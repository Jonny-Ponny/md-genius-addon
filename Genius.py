# Genius.py
# Addon implementation using Genius API + lyricsgenius

import math
import os
import threading
import time
from typing import Any, Dict, List, Optional

import lyricsgenius
from addon_base import MetadataFetcher


def _env_float(name: str, default: float) -> float:
    """Read a float environment variable without crashing on bad values."""
    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) else default


class Genius(MetadataFetcher):
    name = "Genius"
    id = "genius"
    description = "Fetch song and album metadata along with lyrics from Genius"
    version = "1.1.0"
    github = "https://github.com/Jonny-Ponny/md-genius-addon"

    required_env_vars = ["MD_GENIUS_ACCESS_TOKEN", "MD_GENIUS_REQUEST_DELAY"]

    ACCESS_TOKEN = os.getenv("MD_GENIUS_ACCESS_TOKEN", "").strip()
    REQUEST_DELAY = _env_float("MD_GENIUS_REQUEST_DELAY", 0.2)
    REQUEST_TIMEOUT = 20
    RETRIES = 2
    MAX_RESULTS = 50
    MAX_SEARCH_PAGES = 10
    MAX_ALBUM_PAGES = 100

    USER_AGENT = (
        f"metadata-docker-genius-addon/{version} "
        "(+https://github.com/Jonny-Ponny/md-genius-addon)"
    )

    # The app creates a new fetcher instance per API request, so the delay
    # state has to live on the class to apply across requests.
    _rate_lock = threading.Lock()
    _last_request_time = 0.0

    def __init__(self):
        self.genius = None

    def _client(self):
        if not self.ACCESS_TOKEN:
            raise RuntimeError("MD_GENIUS_ACCESS_TOKEN is required")
        if self.genius is None:
            self.genius = lyricsgenius.Genius(
                self.ACCESS_TOKEN,
                timeout=self.REQUEST_TIMEOUT,
                sleep_time=0.0,
                retries=self.RETRIES,
                user_agent=self.USER_AGENT,
                remove_section_headers=False,
                skip_non_songs=True,
            )
        return self.genius

    def _rate_limit(self):
        delay = max(0.0, self.REQUEST_DELAY)
        if delay <= 0:
            return

        cls = type(self)
        with cls._rate_lock:
            now = time.monotonic()
            elapsed = now - cls._last_request_time
            if elapsed < delay:
                time.sleep(delay - elapsed)
            cls._last_request_time = time.monotonic()

    @staticmethod
    def _string(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        return str(value).strip()

    @classmethod
    def _first_string(cls, *values: Any) -> str:
        for value in values:
            text = cls._string(value)
            if text:
                return text
        return ""

    @staticmethod
    def _first_present(*values: Any) -> Any:
        for value in values:
            if value is not None and value != "":
                return value
        return None

    @staticmethod
    def _to_int(value: Any) -> Optional[int]:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @classmethod
    def _validate_id(cls, value: Any, kind: str) -> str:
        text = cls._string(value)
        if not (text.isascii() and text.isdigit()):
            raise RuntimeError(f"Invalid Genius {kind} ID: {text or '(empty)'}")
        return text

    @classmethod
    def _format_date(cls, data: Optional[Dict[str, Any]]) -> str:
        if not isinstance(data, dict):
            return ""

        release_date = cls._first_string(data.get("release_date"))
        if release_date:
            return release_date

        components = data.get("release_date_components")
        if isinstance(components, dict):
            year = cls._to_int(components.get("year"))
            month = cls._to_int(components.get("month"))
            day = cls._to_int(components.get("day"))
            if year:
                if month and day:
                    return f"{year:04d}-{month:02d}-{day:02d}"
                if month:
                    return f"{year:04d}-{month:02d}"
                return f"{year:04d}"

        return cls._first_string(
            data.get("release_date_for_display"),
            data.get("release_date_with_abbreviated_month_for_display"),
        )

    @classmethod
    def _release_type(cls, album: Optional[Dict[str, Any]]) -> str:
        if not isinstance(album, dict):
            return ""
        value = cls._first_string(album.get("album_type"), album.get("type"))
        if not value:
            return ""
        labels = {
            "ep": "EP",
            "single": "Single",
            "album": "Album",
            "compilation": "Compilation",
        }
        return labels.get(value.casefold(), value.title())

    @staticmethod
    def _join_extra(parts: List[str]) -> str:
        unique = []
        seen = set()
        for part in parts:
            if not isinstance(part, str):
                continue
            part = part.strip()
            if part and part.casefold() not in seen:
                seen.add(part.casefold())
                unique.append(part)
        return " · ".join(unique)

    @classmethod
    def _artist_name(cls, data: Optional[Dict[str, Any]], fallback: str = "") -> str:
        if not isinstance(data, dict):
            return fallback

        primary = data.get("primary_artist")
        if isinstance(primary, dict):
            name = cls._first_string(primary.get("name"))
            if name:
                return name

        for key in ("primary_artist_names", "artist_names"):
            name = cls._first_string(data.get(key))
            if name:
                return name

        artist = data.get("artist")
        if isinstance(artist, dict):
            name = cls._first_string(artist.get("name"))
            if name:
                return name
        if isinstance(artist, str):
            name = cls._first_string(artist)
            if name:
                return name

        return fallback

    @classmethod
    def _song_search_extra_info(cls, info: Dict[str, Any]) -> str:
        parts = []
        if info.get("instrumental"):
            parts.append("Instrumental")
        elif info.get("lyrics_state") not in (None, "complete"):
            parts.append("Lyrics unavailable")
        return cls._join_extra(parts)

    def _clamp_limit(self, limit: Any, default: int = 5) -> int:
        try:
            value = int(limit)
        except (TypeError, ValueError):
            value = default
        if value <= 0:
            return 0
        return min(value, self.MAX_RESULTS)

    @staticmethod
    def _error_message(exc: Exception) -> str:
        message = str(exc).strip()
        lowered = message.casefold()
        if (
            "invalid_token" in lowered
            or "status code: 401" in lowered
            or "http 401" in lowered
            or "status code: 403" in lowered
            or "http 403" in lowered
            or "unauthorized" in lowered
        ):
            return (
                "Genius rejected the access token; "
                "check MD_GENIUS_ACCESS_TOKEN"
            )
        if (
            "status code: 429" in lowered
            or "http 429" in lowered
            or "rate limit" in lowered
            or "too many requests" in lowered
        ):
            return (
                "Genius rate limit reached; "
                "increase MD_GENIUS_REQUEST_DELAY"
            )
        return message or exc.__class__.__name__

    # ---------- Search methods ----------

    def _search_songs(self, query: str, limit: int) -> List[Dict[str, Any]]:
        client = self._client()
        results = []
        seen_ids = set()
        page = 1
        seen_pages = set()

        while len(results) < limit and 1 <= page <= self.MAX_SEARCH_PAGES:
            if page in seen_pages:
                break
            seen_pages.add(page)

            self._rate_limit()
            data = client.search_songs(
                query,
                per_page=min(5, limit - len(results)),
                page=page,
            )
            hits = data.get("hits", []) if isinstance(data, dict) else []
            if not isinstance(hits, list) or not hits:
                break

            for hit in hits:
                if not isinstance(hit, dict) or hit.get("type") != "song":
                    continue
                result = hit.get("result")
                if not isinstance(result, dict):
                    continue
                result_id = self._first_string(result.get("id"))
                if not result_id or result_id in seen_ids:
                    continue
                seen_ids.add(result_id)
                results.append(result)
                if len(results) >= limit:
                    break

            next_page = data.get("next_page") if isinstance(data, dict) else None
            if next_page in (None, "", 0):
                break
            try:
                page = int(next_page)
            except (TypeError, ValueError):
                break

        return results[:limit]

    @staticmethod
    def _album_hits(data: Any) -> List[Dict[str, Any]]:
        if not isinstance(data, dict):
            return []

        hits = []
        sections = data.get("sections")
        if isinstance(sections, list):
            for section in sections:
                if not isinstance(section, dict):
                    continue
                section_hits = section.get("hits")
                if isinstance(section_hits, list):
                    hits.extend(section_hits)

        if not hits:
            section_hits = data.get("hits")
            if isinstance(section_hits, list):
                hits.extend(section_hits)

        return hits

    def _search_albums(self, query: str, limit: int) -> List[Dict[str, Any]]:
        client = self._client()
        results = []
        seen_ids = set()
        page = 1
        seen_pages = set()

        while len(results) < limit and 1 <= page <= self.MAX_SEARCH_PAGES:
            if page in seen_pages:
                break
            seen_pages.add(page)

            self._rate_limit()
            data = client.search_albums(
                query,
                per_page=min(50, max(limit - len(results), 1)),
                page=page,
            )
            hits = self._album_hits(data)
            if not hits:
                break

            for hit in hits:
                if not isinstance(hit, dict):
                    continue
                if hit.get("type") not in (None, "album"):
                    continue
                result = hit.get("result") or hit.get("object") or hit
                if not isinstance(result, dict):
                    continue
                result_id = self._first_string(result.get("id"))
                if not result_id or result_id in seen_ids:
                    continue
                seen_ids.add(result_id)
                results.append(result)
                if len(results) >= limit:
                    break

            next_page = data.get("next_page") if isinstance(data, dict) else None
            if next_page in (None, "", 0):
                break
            try:
                page = int(next_page)
            except (TypeError, ValueError):
                break

        return results[:limit]

    def search_songs(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        query = str(query or "").strip()
        limit = self._clamp_limit(limit)
        if not query or limit <= 0:
            return []

        try:
            raw_results = self._search_songs(query, limit)
        except Exception as exc:
            raise RuntimeError(
                f"Genius song search failed: {self._error_message(exc)}"
            ) from exc

        results = []
        for info in raw_results:
            song_id = self._first_string(info.get("id"))
            if not song_id:
                continue

            entry = {
                "id": song_id,
                "title": self._first_string(
                    info.get("title"),
                    info.get("title_with_featured"),
                ) or "Unknown",
                "artist": self._artist_name(info, "Unknown Artist"),
            }

            cover = self._first_string(
                info.get("song_art_image_thumbnail_url"),
                info.get("header_image_thumbnail_url"),
            )
            if cover:
                entry["coverart"] = cover

            date = self._format_date(info)
            if date:
                entry["date"] = date

            extra_info = self._song_search_extra_info(info)
            if extra_info:
                entry["extraInfo"] = extra_info

            results.append(entry)

        return results

    def search_albums(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        query = str(query or "").strip()
        limit = self._clamp_limit(limit)
        if not query or limit <= 0:
            return []

        try:
            raw_results = self._search_albums(query, limit)
        except Exception as exc:
            raise RuntimeError(
                f"Genius album search failed: {self._error_message(exc)}"
            ) from exc

        results = []
        for info in raw_results:
            album_id = self._first_string(info.get("id"))
            if not album_id:
                continue

            entry = {
                "id": album_id,
                "title": self._first_string(
                    info.get("name"),
                    info.get("title"),
                ) or "Unknown",
                "artist": self._artist_name(info, "Unknown Artist"),
            }

            cover = self._first_string(
                info.get("cover_art_thumbnail_url"),
                info.get("cover_art_url"),
            )
            if cover:
                entry["coverart"] = cover

            date = self._format_date(info)
            if date:
                entry["date"] = date

            release_type = self._release_type(info)
            if release_type:
                entry["extraInfo"] = release_type

            results.append(entry)

        return results

    # ---------- Fetch methods ----------

    def _fetch_song_data(self, song_id: str) -> Dict[str, Any]:
        client = self._client()
        self._rate_limit()
        response = client.song(int(song_id))
        if isinstance(response, dict):
            song_data = response.get("song")
            if isinstance(song_data, dict):
                return song_data
            if response.get("id") is not None:
                return response
        raise RuntimeError(f"No song found for Genius ID {song_id}")

    def _fetch_lyrics(
        self,
        song_data: Dict[str, Any],
        song_id: str,
    ) -> Optional[str]:
        if song_data.get("instrumental"):
            return None

        existing = song_data.get("lyrics")
        if isinstance(existing, str) and existing.strip():
            return existing

        client = self._client()
        self._rate_limit()
        try:
            url = self._first_string(song_data.get("url"))
            if url:
                lyrics = client.lyrics(song_url=url)
            else:
                lyrics = client.lyrics(song_id=int(song_id))
        except Exception:
            return None

        if isinstance(lyrics, str) and lyrics.strip():
            return lyrics
        return None

    def _build_track_metadata(
        self,
        song_dict: Dict[str, Any],
        album_dict: Optional[Dict[str, Any]] = None,
        lyrics: Optional[str] = None,
        track_number: Any = None,
        disc_number: Any = None,
    ) -> Dict[str, Any]:
        track: Dict[str, Any] = {}

        song_id = self._first_string(song_dict.get("id"))
        if song_id:
            track["genius_song_id"] = song_id

        title = self._first_string(
            song_dict.get("title"),
            song_dict.get("title_with_featured"),
        )
        if title:
            track["title"] = title

        album = album_dict if isinstance(album_dict, dict) and album_dict else None
        if album is None and isinstance(song_dict.get("album"), dict) and song_dict["album"]:
            album = song_dict["album"]

        artist = self._artist_name(song_dict)
        if not artist and album:
            artist = self._artist_name(album)
        if artist:
            track["artist"] = artist

        album_artist = self._artist_name(album) if album else ""
        album_artist = album_artist or artist
        if album_artist:
            track["albumArtist"] = album_artist

        date = self._format_date(song_dict) or self._format_date(album)
        if date:
            track["date"] = date

        release_type = self._release_type(album)
        if release_type:
            track["releaseType"] = release_type

        if album:
            album_name = self._first_string(album.get("name"), album.get("title"))
            if album_name:
                track["album"] = album_name

            album_id = self._first_string(album.get("id"))
            if album_id:
                track["genius_album_id"] = album_id

            picture = self._first_string(album.get("cover_art_url"))
        else:
            picture = ""

        if not picture:
            picture = self._first_string(
                song_dict.get("song_art_image_url"),
                song_dict.get("header_image_url"),
                song_dict.get("song_art_image_thumbnail_url"),
                song_dict.get("header_image_thumbnail_url"),
            )
        if picture:
            track["picture"] = picture

        lyrics_text = (
            lyrics
            if isinstance(lyrics, str) and lyrics.strip()
            else song_dict.get("lyrics")
        )
        has_lyrics = isinstance(lyrics_text, str) and bool(lyrics_text.strip())
        if has_lyrics:
            track["unsyncedLyrics"] = lyrics_text

        track_number_text = self._first_string(track_number)
        disc_number_text = self._first_string(disc_number)
        if track_number_text:
            track["trackNumber"] = track_number_text
        if disc_number_text:
            track["diskNumber"] = disc_number_text

        extra_parts = []
        if release_type:
            extra_parts.append(release_type)

        disc_num = self._to_int(disc_number_text)
        if track_number_text:
            if disc_num and disc_num > 1:
                extra_parts.append(
                    f"Disc {disc_number_text} · Track {track_number_text}"
                )
            else:
                extra_parts.append(f"Track {track_number_text}")
        elif disc_number_text:
            extra_parts.append(f"Disc {disc_number_text}")

        if song_dict.get("instrumental"):
            extra_parts.append("Instrumental")
        elif not has_lyrics:
            extra_parts.append("Lyrics unavailable")

        extra_info = self._join_extra(extra_parts)
        if extra_info:
            track["extraInfo"] = extra_info

        return self._clean_dict(track)

    def fetch_song_metadata(self, song_id: str) -> Dict[str, Any]:
        try:
            song_id = self._validate_id(song_id, "song")
            song_data = self._fetch_song_data(song_id)
            lyrics = self._fetch_lyrics(song_data, song_id)
            return self._build_track_metadata(song_data, lyrics=lyrics)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to fetch song {song_id} from Genius: "
                f"{self._error_message(exc)}"
            ) from exc

    def _fetch_album_tracks(self, album_id: str) -> List[Dict[str, Any]]:
        client = self._client()
        tracks = []
        page = 1
        seen_pages = set()

        while 1 <= page <= self.MAX_ALBUM_PAGES:
            if page in seen_pages:
                break
            seen_pages.add(page)

            self._rate_limit()
            data = client.album_tracks(
                int(album_id),
                per_page=50,
                page=page,
            )

            if isinstance(data, list):
                page_tracks = data
                next_page = None
            elif isinstance(data, dict):
                page_tracks = data.get("tracks", [])
                next_page = data.get("next_page")
            else:
                break

            if not isinstance(page_tracks, list) or not page_tracks:
                break

            tracks.extend(page_tracks)

            if next_page in (None, "", 0):
                break
            try:
                page = int(next_page)
            except (TypeError, ValueError):
                break

        return tracks

    def fetch_album_metadata(self, album_id: str) -> List[Dict[str, Any]]:
        try:
            album_id = self._validate_id(album_id, "album")
            client = self._client()

            self._rate_limit()
            album_raw = client.album(int(album_id))
            if isinstance(album_raw, dict):
                album_info = album_raw.get("album")
                if not isinstance(album_info, dict) and album_raw.get("id") is not None:
                    album_info = album_raw
            else:
                album_info = None

            if not isinstance(album_info, dict) or not album_info:
                raise RuntimeError(f"No album found for Genius ID {album_id}")

            tracks_metadata = []
            for item in self._fetch_album_tracks(album_id):
                if not isinstance(item, dict):
                    continue

                song_info = item.get("song")
                if not isinstance(song_info, dict):
                    continue

                song_id = self._first_string(song_info.get("id"))
                if not song_id:
                    continue

                track_number = self._first_present(
                    item.get("disc_track_number"),
                    item.get("number"),
                    item.get("track_number"),
                )
                disc_number = self._first_present(
                    item.get("disc_number"),
                    item.get("disc"),
                )

                try:
                    song_data = self._fetch_song_data(song_id)
                    lyrics = self._fetch_lyrics(song_data, song_id)
                    track_meta = self._build_track_metadata(
                        song_data,
                        album_dict=album_info,
                        lyrics=lyrics,
                        track_number=track_number,
                        disc_number=disc_number,
                    )
                except Exception as exc:
                    error_message = self._error_message(exc)
                    if error_message.startswith(
                        (
                            "Genius rejected the access token",
                            "Genius rate limit reached",
                        )
                    ):
                        raise

                    # Keep album metadata even when an individual track
                    # lookup fails for another reason.
                    track_meta = self._build_track_metadata(
                        song_info,
                        album_dict=album_info,
                        track_number=track_number,
                        disc_number=disc_number,
                    )

                tracks_metadata.append(track_meta)

            return tracks_metadata
        except Exception as exc:
            raise RuntimeError(
                f"Failed to fetch album {album_id} from Genius: "
                f"{self._error_message(exc)}"
            ) from exc

    @staticmethod
    def _clean_dict(data: Dict[str, Any]) -> Dict[str, Any]:
        """Filter out keys with None or empty string values."""
        return {
            key: value
            for key, value in data.items()
            if value is not None and value != ""
        }

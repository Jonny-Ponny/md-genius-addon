# Genius.py
# Addon implementation using Genius API + lyricsgenius
# v1.0.0

import os
import time
import lyricsgenius

from typing import List, Dict, Any, Optional

from addon_base import MetadataFetcher


class Genius(MetadataFetcher):
    name = "Genius"
    id = "genius"
    description = "Fetch song and album metadata along with lyrics from Genius"

    required_env_vars = ["MD_GENIUS_ACCESS_TOKEN", "MD_GENIUS_REQUEST_DELAY"]

    ACCESS_TOKEN = os.getenv("MD_GENIUS_ACCESS_TOKEN", "")
    REQUEST_DELAY = float(os.getenv("MD_GENIUS_REQUEST_DELAY", "0.0"))

    def __init__(self):

        token = self.ACCESS_TOKEN if self.ACCESS_TOKEN else None
        self.genius = lyricsgenius.Genius(token)
        self.genius.verbose = False
        self.genius.skip_non_songs = True
        self.genius.remove_section_headers = False

        self._last_request_time = 0.0

    def _rate_limit(self):
        if self.REQUEST_DELAY > 0:
            now = time.time()
            elapsed = now - self._last_request_time
            if elapsed < self.REQUEST_DELAY:
                time.sleep(self.REQUEST_DELAY - elapsed)
            self._last_request_time = time.time()

    def _clean_dict(self, d: Dict) -> Dict:
        """Filter out keys with None or empty string values."""
        return {k: v for k, v in d.items() if v is not None and v != ""}

    def _extract_genres(self, song_dict: Dict) -> Optional[str]:
        """Extract genre tags from Genius song object."""
        tags = song_dict.get("tags", [])
        if not tags and isinstance(song_dict.get("custom_performances"), list):
            tags = song_dict.get("custom_performances", [])

        extracted = []
        if isinstance(tags, list):
            for t in tags:
                if isinstance(t, dict) and t.get("name"):
                    extracted.append(t["name"].title())
                elif isinstance(t, str):
                    extracted.append(t.title())

        if extracted:
            return "; ".join(dict.fromkeys(extracted))
        return None

    def _build_track_metadata(self, song_dict: Dict, album_dict: Optional[Dict] = None) -> Dict[str, Any]:
        track: Dict[str, Any] = {}

        track["genius_song_id"] = str(song_dict.get("id"))
        track["title"] = song_dict.get("title") or song_dict.get("title_with_featured")

        # Artists & Album Artists
        primary_artist = song_dict.get("primary_artist", {})
        artist_name = primary_artist.get("name") if isinstance(primary_artist, dict) else None
        track["artist"] = artist_name or song_dict.get("artist", "Unknown Artist")

        # Set albumArtist (defaults to artist if no albumArtist specified)
        if album_dict:
            album_artist = album_dict.get("artist", {})
            if isinstance(album_artist, dict) and album_artist.get("name"):
                track["albumArtist"] = album_artist.get("name")
            elif isinstance(album_artist, str) and album_artist:
                track["albumArtist"] = album_artist
            else:
                track["albumArtist"] = track["artist"]
        else:
            track["albumArtist"] = track["artist"]

        # Featured, Producers, Writers
        featured = [a.get("name") for a in song_dict.get("featured_artists", []) if a.get("name")]
        if featured:
            track["genius_featured_artists"] = "; ".join(featured)

        producers = [a.get("name") for a in song_dict.get("producer_artists", []) if a.get("name")]
        if producers:
            track["genius_producers"] = "; ".join(producers)

        writers = [a.get("name") for a in song_dict.get("writer_artists", []) if a.get("name")]
        if writers:
            track["genius_writers"] = "; ".join(writers)

        # Genres / Tags
        genre_str = self._extract_genres(song_dict)
        if genre_str:
            track["genre"] = genre_str

        # Full Release Date as Year
        release_date = (song_dict.get("release_date") or (album_dict.get("release_date") if album_dict else None))
        if release_date:
            track["year"] = release_date

        # Album Details & Cover Art
        if album_dict:
            track["album"] = album_dict.get("name")
            # Always prioritize album cover art if provided
            track["picture"] = album_dict.get("cover_art_url") or song_dict.get("song_art_image_url")
            track["genius_album_id"] = str(album_dict.get("id"))
        elif song_dict.get("album"):
            album_info = song_dict["album"]
            track["album"] = album_info.get("name")
            track["picture"] = album_info.get("cover_art_url") or song_dict.get("song_art_image_url")
            track["genius_album_id"] = str(album_info.get("id"))
        else:
            track["picture"] = song_dict.get("header_image_thumbnail_url") or song_dict.get("song_art_image_url")

        # Lyrics
        lyrics = song_dict.get("lyrics")
        if lyrics:
            track["unsyncedLyrics"] = lyrics

        return self._clean_dict(track)

    def search_songs(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        try:
            self._rate_limit()
            res = self.genius.search_songs(query, per_page=min(limit, 50))
            hits = res.get("hits", []) if isinstance(res, dict) else []

            results = []
            for hit in hits[:limit]:
                if hit.get("type") != "song":
                    continue

                song_info = hit.get("result", {})
                primary_artist = song_info.get("primary_artist", {})

                entry = {
                    "id": str(song_info.get("id")),
                    "title": song_info.get("title"),
                    "artist": primary_artist.get("name") if primary_artist else "Unknown Artist",
                    "coverart": song_info.get("song_art_image_thumbnail_url"),
                }
                results.append(self._clean_dict(entry))

            return results
        except Exception:
            return []

    def search_albums(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        try:
            self._rate_limit()
            res = self.genius.search_albums(query, per_page=min(limit, 50))
            
            hits = []
            if isinstance(res, dict):
                hits = res.get("sections", [{}])[0].get("hits", []) if "sections" in res else res.get("hits", [])
            elif isinstance(res, list):
                hits = res

            results = []
            for hit in hits[:limit]:
                album_info = hit.get("result") or hit.get("object") or hit
                if not isinstance(album_info, dict):
                    continue

                artist_info = album_info.get("artist", {})
                artist_name = artist_info.get("name") if isinstance(artist_info, dict) else album_info.get("artist")

                entry = {
                    "id": str(album_info.get("id")),
                    "title": album_info.get("name") or album_info.get("title"),
                    "artist": artist_name or "Unknown Artist",
                    "coverart": album_info.get("cover_art_url"),
                }
                
                rel_date = album_info.get("release_date_for_display") or album_info.get("release_date")
                if rel_date:
                    entry["year"] = rel_date

                if entry.get("id") and entry.get("title"):
                    results.append(self._clean_dict(entry))

            return results
        except Exception:
            return []

    def fetch_song_metadata(self, song_id: str, album_dict: Optional[Dict] = None) -> Dict[str, Any]:
        try:
            self._rate_limit()
            song = self.genius.song(int(song_id))
            if not song or "song" not in song:
                raise RuntimeError(f"No song found for ID {song_id}")

            song_data = song["song"]

            if "lyrics" not in song_data or not song_data["lyrics"]:
                try:
                    song_data["lyrics"] = self.genius.lyrics(song_id=int(song_id))
                except Exception:
                    pass

            return self._build_track_metadata(song_data, album_dict=album_dict)
        except Exception as e:
            raise RuntimeError(f"Failed to fetch song {song_id} from Genius: {e}")

    def fetch_album_metadata(self, album_id: str) -> List[Dict[str, Any]]:
        try:
            self._rate_limit()

            album_raw = self.genius.album(int(album_id))
            album_info = album_raw.get("album", {}) if isinstance(album_raw, dict) else {}

            tracks_raw = self.genius.album_tracks(int(album_id))
            tracks_list = tracks_raw.get("tracks", []) if isinstance(tracks_raw, dict) else []

            tracks_metadata = []

            album_cover = album_info.get("cover_art_url")

            for item in tracks_list:
                song_info = item.get("song")
                if not song_info:
                    continue

                song_id = song_info.get("id")
                if not song_id:
                    continue

                try:
                    track_meta = self.fetch_song_metadata(str(song_id), album_dict=album_info)
                except Exception:
                    track_meta = self._build_track_metadata(song_info, album_dict=album_info)

                # Track and Disc numbers
                track_number = item.get("number") or item.get("track_number")
                disc_number = item.get("disc_number") or item.get("disc")

                if track_number is not None:
                    track_meta["track"] = str(track_number)
                if disc_number is not None:
                    track_meta["disk"] = str(disc_number)

                if "album" not in track_meta and album_info.get("name"):
                    track_meta["album"] = album_info.get("name")
                
                # Enforce album coverart as the picture field in album fetch mode
                if album_cover:
                    track_meta["picture"] = album_cover

                tracks_metadata.append(self._clean_dict(track_meta))

            return tracks_metadata

        except Exception as e:
            raise RuntimeError(f"Failed to fetch album {album_id} from Genius: {e}")
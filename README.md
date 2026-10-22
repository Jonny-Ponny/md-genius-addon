# md-genius-addon

Addon for [metadata-docker](https://github.com/Jonny-Ponny/metadata-docker) that uses the [Genius](https://genius.com/) API and `lyricsgenius` to search for songs and albums, fetch metadata, and retrieve plain (unsynced) lyrics.

**Version:** `1.1.0` · **Source:** <https://github.com/Jonny-Ponny/md-genius-addon>

## Features

- Search Genius songs and albums with pagination.
- Fetch song metadata and lyrics by Genius song ID.
- Fetch album metadata, track/disc numbers, and lyrics for each album track.
- Prefer high-resolution artwork for fetched metadata.
- Include `extraInfo` summaries for search results and fetched tracks.
- Apply a configurable, class-wide request delay for rate limiting.

## Requirements

- A running [metadata-docker](https://github.com/Jonny-Ponny/metadata-docker) instance.
- A Genius API client access token from <https://genius.com/api-clients>.
- Python dependencies from `requirements.txt` (`lyricsgenius` and `requests`).

## Installation

1. Clone this repository into metadata-docker's `/addons` directory.
2. Set `MD_GENIUS_ACCESS_TOKEN` in `docker-compose.yml` or your environment.
3. Restart the container so metadata-docker can discover the addon.

## Environment Variables

| Variable | Purpose | Required | Default |
|----------|---------|----------|---------|
| `MD_GENIUS_ACCESS_TOKEN` | Genius API client access token | Yes | `""` |
| `MD_GENIUS_REQUEST_DELAY` | Delay in seconds between requests to Genius | No | `0.2` |

`MD_GENIUS_REQUEST_DELAY` is applied across addon instances, so rate limiting also works when metadata-docker creates a new fetcher for each request. Set it to `0` to disable the delay. Network requests time out after 20 seconds and transient failures are retried twice by `lyricsgenius`.

## Supported Methods

| Method | Description |
|--------|-------------|
| `search_songs(query, limit=5)` | Search for songs. Results are capped at 50. |
| `fetch_song_metadata(song_id)` | Fetch a song's metadata and lyrics. |
| `search_albums(query, limit=5)` | Search for albums. Results are capped at 50. |
| `fetch_album_metadata(album_id)` | Fetch album metadata and lyrics for all album tracks. |

Song searches are paginated in groups of 5 because of the Genius search API limit. Album tracks are paginated in groups of 50.

## Search Result Fields

Song and album search results use the standard metadata-docker result shape:

- `id` - Genius song or album ID
- `title` - Song or album title
- `artist` - Primary artist
- `date` - Release date, when available
- `coverart` - Thumbnail artwork URL
- `extraInfo` - Additional display text

For songs, `extraInfo` may show `Instrumental` or `Lyrics unavailable`. For albums, it may show the release type (`Album`, `Single`, `EP`, etc.) when Genius provides one.

## Metadata Fields

Fetched metadata uses the current metadata-docker field names:

- `genius_song_id` - Unique Genius song identifier
- `genius_album_id` - Unique Genius album identifier
- `title` - Song title
- `artist` - Primary track artist
- `album` - Album title
- `albumArtist` - Album artist
- `date` - Release date in `YYYY-MM-DD`, `YYYY-MM`, or `YYYY` form when available
- `releaseType` - `Album`, `Single`, `EP`, `Compilation`, or another Genius album type
- `picture` - High-resolution cover art URL
- `trackNumber` - Track number (album fetches)
- `diskNumber` - Disc number (album fetches)
- `unsyncedLyrics` - Plain, unsynced lyrics when available
- `extraInfo` - Display-only summary of release type, track/disc number, and lyric/instrumental status

`genius_song_id` and `genius_album_id` are the only Genius-specific fields returned. `extraInfo` is display-only and is not written to file tags.

## Notes and Behavior

- The addon requires `MD_GENIUS_ACCESS_TOKEN` for search and fetch operations. Without it, calls return an error explaining that the token is required.
- Genius does not expose reliable genre metadata, so this addon does not return a `genre` field. Performer, producer, writer, and custom-performance breakdowns are not returned; only the Genius song and album IDs are exposed as Genius-specific metadata.
- Fetched metadata omits fields that Genius does not provide. For example, a track without available lyrics still returns its other metadata and reports `Lyrics unavailable` in `extraInfo`.
- Album fetches retrieve each track separately so they can include lyrics. This can take longer for large albums; increase `MD_GENIUS_REQUEST_DELAY` if Genius rate-limits requests.
- If an individual per-track lookup fails during an album fetch, the addon still returns that track's album metadata without lyrics instead of failing the whole album. Authentication and rate-limit errors still fail the request with a clear message.

## Troubleshooting

- **`MD_GENIUS_ACCESS_TOKEN is required`**: Set the token in the environment and restart the container.
- **Invalid or expired token errors**: Create a new token in the Genius API client settings and update `MD_GENIUS_ACCESS_TOKEN`.
- **Lyrics unavailable**: Genius may not host lyrics for the song, or the lyrics page may not be accessible. Other metadata is still returned.
- **Rate limit or timeout errors**: Increase `MD_GENIUS_REQUEST_DELAY` and try again.
- **No album tracks returned**: The Genius album may have no linked tracks, or the album ID may be stale.

## License

This project is licensed under the GNU Affero General Public License v3.0. See [LICENSE](LICENSE).

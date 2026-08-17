# md-genius-addon

Addon for [metadata-docker](https://github.com/Jonny-Ponny/metadata-docker) that uses the [Genius](https://genius.com/) API and `lyricsgenius` to fetch song and album metadata, along with full lyrics.

## Environment Variables

This addon requires a Genius Access Token to communicate with the Genius API. 
All runtime configurations can be managed via environment variables.

| Variable | Purpose | Required | Default |
|----------|---------|----------------|---------|
| `MD_GENIUS_ACCESS_TOKEN` | Genius API Client Access Token | Yes | `""` |
| `MD_GENIUS_REQUEST_DELAY` | Delay in seconds between API requests to handle rate limits | No | `0.0` |

## Metadata Fields

The addon returns standard fields expected by metadata-docker along with Genius-specific attributes

- `genius_song_id` - Unique Genius identifier for the song
- `genius_album_id` - Unique Genius identifier for the album
- `title` - Song title
- `artist` - Primary track artist
- `album` - Album title
- `albumArtist` - Album artist
- `year` - Release date string
- `picture` - Cover art image URL
- `track` - Track number
- `disk` - Disc number
- `unsyncedLyrics` - Full song lyrics

Additional Genius-specific fields include `genius_featured_artists`, `genius_producers`, and `genius_writers`

## Using This Addon

1. Place the addon file (`Genius.py`) and its requirements file in metadata-docker `/addons` folder(git clone this repo into `/addons`).
2. Set your `MD_GENIUS_ACCESS_TOKEN` in `docker-compose.yml`.
3. Restart the container for auto-discovery.
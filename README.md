# RADIOKING

Private playlist-growth control room for the public **Hideout City** playlist brand.

## What works now

- Maintains five Spotify playlists for Hideout City.
- Reads Streambase/Cyanite signals for genre, mood, seed playlist, and related-artist fit.
- Stores Spotify OAuth locally and can refresh from `SPOTIFY_REFRESH_TOKEN` in GitHub Actions.
- Saves and pushes playlist artwork.
- Generates Spotify/Cyanite candidate tracks.
- Snapshots Spotify followers and total playlist tracks.
- Serves a free Hideout City link-in-bio page with per-playlist click tracking.
- Generates a guarded weekly growth plan.
- Can push the weekly plan automatically when autopilot is enabled.

## Weekly growth rules

RADIOKING is intentionally conservative:

- Fill playlists toward the target length before rotating.
- Default target length is 60 tracks.
- Default weekly change limit is 8 songs per playlist.
- Keep anchor songs stable.
- Only rotate from the non-anchor tail once a playlist is mature.
- Avoid duplicate artists in the same weekly batch.
- Avoid adding tracks already live in the playlist.
- Prefer candidates backed by Streambase/Cyanite playlist and artist signals.
- Save every add/remove decision to the local SQLite database.

## Run locally

```bash
streamlit run app.py --server.port 8505 --server.address 127.0.0.1
```

## Link-in-bio tracking

RADIOKING includes a free Hideout City bio page and tracked Spotify redirects.

- Bio page: `/?bio=1`
- Tracked playlist links: `/?go=<playlist-slug>&src=instagram`
- Admin metrics: open the **Bio Links** tab in the RADIOKING dashboard.

Set `RADIOKING_PUBLIC_BASE_URL` to the deployed public app URL before putting the link in Instagram. Locally, the dashboard will show `http://127.0.0.1:8505`.

For Streamlit Community Cloud, deploy `app.py` and set these app secrets:

```toml
RADIOKING_PUBLIC_ONLY = "true"
RADIOKING_PUBLIC_BASE_URL = "https://your-app-name.streamlit.app"
```

`RADIOKING_PUBLIC_ONLY` makes the hosted app open directly to the public Hideout City bio page instead of exposing the private control dashboard.

## Run the weekly engine locally

Dry-run, report only:

```bash
python radioking_weekly.py
```

Generate and push to Spotify:

```bash
python radioking_weekly.py --auto-push
```

## GitHub Action

Workflow: `.github/workflows/radioking-weekly-growth.yml`

Default behavior is dry-run. It creates a weekly report artifact and does not change Spotify unless autopilot is enabled.

Required GitHub secrets:

- `SPOTIFY_CLIENT_ID`
- `SPOTIFY_CLIENT_SECRET`
- `SPOTIFY_REFRESH_TOKEN`

Optional GitHub variables:

- `RADIOKING_AUTO_PUSH=true` to let the scheduled job update Spotify automatically.
- `RADIOKING_REFRESH_CANDIDATES=true` to let the weekly job resolve new Spotify candidates. Leave this off for cheaper, faster scheduled runs.
- `RADIOKING_PUBLIC_BASE_URL=https://your-public-radioking-url` for generated bio links.
- `SPOTIFY_REDIRECT_URI=http://127.0.0.1:8505/`
- `STREAMBASE_DB=/path/to/streambase.sqlite` if the runner has access to a Streambase database.

Manual runs can override autopush with the workflow dispatch inputs.

## Chartmetric later

Chartmetric should plug into the candidate scoring layer, not replace the automation. The engine already has room for better momentum, artist-size, and playlist-market signals once the API is connected.

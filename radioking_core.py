from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import time
import base64
import html
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
ARTWORK_DIR = DATA_DIR / "artwork"
DB_PATH = DATA_DIR / "radioking.sqlite"
PUBLIC_SEED_PATH = APP_DIR / "radioking_public_seed.json"
HISTORY_PATH = DATA_DIR / "radioking_history.json"
STREAMBASE_ENV = Path(
    "/Users/nicksadler/Documents/Codex/2026-06-11/lets-get-back-to-streambass/work/streambase-crm/streambase-crm/.env"
)
DEFAULT_STREAMBASE_DB = (
    "/Users/nicksadler/Documents/Codex/2026-06-11/lets-get-back-to-streambass/"
    "work/streambase-crm/streambase-crm/local_data/streambase.sqlite"
)
STREAMBASE_DB = Path(os.getenv("STREAMBASE_DB") or DEFAULT_STREAMBASE_DB)
SPOTIFY_REDIRECT_URI = os.getenv("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8505/")
SPOTIFY_SCOPES = "playlist-modify-public playlist-modify-private playlist-read-private playlist-read-collaborative ugc-image-upload"

HISTORY_TABLES = [
    "playlist_tracks",
    "weekly_runs",
    "weekly_changes",
    "playlist_snapshots",
    "cyanite_source_playlists",
    "cyanite_playlist_tracks",
    "playlist_strategy_settings",
    "strategy_runs",
    "strategy_candidate_adjustments",
]

NOISE_TAGS = {
    "00",
    "01",
    "02",
    "03",
    "unknown",
    "na",
    "n/a",
    "none",
    "",
}


DEFAULT_PLAYLISTS = [
    {
        "name": "Indie Dance & Alt Pop Discovery",
        "positioning": "New indie dance, electro-pop, and alternative dance records with enough pulse for repeat listens.",
        "genre_focus": "Electronic Dance; Pop; Rock",
        "mood_focus": "Energetic; Cool; Uplifting; Sexy",
    },
    {
        "name": "Nu Disco, Funk & Indie Groove",
        "positioning": "Funky indie, nu disco, and groove-first pop that feels social without being obvious.",
        "genre_focus": "Funk / Soul; Pop; Electronic Dance",
        "mood_focus": "Happy; Sexy; Uplifting; Chill",
    },
    {
        "name": "Dream Pop & Bedroom Indie",
        "positioning": "Dreamy indie pop, soft alternative, and melodic discoveries built for saves.",
        "genre_focus": "Pop; Singer / Songwriter; Rock",
        "mood_focus": "Chill; Romantic; Ethereal; Calm",
    },
    {
        "name": "Late Night R&B / Chill Pop",
        "positioning": "R&B, chill pop, and left-field late-night songs with a warm, intimate feel.",
        "genre_focus": "R&B; Pop; Funk / Soul",
        "mood_focus": "Sexy; Romantic; Chill; Calm",
    },
    {
        "name": "Dark Synth, Alt Pop & Electronic",
        "positioning": "Dark synth, cinematic electronic, and moody alt-pop for sharper nighttime listening.",
        "genre_focus": "Electronic Dance; Pop; Rock",
        "mood_focus": "Dark; Ethereal; Sad; Energetic",
    },
    {
        "name": "Indie-Folk Roadtrip",
        "positioning": "Campfire harmonies, backroad guitars, and warm indie-folk/Americana discoveries for long drives and quiet mornings.",
        "genre_focus": "Folk / Country; Singer / Songwriter; Rock; Indie",
        "mood_focus": "Warm; Reflective; Chill; Romantic; Calm; Bittersweet",
    },
]


@dataclass(frozen=True)
class StreambaseSignal:
    songs: int
    top_genres: list[tuple[str, int]]
    top_moods: list[tuple[str, int]]
    catalog_tracks: list[dict[str, Any]]


def connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            create table if not exists playlists (
                id integer primary key autoincrement,
                name text not null unique,
                brand text not null default 'Hideout City',
                spotify_playlist_id text,
                description text,
                positioning text,
                genre_focus text,
                mood_focus text,
                target_length integer not null default 60,
                weekly_swap_count integer not null default 8,
                anchor_ratio real not null default 0.20,
                rising_ratio real not null default 0.60,
                discovery_ratio real not null default 0.20,
                status text not null default 'draft',
                created_at text not null,
                updated_at text not null
            );

            create table if not exists playlist_tracks (
                id integer primary key autoincrement,
                playlist_id integer not null,
                title text not null,
                artist text not null,
                source text not null default 'seed',
                role text not null default 'discovery',
                spotify_track_id text,
                streambase_song_id integer,
                momentum_score real not null default 0,
                fit_score real not null default 0,
                added_at text not null,
                removed_at text,
                foreign key (playlist_id) references playlists(id)
            );

            create table if not exists weekly_runs (
                id integer primary key autoincrement,
                run_week text not null unique,
                status text not null default 'draft',
                notes text,
                created_at text not null,
                approved_at text,
                pushed_at text
            );

            create table if not exists weekly_changes (
                id integer primary key autoincrement,
                run_id integer not null,
                playlist_id integer not null,
                action text not null,
                title text not null,
                artist text not null,
                reason text,
                status text not null default 'proposed',
                created_at text not null,
                foreign key (run_id) references weekly_runs(id),
                foreign key (playlist_id) references playlists(id)
            );

            create table if not exists playlist_snapshots (
                id integer primary key autoincrement,
                playlist_id integer not null,
                snapshot_date text not null,
                follower_count integer not null default 0,
                saves integer,
                notes text,
                foreign key (playlist_id) references playlists(id)
            );

            create table if not exists api_connections (
                service text primary key,
                status text not null default 'not_connected',
                detail text,
                updated_at text not null
            );

            create table if not exists spotify_tokens (
                id integer primary key check (id = 1),
                access_token text not null,
                refresh_token text,
                token_type text,
                scope text,
                expires_at integer not null,
                spotify_user_id text,
                spotify_display_name text,
                updated_at text not null
            );

            create table if not exists playlist_candidates (
                id integer primary key autoincrement,
                playlist_id integer not null,
                spotify_track_id text not null,
                title text not null,
                artist text not null,
                album text,
                spotify_url text,
                popularity integer not null default 0,
                candidate_score real not null default 0,
                source text not null default 'cyanite_artist_graph',
                seed_song_title text,
                seed_playlist_name text,
                selected integer not null default 1,
                created_at text not null,
                unique(playlist_id, spotify_track_id),
                foreign key (playlist_id) references playlists(id)
            );

            create table if not exists playlist_artist_candidates (
                id integer primary key autoincrement,
                playlist_id integer not null,
                artist_name text not null,
                candidate_score real not null default 0,
                appearances integer not null default 0,
                seed_song_title text,
                seed_playlist_name text,
                source text not null default 'cyanite_artist_graph',
                selected integer not null default 1,
                created_at text not null,
                unique(playlist_id, artist_name),
                foreign key (playlist_id) references playlists(id)
            );

            create table if not exists spotify_artist_track_cache (
                artist_key text primary key,
                artist_name text not null,
                spotify_track_id text,
                title text,
                artist text,
                album text,
                spotify_url text,
                popularity integer not null default 0,
                updated_at text not null
            );

            create table if not exists playlist_artwork (
                playlist_id integer primary key,
                local_path text not null,
                original_filename text,
                pushed_at text,
                updated_at text not null,
                foreign key (playlist_id) references playlists(id)
            );

            create table if not exists cyanite_source_playlists (
                id integer primary key autoincrement,
                spotify_playlist_id text not null unique,
                playlist_url text not null,
                playlist_name text,
                source_song_ids text,
                source_song_titles text,
                max_fit_score real not null default 0,
                related_artists text,
                fetched_at text,
                fetch_status text not null default 'pending',
                fetch_error text,
                track_count integer not null default 0,
                created_at text not null,
                updated_at text not null
            );

            create table if not exists cyanite_playlist_tracks (
                id integer primary key autoincrement,
                source_playlist_id integer not null,
                spotify_playlist_id text not null,
                spotify_track_id text not null,
                title text not null,
                artist text not null,
                album text,
                spotify_url text,
                position integer not null default 0,
                source_playlist_name text,
                source_song_titles text,
                source_fit_score real not null default 0,
                candidate_score real not null default 0,
                fetched_at text not null,
                unique(spotify_playlist_id, spotify_track_id),
                foreign key (source_playlist_id) references cyanite_source_playlists(id)
            );

            create table if not exists strategy_runs (
                id integer primary key autoincrement,
                run_week text not null,
                model text,
                status text not null default 'draft',
                prompt_json text,
                response_json text,
                summary text,
                created_at text not null,
                applied_at text
            );

            create table if not exists playlist_strategy_settings (
                playlist_id integer primary key,
                weekly_swap_count integer not null default 8,
                candidate_score_bias real not null default 0,
                strategy_notes text,
                updated_at text not null,
                foreign key (playlist_id) references playlists(id)
            );

            create table if not exists strategy_candidate_adjustments (
                id integer primary key autoincrement,
                strategy_run_id integer not null,
                playlist_id integer not null,
                spotify_track_id text not null,
                boost real not null default 0,
                reason text,
                applied_at text,
                created_at text not null,
                foreign key (strategy_run_id) references strategy_runs(id),
                foreign key (playlist_id) references playlists(id)
            );

            create table if not exists bio_link_clicks (
                id integer primary key autoincrement,
                playlist_id integer,
                slug text not null,
                target_url text not null,
                clicked_at text not null,
                referrer text,
                user_agent text,
                ip_address text,
                source text,
                foreign key (playlist_id) references playlists(id)
            );
            """
        )
        _migrate_db(conn)
    seed_defaults()
    load_public_seed()


def _column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"pragma table_info({table})").fetchall()}


def _migrate_db(conn: sqlite3.Connection) -> None:
    weekly_columns = _column_names(conn, "weekly_changes")
    for column, definition in {
        "spotify_track_id": "text",
        "spotify_url": "text",
        "candidate_score": "real not null default 0",
        "role": "text",
        "metadata_json": "text",
        "applied_at": "text",
    }.items():
        if column not in weekly_columns:
            conn.execute(f"alter table weekly_changes add column {column} {definition}")

    snapshot_columns = _column_names(conn, "playlist_snapshots")
    for column, definition in {
        "spotify_total_tracks": "integer",
        "spotify_playlist_name": "text",
    }.items():
        if column not in snapshot_columns:
            conn.execute(f"alter table playlist_snapshots add column {column} {definition}")


def seed_defaults() -> None:
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        for item in DEFAULT_PLAYLISTS:
            description = (
                f"Curated by Hideout City. Updated weekly with rising artists, "
                f"new discoveries, and a few trusted anchors. {item['positioning']}"
            )
            conn.execute(
                """
                insert or ignore into playlists (
                    name, description, positioning, genre_focus, mood_focus, created_at, updated_at
                ) values (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["name"],
                    description,
                    item["positioning"],
                    item["genre_focus"],
                    item["mood_focus"],
                    now,
                    now,
                ),
            )
        for service, detail in {
            "spotify_oauth": "Needed before RADIOKING can create or update playlists in your Spotify account.",
            "chartmetric": "Planned adapter for momentum, genre, artist, and playlist-market signals.",
        }.items():
            conn.execute(
                """
                insert or ignore into api_connections (service, status, detail, updated_at)
                values (?, 'not_connected', ?, ?)
                """,
                (service, detail, now),
            )


def load_public_seed(path: Path = PUBLIC_SEED_PATH) -> None:
    if not path.exists():
        return
    seed = json.loads(path.read_text(encoding="utf-8"))
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        for playlist in seed.get("playlists", []):
            conn.execute(
                """
                insert into playlists (
                    name, brand, spotify_playlist_id, description, positioning,
                    genre_focus, mood_focus, target_length, weekly_swap_count,
                    status, created_at, updated_at
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, 'spotify_created', ?, ?)
                on conflict(name) do update set
                    spotify_playlist_id=excluded.spotify_playlist_id,
                    description=excluded.description,
                    positioning=excluded.positioning,
                    genre_focus=excluded.genre_focus,
                    mood_focus=excluded.mood_focus,
                    target_length=excluded.target_length,
                    weekly_swap_count=excluded.weekly_swap_count,
                    updated_at=excluded.updated_at
                """,
                (
                    playlist["name"],
                    playlist.get("brand", "Hideout City"),
                    playlist.get("spotify_playlist_id"),
                    playlist.get("description"),
                    playlist.get("positioning"),
                    playlist.get("genre_focus"),
                    playlist.get("mood_focus"),
                    int(playlist.get("target_length") or 60),
                    int(playlist.get("weekly_swap_count") or 8),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "select id from playlists where name = ?",
                (playlist["name"],),
            ).fetchone()
            if not row:
                continue
            for candidate in playlist.get("candidates", []):
                conn.execute(
                    """
                    insert into playlist_candidates (
                        playlist_id, spotify_track_id, title, artist, album, spotify_url,
                        popularity, candidate_score, source, seed_song_title,
                        seed_playlist_name, selected, created_at
                    ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                    on conflict(playlist_id, spotify_track_id) do update set
                        title=excluded.title,
                        artist=excluded.artist,
                        album=excluded.album,
                        spotify_url=excluded.spotify_url,
                        popularity=excluded.popularity,
                        candidate_score=excluded.candidate_score,
                        source=excluded.source,
                        seed_song_title=excluded.seed_song_title,
                        seed_playlist_name=excluded.seed_playlist_name,
                        selected=1
                    """,
                    (
                        row["id"],
                        candidate["spotify_track_id"],
                        candidate["title"],
                        candidate["artist"],
                        candidate.get("album", ""),
                        candidate.get("spotify_url", ""),
                        int(candidate.get("popularity") or 0),
                        float(candidate.get("candidate_score") or 0),
                        candidate.get("source", "public_seed"),
                        candidate.get("seed_song_title", ""),
                        candidate.get("seed_playlist_name", ""),
                        now,
                    ),
                )
        for source in seed.get("cyanite_source_playlists", []):
            spotify_playlist_id = source.get("spotify_playlist_id", "")
            playlist_url = source.get("playlist_url", "")
            if not spotify_playlist_id or not playlist_url:
                continue
            conn.execute(
                """
                insert into cyanite_source_playlists (
                    spotify_playlist_id, playlist_url, playlist_name, source_song_ids,
                    source_song_titles, max_fit_score, related_artists, fetch_status,
                    track_count, created_at, updated_at
                ) values (?, ?, ?, ?, ?, ?, ?, 'pending', 0, ?, ?)
                on conflict(spotify_playlist_id) do update set
                    playlist_url=excluded.playlist_url,
                    playlist_name=excluded.playlist_name,
                    source_song_ids=excluded.source_song_ids,
                    source_song_titles=excluded.source_song_titles,
                    max_fit_score=excluded.max_fit_score,
                    related_artists=excluded.related_artists,
                    fetch_status='pending',
                    updated_at=excluded.updated_at
                """
                ,
                (
                    spotify_playlist_id,
                    playlist_url,
                    source.get("playlist_name", ""),
                    source.get("source_song_ids", ""),
                    source.get("source_song_titles", ""),
                    float(source.get("max_fit_score") or 0),
                    source.get("related_artists", ""),
                    now,
                    now,
                ),
            )


def export_public_seed(path: Path = PUBLIC_SEED_PATH) -> Path:
    init_db()
    playlists = []
    with connect() as conn:
        rows = conn.execute("select * from playlists order by id").fetchall()
        for playlist in rows:
            candidates = conn.execute(
                """
                select spotify_track_id, title, artist, album, spotify_url, popularity,
                       candidate_score, source, seed_song_title, seed_playlist_name
                from playlist_candidates
                where playlist_id = ? and selected = 1
                order by candidate_score desc, popularity desc, artist, title
                """,
                (playlist["id"],),
            ).fetchall()
            playlists.append(
                {
                    "name": playlist["name"],
                    "brand": playlist["brand"],
                    "spotify_playlist_id": playlist["spotify_playlist_id"],
                    "description": playlist["description"],
                    "positioning": playlist["positioning"],
                    "genre_focus": playlist["genre_focus"],
                    "mood_focus": playlist["mood_focus"],
                    "target_length": playlist["target_length"],
                    "weekly_swap_count": playlist["weekly_swap_count"],
                    "candidates": [dict(candidate) for candidate in candidates],
                }
            )
        cyanite_source_playlists = [
            dict(row)
            for row in conn.execute(
                """
                select spotify_playlist_id, playlist_url, playlist_name, source_song_ids,
                       source_song_titles, max_fit_score, related_artists
                from cyanite_source_playlists
                order by max_fit_score desc, playlist_name, spotify_playlist_id
                """
            ).fetchall()
        ]
    payload = {
        "exported_at": datetime.utcnow().isoformat(timespec="seconds"),
        "app": "RADIOKING",
        "brand": "Hideout City",
        "playlists": playlists,
        "cyanite_source_playlists": cyanite_source_playlists,
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return path


def export_history(path: Path = HISTORY_PATH) -> Path:
    """Export durable, non-secret state for GitHub Actions persistence."""

    init_db()
    payload: dict[str, Any] = {
        "exported_at": datetime.utcnow().isoformat(timespec="seconds"),
        "app": "RADIOKING",
        "tables": {},
    }
    with connect() as conn:
        for table in HISTORY_TABLES:
            order_column = "id" if "id" in _column_names(conn, table) else "rowid"
            payload["tables"][table] = [
                dict(row) for row in conn.execute(f"select * from {table} order by {order_column}").fetchall()
            ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return path


def import_history(path: Path = HISTORY_PATH) -> dict[str, int]:
    """Restore durable, non-secret state from the committed history file."""

    init_db()
    if not path.exists():
        return {"history_missing": 1}
    payload = json.loads(path.read_text(encoding="utf-8"))
    tables = payload.get("tables", {})
    restored: dict[str, int] = {}
    with connect() as conn:
        for table in HISTORY_TABLES:
            rows = tables.get(table, [])
            if not rows:
                restored[table] = 0
                continue
            conn.execute(f"delete from {table}")
            columns = list(rows[0].keys())
            placeholders = ", ".join("?" for _ in columns)
            column_sql = ", ".join(columns)
            sql = f"insert into {table} ({column_sql}) values ({placeholders})"
            conn.executemany(sql, ([row.get(column) for column in columns] for row in rows))
            restored[table] = len(rows)
    return restored


def parse_tags(value: str | None) -> list[str]:
    if not value:
        return []
    parts = re.split(r"[;,|]", value)
    tags = []
    for part in parts:
        clean = part.strip()
        if clean.lower() not in NOISE_TAGS and not clean.isnumeric():
            tags.append(clean)
    return tags


def streambase_signal() -> StreambaseSignal:
    if not STREAMBASE_DB.exists():
        return StreambaseSignal(0, [], [], [])
    query = """
        select
            s.id,
            s.title,
            coalesce(nullif(s.artist_name, ''), 'Unknown Artist') as artist,
            s.spotify_url,
            ap.genre_tags,
            ap.mood_tags,
            ap.energy,
            ap.danceability,
            ap.reference_artists
        from songs s
        left join song_audio_profiles ap on ap.song_id = s.id
        order by s.id
    """
    genre_counts: Counter[str] = Counter()
    mood_counts: Counter[str] = Counter()
    tracks: list[dict[str, Any]] = []
    with sqlite3.connect(STREAMBASE_DB) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(query).fetchall()
    for row in rows:
        genres = parse_tags(row["genre_tags"])
        moods = parse_tags(row["mood_tags"])
        genre_counts.update(genres)
        mood_counts.update(moods)
        tracks.append(
            {
                "streambase_song_id": row["id"],
                "title": row["title"],
                "artist": row["artist"],
                "spotify_url": row["spotify_url"],
                "spotify_track_id": spotify_track_id_from_url(row["spotify_url"]),
                "genres": genres,
                "moods": moods,
                "energy": row["energy"] or "",
                "danceability": row["danceability"],
                "reference_artists": parse_tags(row["reference_artists"]),
            }
        )
    return StreambaseSignal(
        songs=len(rows),
        top_genres=genre_counts.most_common(8),
        top_moods=mood_counts.most_common(12),
        catalog_tracks=tracks,
    )


def list_playlists() -> list[sqlite3.Row]:
    init_db()
    with connect() as conn:
        return conn.execute("select * from playlists order by id").fetchall()


def playlist_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
    return slug or "playlist"


def bio_playlist_url(playlist: sqlite3.Row, source: str = "instagram") -> str:
    content = playlist_slug(playlist["name"])
    campaign = "hideout_city"
    return (
        f"https://open.spotify.com/playlist/{playlist['spotify_playlist_id']}"
        f"?utm_source={urllib.parse.quote(source)}"
        "&utm_medium=bio"
        f"&utm_campaign={campaign}"
        f"&utm_content={urllib.parse.quote(content)}"
    )


def bio_links(source: str = "instagram") -> list[dict[str, Any]]:
    links: list[dict[str, Any]] = []
    for playlist in list_playlists():
        if not playlist["spotify_playlist_id"]:
            continue
        links.append(
            {
                "playlist_id": playlist["id"],
                "name": playlist["name"],
                "slug": playlist_slug(playlist["name"]),
                "description": playlist["positioning"] or playlist["description"] or "",
                "spotify_playlist_id": playlist["spotify_playlist_id"],
                "target_url": bio_playlist_url(playlist, source=source),
            }
        )
    return links


def bio_link_for_slug(slug: str, source: str = "instagram") -> dict[str, Any] | None:
    normalized = playlist_slug(slug)
    for link in bio_links(source=source):
        if link["slug"] == normalized:
            return link
    return None


def record_bio_click(
    slug: str,
    target_url: str,
    playlist_id: int | None = None,
    referrer: str = "",
    user_agent: str = "",
    ip_address: str = "",
    source: str = "instagram",
) -> None:
    init_db()
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        conn.execute(
            """
            insert into bio_link_clicks (
                playlist_id, slug, target_url, clicked_at, referrer,
                user_agent, ip_address, source
            ) values (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (playlist_id, slug, target_url, now, referrer, user_agent, ip_address, source),
        )


def bio_click_summary(days: int = 30) -> list[dict[str, Any]]:
    init_db()
    with connect() as conn:
        rows = conn.execute(
            """
            select
                coalesce(p.name, b.slug) as playlist,
                b.slug,
                count(*) as clicks,
                sum(case when date(b.clicked_at) = date('now') then 1 else 0 end) as today_clicks,
                max(b.clicked_at) as last_click
            from bio_link_clicks b
            left join playlists p on p.id = b.playlist_id
            where b.clicked_at >= datetime('now', ?)
            group by coalesce(p.name, b.slug), b.slug
            order by clicks desc, playlist
            """,
            (f"-{int(days)} days",),
        ).fetchall()
    return [dict(row) for row in rows]


def get_playlist_tracks(playlist_id: int, include_removed: bool = False) -> list[sqlite3.Row]:
    where = "" if include_removed else "where removed_at is null"
    with connect() as conn:
        return conn.execute(
            f"""
            select * from playlist_tracks
            {where} {'and' if where else 'where'} playlist_id = ?
            order by removed_at is not null, role, artist, title
            """,
            (playlist_id,),
        ).fetchall()


def spotify_track_id_from_url(value: str | None) -> str | None:
    if not value:
        return None
    match = re.search(r"(?:open\.spotify\.com/track/|spotify:track:)([A-Za-z0-9]+)", value)
    return match.group(1) if match else None


def spotify_playlist_id_from_url(value: str | None) -> str | None:
    if not value:
        return None
    match = re.search(r"(?:open\.spotify\.com/playlist/|spotify:playlist:)([A-Za-z0-9]+)", value)
    return match.group(1) if match else None


def snapshot_delta(playlist_id: int) -> dict[str, int | None]:
    with connect() as conn:
        rows = conn.execute(
            """
            select follower_count from playlist_snapshots
            where playlist_id = ?
            order by snapshot_date desc, id desc
            limit 2
            """,
            (playlist_id,),
        ).fetchall()
    latest = rows[0]["follower_count"] if rows else None
    previous = rows[1]["follower_count"] if len(rows) > 1 else None
    return {"latest": latest, "delta": None if latest is None or previous is None else latest - previous}


def upsert_snapshot(playlist_id: int, follower_count: int, notes: str = "") -> None:
    now = date.today().isoformat()
    with connect() as conn:
        conn.execute(
            """
            insert into playlist_snapshots (playlist_id, snapshot_date, follower_count, notes)
            values (?, ?, ?, ?)
            """,
            (playlist_id, now, follower_count, notes),
        )


def save_spotify_snapshot(
    playlist_id: int,
    follower_count: int,
    total_tracks: int | None,
    spotify_name: str,
    notes: str = "Spotify weekly automation snapshot.",
) -> None:
    now = date.today().isoformat()
    with connect() as conn:
        conn.execute(
            """
            insert into playlist_snapshots (
                playlist_id, snapshot_date, follower_count, spotify_total_tracks,
                spotify_playlist_name, notes
            ) values (?, ?, ?, ?, ?, ?)
            """,
            (playlist_id, now, follower_count, total_tracks, spotify_name, notes),
        )


def score_track_for_playlist(track: dict[str, Any], playlist: sqlite3.Row) -> float:
    playlist_genres = {tag.lower() for tag in parse_tags(playlist["genre_focus"])}
    playlist_moods = {tag.lower() for tag in parse_tags(playlist["mood_focus"])}
    track_genres = {tag.lower() for tag in track["genres"]}
    track_moods = {tag.lower() for tag in track["moods"]}
    genre_score = len(playlist_genres & track_genres) * 3
    mood_score = len(playlist_moods & track_moods) * 2
    energy_bonus = 1 if (track.get("energy") or "").lower() in {"medium", "high", "variable"} else 0
    return genre_score + mood_score + energy_bonus


def seed_tracks_from_streambase(limit_per_playlist: int = 12) -> None:
    signal = streambase_signal()
    playlists = list_playlists()
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        for playlist in playlists:
            existing = conn.execute(
                "select count(*) from playlist_tracks where playlist_id = ? and removed_at is null",
                (playlist["id"],),
            ).fetchone()[0]
            if existing:
                continue
            scored = [
                (score_track_for_playlist(track, playlist), track)
                for track in signal.catalog_tracks
            ]
            scored.sort(key=lambda item: item[0], reverse=True)
            for index, (score, track) in enumerate(scored[:limit_per_playlist]):
                role = "anchor" if index < 3 else "discovery"
                conn.execute(
                    """
                    insert into playlist_tracks (
                        playlist_id, title, artist, source, role, streambase_song_id,
                        spotify_track_id, fit_score, added_at
                    ) values (?, ?, ?, 'streambase_seed', ?, ?, ?, ?, ?)
                    """,
                    (
                        playlist["id"],
                        track["title"],
                        track["artist"],
                        role,
                        track["streambase_song_id"],
                        track.get("spotify_track_id"),
                        score,
                        now,
                    ),
                )


def backfill_spotify_track_ids() -> None:
    signal = streambase_signal()
    by_song_id = {
        track["streambase_song_id"]: track.get("spotify_track_id")
        for track in signal.catalog_tracks
        if track.get("spotify_track_id")
    }
    with connect() as conn:
        rows = conn.execute(
            """
            select id, streambase_song_id from playlist_tracks
            where spotify_track_id is null and streambase_song_id is not null
            """
        ).fetchall()
        for row in rows:
            spotify_track_id = by_song_id.get(row["streambase_song_id"])
            if spotify_track_id:
                conn.execute(
                    "update playlist_tracks set spotify_track_id = ? where id = ?",
                    (spotify_track_id, row["id"]),
                )


def current_week_start() -> str:
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    return monday.isoformat()


def ensure_weekly_run() -> sqlite3.Row:
    init_db()
    seed_tracks_from_streambase()
    backfill_spotify_track_ids()
    week = current_week_start()
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        conn.execute(
            """
            insert or ignore into weekly_runs (run_week, status, notes, created_at)
            values (?, 'draft', 'Local draft. Chartmetric/Spotify push not connected yet.', ?)
            """,
            (week, now),
        )
        run = conn.execute("select * from weekly_runs where run_week = ?", (week,)).fetchone()
        existing = conn.execute("select count(*) from weekly_changes where run_id = ?", (run["id"],)).fetchone()[0]
        if existing == 0:
            _create_demo_changes(conn, run["id"])
        return conn.execute("select * from weekly_runs where id = ?", (run["id"],)).fetchone()


def _create_demo_changes(conn: sqlite3.Connection, run_id: int) -> None:
    now = datetime.utcnow().isoformat(timespec="seconds")
    playlists = conn.execute("select * from playlists order by id").fetchall()
    for playlist in playlists:
        current = conn.execute(
            """
            select title, artist, fit_score from playlist_tracks
            where playlist_id = ? and removed_at is null
            order by fit_score asc, id asc
            limit 2
            """,
            (playlist["id"],),
        ).fetchall()
        for row in current:
            conn.execute(
                """
                insert into weekly_changes (run_id, playlist_id, action, title, artist, reason, created_at)
                values (?, ?, 'remove', ?, ?, ?, ?)
                """,
                (
                    run_id,
                    playlist["id"],
                    row["title"],
                    row["artist"],
                    "Lowest local fit score in the current seed list. This becomes performance-based after Spotify snapshots connect.",
                    now,
                ),
            )
        for idx in range(1, 3):
            conn.execute(
                """
                insert into weekly_changes (run_id, playlist_id, action, title, artist, reason, created_at)
                values (?, ?, 'add', ?, ?, ?, ?)
                """,
                (
                    run_id,
                    playlist["id"],
                    f"Chartmetric candidate {idx}",
                    "TBD rising artist",
                    "Placeholder slot. Later Chartmetric fills this with a rising song that matches the playlist's genre, mood, and momentum profile.",
                    now,
                ),
            )


def weekly_changes(run_id: int) -> list[sqlite3.Row]:
    with connect() as conn:
        return conn.execute(
            """
            select wc.*, p.name as playlist_name
            from weekly_changes wc
            join playlists p on p.id = wc.playlist_id
            where wc.run_id = ?
            order by p.id, wc.action, wc.id
            """,
            (run_id,),
        ).fetchall()


def approve_weekly_run(run_id: int) -> None:
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        conn.execute(
            "update weekly_runs set status = 'approved', approved_at = ? where id = ?",
            (now, run_id),
        )
        conn.execute(
            "update weekly_changes set status = 'approved' where run_id = ?",
            (run_id,),
        )


def connection_status() -> dict[str, dict[str, str]]:
    init_db()
    with connect() as conn:
        rows = conn.execute("select * from api_connections order by service").fetchall()
    return {
        row["service"]: {
            "status": row["status"],
            "detail": row["detail"] or "",
            "updated_at": row["updated_at"],
        }
        for row in rows
    }


def _load_env_values() -> dict[str, str]:
    values: dict[str, str] = {}
    for path in [APP_DIR / ".env", STREAMBASE_ENV]:
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values.setdefault(key.strip(), value.strip().strip("'\""))
    for key, value in os.environ.items():
        values[key] = value
    return values


def spotify_credentials_status() -> dict[str, str | bool]:
    values = _load_env_values()
    return {
        "client_id_configured": bool(values.get("SPOTIFY_CLIENT_ID")),
        "client_secret_configured": bool(values.get("SPOTIFY_CLIENT_SECRET")),
        "redirect_uri": SPOTIFY_REDIRECT_URI,
        "scopes": SPOTIFY_SCOPES,
    }


def _spotify_credentials() -> tuple[str, str]:
    values = _load_env_values()
    client_id = values.get("SPOTIFY_CLIENT_ID", "")
    client_secret = values.get("SPOTIFY_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        raise RuntimeError("Spotify client ID/secret are not configured.")
    return client_id, client_secret


def create_spotify_auth_url() -> str:
    client_id, _ = _spotify_credentials()
    state = secrets.token_urlsafe(24)
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        conn.execute(
            """
            insert or replace into api_connections (service, status, detail, updated_at)
            values ('spotify_oauth_state', 'pending', ?, ?)
            """,
            (state, now),
        )
    params = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": SPOTIFY_REDIRECT_URI,
        "scope": SPOTIFY_SCOPES,
        "state": state,
        "show_dialog": "true",
    }
    return "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode(params)


def spotify_oauth_state() -> str | None:
    with connect() as conn:
        row = conn.execute(
            "select detail from api_connections where service = 'spotify_oauth_state'"
        ).fetchone()
    return row["detail"] if row else None


def _spotify_token_request(data: dict[str, str]) -> dict[str, Any]:
    client_id, client_secret = _spotify_credentials()
    body = urllib.parse.urlencode(data).encode("utf-8")
    basic = f"{client_id}:{client_secret}".encode("utf-8")
    import base64

    request = urllib.request.Request(
        "https://accounts.spotify.com/api/token",
        data=body,
        headers={
            "Authorization": "Basic " + base64.b64encode(basic).decode("ascii"),
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    return _json_request(request)


def exchange_spotify_code(code: str, state: str | None) -> dict[str, Any]:
    expected_state = spotify_oauth_state()
    if expected_state and state != expected_state:
        raise RuntimeError("Spotify OAuth state mismatch. Please start the connection again.")
    token = _spotify_token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": SPOTIFY_REDIRECT_URI,
        }
    )
    profile = _spotify_api("GET", "/v1/me", access_token=token["access_token"])
    save_spotify_token(token, profile)
    return profile


def save_spotify_token(token: dict[str, Any], profile: dict[str, Any]) -> None:
    expires_at = int(time.time()) + int(token.get("expires_in", 3600)) - 60
    now = datetime.utcnow().isoformat(timespec="seconds")
    display_name = profile.get("display_name") or profile.get("id") or "Spotify user"
    with connect() as conn:
        conn.execute(
            """
            insert or replace into spotify_tokens (
                id, access_token, refresh_token, token_type, scope, expires_at,
                spotify_user_id, spotify_display_name, updated_at
            ) values (1, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                token["access_token"],
                token.get("refresh_token"),
                token.get("token_type"),
                token.get("scope"),
                expires_at,
                profile.get("id"),
                display_name,
                now,
            ),
        )
        conn.execute(
            """
            insert or replace into api_connections (service, status, detail, updated_at)
            values ('spotify_oauth', 'connected', ?, ?)
            """,
            (f"Connected as {display_name}.", now),
        )


def spotify_token_row() -> sqlite3.Row | None:
    init_db()
    with connect() as conn:
        return conn.execute("select * from spotify_tokens where id = 1").fetchone()


def spotify_profile_label() -> str:
    row = spotify_token_row()
    if not row:
        return "Not connected"
    return row["spotify_display_name"] or row["spotify_user_id"] or "Connected"


def spotify_access_token() -> str:
    row = spotify_token_row()
    env_refresh_token = _load_env_values().get("SPOTIFY_REFRESH_TOKEN", "")
    if not row and env_refresh_token:
        token = _spotify_token_request(
            {
                "grant_type": "refresh_token",
                "refresh_token": env_refresh_token,
            }
        )
        profile = _spotify_api("GET", "/v1/me", access_token=token["access_token"])
        if not token.get("refresh_token"):
            token["refresh_token"] = env_refresh_token
        save_spotify_token(token, profile)
        return token["access_token"]
    if not row:
        raise RuntimeError("Spotify is not connected. Connect locally or set SPOTIFY_REFRESH_TOKEN in GitHub secrets.")
    if row["expires_at"] > int(time.time()):
        return row["access_token"]
    if not row["refresh_token"]:
        raise RuntimeError("Spotify token expired and no refresh token is stored.")
    token = _spotify_token_request(
        {
            "grant_type": "refresh_token",
            "refresh_token": row["refresh_token"],
        }
    )
    profile = {
        "id": row["spotify_user_id"],
        "display_name": row["spotify_display_name"],
    }
    if not token.get("refresh_token"):
        token["refresh_token"] = row["refresh_token"]
    save_spotify_token(token, profile)
    return token["access_token"]


def _json_request(request: urllib.request.Request) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            text = response.read().decode("utf-8")
            return json.loads(text) if text else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Spotify API error {exc.code}: {detail}") from exc


def _spotify_api(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    access_token: str | None = None,
) -> dict[str, Any]:
    token = access_token or spotify_access_token()
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        "https://api.spotify.com" + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    return _json_request(request)


def spotify_track_uris_for_playlist(playlist_id: int) -> list[str]:
    tracks = get_playlist_tracks(playlist_id)
    uris = []
    seen = set()
    for track in tracks:
        spotify_track_id = track["spotify_track_id"]
        if not spotify_track_id or spotify_track_id in seen:
            continue
        seen.add(spotify_track_id)
        uris.append(f"spotify:track:{spotify_track_id}")
    return uris


def spotify_playlist_snapshot(playlist: sqlite3.Row, access_token: str | None = None) -> dict[str, Any]:
    if not playlist["spotify_playlist_id"]:
        raise RuntimeError(f"{playlist['name']} has no Spotify playlist ID.")
    fields = urllib.parse.quote("id,name,followers(total),items(total),external_urls")
    data = _spotify_api(
        "GET",
        f"/v1/playlists/{playlist['spotify_playlist_id']}?fields={fields}",
        access_token=access_token,
    )
    followers = ((data.get("followers") or {}).get("total") or 0)
    tracks = ((data.get("items") or {}).get("total") or 0)
    save_spotify_snapshot(
        playlist["id"],
        int(followers),
        int(tracks),
        data.get("name") or playlist["name"],
    )
    return {
        "playlist": playlist["name"],
        "spotify_playlist_id": playlist["spotify_playlist_id"],
        "spotify_name": data.get("name") or playlist["name"],
        "followers": int(followers),
        "tracks": int(tracks),
        "external_url": (data.get("external_urls") or {}).get("spotify", ""),
    }


def spotify_playlist_items(spotify_playlist_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
    token = access_token or spotify_access_token()
    fields = urllib.parse.quote(
        "items(item(id,name,artists(name),album(name),external_urls,type)),next,total"
    )
    path = f"/v1/playlists/{spotify_playlist_id}/items?limit=100&market=US&fields={fields}"
    items: list[dict[str, Any]] = []
    while path:
        page = _spotify_api("GET", path, access_token=token)
        for item in page.get("items") or []:
            track = item.get("item") or {}
            if track.get("type") and track.get("type") != "track":
                continue
            if not track.get("id"):
                continue
            items.append(
                {
                    "spotify_track_id": track["id"],
                    "title": track.get("name") or "",
                    "artist": ", ".join(
                        artist.get("name", "")
                        for artist in track.get("artists") or []
                        if artist.get("name")
                    ),
                    "album": (track.get("album") or {}).get("name", ""),
                    "spotify_url": (track.get("external_urls") or {}).get("spotify", ""),
                }
            )
        next_url = page.get("next")
        path = next_url.replace("https://api.spotify.com", "") if next_url else ""
    return items


def _collect_embed_track_objects(value: Any, tracks: list[dict[str, Any]]) -> None:
    if isinstance(value, dict):
        uri = value.get("uri")
        title = value.get("title")
        artist = value.get("subtitle")
        if (
            isinstance(uri, str)
            and uri.startswith("spotify:track:")
            and isinstance(title, str)
            and isinstance(artist, str)
        ):
            tracks.append(
                {
                    "spotify_track_id": uri.rsplit(":", 1)[-1],
                    "title": title,
                    "artist": artist,
                    "album": "",
                    "spotify_url": f"https://open.spotify.com/track/{uri.rsplit(':', 1)[-1]}",
                }
            )
        for child in value.values():
            _collect_embed_track_objects(child, tracks)
    elif isinstance(value, list):
        for child in value:
            _collect_embed_track_objects(child, tracks)


def extract_spotify_embed_tracks(html_text: str) -> list[dict[str, Any]]:
    match = re.search(
        r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
        html_text,
        flags=re.DOTALL,
    )
    if not match:
        return []
    payload = json.loads(html.unescape(match.group(1)))
    raw_tracks: list[dict[str, Any]] = []
    _collect_embed_track_objects(payload, raw_tracks)
    tracks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for track in raw_tracks:
        track_id = track["spotify_track_id"]
        if track_id in seen:
            continue
        seen.add(track_id)
        tracks.append(track)
    return tracks


def spotify_embed_playlist_items(spotify_playlist_id: str) -> list[dict[str, Any]]:
    request = urllib.request.Request(
        f"https://open.spotify.com/embed/playlist/{spotify_playlist_id}",
        headers={"User-Agent": "RADIOKING playlist research"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        html_text = response.read().decode("utf-8", errors="replace")
    return extract_spotify_embed_tracks(html_text)


def replace_spotify_playlist_items(
    spotify_playlist_id: str,
    uris: list[str],
    access_token: str | None = None,
) -> None:
    token = access_token or spotify_access_token()
    _spotify_api(
        "PUT",
        f"/v1/playlists/{spotify_playlist_id}/items",
        {"uris": uris[:100]},
        access_token=token,
    )


def import_cyanite_source_playlists_from_streambase() -> dict[str, int]:
    init_db()
    if not STREAMBASE_DB.is_file():
        return {"source_playlists": 0, "streambase_missing": 1}
    query = """
        select
            spt.playlist_url,
            max(spt.playlist_name) as playlist_name,
            group_concat(distinct spt.song_id) as source_song_ids,
            group_concat(distinct s.title) as source_song_titles,
            max(coalesce(spt.fit_score, 0)) as max_fit_score,
            group_concat(distinct coalesce(nullif(spt.related_artists, ''), p.related_artists, '')) as related_artists
        from song_playlist_targets spt
        join songs s on s.id = spt.song_id
        left join playlists p on p.url = spt.playlist_url
        where spt.source = 'cyanite_seed'
          and spt.playlist_url like '%open.spotify.com/playlist/%'
        group by spt.playlist_url
        order by max_fit_score desc, playlist_name
    """
    now = datetime.utcnow().isoformat(timespec="seconds")
    imported = 0
    skipped = 0
    with sqlite3.connect(STREAMBASE_DB) as source_conn:
        source_conn.row_factory = sqlite3.Row
        rows = source_conn.execute(query).fetchall()
    with connect() as conn:
        for row in rows:
            spotify_playlist_id = spotify_playlist_id_from_url(row["playlist_url"])
            if not spotify_playlist_id:
                skipped += 1
                continue
            conn.execute(
                """
                insert into cyanite_source_playlists (
                    spotify_playlist_id, playlist_url, playlist_name, source_song_ids,
                    source_song_titles, max_fit_score, related_artists, created_at, updated_at
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?)
                on conflict(spotify_playlist_id) do update set
                    playlist_url=excluded.playlist_url,
                    playlist_name=excluded.playlist_name,
                    source_song_ids=excluded.source_song_ids,
                    source_song_titles=excluded.source_song_titles,
                    max_fit_score=excluded.max_fit_score,
                    related_artists=excluded.related_artists,
                    updated_at=excluded.updated_at
                """,
                (
                    spotify_playlist_id,
                    row["playlist_url"],
                    row["playlist_name"],
                    row["source_song_ids"],
                    row["source_song_titles"],
                    float(row["max_fit_score"] or 0),
                    row["related_artists"] or "",
                    now,
                    now,
                ),
            )
            imported += 1
    return {"source_playlists": imported, "skipped": skipped}


def fetch_cyanite_playlist_tracks(limit: int | None = None, refresh: bool = False) -> dict[str, Any]:
    init_db()
    import_cyanite_source_playlists_from_streambase()
    try:
        token: str | None = spotify_access_token()
    except Exception:
        token = None
    where = "" if refresh else "where fetch_status != 'fetched'"
    limit_clause = "" if limit is None else "limit ?"
    params: tuple[Any, ...] = tuple() if limit is None else (limit,)
    with connect() as conn:
        sources = conn.execute(
            f"""
            select * from cyanite_source_playlists
            {where}
            order by max_fit_score desc, playlist_name
            {limit_clause}
            """,
            params,
        ).fetchall()

    fetched = 0
    failed = 0
    tracks_saved = 0
    for source in sources:
        fetched_at = datetime.utcnow().isoformat(timespec="seconds")
        try:
            fetch_status = "fetched"
            try:
                if not token:
                    raise RuntimeError("Spotify token unavailable; using public embed fallback.")
                tracks = spotify_playlist_items(source["spotify_playlist_id"], access_token=token)
                if not tracks:
                    raise RuntimeError("Spotify API returned no visible tracks; using public embed fallback.")
            except Exception:
                tracks = spotify_embed_playlist_items(source["spotify_playlist_id"])
                fetch_status = "fetched_embed"
            if not tracks:
                raise RuntimeError("No playlist tracks were visible through Spotify API or public embed.")
            with connect() as conn:
                conn.execute(
                    "delete from cyanite_playlist_tracks where source_playlist_id = ?",
                    (source["id"],),
                )
                for position, track in enumerate(tracks, start=1):
                    score = float(source["max_fit_score"] or 0)
                    conn.execute(
                        """
                        insert or ignore into cyanite_playlist_tracks (
                            source_playlist_id, spotify_playlist_id, spotify_track_id,
                            title, artist, album, spotify_url, position,
                            source_playlist_name, source_song_titles, source_fit_score,
                            candidate_score, fetched_at
                        ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            source["id"],
                            source["spotify_playlist_id"],
                            track["spotify_track_id"],
                            track["title"],
                            track["artist"],
                            track.get("album", ""),
                            track.get("spotify_url", ""),
                            position,
                            source["playlist_name"],
                            source["source_song_titles"],
                            score,
                            score,
                            fetched_at,
                        ),
                    )
                conn.execute(
                    """
                    update cyanite_source_playlists
                    set fetch_status=?, fetch_error=null, fetched_at=?, track_count=?, updated_at=?
                    where id=?
                    """,
                    (fetch_status, fetched_at, len(tracks), fetched_at, source["id"]),
                )
            fetched += 1
            tracks_saved += len(tracks)
        except Exception as exc:
            failed += 1
            with connect() as conn:
                conn.execute(
                    """
                    update cyanite_source_playlists
                    set fetch_status='error', fetch_error=?, updated_at=?
                    where id=?
                    """,
                    (str(exc)[:500], fetched_at, source["id"]),
                )
    return {"playlists_fetched": fetched, "playlists_failed": failed, "tracks_seen": tracks_saved}


def score_cyanite_playlist_tracks_into_candidates(limit_per_playlist: int = 300) -> list[dict[str, Any]]:
    init_db()
    signal = streambase_signal()
    source_song_scores: dict[str, dict[int, float]] = {}
    playlists = list_playlists()
    for playlist in playlists:
        score_by_song: dict[int, float] = {}
        for track in signal.catalog_tracks:
            score_by_song[int(track["streambase_song_id"])] = score_track_for_playlist(track, playlist)
        source_song_scores[playlist["id"]] = score_by_song

    results: list[dict[str, Any]] = []
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        for playlist in playlists:
            rows = conn.execute(
                """
                select
                    cpt.*,
                    csp.source_song_ids,
                    csp.source_song_titles,
                    csp.max_fit_score
                from cyanite_playlist_tracks cpt
                join cyanite_source_playlists csp on csp.id = cpt.source_playlist_id
                order by csp.max_fit_score desc, cpt.position asc
                """
            ).fetchall()
            scored: list[tuple[float, sqlite3.Row]] = []
            seen_track_ids: set[str] = set()
            seen_artist_titles: set[tuple[str, str]] = set()
            artist_counts: Counter[str] = Counter()
            for row in rows:
                if row["spotify_track_id"] in seen_track_ids:
                    continue
                key = _track_key(row["title"], row["artist"])
                if key in seen_artist_titles:
                    continue
                source_song_bonus = 0.0
                for raw_id in parse_tags(row["source_song_ids"]):
                    if raw_id.isnumeric():
                        source_song_bonus = max(
                            source_song_bonus,
                            source_song_scores[playlist["id"]].get(int(raw_id), 0.0),
                        )
                artist_key = _artist_key(row["artist"])
                artist_penalty = min(artist_counts[artist_key], 3) * 4
                position_bonus = max(0.0, 20.0 - (float(row["position"] or 0) / 5.0))
                score = float(row["max_fit_score"] or 0) + (source_song_bonus * 8.0) + position_bonus - artist_penalty
                scored.append((score, row))
                seen_track_ids.add(row["spotify_track_id"])
                seen_artist_titles.add(key)
                artist_counts[artist_key] += 1
            scored.sort(key=lambda item: item[0], reverse=True)
            inserted = 0
            for score, row in scored[:limit_per_playlist]:
                conn.execute(
                    """
                    insert into playlist_candidates (
                        playlist_id, spotify_track_id, title, artist, album, spotify_url,
                        popularity, candidate_score, source, seed_song_title,
                        seed_playlist_name, selected, created_at
                    ) values (?, ?, ?, ?, ?, ?, 0, ?, 'cyanite_playlist_track_miner', ?, ?, 1, ?)
                    on conflict(playlist_id, spotify_track_id) do update set
                        title=excluded.title,
                        artist=excluded.artist,
                        album=excluded.album,
                        spotify_url=excluded.spotify_url,
                        candidate_score=max(playlist_candidates.candidate_score, excluded.candidate_score),
                        source=case
                            when excluded.candidate_score >= playlist_candidates.candidate_score
                            then excluded.source
                            else playlist_candidates.source
                        end,
                        seed_song_title=case
                            when excluded.candidate_score >= playlist_candidates.candidate_score
                            then excluded.seed_song_title
                            else playlist_candidates.seed_song_title
                        end,
                        seed_playlist_name=case
                            when excluded.candidate_score >= playlist_candidates.candidate_score
                            then excluded.seed_playlist_name
                            else playlist_candidates.seed_playlist_name
                        end,
                        selected=1
                    """,
                    (
                        playlist["id"],
                        row["spotify_track_id"],
                        row["title"],
                        row["artist"],
                        row["album"],
                        row["spotify_url"],
                        score,
                        row["source_song_titles"],
                        row["source_playlist_name"],
                        now,
                    ),
                )
                inserted += 1
            results.append({"playlist": playlist["name"], "candidates_scored": inserted})
    return results


def mine_cyanite_playlist_track_pool(
    fetch_limit: int | None = None,
    refresh: bool = False,
    candidates_per_playlist: int = 300,
) -> dict[str, Any]:
    imported = import_cyanite_source_playlists_from_streambase()
    fetched = fetch_cyanite_playlist_tracks(limit=fetch_limit, refresh=refresh)
    scored = score_cyanite_playlist_tracks_into_candidates(limit_per_playlist=candidates_per_playlist)
    return {
        "imported": imported,
        "fetched": fetched,
        "scored": scored,
    }


def _spotify_api_list(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    access_token: str | None = None,
) -> list[Any]:
    token = access_token or spotify_access_token()
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        "https://api.spotify.com" + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            text = response.read().decode("utf-8")
            return json.loads(text) if text else []
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Spotify API error {exc.code}: {detail}") from exc


def cyanite_artist_pool_for_playlist(playlist: sqlite3.Row, limit_artists: int = 80) -> list[dict[str, Any]]:
    signal = streambase_signal()
    scored_tracks = [
        (score_track_for_playlist(track, playlist), track)
        for track in signal.catalog_tracks
    ]
    scored_tracks.sort(key=lambda item: item[0], reverse=True)
    scored_by_title = {track["title"]: score for score, track in scored_tracks}
    query = f"""
        select
            s.title as seed_song_title,
            spt.playlist_name,
            spt.playlist_url,
            spt.fit_score,
            coalesce(nullif(spt.related_artists, ''), p.related_artists, '') as related_artists,
            coalesce(p.followers, 0) as followers
        from song_playlist_targets spt
        join songs s on s.id = spt.song_id
        left join playlists p on p.url = spt.playlist_url
        where spt.source = 'cyanite_seed'
          and length(coalesce(nullif(spt.related_artists, ''), p.related_artists, '')) > 0
    """
    artist_scores: dict[str, dict[str, Any]] = {}
    with sqlite3.connect(STREAMBASE_DB) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(query).fetchall()
    for row in rows:
        song_id_score = float(scored_by_title.get(row["seed_song_title"], 0))
        playlist_fit = float(row["fit_score"] or 0)
        follower_bonus = min(float(row["followers"] or 0), 50000.0) / 10000.0
        base_score = song_id_score + playlist_fit + follower_bonus
        for artist in parse_tags(row["related_artists"]):
            if artist.lower() in {"strange hotels", "unknown artist"}:
                continue
            key = artist.casefold()
            current = artist_scores.setdefault(
                key,
                {
                    "artist": artist,
                    "score": 0.0,
                    "appearances": 0,
                    "seed_song_title": row["seed_song_title"],
                    "seed_playlist_name": row["playlist_name"],
                },
            )
            current["score"] += base_score
            current["appearances"] += 1
            if base_score > current.get("best_base_score", -1):
                current["best_base_score"] = base_score
                current["seed_song_title"] = row["seed_song_title"]
                current["seed_playlist_name"] = row["playlist_name"]
    artists = list(artist_scores.values())
    artists.sort(key=lambda item: (item["score"], item["appearances"]), reverse=True)
    return artists[:limit_artists]


def spotify_top_track_for_artist(artist_name: str) -> dict[str, Any] | None:
    init_db()
    artist_key = artist_name.casefold().strip()
    with connect() as conn:
        cached = conn.execute(
            "select * from spotify_artist_track_cache where artist_key = ?",
            (artist_key,),
        ).fetchone()
    if cached:
        if not cached["spotify_track_id"]:
            return None
        return {
            "spotify_track_id": cached["spotify_track_id"],
            "title": cached["title"],
            "artist": cached["artist"],
            "album": cached["album"],
            "spotify_url": cached["spotify_url"],
            "popularity": cached["popularity"],
        }

    query = urllib.parse.urlencode(
        {"q": f'artist:"{artist_name}"', "type": "track", "limit": "5", "market": "US"}
    )
    search = _spotify_api("GET", f"/v1/search?{query}")
    result = None
    items = ((search.get("tracks") or {}).get("items") or [])
    for track in items:
        if not track.get("id"):
            continue
        artists = ", ".join(a.get("name", "") for a in track.get("artists") or [] if a.get("name"))
        result = {
            "spotify_track_id": track["id"],
            "title": track.get("name") or "",
            "artist": artists or artist_name,
            "album": (track.get("album") or {}).get("name", ""),
            "spotify_url": (track.get("external_urls") or {}).get("spotify", ""),
            "popularity": int(track.get("popularity") or 0),
        }
        break
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        conn.execute(
            """
            insert or replace into spotify_artist_track_cache (
                artist_key, artist_name, spotify_track_id, title, artist, album,
                spotify_url, popularity, updated_at
            ) values (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                artist_key,
                artist_name,
                (result or {}).get("spotify_track_id"),
                (result or {}).get("title"),
                (result or {}).get("artist"),
                (result or {}).get("album"),
                (result or {}).get("spotify_url"),
                int((result or {}).get("popularity") or 0),
                now,
            ),
        )
    return result


def _clean_visible_cell(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("\u2013", "-").replace("\u2014", "-")).strip()


def parse_visible_playlist_rows(text: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for raw_line in text.splitlines():
        line = _clean_visible_cell(raw_line)
        if not line:
            continue
        lowered = line.casefold()
        if lowered in {"title", "song", "artist", "songs"}:
            continue
        if "title" in lowered and "artist" in lowered and len(line) < 60:
            continue

        parts: list[str] = []
        for separator in ["\t", "|", ","]:
            if separator in line:
                parts = [_clean_visible_cell(part) for part in line.split(separator) if _clean_visible_cell(part)]
                break
        if not parts and " - " in line:
            parts = [_clean_visible_cell(part) for part in line.split(" - ", 1)]
        if len(parts) < 2:
            continue

        title, artist = parts[0], parts[1]
        if not title or not artist:
            continue
        key = (title.casefold(), artist.casefold())
        if key in seen:
            continue
        seen.add(key)
        rows.append({"title": title, "artist": artist})
    return rows


def spotify_search_track(title: str, artist: str) -> dict[str, Any] | None:
    query = urllib.parse.urlencode(
        {
            "q": f'track:"{title}" artist:"{artist}"',
            "type": "track",
            "limit": "5",
            "market": "US",
        }
    )
    search = _spotify_api("GET", f"/v1/search?{query}")
    items = ((search.get("tracks") or {}).get("items") or [])
    title_key = _track_key(title, artist)[0]
    artist_key = _artist_key(artist)
    best: tuple[int, dict[str, Any]] | None = None
    for track in items:
        if not track.get("id"):
            continue
        artists = ", ".join(a.get("name", "") for a in track.get("artists") or [] if a.get("name"))
        candidate_title_key = _track_key(track.get("name"), artists)[0]
        candidate_artist_key = _artist_key(artists)
        score = 0
        if candidate_title_key == title_key:
            score += 3
        if artist_key and artist_key in candidate_artist_key:
            score += 3
        score += min(int(track.get("popularity") or 0), 100) // 25
        result = {
            "spotify_track_id": track["id"],
            "title": track.get("name") or title,
            "artist": artists or artist,
            "album": (track.get("album") or {}).get("name", ""),
            "spotify_url": (track.get("external_urls") or {}).get("spotify", ""),
            "popularity": int(track.get("popularity") or 0),
        }
        if best is None or score > best[0]:
            best = (score, result)
    return best[1] if best else None


def import_visible_cyanite_playlist_tracks(
    playlist_url: str,
    visible_rows_text: str,
) -> dict[str, Any]:
    init_db()
    import_cyanite_source_playlists_from_streambase()
    spotify_playlist_id = spotify_playlist_id_from_url(playlist_url)
    if not spotify_playlist_id:
        raise RuntimeError("Paste a valid Spotify playlist URL from Cyanite.")

    now = datetime.utcnow().isoformat(timespec="seconds")
    parsed_rows = parse_visible_playlist_rows(visible_rows_text)
    with connect() as conn:
        source = conn.execute(
            "select * from cyanite_source_playlists where spotify_playlist_id = ?",
            (spotify_playlist_id,),
        ).fetchone()
        if not source:
            conn.execute(
                """
                insert into cyanite_source_playlists (
                    spotify_playlist_id, playlist_url, playlist_name, created_at, updated_at
                ) values (?, ?, ?, ?, ?)
                """,
                (spotify_playlist_id, playlist_url, "Visible Spotify playlist import", now, now),
            )
            source = conn.execute(
                "select * from cyanite_source_playlists where spotify_playlist_id = ?",
                (spotify_playlist_id,),
            ).fetchone()

    resolved = 0
    unresolved: list[dict[str, str]] = []
    tracks_saved = 0
    with connect() as conn:
        for position, row in enumerate(parsed_rows, start=1):
            try:
                track = spotify_search_track(row["title"], row["artist"])
            except Exception:
                track = None
            if not track:
                unresolved.append(row)
                continue
            resolved += 1
            conn.execute(
                """
                insert or ignore into cyanite_playlist_tracks (
                    source_playlist_id, spotify_playlist_id, spotify_track_id,
                    title, artist, album, spotify_url, position,
                    source_playlist_name, source_song_titles, source_fit_score,
                    candidate_score, fetched_at
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source["id"],
                    spotify_playlist_id,
                    track["spotify_track_id"],
                    track["title"],
                    track["artist"],
                    track.get("album", ""),
                    track.get("spotify_url", ""),
                    position,
                    source["playlist_name"] or "Visible Spotify playlist import",
                    source["source_song_titles"] or "",
                    float(source["max_fit_score"] or 0),
                    float(source["max_fit_score"] or 0),
                    now,
                ),
            )
            tracks_saved += 1
        conn.execute(
            """
            update cyanite_source_playlists
            set fetch_status='visible_import', fetch_error=null, fetched_at=?,
                track_count=max(track_count, ?), updated_at=?
            where id=?
            """,
            (now, tracks_saved, now, source["id"]),
        )
    scored = score_cyanite_playlist_tracks_into_candidates(limit_per_playlist=300)
    return {
        "playlist_id": spotify_playlist_id,
        "rows_parsed": len(parsed_rows),
        "tracks_resolved": resolved,
        "tracks_saved": tracks_saved,
        "unresolved": unresolved[:25],
        "scored": scored,
    }


def generate_cyanite_candidates(limit_per_playlist: int = 12) -> list[dict[str, Any]]:
    token = spotify_access_token()
    created_at = datetime.utcnow().isoformat(timespec="seconds")
    results: list[dict[str, Any]] = []
    with connect() as conn:
        playlists = conn.execute("select * from playlists order by id").fetchall()
        for playlist in playlists:
            artist_pool = cyanite_artist_pool_for_playlist(playlist, limit_artists=max(24, limit_per_playlist * 3))
            added = 0
            seen_artists: set[str] = set()
            for artist_item in artist_pool:
                artist_name = artist_item["artist"]
                if artist_name.casefold() in seen_artists:
                    continue
                seen_artists.add(artist_name.casefold())
                try:
                    track = spotify_top_track_for_artist(artist_name)
                except Exception:
                    continue
                if not track:
                    continue
                score = float(artist_item["score"]) + (track["popularity"] / 10.0)
                conn.execute(
                    """
                    insert or ignore into playlist_candidates (
                        playlist_id, spotify_track_id, title, artist, album, spotify_url,
                        popularity, candidate_score, seed_song_title, seed_playlist_name,
                        selected, created_at
                    ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        playlist["id"],
                        track["spotify_track_id"],
                        track["title"],
                        track["artist"],
                        track["album"],
                        track["spotify_url"],
                        track["popularity"],
                        score,
                        artist_item.get("seed_song_title", ""),
                        artist_item.get("seed_playlist_name", ""),
                        created_at,
                    ),
                )
                added += 1
                if added >= limit_per_playlist:
                    break
            results.append(
                {
                    "playlist": playlist["name"],
                    "artist_pool": len(artist_pool),
                    "candidate_tracks_added": added,
                }
            )
    return results


def generate_cyanite_artist_candidates(limit_per_playlist: int = 30) -> list[dict[str, Any]]:
    created_at = datetime.utcnow().isoformat(timespec="seconds")
    results = []
    with connect() as conn:
        playlists = conn.execute("select * from playlists order by id").fetchall()
        for playlist in playlists:
            artist_pool = cyanite_artist_pool_for_playlist(playlist, limit_artists=limit_per_playlist)
            for artist in artist_pool:
                conn.execute(
                    """
                    insert into playlist_artist_candidates (
                        playlist_id, artist_name, candidate_score, appearances,
                        seed_song_title, seed_playlist_name, source, selected, created_at
                    ) values (?, ?, ?, ?, ?, ?, 'cyanite_artist_graph', 1, ?)
                    on conflict(playlist_id, artist_name) do update set
                        candidate_score=excluded.candidate_score,
                        appearances=excluded.appearances,
                        seed_song_title=excluded.seed_song_title,
                        seed_playlist_name=excluded.seed_playlist_name,
                        selected=1
                    """,
                    (
                        playlist["id"],
                        artist["artist"],
                        float(artist["score"]),
                        int(artist["appearances"]),
                        artist.get("seed_song_title", ""),
                        artist.get("seed_playlist_name", ""),
                        created_at,
                    ),
                )
            results.append(
                {
                    "playlist": playlist["name"],
                    "artist_candidates": len(artist_pool),
                }
            )
    return results


def _selected_candidates_for_growth(playlist_id: int, limit: int = 100) -> list[sqlite3.Row]:
    with connect() as conn:
        playlist = conn.execute("select * from playlists where id = ?", (playlist_id,)).fetchone()
        rows = conn.execute(
            """
            select * from playlist_candidates
            where playlist_id = ? and selected = 1 and spotify_track_id is not null
            order by candidate_score desc, popularity desc, created_at desc, artist, title
            limit ?
            """,
            (playlist_id, max(limit * 6, 300)),
        ).fetchall()
    if not playlist:
        return rows[:limit]
    filtered = [row for row in rows if _candidate_matches_playlist_lane(row, playlist)]
    return (filtered or rows)[:limit]


FOLK_SOURCE_TERMS = {
    "folk",
    "americana",
    "country",
    "acoustic",
    "singer",
    "songwriter",
    "backroads",
    "farmers market",
    "granola",
    "hiking",
    "outdoors",
    "road-trip",
    "wildflowers",
    "relaxing mornings",
    "leonard cohen",
    "stomp",
    "van life",
    "campfire",
    "rains",
    "ukulele",
}


PLAYLIST_LANE_TERMS = {
    "indie dance & alt pop discovery": {
        "dance",
        "electro",
        "electronic",
        "house",
        "groove",
        "tame impala",
        "goth babe",
        "inner wave",
        "metronomy",
        "neil frances",
        "jungle",
        "glass animals",
        "pond",
        "still woozy",
        "parcels",
        "toro y moi",
        "mild high club",
    },
    "nu disco, funk & indie groove": {
        "disco",
        "funk",
        "groove",
        "dance",
        "parcels",
        "jungle",
        "franc moody",
        "neil frances",
        "poolside",
        "sg lewis",
        "roosevelt",
        "l'impératrice",
        "l'imperatrice",
        "vulfpeck",
        "thundercat",
        "chromeo",
        "kaytranada",
        "daft punk",
        "baltra",
        "todd terje",
        "chrome sparks",
        "boogie",
    },
    "dream pop & bedroom indie": {
        "dream",
        "bedroom",
        "chill",
        "beach",
        "soft",
        "men i trust",
        "wild nothing",
        "her's",
        "crumb",
        "yot club",
        "no vacation",
        "beach fossils",
        "turnover",
        "alvvays",
        "japanese breakfast",
        "current joys",
        "dayglow",
    },
    "late night r&b / chill pop": {
        "r&b",
        "soul",
        "late",
        "chill",
        "steve lacy",
        "thundercat",
        "omar apollo",
        "daniel caesar",
        "kali uchis",
        "the internet",
        "kaytranada",
        "sza",
        "tom misch",
        "jordan rakei",
        "mac ayres",
        "yellow days",
    },
    "dark synth, alt pop & electronic": {
        "dark",
        "synth",
        "electronic",
        "night",
        "chromatics",
        "m83",
        "the knife",
        "tr/st",
        "crystal castles",
        "mgmt",
        "grimes",
        "desire",
        "kavinsky",
        "mr.kitty",
        "health",
        "purity ring",
        "portishead",
    },
}


def _candidate_matches_playlist_lane(candidate: sqlite3.Row, playlist: sqlite3.Row) -> bool:
    playlist_name = (playlist["name"] or "").casefold()
    source_text = " ".join(
        str(candidate[key] or "")
        for key in ("title", "artist", "source", "seed_song_title", "seed_playlist_name")
    ).casefold()
    is_folk_source = any(term in source_text for term in FOLK_SOURCE_TERMS)
    if "folk" in playlist_name or "roadtrip" in playlist_name:
        return is_folk_source
    lane_terms = PLAYLIST_LANE_TERMS.get(playlist_name)
    if not lane_terms:
        return not is_folk_source
    return not is_folk_source and any(term in source_text for term in lane_terms)


def _recent_weekly_changes(limit: int = 80) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            select wr.run_week, wr.status as run_status, p.name as playlist_name,
                   wc.action, wc.title, wc.artist, wc.reason, wc.status, wc.candidate_score
            from weekly_changes wc
            join weekly_runs wr on wr.id = wc.run_id
            join playlists p on p.id = wc.playlist_id
            order by wr.run_week desc, wc.id desc
            limit ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def _recent_snapshots(limit: int = 60) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            select p.name as playlist_name, ps.snapshot_date, ps.follower_count,
                   ps.spotify_total_tracks, ps.notes
            from playlist_snapshots ps
            join playlists p on p.id = ps.playlist_id
            order by ps.snapshot_date desc, ps.id desc
            limit ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def strategy_report_payload(candidate_limit: int = 25) -> dict[str, Any]:
    init_db()
    playlists_payload: list[dict[str, Any]] = []
    for playlist in list_playlists():
        tracks = get_playlist_tracks(playlist["id"])
        candidates = get_playlist_candidates(playlist["id"], limit=candidate_limit)
        playlists_payload.append(
            {
                "id": playlist["id"],
                "name": playlist["name"],
                "positioning": playlist["positioning"],
                "genre_focus": playlist["genre_focus"],
                "mood_focus": playlist["mood_focus"],
                "target_length": playlist["target_length"],
                "weekly_swap_count": playlist["weekly_swap_count"],
                "followers": snapshot_delta(playlist["id"]),
                "current_tracks": [
                    {
                        "title": row["title"],
                        "artist": row["artist"],
                        "role": row["role"],
                        "source": row["source"],
                        "fit_score": row["fit_score"],
                    }
                    for row in tracks[:80]
                ],
                "top_candidates": [
                    {
                        "spotify_track_id": row["spotify_track_id"],
                        "title": row["title"],
                        "artist": row["artist"],
                        "candidate_score": row["candidate_score"],
                        "source": row["source"],
                        "seed_song_title": row["seed_song_title"],
                        "seed_playlist_name": row["seed_playlist_name"],
                    }
                    for row in candidates
                ],
            }
        )
    return {
        "generated_at": datetime.utcnow().isoformat(timespec="seconds"),
        "app": "RADIOKING",
        "hard_rules": {
            "max_weekly_adds_or_removes_per_playlist": 8,
            "do_not_remove_before_target_length": True,
            "target_length": 60,
            "protect_anchor_tail": True,
            "avoid_duplicate_artists": True,
            "keep_playlist_vibe_consistent_with_title": True,
            "avoid_spammy_behavior": True,
        },
        "playlists": playlists_payload,
        "recent_snapshots": _recent_snapshots(),
        "recent_weekly_changes": _recent_weekly_changes(),
    }


STRATEGY_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "global_notes": {"type": "array", "items": {"type": "string"}},
        "playlist_recommendations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "playlist_name": {"type": "string"},
                    "weekly_swap_count": {"type": "integer", "minimum": 0, "maximum": 8},
                    "strategy_notes": {"type": "string"},
                    "candidate_boosts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "spotify_track_id": {"type": "string"},
                                "boost": {"type": "number", "minimum": 0, "maximum": 25},
                                "reason": {"type": "string"},
                            },
                            "required": ["spotify_track_id", "boost", "reason"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["playlist_name", "weekly_swap_count", "strategy_notes", "candidate_boosts"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "global_notes", "playlist_recommendations"],
    "additionalProperties": False,
}


def _openai_chat_completion_json(prompt_payload: dict[str, Any]) -> dict[str, Any]:
    values = _load_env_values()
    api_key = values.get("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured.")
    model = values.get("OPENAI_MODEL", "gpt-5")
    request_payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are RADIOKING's weekly playlist growth strategist. "
                    "Improve Spotify playlist growth while obeying all hard rules. "
                    "Never recommend spammy behavior, mass churn, misleading titles, or vibe drift. "
                    "Only choose candidate boosts from provided candidate track IDs."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(prompt_payload, sort_keys=True),
            },
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "radioking_strategy_recommendation",
                "strict": True,
                "schema": STRATEGY_RESPONSE_SCHEMA,
            },
        },
    }
    request = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(request_payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OpenAI strategy advisor error {exc.code}: {detail}") from exc
    content = data["choices"][0]["message"]["content"]
    return {
        "model": model,
        "raw": data,
        "strategy": json.loads(content),
    }


def run_ai_strategy_advisor(apply: bool = True) -> dict[str, Any]:
    init_db()
    prompt_payload = strategy_report_payload()
    week = current_week_start()
    created_at = datetime.utcnow().isoformat(timespec="seconds")
    try:
        response = _openai_chat_completion_json(prompt_payload)
        status = "generated"
        strategy = response["strategy"]
        model = response["model"]
        summary = strategy.get("summary", "")
        response_json = json.dumps(strategy, sort_keys=True)
    except Exception as exc:
        status = "skipped"
        strategy = {
            "summary": f"AI strategy advisor skipped: {exc}",
            "global_notes": [],
            "playlist_recommendations": [],
        }
        model = _load_env_values().get("OPENAI_MODEL", "gpt-5")
        summary = strategy["summary"]
        response_json = json.dumps(strategy, sort_keys=True)

    with connect() as conn:
        cursor = conn.execute(
            """
            insert into strategy_runs (
                run_week, model, status, prompt_json, response_json, summary, created_at
            ) values (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                week,
                model,
                status,
                json.dumps(prompt_payload, sort_keys=True),
                response_json,
                summary,
                created_at,
            ),
        )
        strategy_run_id = int(cursor.lastrowid)
    applied = False
    if apply and status == "generated":
        apply_ai_strategy(strategy_run_id, strategy)
        applied = True
    return {
        "strategy_run_id": strategy_run_id,
        "status": status,
        "applied": applied,
        "summary": summary,
    }


def apply_ai_strategy(strategy_run_id: int, strategy: dict[str, Any]) -> None:
    now = datetime.utcnow().isoformat(timespec="seconds")
    playlist_by_name = {row["name"]: row for row in list_playlists()}
    with connect() as conn:
        for recommendation in strategy.get("playlist_recommendations", []):
            playlist = playlist_by_name.get(recommendation.get("playlist_name", ""))
            if not playlist:
                continue
            swap_count = max(0, min(8, int(recommendation.get("weekly_swap_count", playlist["weekly_swap_count"]) or 0)))
            notes = str(recommendation.get("strategy_notes") or "")[:1000]
            conn.execute(
                """
                insert into playlist_strategy_settings (
                    playlist_id, weekly_swap_count, strategy_notes, updated_at
                ) values (?, ?, ?, ?)
                on conflict(playlist_id) do update set
                    weekly_swap_count=excluded.weekly_swap_count,
                    strategy_notes=excluded.strategy_notes,
                    updated_at=excluded.updated_at
                """,
                (playlist["id"], swap_count, notes, now),
            )
            for boost in recommendation.get("candidate_boosts", []):
                track_id = str(boost.get("spotify_track_id") or "")
                if not track_id:
                    continue
                boost_amount = max(0.0, min(25.0, float(boost.get("boost") or 0)))
                candidate = conn.execute(
                    """
                    select id from playlist_candidates
                    where playlist_id = ? and spotify_track_id = ?
                    """,
                    (playlist["id"], track_id),
                ).fetchone()
                if not candidate:
                    continue
                conn.execute(
                    """
                    insert into strategy_candidate_adjustments (
                        strategy_run_id, playlist_id, spotify_track_id, boost, reason,
                        applied_at, created_at
                    ) values (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        strategy_run_id,
                        playlist["id"],
                        track_id,
                        boost_amount,
                        str(boost.get("reason") or "")[:1000],
                        now,
                        now,
                    ),
                )
                conn.execute(
                    """
                    update playlist_candidates
                    set candidate_score = candidate_score + ?
                    where id = ?
                    """,
                    (boost_amount, candidate["id"]),
                )
        conn.execute(
            "update strategy_runs set status = 'applied', applied_at = ? where id = ? and status = 'generated'",
            (now, strategy_run_id),
        )


def playlist_strategy_settings(playlist_id: int) -> dict[str, Any] | None:
    init_db()
    with connect() as conn:
        row = conn.execute(
            """
            select * from playlist_strategy_settings
            where playlist_id = ?
            """,
            (playlist_id,),
        ).fetchone()
    return dict(row) if row else None


def _active_local_track_ids(playlist_id: int) -> set[str]:
    return {
        row["spotify_track_id"]
        for row in get_playlist_tracks(playlist_id)
        if row["spotify_track_id"]
    }


def _artist_key(name: str | None) -> str:
    return re.sub(r"\s+", " ", (name or "").casefold()).strip()


def _track_key(title: str | None, artist: str | None) -> tuple[str, str]:
    return (
        re.sub(r"\s+", " ", (title or "").casefold()).strip(),
        _artist_key((artist or "").split(",")[0]),
    )


def _insert_weekly_change(
    conn: sqlite3.Connection,
    run_id: int,
    playlist_id: int,
    action: str,
    title: str,
    artist: str,
    reason: str,
    spotify_track_id: str | None = None,
    spotify_url: str | None = None,
    candidate_score: float = 0,
    role: str | None = None,
    metadata: dict[str, Any] | None = None,
    status: str = "proposed",
) -> None:
    now = datetime.utcnow().isoformat(timespec="seconds")
    conn.execute(
        """
        insert into weekly_changes (
            run_id, playlist_id, action, title, artist, reason, status, created_at,
            spotify_track_id, spotify_url, candidate_score, role, metadata_json
        ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            playlist_id,
            action,
            title,
            artist,
            reason,
            status,
            now,
            spotify_track_id,
            spotify_url,
            candidate_score,
            role,
            json.dumps(metadata or {}, sort_keys=True),
        ),
    )


def _delete_existing_run_changes(conn: sqlite3.Connection, run_id: int) -> None:
    conn.execute("delete from weekly_changes where run_id = ?", (run_id,))


def _growth_reason(candidate: sqlite3.Row, playlist: sqlite3.Row) -> str:
    reason_bits = [
        "Matches the playlist's Cyanite/Streambase artist graph",
        f"score {float(candidate['candidate_score']):.1f}",
    ]
    if candidate["popularity"]:
        reason_bits.append(f"Spotify popularity {candidate['popularity']}")
    if candidate["seed_song_title"]:
        reason_bits.append(f"seeded by {candidate['seed_song_title']}")
    if candidate["seed_playlist_name"]:
        reason_bits.append(f"found near {candidate['seed_playlist_name']}")
    return "; ".join(reason_bits) + "."


def generate_weekly_growth_run(force: bool = False) -> dict[str, Any]:
    init_db()
    seed_tracks_from_streambase()
    backfill_spotify_track_ids()
    token = spotify_access_token()
    week = current_week_start()
    now = datetime.utcnow().isoformat(timespec="seconds")
    results: list[dict[str, Any]] = []

    with connect() as conn:
        conn.execute(
            """
            insert or ignore into weekly_runs (run_week, status, notes, created_at)
            values (?, 'draft', ?, ?)
            """,
            (week, "RADIOKING growth engine draft.", now),
        )
        run = conn.execute("select * from weekly_runs where run_week = ?", (week,)).fetchone()
        if run["status"] in {"approved", "pushed"} and not force:
            return {
                "run_id": run["id"],
                "run_week": run["run_week"],
                "status": run["status"],
                "skipped": "Existing approved/pushed run. Use force=True to rebuild.",
                "playlists": [],
            }
        _delete_existing_run_changes(conn, run["id"])
        conn.execute(
            "update weekly_runs set status = 'draft', notes = ?, created_at = ? where id = ?",
            ("RADIOKING growth engine draft. Spotify-native, Chartmetric-ready.", now, run["id"]),
        )
        playlists = conn.execute("select * from playlists order by id").fetchall()

    weekly_added_ids: set[str] = set()
    for playlist in playlists:
        strategy_settings = playlist_strategy_settings(playlist["id"]) or {}
        weekly_swap_count = max(
            0,
            min(8, int(strategy_settings.get("weekly_swap_count") or playlist["weekly_swap_count"] or 8)),
        )
        strategy_notes = strategy_settings.get("strategy_notes") or ""
        if not playlist["spotify_playlist_id"]:
            results.append(
                {
                    "playlist": playlist["name"],
                    "snapshot": "missing Spotify playlist ID",
                    "weekly_swap_count": weekly_swap_count,
                    "strategy_notes": strategy_notes,
                    "adds": 0,
                    "removes": 0,
                }
            )
            continue

        snapshot = spotify_playlist_snapshot(playlist, access_token=token)
        live_items = spotify_playlist_items(playlist["spotify_playlist_id"], access_token=token)
        active_ids = {item["spotify_track_id"] for item in live_items if item.get("spotify_track_id")}
        if not active_ids:
            active_ids = _active_local_track_ids(playlist["id"])
        active_track_keys = {_track_key(item.get("title"), item.get("artist")) for item in live_items}
        active_artist_keys = {_artist_key(item.get("artist")) for item in live_items}

        candidates = _selected_candidates_for_growth(playlist["id"], limit=max(100, playlist["target_length"] * 2))
        refresh_candidates = _load_env_values().get("RADIOKING_REFRESH_CANDIDATES", "").lower() in {"1", "true", "yes"}
        if refresh_candidates and len(candidates) < weekly_swap_count:
            try:
                generate_cyanite_artist_candidates(limit_per_playlist=60)
                generate_cyanite_candidates(limit_per_playlist=20)
                candidates = _selected_candidates_for_growth(playlist["id"], limit=max(100, playlist["target_length"] * 2))
            except Exception:
                pass

        adds: list[sqlite3.Row] = []
        seen_add_artists: set[str] = set()
        target_length = int(playlist["target_length"])
        current_count = len(active_ids) if active_ids else int(snapshot["tracks"])
        fill_gap = max(0, target_length - current_count)
        add_limit = min(weekly_swap_count, fill_gap if fill_gap else weekly_swap_count)
        for candidate in candidates:
            candidate_id = candidate["spotify_track_id"]
            artist_key = _artist_key(candidate["artist"])
            track_key = _track_key(candidate["title"], candidate["artist"])
            if not candidate_id or candidate_id in active_ids or candidate_id in weekly_added_ids or track_key in active_track_keys:
                continue
            if artist_key in active_artist_keys or artist_key in seen_add_artists:
                continue
            adds.append(candidate)
            weekly_added_ids.add(candidate_id)
            seen_add_artists.add(artist_key)
            if len(adds) >= add_limit:
                break

        removals: list[dict[str, Any]] = []
        if current_count >= target_length and adds:
            protected_count = max(12, int(target_length * float(playlist["anchor_ratio"])))
            removable = live_items[protected_count:]
            removal_count = min(len(adds), weekly_swap_count, len(removable))
            removals = removable[-removal_count:] if removal_count else []

        with connect() as conn:
            for item in removals:
                _insert_weekly_change(
                    conn,
                    run["id"],
                    playlist["id"],
                    "remove",
                    item["title"],
                    item["artist"],
                    "Guarded weekly rotation: removes from the non-anchor tail only after the playlist reaches target length.",
                    spotify_track_id=item["spotify_track_id"],
                    spotify_url=item.get("spotify_url", ""),
                    role="rotation_out",
                    metadata={"source": "spotify_live_tail"},
                )
            for candidate in adds:
                _insert_weekly_change(
                    conn,
                    run["id"],
                    playlist["id"],
                    "add",
                    candidate["title"],
                    candidate["artist"],
                    _growth_reason(candidate, playlist),
                    spotify_track_id=candidate["spotify_track_id"],
                    spotify_url=candidate["spotify_url"],
                    candidate_score=float(candidate["candidate_score"] or 0),
                    role="growth_candidate",
                    metadata={
                        "source": candidate["source"],
                        "seed_song_title": candidate["seed_song_title"],
                        "seed_playlist_name": candidate["seed_playlist_name"],
                        "popularity": candidate["popularity"],
                    },
                )

        results.append(
            {
                "playlist": playlist["name"],
                "followers": snapshot["followers"],
                "current_tracks": current_count,
                "target_tracks": target_length,
                "weekly_swap_count": weekly_swap_count,
                "strategy_notes": strategy_notes,
                "candidate_pool": len(candidates),
                "adds": len(adds),
                "removes": len(removals),
            }
        )

    return {
        "run_id": run["id"],
        "run_week": week,
        "status": "draft",
        "playlists": results,
    }


def apply_weekly_growth_run(run_id: int | None = None, auto_approve: bool = False) -> list[dict[str, Any]]:
    token = spotify_access_token()
    with connect() as conn:
        if run_id is None:
            run = conn.execute(
                "select * from weekly_runs order by run_week desc, id desc limit 1"
            ).fetchone()
        else:
            run = conn.execute("select * from weekly_runs where id = ?", (run_id,)).fetchone()
        if not run:
            raise RuntimeError("No weekly run found.")
        if auto_approve and run["status"] == "draft":
            conn.execute(
                "update weekly_runs set status = 'approved', approved_at = ? where id = ?",
                (datetime.utcnow().isoformat(timespec="seconds"), run["id"]),
            )
            conn.execute(
                "update weekly_changes set status = 'approved' where run_id = ?",
                (run["id"],),
            )
            run = conn.execute("select * from weekly_runs where id = ?", (run["id"],)).fetchone()
        if run["status"] not in {"approved", "pushed"}:
            raise RuntimeError("Weekly run must be approved before pushing. Pass auto_approve=True for autopilot.")
        playlists = conn.execute("select * from playlists order by id").fetchall()

    pushed_at = datetime.utcnow().isoformat(timespec="seconds")
    results: list[dict[str, Any]] = []
    for playlist in playlists:
        if not playlist["spotify_playlist_id"]:
            continue
        with connect() as conn:
            changes = conn.execute(
                """
                select * from weekly_changes
                where run_id = ? and playlist_id = ? and status in ('approved', 'proposed')
                order by action desc, candidate_score desc, id
                """,
                (run["id"], playlist["id"]),
            ).fetchall()
        live_items = spotify_playlist_items(playlist["spotify_playlist_id"], access_token=token)
        by_id = {item["spotify_track_id"]: item for item in live_items if item.get("spotify_track_id")}
        remove_ids = {row["spotify_track_id"] for row in changes if row["action"] == "remove" and row["spotify_track_id"]}
        add_changes = [row for row in changes if row["action"] == "add" and row["spotify_track_id"]]
        ordered_ids = [
            item["spotify_track_id"]
            for item in live_items
            if item.get("spotify_track_id") and item["spotify_track_id"] not in remove_ids
        ]
        for row in add_changes:
            if row["spotify_track_id"] not in ordered_ids:
                ordered_ids.append(row["spotify_track_id"])
        uris = [f"spotify:track:{track_id}" for track_id in ordered_ids[: int(playlist["target_length"])]]
        replace_spotify_playlist_items(playlist["spotify_playlist_id"], uris, access_token=token)

        with connect() as conn:
            for row in changes:
                if row["action"] == "remove" and row["spotify_track_id"]:
                    conn.execute(
                        """
                        update playlist_tracks
                        set removed_at = ?
                        where playlist_id = ? and spotify_track_id = ? and removed_at is null
                        """,
                        (pushed_at, playlist["id"], row["spotify_track_id"]),
                    )
                if row["action"] == "add" and row["spotify_track_id"]:
                    conn.execute(
                        """
                        insert into playlist_tracks (
                            playlist_id, title, artist, source, role, spotify_track_id,
                            momentum_score, fit_score, added_at
                        ) values (?, ?, ?, 'radioking_growth', 'growth_candidate', ?, ?, ?, ?)
                        """,
                        (
                            playlist["id"],
                            row["title"],
                            row["artist"],
                            row["spotify_track_id"],
                            float(row["candidate_score"] or 0),
                            float(row["candidate_score"] or 0),
                            pushed_at,
                        ),
                    )
            conn.execute(
                "update weekly_changes set status = 'applied', applied_at = ? where run_id = ? and playlist_id = ?",
                (pushed_at, run["id"], playlist["id"]),
            )
        results.append(
            {
                "playlist": playlist["name"],
                "spotify_playlist_id": playlist["spotify_playlist_id"],
                "tracks_after": len(uris),
                "adds": sum(1 for row in changes if row["action"] == "add"),
                "removes": sum(1 for row in changes if row["action"] == "remove"),
            }
        )

    with connect() as conn:
        conn.execute(
            "update weekly_runs set status = 'pushed', pushed_at = ? where id = ?",
            (pushed_at, run["id"]),
        )
    return results


def run_weekly_growth_engine(
    auto_push: bool = False,
    force: bool = False,
    ai_strategy: bool = False,
) -> dict[str, Any]:
    strategy: dict[str, Any] | None = None
    if ai_strategy:
        strategy = run_ai_strategy_advisor(apply=True)
    draft = generate_weekly_growth_run(force=force)
    pushed: list[dict[str, Any]] = []
    if auto_push:
        pushed = apply_weekly_growth_run(int(draft["run_id"]), auto_approve=True)
    return {
        "generated_at": datetime.utcnow().isoformat(timespec="seconds"),
        "auto_push": auto_push,
        "ai_strategy": strategy,
        "draft": draft,
        "pushed": pushed,
    }


def get_playlist_artist_candidates(playlist_id: int, limit: int = 60) -> list[sqlite3.Row]:
    with connect() as conn:
        return conn.execute(
            """
            select * from playlist_artist_candidates
            where playlist_id = ?
            order by candidate_score desc, appearances desc, artist_name
            limit ?
            """,
            (playlist_id, limit),
        ).fetchall()


def get_playlist_candidates(playlist_id: int, limit: int = 60) -> list[sqlite3.Row]:
    with connect() as conn:
        return conn.execute(
            """
            select * from playlist_candidates
            where playlist_id = ?
            order by candidate_score desc, popularity desc, artist, title
            limit ?
            """,
            (playlist_id, limit),
        ).fetchall()


def selected_candidate_uris_for_playlist(playlist_id: int, limit: int = 60) -> list[str]:
    candidates = get_playlist_candidates(playlist_id, limit=limit)
    uris = []
    seen = set()
    for candidate in candidates:
        track_id = candidate["spotify_track_id"]
        if not candidate["selected"] or track_id in seen:
            continue
        seen.add(track_id)
        uris.append(f"spotify:track:{track_id}")
    return uris


def sync_selected_candidates_to_spotify() -> list[dict[str, Any]]:
    token = spotify_access_token()
    results = []
    with connect() as conn:
        playlists = conn.execute("select * from playlists order by id").fetchall()
        for playlist in playlists:
            if not playlist["spotify_playlist_id"]:
                continue
            uris = selected_candidate_uris_for_playlist(playlist["id"], limit=60)
            replace_spotify_playlist_items(playlist["spotify_playlist_id"], uris, access_token=token)
            results.append(
                {
                    "playlist": playlist["name"],
                    "spotify_playlist_id": playlist["spotify_playlist_id"],
                    "tracks_synced": len(uris[:100]),
                }
            )
    return results


def get_playlist_artwork(playlist_id: int) -> sqlite3.Row | None:
    init_db()
    with connect() as conn:
        return conn.execute(
            "select * from playlist_artwork where playlist_id = ?",
            (playlist_id,),
        ).fetchone()


def save_playlist_artwork(playlist_id: int, jpeg_bytes: bytes, original_filename: str = "") -> Path:
    init_db()
    ARTWORK_DIR.mkdir(parents=True, exist_ok=True)
    path = ARTWORK_DIR / f"playlist_{playlist_id}.jpg"
    path.write_bytes(jpeg_bytes)
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        conn.execute(
            """
            insert into playlist_artwork (playlist_id, local_path, original_filename, updated_at)
            values (?, ?, ?, ?)
            on conflict(playlist_id) do update set
                local_path=excluded.local_path,
                original_filename=excluded.original_filename,
                updated_at=excluded.updated_at
            """,
            (playlist_id, str(path), original_filename, now),
        )
    return path


def push_playlist_artwork_to_spotify(playlist_id: int) -> dict[str, Any]:
    token = spotify_access_token()
    with connect() as conn:
        playlist = conn.execute("select * from playlists where id = ?", (playlist_id,)).fetchone()
        artwork = conn.execute("select * from playlist_artwork where playlist_id = ?", (playlist_id,)).fetchone()
    if not playlist:
        raise RuntimeError("Playlist not found.")
    if not playlist["spotify_playlist_id"]:
        raise RuntimeError("Playlist has not been created on Spotify yet.")
    if not artwork or not Path(artwork["local_path"]).exists():
        raise RuntimeError("No saved artwork found for this playlist.")

    image_payload = base64.b64encode(Path(artwork["local_path"]).read_bytes())
    request = urllib.request.Request(
        f"https://api.spotify.com/v1/playlists/{playlist['spotify_playlist_id']}/images",
        data=image_payload,
        method="PUT",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "image/jpeg",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30):
            pass
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Spotify artwork upload error {exc.code}: {detail}") from exc

    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        conn.execute("update playlist_artwork set pushed_at = ? where playlist_id = ?", (now, playlist_id))
    return {
        "playlist": playlist["name"],
        "spotify_playlist_id": playlist["spotify_playlist_id"],
        "pushed_at": now,
    }


def push_playlist_shells_to_spotify(sync_tracks: bool = False) -> list[dict[str, Any]]:
    token = spotify_access_token()
    profile = _spotify_api("GET", "/v1/me", access_token=token)
    user_id = profile["id"]
    results = []
    now = datetime.utcnow().isoformat(timespec="seconds")
    with connect() as conn:
        playlists = conn.execute("select * from playlists order by id").fetchall()
        for playlist in playlists:
            if playlist["spotify_playlist_id"]:
                spotify_playlist = _spotify_api(
                    "GET",
                    f"/v1/playlists/{playlist['spotify_playlist_id']}",
                    access_token=token,
                )
                _spotify_api(
                    "PUT",
                    f"/v1/playlists/{playlist['spotify_playlist_id']}",
                    {
                        "name": playlist["name"],
                        "description": playlist["description"],
                        "public": True,
                    },
                    access_token=token,
                )
                action = "updated"
                spotify_playlist_id = spotify_playlist["id"]
            else:
                spotify_playlist = _spotify_api(
                    "POST",
                    "/v1/me/playlists",
                    {
                        "name": playlist["name"],
                        "description": playlist["description"],
                        "public": True,
                    },
                    access_token=token,
                )
                spotify_playlist_id = spotify_playlist["id"]
                conn.execute(
                    """
                    update playlists
                    set spotify_playlist_id = ?, status = 'spotify_created', updated_at = ?
                    where id = ?
                    """,
                    (spotify_playlist_id, now, playlist["id"]),
                )
                action = "created"
            track_count = 0
            if sync_tracks:
                uris = spotify_track_uris_for_playlist(playlist["id"])
                if uris:
                    replace_spotify_playlist_items(spotify_playlist_id, uris, access_token=token)
                    track_count = len(uris[:100])
            results.append(
                {
                    "playlist": playlist["name"],
                    "action": action,
                    "spotify_playlist_id": spotify_playlist_id,
                    "tracks_synced": track_count,
                    "external_url": spotify_playlist.get("external_urls", {}).get("spotify"),
                }
            )
        conn.execute(
            """
            insert or replace into api_connections (service, status, detail, updated_at)
            values ('spotify_oauth', 'connected', ?, ?)
            """,
            (f"Connected as {profile.get('display_name') or user_id}. Last Spotify push: {now}.", now),
        )
    return results


def export_state() -> dict[str, Any]:
    run = ensure_weekly_run()
    playlists = []
    for playlist in list_playlists():
        playlists.append(
            {
                "name": playlist["name"],
                "description": playlist["description"],
                "spotify_playlist_id": playlist["spotify_playlist_id"],
                "target_length": playlist["target_length"],
                "weekly_swap_count": playlist["weekly_swap_count"],
                "tracks": [dict(row) for row in get_playlist_tracks(playlist["id"])],
                "followers": snapshot_delta(playlist["id"]),
            }
        )
    return {
        "exported_at": datetime.utcnow().isoformat(timespec="seconds"),
        "brand": "Hideout City",
        "app": "RADIOKING",
        "weekly_run": dict(run),
        "connections": connection_status(),
        "streambase": {
            "db_path": str(STREAMBASE_DB),
            "signal": streambase_signal().__dict__,
        },
        "playlists": playlists,
        "weekly_changes": [dict(row) for row in weekly_changes(run["id"])],
    }


def export_json() -> str:
    return json.dumps(export_state(), indent=2, default=str)

from __future__ import annotations

import base64
import html
import io
import os
import urllib.parse
from pathlib import Path

import pandas as pd
import streamlit as st
from PIL import Image, ImageOps

from radioking_core import (
    approve_weekly_run,
    bio_click_summary,
    bio_link_for_slug,
    bio_links,
    connection_status,
    create_spotify_auth_url,
    exchange_spotify_code,
    ensure_weekly_run,
    export_json,
    generate_cyanite_artist_candidates,
    generate_cyanite_candidates,
    get_playlist_artist_candidates,
    get_playlist_artwork,
    get_playlist_candidates,
    get_playlist_tracks,
    import_visible_cyanite_playlist_tracks,
    init_db,
    list_playlists,
    mine_cyanite_playlist_track_pool,
    push_playlist_shells_to_spotify,
    push_playlist_artwork_to_spotify,
    record_bio_click,
    run_weekly_growth_engine,
    save_playlist_artwork,
    seed_tracks_from_streambase,
    snapshot_delta,
    spotify_credentials_status,
    spotify_profile_label,
    sync_selected_candidates_to_spotify,
    streambase_signal,
    upsert_snapshot,
    weekly_changes,
)


APP_DIR = Path(__file__).resolve().parent
HIDEOUT_LOGO_PATH = APP_DIR / "assets" / "hideout_city_logo.jpg"


st.set_page_config(
    page_title="RADIOKING",
    page_icon="RK",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def css() -> None:
    st.markdown(
        """
        <style>
        :root {
            --rk-bg: #07061a;
            --rk-ink: #f7f3ff;
            --rk-muted: #c9bce6;
            --rk-line: rgba(77, 235, 255, 0.38);
            --hc-cyan: #23e7ff;
            --hc-pink: #ff5bc8;
            --rk-red: #c93b33;
            --rk-green: #2f7d56;
            --rk-blue: #315f8f;
        }
        .stApp { background: var(--rk-bg); color: var(--rk-ink); }
        [data-testid="stHeader"] { background: transparent; }
        .block-container { padding-top: 1.5rem; max-width: 1440px; }
        h1, h2, h3 { letter-spacing: 0; }
        .rk-topline {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            padding-bottom: 14px;
            border-bottom: 1px solid var(--rk-line);
        }
        .rk-title {
            font-size: 34px;
            font-weight: 800;
            line-height: 1.05;
        }
        .rk-subtitle {
            color: var(--rk-muted);
            font-size: 15px;
            margin-top: 4px;
        }
        .rk-pill {
            border: 1px solid var(--rk-line);
            padding: 7px 10px;
            border-radius: 999px;
            font-size: 13px;
            background: #fffaf1;
            white-space: nowrap;
        }
        .rk-live {
            background: #201f1c;
            color: white;
            border-color: #201f1c;
            font-weight: 700;
        }
        .rk-panel {
            border-top: 1px solid var(--rk-line);
            padding-top: 18px;
            margin-top: 18px;
        }
        .rk-card {
            border: 1px solid var(--rk-line);
            border-radius: 8px;
            background: #fffdf8;
            padding: 16px;
            min-height: 176px;
        }
        .rk-card h3 {
            margin: 0 0 8px 0;
            font-size: 18px;
        }
        .rk-small {
            color: var(--rk-muted);
            font-size: 13px;
            line-height: 1.35;
        }
        .rk-metric {
            font-size: 24px;
            font-weight: 750;
            margin-top: 10px;
        }
        .rk-positive { color: var(--rk-green); }
        .rk-negative { color: var(--rk-red); }
        .rk-neutral { color: var(--rk-muted); }
        div[data-testid="stMetricValue"] { font-size: 24px; }
        div[data-testid="stDataFrame"] { border: 1px solid var(--rk-line); border-radius: 8px; }
        .stButton > button {
            border-radius: 8px;
            border: 1px solid var(--hc-cyan);
            background: #111025;
            color: white;
            font-weight: 700;
        }
        .stLinkButton a {
            border-radius: 8px;
            border: 1px solid var(--hc-cyan);
            background: linear-gradient(90deg, rgba(35, 231, 255, 0.18), rgba(255, 91, 200, 0.18));
            color: white !important;
            font-weight: 800;
            box-shadow: 0 0 18px rgba(35, 231, 255, 0.16), inset 0 0 18px rgba(255, 91, 200, 0.08);
        }
        .stLinkButton a div,
        .stLinkButton a p,
        .stLinkButton a span {
            color: white !important;
        }
        .stDownloadButton > button {
            border-radius: 8px;
            border: 1px solid var(--rk-line);
            background: #fffdf8;
            color: var(--rk-ink);
        }
        [data-testid="stAppViewContainer"],
        [data-testid="stVerticalBlock"],
        .main,
        p,
        div {
            color: var(--rk-ink);
        }
        .hc-bio {
            min-height: 100vh;
            max-width: 680px;
            margin: 0 auto;
            padding: 36px 18px 48px;
            color: var(--rk-ink);
        }
        .hc-brand {
            font-size: 38px;
            font-weight: 900;
            line-height: 1;
            margin-bottom: 10px;
            text-align: center;
            color: var(--rk-ink);
            text-shadow: 0 0 18px rgba(35, 231, 255, 0.45);
        }
        .hc-logo {
            display: flex;
            justify-content: center;
            margin: 0 auto 18px;
        }
        .hc-logo img {
            width: min(340px, 86vw);
            border-radius: 8px;
            display: block;
            box-shadow: 0 0 28px rgba(35, 231, 255, 0.18), 0 0 34px rgba(255, 91, 200, 0.12);
        }
        .hc-copy {
            color: var(--rk-muted);
            font-size: 16px;
            line-height: 1.45;
            margin-bottom: 24px;
            text-align: center;
        }
        .hc-bio [data-testid="stCaptionContainer"] {
            text-align: center;
        }
        .hc-desc {
            color: var(--rk-muted);
            font-size: 14px;
            line-height: 1.4;
            text-align: center;
            margin: -2px 0 18px;
        }
        .hc-link {
            display: block;
            text-decoration: none;
            color: var(--rk-ink) !important;
            border: 1px solid var(--rk-line);
            background: #fffdf8;
            padding: 15px 16px;
            border-radius: 8px;
            margin: 10px 0;
        }
        .hc-link:hover {
            border-color: var(--rk-ink);
            background: #fffaf1;
        }
        .hc-link-title {
            font-weight: 800;
            font-size: 16px;
        }
        .hc-link-desc {
            color: var(--rk-muted);
            font-size: 13px;
            margin-top: 4px;
            line-height: 1.35;
        }
        .hc-foot {
            color: var(--rk-muted);
            font-size: 12px;
            text-align: center;
            margin-top: 22px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def status_badge(status: str) -> str:
    if status == "connected":
        return "Connected"
    if status == "approved":
        return "Approved"
    return "Not connected"


def follower_label(delta: int | None) -> tuple[str, str]:
    if delta is None:
        return "No baseline", "rk-neutral"
    if delta > 0:
        return f"+{delta}", "rk-positive"
    if delta < 0:
        return str(delta), "rk-negative"
    return "0", "rk-neutral"


def render_header() -> None:
    st.markdown(
        """
        <div class="rk-topline">
            <div>
                <div class="rk-title">RADIOKING</div>
                <div class="rk-subtitle">Private control room for growing Hideout City playlists.</div>
            </div>
            <div style="display:flex; gap:8px; flex-wrap:wrap; justify-content:flex-end;">
                <span class="rk-pill rk-live">HIDEOUT CITY</span>
                <span class="rk-pill">Weekly approval mode</span>
                <span class="rk-pill">Chartmetric shape ready</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_connections() -> None:
    statuses = connection_status()
    cols = st.columns(2)
    spotify = statuses.get("spotify_oauth", {})
    chartmetric = statuses.get("chartmetric", {})
    with cols[0]:
        st.metric("Spotify OAuth", status_badge(spotify.get("status", "not_connected")))
        st.caption(spotify.get("detail", "Needed before playlists can be pushed."))
    with cols[1]:
        st.metric("Chartmetric", status_badge(chartmetric.get("status", "not_connected")))
        st.caption(chartmetric.get("detail", "Momentum adapter planned, not connected."))


def handle_spotify_callback() -> None:
    params = st.query_params
    if "error" in params:
        st.error(f"Spotify denied the connection: {params.get('error')}")
        return
    if "code" not in params:
        return
    try:
        profile = exchange_spotify_code(params.get("code"), params.get("state"))
        st.query_params.clear()
        st.success(f"Spotify connected as {profile.get('display_name') or profile.get('id')}.")
        st.rerun()
    except Exception as exc:
        st.error(str(exc))


def render_spotify_push() -> None:
    st.subheader("Spotify Push")
    creds = spotify_credentials_status()
    connected_label = spotify_profile_label()
    c1, c2, c3 = st.columns(3)
    c1.metric("Account", connected_label)
    c2.metric("Client ID", "Ready" if creds["client_id_configured"] else "Missing")
    c3.metric("Client Secret", "Ready" if creds["client_secret_configured"] else "Missing")
    st.caption(f"Redirect URI: {creds['redirect_uri']}")
    st.caption(f"Scopes: {creds['scopes']}")
    st.info(
        "If Spotify says `redirect_uri: Not matching configuration`, open your Spotify Developer Dashboard, "
        "choose this app, add both `http://127.0.0.1/` and "
        f"`{creds['redirect_uri']}` to Redirect URIs, save it, then click Connect Spotify again."
    )

    if not creds["client_id_configured"] or not creds["client_secret_configured"]:
        st.warning("Spotify credentials are not configured yet. Add SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET.")
        return

    auth_url = create_spotify_auth_url()
    st.link_button("Connect Spotify", auth_url, use_container_width=True)

    st.divider()
    sync_tracks = st.checkbox(
        "Also sync current Streambase seed tracks",
        value=False,
        help="Leave this off for now if you only want the five Hideout City playlist shells created.",
    )
    if sync_tracks:
        st.warning("This will fill the playlists with current Streambase seed tracks. Leave it off until Chartmetric candidates are ready if you want discovery-first playlists.")
    if st.button("Push five Hideout City playlists to Spotify", use_container_width=True):
        try:
            results = push_playlist_shells_to_spotify(sync_tracks=sync_tracks)
            st.success("Spotify push complete.")
            st.dataframe(pd.DataFrame(results), hide_index=True, use_container_width=True)
        except Exception as exc:
            st.error(str(exc))


def render_streambase_signal() -> None:
    signal = streambase_signal()
    st.subheader("Streambase Signal")
    c1, c2, c3 = st.columns([1, 2, 2])
    c1.metric("Catalog songs", signal.songs)
    c2.write("Top genres")
    c2.dataframe(pd.DataFrame(signal.top_genres, columns=["Genre", "Songs"]), hide_index=True, use_container_width=True)
    c3.write("Top moods")
    c3.dataframe(pd.DataFrame(signal.top_moods[:8], columns=["Mood", "Songs"]), hide_index=True, use_container_width=True)


def render_playlist_card(playlist) -> None:
    tracks = get_playlist_tracks(playlist["id"])
    delta = snapshot_delta(playlist["id"])
    label, klass = follower_label(delta["delta"])
    latest = "Not tracked" if delta["latest"] is None else f"{delta['latest']:,}"
    st.markdown(
        f"""
        <div class="rk-card">
            <h3>{playlist['name']}</h3>
            <div class="rk-small">{playlist['positioning']}</div>
            <div class="rk-metric">{len(tracks)} / {playlist['target_length']} tracks</div>
            <div class="rk-small">Followers: {latest} · Weekly change: <span class="{klass}">{label}</span></div>
            <div class="rk-small">Weekly rotation: {playlist['weekly_swap_count']} songs</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_playlists() -> None:
    st.subheader("Five Playlist System")
    playlists = list_playlists()
    for row in range(0, len(playlists), 2):
        cols = st.columns(2)
        for col, playlist in zip(cols, playlists[row : row + 2]):
            with col:
                render_playlist_card(playlist)
                tracks = get_playlist_tracks(playlist["id"])
                track_df = pd.DataFrame(
                    [
                        {
                            "Role": track["role"],
                            "Song": track["title"],
                            "Artist": track["artist"],
                            "Fit": round(track["fit_score"], 1),
                            "Source": track["source"],
                        }
                        for track in tracks
                    ]
                )
                with st.expander("Track list", expanded=False):
                    st.dataframe(track_df, hide_index=True, use_container_width=True)
                    with st.form(f"snapshot_{playlist['id']}", clear_on_submit=True):
                        follower_count = st.number_input(
                            "Current follower count",
                            min_value=0,
                            step=1,
                            key=f"followers_{playlist['id']}",
                        )
                        notes = st.text_input("Snapshot note", key=f"notes_{playlist['id']}")
                        if st.form_submit_button("Save follower snapshot"):
                            upsert_snapshot(playlist["id"], int(follower_count), notes)
                            st.success("Follower snapshot saved.")
                            st.rerun()


def render_weekly_approval() -> None:
    run = ensure_weekly_run()
    changes = weekly_changes(run["id"])
    st.subheader("This Week's Approval")
    st.caption(
        "Growth engine rules: fill toward 60 tracks first, rotate only the non-anchor tail, "
        "avoid duplicate artists, keep genre/mood fit from Streambase and Cyanite, and log every change."
    )
    left, right = st.columns([2, 1])
    with left:
        st.caption(f"Week starting {run['run_week']} · Status: {run['status']}")
    with right:
        disabled = run["status"] == "approved"
        if st.button("Approve weekly update", disabled=disabled, use_container_width=True):
            approve_weekly_run(run["id"])
            st.success("Approved. Spotify push will become active after OAuth is connected.")
            st.rerun()
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Generate growth plan", use_container_width=True):
            try:
                result = run_weekly_growth_engine(auto_push=False, force=True, ai_strategy=True)
                st.success("Growth plan generated.")
                st.json(result)
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
    with c2:
        if st.button("Autopilot: generate and push now", use_container_width=True):
            try:
                result = run_weekly_growth_engine(auto_push=True, force=True, ai_strategy=True)
                st.success("Autopilot push complete.")
                st.json(result)
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
    df = pd.DataFrame(
        [
            {
                "Playlist": row["playlist_name"].replace("Hideout City: ", ""),
                "Action": row["action"].upper(),
                "Song": row["title"],
                "Artist": row["artist"],
                "Score": round(float(row["candidate_score"] or 0), 1),
                "Reason": row["reason"],
                "Status": row["status"],
            }
            for row in changes
        ]
    )
    st.dataframe(df, hide_index=True, use_container_width=True)


def render_cyanite_candidates() -> None:
    st.subheader("Cyanite Candidate Tracks")
    st.caption(
        "This builds first-draft tracklists from artists found in the Cyanite-matched playlists, "
        "then scores them into the five Hideout City playlists. Nothing syncs to Spotify until you push it."
    )
    c1, c2, c3 = st.columns([1, 1, 1])
    with c1:
        limit = st.slider("Candidates per playlist", min_value=5, max_value=30, value=12, step=1)
    with c2:
        st.write("")
        st.write("")
        if st.button("Generate artist candidates", use_container_width=True):
            try:
                results = generate_cyanite_artist_candidates(limit_per_playlist=int(limit))
                st.success("Cyanite artist candidates generated.")
                st.dataframe(pd.DataFrame(results), hide_index=True, use_container_width=True)
            except Exception as exc:
                st.error(str(exc))
    with c3:
        st.write("")
        st.write("")
        if st.button("Resolve track candidates with Spotify search", use_container_width=True):
            try:
                results = generate_cyanite_candidates(limit_per_playlist=int(limit))
                st.success("Cyanite candidate generation complete.")
                st.dataframe(pd.DataFrame(results), hide_index=True, use_container_width=True)
            except Exception as exc:
                st.error(str(exc))

    st.divider()
    st.write("Cyanite playlist track miner")
    st.caption(
        "Pulls the actual songs inside Cyanite-recommended Spotify playlists and scores them into RADIOKING's candidate pools."
    )
    m1, m2, m3 = st.columns([1, 1, 1])
    with m1:
        mine_limit = st.number_input("Source playlists to fetch", min_value=1, max_value=350, value=50, step=25)
    with m2:
        keep_candidates = st.number_input("Keep candidates per playlist", min_value=50, max_value=1000, value=300, step=50)
    with m3:
        refresh_mined = st.checkbox("Refetch already mined", value=False)
    if st.button("Mine Cyanite playlist tracks", use_container_width=True):
        try:
            result = mine_cyanite_playlist_track_pool(
                fetch_limit=int(mine_limit),
                refresh=refresh_mined,
                candidates_per_playlist=int(keep_candidates),
            )
            st.success("Cyanite playlist tracks mined.")
            st.json(result)
        except Exception as exc:
            st.error(str(exc))

    st.write("Visible playlist import")
    st.caption(
        "When Spotify blocks playlist API reads, paste the playlist URL and visible rows like "
        "`Song Title - Artist` or tab-separated `Song Title    Artist`. RADIOKING resolves them to Spotify IDs."
    )
    visible_url = st.text_input("Cyanite/Spotify playlist URL", key="visible_playlist_url")
    visible_rows = st.text_area(
        "Visible song rows",
        height=160,
        placeholder="Song Title - Artist\nAnother Song - Another Artist",
        key="visible_playlist_rows",
    )
    if st.button("Import visible playlist rows", use_container_width=True):
        try:
            result = import_visible_cyanite_playlist_tracks(visible_url, visible_rows)
            st.success("Visible playlist rows imported and scored.")
            st.json(result)
        except Exception as exc:
            st.error(str(exc))

    playlists = list_playlists()
    total_candidates = 0
    for playlist in playlists:
        artist_candidates = get_playlist_artist_candidates(playlist["id"], limit=60)
        candidates = get_playlist_candidates(playlist["id"], limit=60)
        total_candidates += len(candidates)
        with st.expander(
            f"{playlist['name']} · {len(artist_candidates)} artists · {len(candidates)} tracks",
            expanded=len(artist_candidates) > 0 or len(candidates) > 0,
        ):
            if artist_candidates:
                st.write("Artist candidates")
                artist_df = pd.DataFrame(
                    [
                        {
                            "Score": round(row["candidate_score"], 1),
                            "Artist": row["artist_name"],
                            "Appearances": row["appearances"],
                            "Seed song": row["seed_song_title"],
                            "Seed playlist": row["seed_playlist_name"],
                        }
                        for row in artist_candidates
                    ]
                )
                st.dataframe(artist_df, hide_index=True, use_container_width=True)
            if not candidates:
                st.caption("No track candidates generated yet. Artist candidates can be resolved into tracks later.")
                continue
            st.write("Track candidates")
            df = pd.DataFrame(
                [
                    {
                        "Score": round(row["candidate_score"], 1),
                        "Popularity": row["popularity"],
                        "Song": row["title"],
                        "Artist": row["artist"],
                        "Seed song": row["seed_song_title"],
                        "Seed playlist": row["seed_playlist_name"],
                        "Spotify": row["spotify_url"],
                    }
                    for row in candidates
                ]
            )
            st.dataframe(df, hide_index=True, use_container_width=True)

    st.divider()
    st.caption(f"Total candidate tracks in RADIOKING: {total_candidates}")
    if st.button("Sync selected candidate tracks to Spotify", disabled=total_candidates == 0, use_container_width=True):
        try:
            results = sync_selected_candidates_to_spotify()
            st.success("Candidate tracks synced to Spotify.")
            st.dataframe(pd.DataFrame(results), hide_index=True, use_container_width=True)
        except Exception as exc:
            st.error(str(exc))


def uploaded_image_to_jpeg(uploaded_file) -> bytes:
    source = Image.open(uploaded_file)
    source = ImageOps.exif_transpose(source).convert("RGB")
    square = ImageOps.fit(source, (640, 640), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    out = io.BytesIO()
    square.save(out, format="JPEG", quality=92, optimize=True)
    return out.getvalue()


def render_artwork() -> None:
    st.subheader("Playlist Artwork")
    st.caption("Upload one square cover per playlist. RADIOKING saves a local JPEG first; Spotify only changes when you click push.")
    for playlist in list_playlists():
        artwork = get_playlist_artwork(playlist["id"])
        with st.expander(f"Artwork for: {playlist['name']}", expanded=True):
            st.markdown(f"### {playlist['name']}")
            if playlist["spotify_playlist_id"]:
                st.caption(f"Spotify playlist ID: {playlist['spotify_playlist_id']}")
                st.link_button(
                    f"Open {playlist['name']} on Spotify",
                    f"https://open.spotify.com/playlist/{playlist['spotify_playlist_id']}",
                    use_container_width=True,
                )
            c1, c2 = st.columns([1, 2])
            with c1:
                if artwork:
                    st.image(artwork["local_path"], caption="Saved artwork", width=220)
                    if artwork["pushed_at"]:
                        st.caption(f"Pushed to Spotify: {artwork['pushed_at']}")
                    else:
                        st.caption("Saved locally, not pushed yet.")
                else:
                    st.caption("No artwork saved yet.")
            with c2:
                uploaded = st.file_uploader(
                    f"Upload artwork for {playlist['name']}",
                    type=["jpg", "jpeg", "png", "webp"],
                    key=f"artwork_upload_{playlist['id']}",
                )
                if uploaded is not None:
                    try:
                        jpeg_bytes = uploaded_image_to_jpeg(uploaded)
                        st.image(jpeg_bytes, caption=f"Preview for {playlist['name']}", width=220)
                        if st.button(f"Save artwork for {playlist['name']}", key=f"save_artwork_{playlist['id']}"):
                            save_playlist_artwork(playlist["id"], jpeg_bytes, uploaded.name)
                            st.success("Artwork saved locally.")
                            st.rerun()
                    except Exception as exc:
                        st.error(f"Could not process image: {exc}")
                if st.button(f"Push cover to Spotify for {playlist['name']}", key=f"push_artwork_{playlist['id']}", disabled=artwork is None):
                    try:
                        result = push_playlist_artwork_to_spotify(playlist["id"])
                        st.success(f"Cover pushed to Spotify for {result['playlist']}.")
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))


def render_export() -> None:
    st.subheader("System Export")
    st.caption("A JSON snapshot of the current RADIOKING plan. Useful before adding Spotify OAuth or Chartmetric.")
    st.download_button(
        "Download RADIOKING state",
        export_json(),
        file_name="radioking_state.json",
        mime="application/json",
        use_container_width=True,
    )


def query_value(name: str) -> str:
    value = st.query_params.get(name, "")
    if isinstance(value, list):
        return str(value[0]) if value else ""
    return str(value or "")


def app_base_url() -> str:
    configured = os.environ.get("RADIOKING_PUBLIC_BASE_URL", "").strip().rstrip("/")
    return configured or "http://127.0.0.1:8505"


def public_only_mode() -> bool:
    return os.environ.get("RADIOKING_PUBLIC_ONLY", "").casefold() in {"1", "true", "yes"}


def request_header(name: str) -> str:
    context = getattr(st, "context", None)
    headers = getattr(context, "headers", {}) if context else {}
    try:
        return str(headers.get(name, ""))
    except Exception:
        return ""


def artwork_data_uri(playlist_id: int) -> str:
    artwork = get_playlist_artwork(playlist_id)
    if not artwork:
        return ""
    try:
        with open(artwork["local_path"], "rb") as handle:
            encoded = base64.b64encode(handle.read()).decode("ascii")
        return f"data:image/jpeg;base64,{encoded}"
    except Exception:
        return ""


def render_bio_redirect(slug: str) -> None:
    source = query_value("src") or "instagram"
    link = bio_link_for_slug(slug, source=source)
    css()
    if not link:
        st.error("That Hideout City link was not found.")
        st.link_button("Open Hideout City playlists", "?bio=1")
        return
    record_bio_click(
        link["slug"],
        link["target_url"],
        playlist_id=int(link["playlist_id"]),
        referrer=request_header("referer"),
        user_agent=request_header("user-agent"),
        ip_address=request_header("x-forwarded-for"),
        source=source,
    )
    safe_url = html.escape(link["target_url"], quote=True)
    st.markdown(
        f"""
        <meta http-equiv="refresh" content="0; url={safe_url}">
        <script>window.location.replace("{safe_url}");</script>
        <div class="hc-bio">
            <div class="hc-brand">Hideout City</div>
            <p class="hc-copy">Opening {html.escape(link["name"])} on Spotify...</p>
            <a class="hc-link" href="{safe_url}">
                <div class="hc-link-title">Open on Spotify</div>
            </a>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_public_bio() -> None:
    source = query_value("src") or "instagram"
    css()
    links = bio_links(source=source)
    if HIDEOUT_LOGO_PATH.exists():
        left, middle, right = st.columns([1, 2, 1])
        with middle:
            st.image(str(HIDEOUT_LOGO_PATH), use_container_width=True)
    st.markdown(
        """
        <p class="hc-copy">
            Your home for all things indie and alternative.
        </p>
        """,
        unsafe_allow_html=True,
    )
    for link in links:
        href = f"?go={urllib.parse.quote(link['slug'])}&src={urllib.parse.quote(source)}"
        st.link_button(link["name"], href, use_container_width=True)
        st.markdown(f'<p class="hc-desc">{html.escape(link["description"])}</p>', unsafe_allow_html=True)
    st.markdown('<div class="hc-foot">Curated by Hideout City</div>', unsafe_allow_html=True)


def render_bio_links_admin() -> None:
    st.subheader("Hideout City Link-In-Bio")
    bio_url = f"{app_base_url()}/?bio=1"
    st.caption("Use this as the Instagram bio URL once RadioKing is deployed to a public address.")
    st.code(bio_url)
    st.link_button("Preview bio page", "?bio=1", use_container_width=True)

    rows = []
    for link in bio_links():
        rows.append(
            {
                "playlist": link["name"],
                "tracked_url": f"{app_base_url()}/?go={link['slug']}&src=instagram",
                "spotify_url": link["target_url"],
            }
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    st.subheader("Traffic")
    summary = bio_click_summary(days=30)
    if summary:
        st.dataframe(pd.DataFrame(summary), hide_index=True, use_container_width=True)
    else:
        st.caption("No tracked clicks yet.")


def main() -> None:
    init_db()
    seed_tracks_from_streambase()
    go_slug = query_value("go")
    if go_slug:
        render_bio_redirect(go_slug)
        return
    if query_value("bio") or public_only_mode():
        render_public_bio()
        return
    css()
    handle_spotify_callback()
    render_header()
    st.markdown('<div class="rk-panel">', unsafe_allow_html=True)
    render_connections()
    tab_overview, tab_approval, tab_candidates, tab_artwork, tab_bio, tab_spotify, tab_signal, tab_export = st.tabs(
        ["Playlists", "Weekly Approval", "Cyanite Candidates", "Artwork", "Bio Links", "Spotify Push", "Streambase Signal", "Export"]
    )
    with tab_overview:
        render_playlists()
    with tab_approval:
        render_weekly_approval()
    with tab_candidates:
        render_cyanite_candidates()
    with tab_artwork:
        render_artwork()
    with tab_bio:
        render_bio_links_admin()
    with tab_spotify:
        render_spotify_push()
    with tab_signal:
        render_streambase_signal()
    with tab_export:
        render_export()
    st.markdown("</div>", unsafe_allow_html=True)


if __name__ == "__main__":
    main()

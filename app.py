import os
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st

# Base URL of the FastAPI app (override with env var BASE_API or .streamlit/secrets.toml)
BASE_API = os.environ.get("BASE_API", "https://windzer007.alwaysdata.net").rstrip("/")
TIMEOUT = 20
REFRESH_SECONDS = 30  # how often the background pinger and the pages call the API
PING_PATH = "/"  # endpoint the background pinger requests (the base address)

# Browser-like headers for the ping (HTTP/2 ":pseudo" headers are set by the library)
BROWSER_HEADERS = {
    "cache-control": "max-age=0",
    "sec-ch-ua": '"Chromium";v="158", "Not.A/Brand";v="24", "Google Chrome";v="158"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "upgrade-insecure-requests": "1",
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
    ),
    "accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,"
        "image/avif,image/webp,image/apng,*/*;q=0.8,"
        "application/signed-exchange;v=b3;q=0.7"
    ),
    "sec-fetch-site": "cross-site",
    "sec-fetch-mode": "navigate",
    "sec-fetch-user": "?1",
    "sec-fetch-dest": "document",
    "accept-encoding": "gzip, deflate",  # br/zstd need extra libraries to decode
    "accept-language": "en-US,en;q=0.9",
    "priority": "u=0, i",
}
TIMEZONE = "Asia/Kolkata"  # UTC+5:30, any IANA name works
TIME_FORMAT = "%d %b %Y, %I:%M:%S %p %Z"  # 04 Dec 2026, 10:45:12 AM IST

st.set_page_config(page_title="Keep-Alive Dashboard", page_icon="💤", layout="wide")


# ---------------------------------------------------------------- API helpers
def now_str() -> str:
    return datetime.now(ZoneInfo(TIMEZONE)).strftime(TIME_FORMAT)


@st.cache_resource
def start_pinger():
    """Start ONE background thread per server process (shared by all visitors).

    It keeps pinging every REFRESH_SECONDS even when nobody has the page open,
    as long as this Streamlit server process stays alive.
    """
    stats = {"count": 0, "last_sent": None, "last_status": None, "last_error": None}
    lock = threading.Lock()

    def loop():
        while True:
            try:
                r = requests.get(
                    f"{BASE_API}{PING_PATH}", headers=BROWSER_HEADERS, timeout=TIMEOUT
                )
                status, error = r.status_code, None
            except Exception as e:
                status, error = None, f"{type(e).__name__}: {e}"
            with lock:
                stats["count"] += 1
                stats["last_sent"] = now_str()
                stats["last_status"] = status
                stats["last_error"] = error
            time.sleep(REFRESH_SECONDS)

    threading.Thread(target=loop, daemon=True, name="pinger").start()
    return stats, lock


def show_request_time():
    stats, lock = start_pinger()
    with lock:
        s = dict(stats)
    result = f"✅ {s['last_status']}" if s["last_status"] else f"❌ {s['last_error']}"
    st.caption(
        f"🕒 Last request sent: **{s['last_sent']}** ({result}) · "
        f"Requests sent so far: **{s['count']}** · "
        f"pings every {REFRESH_SECONDS} seconds in the background"
    )


def api_get(path: str):
    """GET -> parsed JSON, or None (and an on-screen error) if the API is unreachable."""
    try:
        r = requests.get(f"{BASE_API}{path}", timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        st.error(f"Could not load `{path}` from {BASE_API}: {e}")
        return None


def error_text(r: requests.Response) -> str:
    try:
        return str(r.json().get("detail", r.text))
    except ValueError:
        return r.text[:200]


def flash(kind: str, message: str):
    """Show a message after st.rerun()."""
    st.session_state["flash"] = (kind, message)


def show_flash():
    if "flash" in st.session_state:
        kind, message = st.session_state.pop("flash")
        getattr(st, kind)(message)


def short(site: str) -> str:
    return site.replace("https://", "").replace("http://", "")


# ---------------------------------------------------------------- pages
@st.fragment(run_every=REFRESH_SECONDS)
def status_counts_view():
    counts = api_get("/count_status")
    live = api_get("/status") or {}
    show_request_time()

    if counts is None:
        return
    if not counts:
        st.info("No websites yet. Add one from the **Add website** page.")
        return

    df = pd.DataFrame(
        [
            {
                "Website": short(site),
                "Status checks": n,
                "Current state": live.get(site, {}).get("state", "not checked yet"),
            }
            for site, n in counts.items()
        ]
    )
    c1, c2 = st.columns(2)
    c1.metric("Websites", len(df))
    c2.metric("Total status checks", int(df["Status checks"].sum()))

    st.dataframe(df, hide_index=True)


def page_status_counts():
    st.header("📊 Status checks")
    st.caption("How many times each website's status has been checked (one check per minute).")
    status_counts_view()


@st.fragment(run_every=REFRESH_SECONDS)
def click_count_view():
    counts = api_get("/click_count")
    show_request_time()

    if counts is None:
        return
    if not counts:
        st.info("No websites yet. Add one from the **Add website** page.")
        return

    df = pd.DataFrame(
        [{"Website": short(site), "Clicks": n} for site, n in counts.items()]
    )
    c1, c2 = st.columns(2)
    c1.metric("Websites", len(df))
    c2.metric("Total clicks", int(df["Clicks"].sum()))

    st.dataframe(df, hide_index=True)


def page_click_count():
    st.header("🖱️ Wake-up clicks")
    st.caption("How many times the wake-up button was clicked for each website.")
    click_count_view()


def page_add_website():
    st.header("➕ Add website")
    show_flash()

    with st.form("add_form", clear_on_submit=True):
        url = st.text_input(
            "Website URL",
            placeholder="https://example.streamlit.app  (trailing / is fine)",
        )
        submitted = st.form_submit_button("Add website")

    if submitted:
        if not url.strip():
            st.warning("Please enter a URL.")
        else:
            try:
                r = requests.post(f"{BASE_API}/websites", json={"url": url}, timeout=TIMEOUT)
                if r.ok:
                    data = r.json()
                    if data["added"]:
                        flash("success", f"Added {data['website']}")
                    else:
                        flash("info", f"{data['website']} is already in the list")
                    st.rerun()
                else:
                    st.error(f"Could not add: {error_text(r)}")
            except requests.RequestException as e:
                st.error(f"API error: {e}")

    st.subheader("Current websites")
    sites = api_get("/websites")
    if sites is not None:
        st.write(f"{len(sites)} website(s)")
        st.dataframe(pd.DataFrame({"Website": sites}), hide_index=True)


def page_delete_website():
    st.header("🗑️ Delete website")
    show_flash()

    sites = api_get("/websites")
    if sites is None:
        return
    if not sites:
        st.info("The list is empty.")
        return

    site = st.selectbox("Choose a website to delete", sites)
    confirm = st.checkbox("Yes, delete this website")
    if st.button("Delete", type="primary", disabled=not confirm):
        try:
            r = requests.delete(f"{BASE_API}/websites", params={"url": site}, timeout=TIMEOUT)
            if r.ok:
                flash("success", f"Deleted {site}")
                st.rerun()
            else:
                st.error(f"Could not delete: {error_text(r)}")
        except requests.RequestException as e:
            st.error(f"API error: {e}")


# ---------------------------------------------------------------- navigation
PAGES = {
    "📊 Status checks": page_status_counts,
    "🖱️ Click count": page_click_count,
    "➕ Add website": page_add_website,
    "🗑️ Delete website": page_delete_website,
}

start_pinger()  # no-op after the first call; the thread keeps running

st.sidebar.title("💤 Keep-Alive")
choice = st.sidebar.radio("Page", list(PAGES), label_visibility="collapsed")
if st.sidebar.button("🔄 Refresh"):
    st.rerun()
st.sidebar.caption(f"API: {BASE_API}")

PAGES[choice]()

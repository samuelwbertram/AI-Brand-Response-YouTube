"""
YouTube Scraper (daily panel) - AI Brand Response project
Version 2.2, 26 Nov 2026. Repository: github.com/samuelwbertram/AI-Brand-Response-YouTube
Data folder: Google Drive  youtube_factcheck/v2/   (never stored in the repository)

Runs daily on GitHub Actions (or by hand in Colab). Each run, in this order:
  0. LOCK      - only one run at a time across all co-authors (v2/run.lock).
  1. DISCOVER  - searches the S&P 100 company names for NEW videos (sliding
                 date window; each company at most once a day). Spare search
                 calls then BACKFILL older monthly windows (2023 to Aug 2026).
  2. PANEL     - re-polls daily-discovered videos at exactly days
                 1, 2, 3, 7, 14, 30, 60 after their first pull, then retires
                 them. Capped at PANEL_BUDGET units per run.
  3. NEW VIDEOS- first pull (comments + all replies, up to 10,000 newest) of
                 newly found videos, newest first. These join the panel.
  4. FILL      - with any units left: one-off pulls of backfill videos, then a
                 ONE-TIME refresh of each v1 video (oldest first). Neither ever
                 joins the panel, and each video is done once only.
  5. REPORT    - prints one line starting SCRAPER_STATUS= and logs v2/runs.csv.

Settings (GitHub repository secrets, or Colab Secrets) - private to each researcher:
  YT_API_KEY  (required) - that researcher's own YouTube Data API key
  RUNNER_NAME (optional) - their name, shown in runs.csv
The v1 CSVs are read only and never modified.
"""

import os
import json
import time
import uuid
import hashlib
import traceback
from datetime import datetime, timedelta, timezone

import requests
import pandas as pd

# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------

# Where the data lives.
#  - Colab:  SCRAPER_DATA_DIR = /content/drive/MyDrive/youtube_factcheck (the Drive mount; default)
#  - GitHub: SCRAPER_DATA_DIR = ./data (a local working copy) and SCRAPER_REMOTE = gdrive:
#            (an rclone remote whose root is the youtube_factcheck folder). The run copies the
#            tracking files in from Drive, works locally, then copies new files back out.
DATA_DIR = os.environ.get("SCRAPER_DATA_DIR", "/content/drive/MyDrive/youtube_factcheck")
REMOTE = os.environ.get("SCRAPER_REMOTE", "").strip()      # e.g. "gdrive:" ; empty = no sync
V2_DIR = os.path.join(DATA_DIR, "v2")

# v1 files: read-only (to skip videos already scraped and to seed windows)
LEGACY_VIDEOS_FILE = os.path.join(DATA_DIR, "youtube_candidate_videos.csv")
LEGACY_DONE_QUERIES_FILE = os.path.join(DATA_DIR, "completed_queries.csv")

# Quota: the default shared pool is 10,000 units/day (resets midnight Pacific).
# On this project each search.list call ALSO draws 100 units from the shared
# pool, on top of its separate 100-calls/day search bucket (verified
# empirically 27 Nov 2026: 95 searches exhausted the whole day's quota before
# comment pulls began). Searches are therefore budgeted in units too.
UNIT_CEILING = 9800          # stop all calls here (200 spare) -- PER KEY
PANEL_BUDGET = 4000          # max units the re-poll panel may use per run -- PER KEY
# Extra keys: the run reads YT_API_KEY plus YT_API_KEY_2 ... YT_API_KEY_5 (any that are set).
# It uses one key until that key's day is spent, then moves to the next, so the day's
# ceiling and the panel budget grow with the number of keys. Searches keep one shared budget.
EXTRA_KEY_NAMES = ["YT_API_KEY_2", "YT_API_KEY_3", "YT_API_KEY_4", "YT_API_KEY_5"]
MAX_RUN_MIN = int(os.environ.get("SCRAPER_MAX_RUN_MIN", "270"))  # stop making calls after this (job limit is 330)
SEARCH_UNIT_COST = 100       # shared-pool units one search.list call costs
SEARCH_UNITS_BUDGET = 3000   # max units per run on discovery (= 30 searches)
SEARCH_CALLS_MAX = 95        # secondary cap: the 100-calls/day search bucket

# Discovery
MAX_VIDEOS_PER_QUERY = 50
DEFAULT_WINDOW_START = "2026-08-01T00:00:00Z"   # if a company has no history
SEARCH_REGION = "US"
SEARCH_LANGUAGE = "en"

# First pull (same as v1)
MAX_COMMENTS_FIRST_PULL = 10000

# Panel re-polls
POLL_DAYS = [1, 2, 3, 7, 14, 30, 60]   # ages (days after first pull); then retire
DUE_TOLERANCE_HOURS = 3                 # a poll counts as due this many hours early
REPOLL_TIME_PAGES = 20                  # newest 2,000 top-level threads per re-poll
RELEVANCE_PAGES = 2                     # top 200 "top comments" (visibility rank)
REPLY_REFETCH_MAX = 30                  # max threads per re-poll whose replies get re-fetched

FLUSH_EVERY_N_VIDEOS = 50   # fewer, larger data files

# Fill phase (uses leftover quota once the panel and new videos are done)
DAILY_SEARCH_MIN_GAP_HOURS = 20       # a company is searched for new videos at most once per ~day
BACKFILL_START = "2023-01-01"         # spare search calls search older monthly windows ...
BACKFILL_END = "2026-08-01"           # ... from here backwards to BACKFILL_START (one pull per video)
LEGACY_REFRESH = True                 # leftover units re-pull v1 videos once each (oldest first)

LOCK_WAIT_MIN = int(os.environ.get("SCRAPER_LOCK_WAIT_MIN", "0"))     # minutes to wait for a lock before giving up
LOCK_VERIFY_SEC = int(os.environ.get("SCRAPER_LOCK_VERIFY_SEC", "10"))  # re-read delay after taking the lock
LOCK_STALE_MIN = 45  # a lock not refreshed for this long belongs to a dead run (live runs refresh every ~5 min)
CHECKPOINT_SEC = int(os.environ.get("SCRAPER_CHECKPOINT_SEC", "600"))  # push progress to Drive this often
BASE_URL = "https://www.googleapis.com/youtube/v3"

SP100_COMPANIES = [
    "3M", "AbbVie", "Abbott", "Accenture", "Adobe", "AIG", "Altria", "AMD",
    "Amazon", "American Express", "Amgen", "Apple", "AT&T", "Bank of America",
    "Berkshire Hathaway", "BlackRock", "BNY Mellon", "Boeing", "Booking.com",
    "Bristol Myers Squibb", "Broadcom", "Capital One", "Caterpillar",
    "Charles Schwab", "Charter Communications", "Chevron", "Cisco",
    "Citigroup", "Coca-Cola", "Colgate-Palmolive", "Comcast",
    "ConocoPhillips", "Costco", "CVS", "Danaher", "John Deere", "Disney",
    "Duke Energy", "Eli Lilly", "Emerson Electric", "ExxonMobil", "FedEx",
    "Ford", "GE Aerospace", "General Dynamics", "General Motors", "Gilead",
    "Goldman Sachs", "Google", "Home Depot", "Honeywell", "IBM", "Intel",
    "Intuit", "Intuitive Surgical", "Johnson & Johnson", "JPMorgan Chase",
    "Kimberly-Clark", "Linde", "Lockheed Martin", "Lowe's", "Mastercard",
    "McDonald's", "Medtronic", "Merck", "Meta", "MetLife", "Microsoft",
    "Mondelez", "Morgan Stanley", "Netflix", "NextEra Energy", "Nike",
    "Nvidia", "Oracle", "Palantir", "PayPal", "PepsiCo", "Pfizer",
    "Philip Morris", "Procter & Gamble", "Qualcomm", "RTX", "Salesforce",
    "SLB", "ServiceNow", "Simon Property Group", "Southern Company",
    "Starbucks", "Target", "Tesla", "Texas Instruments", "Thermo Fisher",
    "T-Mobile", "Union Pacific", "UPS", "UnitedHealth", "US Bancorp",
    "Verizon", "Visa", "Walmart", "Wells Fargo",
]

QUERY_OVERRIDES = {
    "3M": "3M company", "Abbott": "Abbott Laboratories", "AIG": "AIG insurance",
    "Altria": "Altria tobacco company", "AMD": "AMD company",
    "Apple": "Apple company", "Caterpillar": "Caterpillar Inc",
    "Charter Communications": "Charter Spectrum",
    "Danaher": "Danaher Corporation", "Gilead": "Gilead Sciences",
    "Linde": "Linde company", "Meta": "Meta company Facebook",
    "Oracle": "Oracle company", "RTX": "RTX Raytheon",
    "SLB": "SLB Schlumberger", "Southern Company": "Southern Company utility",
    "Target": "Target store", "US Bancorp": "US Bank",
    "Visa": "Visa card company",
}


def query_for(company):
    return QUERY_OVERRIDES.get(company, company)


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s):
    if s is None or (isinstance(s, float) and pd.isna(s)) or s == "":
        return None
    return pd.Timestamp(s).tz_convert("UTC") if pd.Timestamp(s).tzinfo else pd.Timestamp(s).tz_localize("UTC")


# ---------------------------------------------------------------------------
# API client with local quota accounting
# ---------------------------------------------------------------------------

class QuotaExceeded(Exception):
    """YouTube says the shared daily quota is used up."""


class SearchQuotaExceeded(Exception):
    """YouTube says the search bucket is used up."""


class BudgetReached(Exception):
    """Our own per-phase unit ceiling is reached."""


class RunLocked(Exception):
    """Another person's run is in progress on the shared folder."""


class YouTubeClient:
    def __init__(self, api_key, session=None):
        keys = api_key if isinstance(api_key, (list, tuple)) else [api_key]
        self.keys = [k for k in keys if k]
        if not self.keys:
            raise RuntimeError("NO_API_KEY")
        self.key_idx = 0
        self.key_units = [0] * len(self.keys)   # units charged to each key this run
        self.key_switches = 0
        self.session = session or requests.Session()
        self.units = 0
        self.search_calls = 0
        self.search_units = 0
        self.errors = 0
        self.started = time.monotonic()
        self.phase_limit = self.ceiling

    @property
    def n_keys(self):
        return len(self.keys)

    @property
    def ceiling(self):
        """The day's unit ceiling across all keys."""
        return UNIT_CEILING * self.n_keys

    @property
    def api_key(self):
        return self.keys[self.key_idx]

    def _next_key(self, spent_by_youtube=False):
        """Move to the next key with room left. Returns False if none is left."""
        if spent_by_youtube:
            self.key_units[self.key_idx] = UNIT_CEILING
        for j in range(self.key_idx + 1, self.n_keys):
            if self.key_units[j] < UNIT_CEILING:
                self.key_idx = j
                self.key_switches += 1
                print(f"    switching to API key {j + 1} of {self.n_keys}", flush=True)
                return True
        return False

    def get(self, endpoint, params):
        is_search = endpoint == "search"
        cost = SEARCH_UNIT_COST if is_search else 1
        if MAX_RUN_MIN and time.monotonic() - self.started > MAX_RUN_MIN * 60:
            raise BudgetReached("time")
        if is_search:
            if (self.search_calls >= SEARCH_CALLS_MAX
                    or self.search_units + SEARCH_UNIT_COST > SEARCH_UNITS_BUDGET
                    or self.units + SEARCH_UNIT_COST > self.ceiling):
                raise BudgetReached("search")
        elif self.units >= min(self.phase_limit, self.ceiling):
            raise BudgetReached(endpoint)
        # this key's own day is spent -> next key, or stop
        if self.key_units[self.key_idx] + cost > UNIT_CEILING and not self._next_key():
            raise BudgetReached("all_keys")

        try:
            return self._call(endpoint, params, is_search, cost)
        except (QuotaExceeded, SearchQuotaExceeded):
            # YouTube says this key is spent: try the next key once per remaining key
            while self._next_key(spent_by_youtube=True):
                try:
                    return self._call(endpoint, params, is_search, cost)
                except (QuotaExceeded, SearchQuotaExceeded):
                    continue
            raise

    def _call(self, endpoint, params, is_search, cost):
        params = dict(params)
        params["key"] = self.api_key
        response = None
        for attempt in range(4):
            try:
                response = self.session.get(f"{BASE_URL}/{endpoint}", params=params, timeout=30)
            except requests.exceptions.RequestException as e:
                print(f"    network issue ({e.__class__.__name__}), retry {attempt + 1}/4")
                time.sleep(2 ** attempt)
                continue
            if response.status_code in (429, 500, 502, 503, 504):
                if response.status_code == 429 and "uota" in (response.text or ""):
                    break   # quota exhaustion, not a transient blip: retrying only burns quota
                print(f"    HTTP {response.status_code}, retry {attempt + 1}/4")
                time.sleep(2 ** attempt)
                continue
            break

        # every attempted call counts against quota
        if is_search:
            self.search_calls += 1
            self.search_units += SEARCH_UNIT_COST
        self.units += cost
        self.key_units[self.key_idx] += cost

        if response is None:
            self.errors += 1
            return None, "network"
        if response.status_code == 200:
            return response.json(), None

        body = response.text
        if response.status_code in (403, 429) and (
                "quotaExceeded" in body or "dailyLimitExceeded" in body or "Quota exceeded" in body):
            if is_search:
                raise SearchQuotaExceeded()
            raise QuotaExceeded()
        if response.status_code == 403 and "commentsDisabled" in body:
            return None, "comments_disabled"
        if response.status_code == 404:
            return None, "not_found"   # e.g. video deleted / made private
        self.errors += 1
        print("    Error:", response.status_code, body[:300])
        return None, f"http_{response.status_code}"


# ---------------------------------------------------------------------------
# Row builders
# ---------------------------------------------------------------------------

def comment_row(item, video_id, parent_id, is_reply, ctx):
    s = item["snippet"]
    return {
        "snapshot_id": ctx["snapshot_id"],
        "poll_label": ctx["poll_label"],
        "pull_mode": ctx["pull_mode"],
        "run_id": ctx["run_id"],
        "scraped_at": ctx["scraped_at"],
        "video_id": video_id,
        "comment_id": item["id"],
        "parent_comment_id": parent_id,
        "is_reply": is_reply,
        "author_channel_id": (s.get("authorChannelId") or {}).get("value"),
        "author_display_name": s.get("authorDisplayName"),
        "like_count": s.get("likeCount"),
        "total_reply_count": None,
        "can_reply": None,
        "is_public": None,
        "rank": None,
        "comment_published_at": s.get("publishedAt"),
        "comment_updated_at": s.get("updatedAt"),
    }


def text_row(item, video_id, ctx):
    s = item["snippet"]
    return {
        "comment_id": item["id"],
        "video_id": video_id,
        "comment_updated_at": s.get("updatedAt"),
        "comment_text": s.get("textDisplay"),
        "text_original": s.get("textOriginal"),   # only returned to the author; usually empty
        "first_seen_at": ctx["scraped_at"],
    }


# ---------------------------------------------------------------------------
# Collectors
# ---------------------------------------------------------------------------

def fetch_replies(yt, parent_id, video_id, ctx, out):
    token = None
    while True:
        params = {"part": "snippet", "parentId": parent_id, "maxResults": 100, "textFormat": "plainText"}
        if token:
            params["pageToken"] = token
        data, err = yt.get("comments", params)
        if data is None:
            return False
        for item in data.get("items", []):
            out["obs"].append(comment_row(item, video_id, parent_id, True, ctx))
            out["text"].append(text_row(item, video_id, ctx))
        token = data.get("nextPageToken")
        if not token:
            return True


def pull_threads(yt, video_id, ctx, out, order, max_pages, max_comments=None,
                 reply_policy="all", known_reply_counts=None, reply_refetch_max=None):
    """Pull commentThreads pages. Returns dict with complete/partial info.

    reply_policy:
      'all'     - fetch every reply (first pull, as in v1)
      'changed' - only re-fetch replies where totalReplyCount changed (re-poll)
      'none'    - inline replies only (relevance pass)
    """
    token, pages, rank, n_comments, refetched = None, 0, 0, 0, 0
    complete, reason = False, None
    while True:
        params = {"part": "snippet,replies", "videoId": video_id, "maxResults": 100,
                  "textFormat": "plainText", "order": order}
        if token:
            params["pageToken"] = token
        try:
            data, err = yt.get("commentThreads", params)
        except BudgetReached:
            reason = "budget"
            break
        if data is None:
            reason = err
            if err in ("comments_disabled", "not_found"):
                complete = True
            break
        for item in data.get("items", []):
            rank += 1
            top = item["snippet"]["topLevelComment"]
            row = comment_row(top, video_id, None, False, ctx)
            reply_count = item["snippet"].get("totalReplyCount", 0)
            row["total_reply_count"] = reply_count
            row["can_reply"] = item["snippet"].get("canReply")
            row["is_public"] = item["snippet"].get("isPublic")
            row["rank"] = rank
            out["obs"].append(row)
            out["text"].append(text_row(top, video_id, ctx))
            out["state"][top["id"]] = reply_count
            n_comments += 1

            inline = item.get("replies", {}).get("comments", [])
            need_more = reply_count > len(inline)
            if reply_policy == "changed":
                prev = (known_reply_counts or {}).get(top["id"])
                need_more = need_more and (prev is None or prev != reply_count)
            if need_more and reply_policy != "none" and \
                    (reply_refetch_max is None or refetched < reply_refetch_max):
                refetched += 1
                try:
                    ok = fetch_replies(yt, top["id"], video_id, ctx, out)
                except BudgetReached:
                    reason = "budget"
                    ok = False
                n_comments += reply_count
                if not ok:
                    # fall back to inline replies so nothing is lost
                    for r in inline:
                        out["obs"].append(comment_row(r, video_id, top["id"], True, ctx))
                        out["text"].append(text_row(r, video_id, ctx))
                    if reason == "budget":
                        break
            else:
                for r in inline:
                    out["obs"].append(comment_row(r, video_id, top["id"], True, ctx))
                    out["text"].append(text_row(r, video_id, ctx))
                n_comments += len(inline)
        if reason == "budget":
            break
        pages += 1
        token = data.get("nextPageToken")
        if not token:
            complete = True
            break
        if max_pages is not None and pages >= max_pages:
            reason = "page_cap"
            break
        if max_comments is not None and n_comments >= max_comments:
            reason = "comment_cap"
            break
        time.sleep(0.05)
    return {"complete": complete, "reason": reason, "pages": pages, "n_comments": n_comments}


def search_company(yt, company, window_start, window_end, run_id, kind="daily"):
    q = query_for(company)
    data, err = yt.get("search", {
        "part": "snippet", "q": q, "type": "video", "maxResults": MAX_VIDEOS_PER_QUERY,
        "order": "relevance", "publishedAfter": window_start, "publishedBefore": window_end,
        "regionCode": SEARCH_REGION, "relevanceLanguage": SEARCH_LANGUAGE,
    })
    results = []
    if data:
        rank = 0
        for item in data.get("items", []):
            vid = item.get("id", {}).get("videoId")
            if not vid:
                continue
            rank += 1
            sn = item["snippet"]
            results.append({
                "company": company, "search_query": q, "video_id": vid,
                "video_url": f"https://www.youtube.com/watch?v={vid}",
                "title": sn.get("title"), "description": sn.get("description"),
                "channel_title": sn.get("channelTitle"), "channel_id": sn.get("channelId"),
                "published_at": sn.get("publishedAt"), "search_rank": rank,
                "search_window_start": window_start, "search_window_end": window_end,
                "discovered_at": iso(utcnow()), "discovery_run_id": run_id, "discovery_kind": kind,
            })
    log = {"kind": kind, "company": company, "query": q, "window_start": window_start, "window_end": window_end,
           "searched_at": iso(utcnow()), "n_results": len(results), "error": err,
           "total_results_estimate": (data or {}).get("pageInfo", {}).get("totalResults"),
           "run_id": run_id}
    return results, log


def video_details(yt, video_ids):
    rows = []
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        data, _ = yt.get("videos", {"part": "snippet,statistics,contentDetails,topicDetails,status",
                                    "id": ",".join(batch), "maxResults": 50})
        if not data:
            continue
        for it in data.get("items", []):
            sn, st = it.get("snippet", {}), it.get("statistics", {})
            status, td = it.get("status", {}), it.get("topicDetails", {})
            rows.append({
                "video_id": it.get("id"),
                "category_id": sn.get("categoryId"),
                "tags": json.dumps(sn.get("tags", [])),
                "default_language": sn.get("defaultLanguage"),
                "default_audio_language": sn.get("defaultAudioLanguage"),
                "duration": it.get("contentDetails", {}).get("duration"),
                "topic_categories": json.dumps(td.get("topicCategories", [])),
                "made_for_kids": status.get("madeForKids"),
                "contains_synthetic_media": status.get("containsSyntheticMedia"),
                "view_count": st.get("viewCount"), "like_count": st.get("likeCount"),
                "comment_count": st.get("commentCount"),
                "scraped_at": iso(utcnow()),
            })
    return rows


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

class Store:
    def __init__(self, run_id):
        self.run_id = run_id
        self.part = 0
        self.new_files = []      # data parts written by THIS run (relative to V2_DIR)
        for sub in ["comment_obs", "comment_text", "videos", "video_obs"]:
            os.makedirs(os.path.join(V2_DIR, sub), exist_ok=True)

    def path(self, name):
        return os.path.join(V2_DIR, name)

    def write_part(self, sub, rows):
        if not rows:
            return
        df = pd.DataFrame(rows)
        for c in df.columns:
            if df[c].dtype == object:
                df[c] = df[c].astype("string")
        self.part += 1
        month = utcnow().strftime("%Y-%m")       # monthly subfolders keep Drive listings small
        rel = os.path.join(sub, month, f"{self.run_id}_{self.part:04d}.parquet")
        os.makedirs(os.path.dirname(os.path.join(V2_DIR, rel)), exist_ok=True)
        df.to_parquet(os.path.join(V2_DIR, rel), index=False)
        self.new_files.append(rel)

    def append_csv(self, name, rows):
        if not rows:
            return
        p = self.path(name)
        pd.DataFrame(rows).to_csv(p, mode="a", index=False, header=not os.path.exists(p))

    def read_csv(self, name):
        p = self.path(name)
        return pd.read_csv(p) if os.path.exists(p) else pd.DataFrame()

    def load_tasks(self):
        p = self.path("tasks.parquet")
        if os.path.exists(p):
            return pd.read_parquet(p)
        return pd.DataFrame(columns=["video_id", "company", "published_at", "discovered_at",
                                     "source", "status", "first_pull_at", "next_poll_idx", "last_polled_at",
                                     "attempts"])

    def save_tasks(self, df):
        tmp = self.path("tasks.tmp.parquet")
        df.to_parquet(tmp, index=False)
        os.replace(tmp, self.path("tasks.parquet"))

    def load_state(self):
        p = self.path("thread_state.parquet")
        if os.path.exists(p):
            df = pd.read_parquet(p)
            state = {}
            for r in df.itertuples():
                state.setdefault(r.video_id, {})[r.comment_id] = r.total_reply_count
            return state
        return {}

    def save_state(self, state):
        rows = [{"video_id": v, "comment_id": c, "total_reply_count": n}
                for v, d in state.items() for c, n in d.items()]
        df = pd.DataFrame(rows, columns=["video_id", "comment_id", "total_reply_count"])
        tmp = self.path("thread_state.tmp.parquet")
        df.to_parquet(tmp, index=False)
        os.replace(tmp, self.path("thread_state.parquet"))

    def load_text_seen(self):
        """comment_id -> updated_at for panel videos, so text is stored once (and again only if edited)."""
        p = self.path("text_state.parquet")
        seen = {}
        if os.path.exists(p):
            for r in pd.read_parquet(p).itertuples():
                u = r.comment_updated_at
                seen.setdefault(r.video_id, {})[r.comment_id] = "" if pd.isna(u) else str(u)
        return seen

    def save_text_seen(self, seen):
        rows = [{"video_id": v, "comment_id": c, "comment_updated_at": u}
                for v, d in seen.items() for c, u in d.items()]
        df = pd.DataFrame(rows, columns=["video_id", "comment_id", "comment_updated_at"]).astype("string")
        tmp = self.path("text_state.tmp.parquet")
        df.to_parquet(tmp, index=False)
        os.replace(tmp, self.path("text_state.parquet"))

    def known_video_ids(self):
        ids = set()
        if os.path.exists(LEGACY_VIDEOS_FILE):
            ids |= set(pd.read_csv(LEGACY_VIDEOS_FILE, usecols=["video_id"])["video_id"].astype(str))
        tasks = self.load_tasks()
        ids |= set(tasks["video_id"].astype(str))
        return ids


def legacy_last_search():
    """Last v1 search time per company, used to seed sliding windows."""
    if not os.path.exists(LEGACY_DONE_QUERIES_FILE):
        return {}
    df = pd.read_csv(LEGACY_DONE_QUERIES_FILE)
    df["completed_at"] = pd.to_datetime(df["completed_at"], errors="coerce", utc=True)
    return df.groupby("query")["completed_at"].max().to_dict()




# ---------------------------------------------------------------------------
# Remote sync (GitHub Actions <-> Google Drive via rclone). No-ops when REMOTE is empty.
# ---------------------------------------------------------------------------

import subprocess

STATE_FILES = ["tasks.parquet", "thread_state.parquet", "text_state.parquet", "search_log.csv",
               "legacy_refresh.csv", "runs.csv"]
LEGACY_FILES = ["youtube_candidate_videos.csv", "completed_queries.csv"]


def _remote_path(*parts):
    base = REMOTE if REMOTE.endswith((":", "/")) else REMOTE + "/"
    return base + "/".join(parts)


def _rclone(*args, input_text=None, check=True):
    cmd = ["rclone", *args]
    r = subprocess.run(cmd, input=input_text, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"RCLONE_FAILED: {' '.join(args[:2])}: {r.stderr.strip()[:200]}")
    return r


def lock_read():
    """Return the current lock dict, or None if there is no lock."""
    if REMOTE:
        r = _rclone("cat", _remote_path("v2", "run.lock"), check=False)
        if r.returncode != 0 or not r.stdout.strip():
            return None
        try:
            return json.loads(r.stdout)
        except Exception:
            return {}
    p = os.path.join(V2_DIR, "run.lock")
    if not os.path.exists(p):
        return None
    try:
        with open(p) as f:
            return json.load(f)
    except Exception:
        return {}


def lock_write(lock):
    text = json.dumps(lock)
    if REMOTE:
        _rclone("rcat", _remote_path("v2", "run.lock"), input_text=text)
    else:
        with open(os.path.join(V2_DIR, "run.lock"), "w") as f:
            f.write(text)


def lock_remove():
    if REMOTE:
        _rclone("deletefile", _remote_path("v2", "run.lock"), check=False)
    else:
        p = os.path.join(V2_DIR, "run.lock")
        if os.path.exists(p):
            os.remove(p)


def pull_state():
    """Copy the tracking files and the v1 video list from Drive into the local working copy."""
    if not REMOTE:
        return
    os.makedirs(V2_DIR, exist_ok=True)
    inc = []
    for f in STATE_FILES:
        inc += ["--include", f]
    _rclone("copy", _remote_path("v2"), V2_DIR, "--max-depth", "1", *inc)
    inc = []
    for f in LEGACY_FILES:
        inc += ["--include", f]
    _rclone("copy", REMOTE, DATA_DIR, "--max-depth", "1", *inc)


DATA_DIRS = ["comment_obs", "comment_text", "videos", "video_obs"]
_last_checkpoint = [0.0]
_last_lock_beat = [0.0]
_lock_payload = [None]


def push_results(store, final):
    """Copy this run's output back to Drive. Never deletes anything on Drive.

    Data parts go first and the tracking files last, so the tracking files never
    claim work whose data has not reached Drive. If a push is cut off partway,
    the next run simply redoes the unclaimed work; duplicate snapshot rows from
    such overlaps are removed in analysis (see DATA.md). Only files THIS run
    wrote are pushed (rclone --files-from), so push time stays flat as the
    dataset grows. Tracking files upload once, at the end (final=True) - a
    killed run redoes at most its own unclaimed work."""
    if not REMOTE:
        return
    if store.new_files:
        lst = os.path.join(V2_DIR, "_push_list.txt")
        with open(lst, "w") as f:
            f.write("\n".join(store.new_files) + "\n")
        _rclone("copy", V2_DIR, _remote_path("v2"), "--files-from", lst)
    if final:
        _rclone("copy", V2_DIR, _remote_path("v2"), "--max-depth", "1",
                "--exclude", "run.lock", "--exclude", "*.tmp.parquet",
                "--exclude", "_push_list.txt")


def maybe_checkpoint(store):
    """Push progress to Drive every CHECKPOINT_SEC seconds, so a killed run
    loses at most that much work. rclone only transfers new or changed files."""
    if not REMOTE:
        return
    now = time.monotonic()
    if now - _last_checkpoint[0] >= CHECKPOINT_SEC:
        _last_checkpoint[0] = now
        try:
            push_results(store, final=False)
            print(f"  ...checkpoint saved to Drive", flush=True)
        except Exception as e:
            print(f"  checkpoint failed (will retry next interval): {str(e)[:120]}", flush=True)


def append_public_log(summary):
    """One counts-only line per run for the repo's logs/ (no data, no keys).
    Each runner gets their own file, so co-author forks never conflict on sync."""
    path = os.environ.get("RUN_LOG_PATH")
    if not path:
        return
    base, ext = os.path.splitext(path)
    safe = "".join(c for c in str(summary.get("runner", "unnamed")) if c.isalnum() or c in "-_") or "unnamed"
    path = f"{base}_{safe}{ext}"
    has_header = os.path.exists(path) and "| Date (UTC) |" in open(path).read()
    with open(path, "a") as f:
        if not has_header:
            f.write("\n")
            f.write("| Date (UTC) | Runner | Status | Units used | New videos | First pulls | Re-polls | Retired | Backfill pulls | v1 refreshed | Queue |\n")
            f.write("|---|---|---|---|---|---|---|---|---|---|---|\n")
        f.write(f"| {summary['started_at'][:16].replace('T', ' ')} | {summary['runner']} | {summary['status']} | "
                f"{summary['units_used']} | {summary['new_videos']} | {summary['first_pulls']} | "
                f"{summary['polls']} | {summary['retired']} | {summary['backfill_pulls']} | "
                f"{summary['legacy_refreshed']} | {summary['queued_new']} |\n")

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def ensure_drive():
    if not DATA_DIR.startswith("/content/drive"):
        return  # local/testing
    if os.path.isdir("/content/drive/MyDrive"):
        return
    from google.colab import drive
    print("Drive not auto-mounted; calling drive.mount (may show a consent prompt)...")
    drive.mount("/content/drive")
    if not os.path.isdir("/content/drive/MyDrive"):
        raise RuntimeError("DRIVE_NOT_MOUNTED")


def all_keys():
    """YT_API_KEY first, then any extra keys that are set (blank ones are skipped)."""
    keys = [get_secret("YT_API_KEY")] + [get_secret(n) for n in EXTRA_KEY_NAMES]
    out = []
    for k in keys:
        k = (k or "").strip()
        if k and k not in out:
            out.append(k)
    return out


def get_secret(name, default=None):
    val = os.environ.get(name)
    if val:
        return val
    try:
        from google.colab import userdata
        return userdata.get(name)
    except Exception:
        return default


def legacy_videos():
    """v1 videos for the one-time refresh, oldest first."""
    if not os.path.exists(LEGACY_VIDEOS_FILE):
        return pd.DataFrame(columns=["video_id", "company", "published_at"])
    cols = pd.read_csv(LEGACY_VIDEOS_FILE, nrows=0).columns
    use = [c for c in ["video_id", "company", "published_at"] if c in cols]
    df = pd.read_csv(LEGACY_VIDEOS_FILE, usecols=use).drop_duplicates("video_id")
    if "published_at" in df:
        df = df.sort_values("published_at", na_position="last")
    return df


def backfill_windows():
    """Monthly windows, newest month first."""
    months = pd.date_range(BACKFILL_START, BACKFILL_END, freq="MS", tz="UTC")
    wins = [(iso(a.to_pydatetime()), iso(b.to_pydatetime())) for a, b in zip(months[:-1], months[1:])]
    return wins[::-1]


_last_beat = [0.0]


def beat(yt, counts):
    """Progress line at most every 2 minutes, so a live log always shows movement."""
    now = time.monotonic()
    if now - _last_beat[0] >= 120:
        _last_beat[0] = now
        print(f"  ...working: units={yt.units} searches={counts['searches_daily'] + counts['searches_backfill']} "
              f"first_pulls={counts['first_pulls']} polls={counts['polls']} "
              f"backfill={counts['backfill_pulls']} legacy={counts['legacy_refreshed']}", flush=True)


def new_text_only(rows, seen):
    """Keep a comment's text only if it is new or its updated_at changed (seen is updated)."""
    kept = []
    for r in rows:
        u = r.get("comment_updated_at") or ""
        if seen.get(r["comment_id"]) == u:
            continue
        seen[r["comment_id"]] = u
        kept.append(r)
    return kept


def one_pull(yt, vid, label, mode, run_id):
    """Full pull (up to MAX_COMMENTS_FIRST_PULL newest + all replies)."""
    ctx = {"run_id": run_id, "scraped_at": iso(utcnow()), "poll_label": label,
           "snapshot_id": f"{vid}:{label}", "pull_mode": mode}
    vid_out = {"obs": [], "text": [], "state": {}}
    r = pull_threads(yt, vid, ctx, vid_out, order="time", max_pages=None,
                     max_comments=MAX_COMMENTS_FIRST_PULL, reply_policy="all")
    for row in vid_out["obs"]:
        row["pull_complete"] = r["complete"]
        row["pull_stop_reason"] = r["reason"]
    return r, vid_out, ctx


def run(yt=None):
    started = utcnow()
    run_id = started.strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:4]
    runner = (os.environ.get("SCRAPER_RUNNER_NAME")           # GitHub (RUNNER_NAME is taken by the runner itself)
              or get_secret("RUNNER_NAME", "unnamed") or "unnamed")   # Colab
    status, note = "OK", ""
    counts = {"searches_daily": 0, "searches_backfill": 0, "new_videos": 0, "backfill_videos": 0,
              "first_pulls": 0, "polls": 0, "retired": 0, "backfill_pulls": 0,
              "legacy_refreshed": 0, "queued_new": 0, "queued_backfill": 0, "obs_rows": 0}
    store = None
    have_lock = False
    panel_units = 0
    tasks = state = text_seen = None
    out = {"obs": [], "text": [], "state": {}}
    ran_out_of_units = False

    def flush(final=False):
        nonlocal out
        counts["obs_rows"] += len(out["obs"])
        store.write_part("comment_obs", out["obs"])
        store.write_part("comment_text", out["text"])
        out = {"obs": [], "text": [], "state": {}}
        store.save_tasks(tasks)
        store.save_state(state)
        if text_seen is not None:
            store.save_text_seen(text_seen)
        if _lock_payload[0] and time.monotonic() - _last_lock_beat[0] >= 300:
            _last_lock_beat[0] = time.monotonic()
            try:
                _lock_payload[0]["started_at"] = iso(utcnow())   # refreshed = still alive
                lock_write(_lock_payload[0])
            except Exception as e:
                print("lock refresh failed:", str(e)[:120], flush=True)
        maybe_checkpoint(store)

    try:
        ensure_drive()
        os.makedirs(V2_DIR, exist_ok=True)

        # ---------------- SMOKE TEST (setup check, ~1 quota unit) ----------------
        if os.environ.get("SCRAPER_SMOKE") == "1":
            yt = yt or YouTubeClient(all_keys())
            data, err = yt.get("videos", {"part": "id", "id": "jNQXAC9IVRw", "maxResults": 1})
            if data is None:
                raise RuntimeError(f"SMOKE_KEY_FAILED: {err}")
            if REMOTE:
                _rclone("lsf", REMOTE, "--max-depth", "1")
            print("key=valid drive=reachable", flush=True)
            status = "SMOKE_OK"
            raise RunLocked()   # clean early exit; the finally block prints and returns the summary

        # ---------------- 0. LOCK ----------------
        # Wait up to LOCK_WAIT_MIN for a busy lock instead of forfeiting the day's
        # quota; then take it, wait LOCK_VERIFY_SEC, and re-read to make sure no
        # other run grabbed it in the same instant.
        deadline = time.monotonic() + LOCK_WAIT_MIN * 60
        waited = False
        while True:
            lock = lock_read()
            age_min = 999.0
            if lock is not None:
                try:
                    age_min = (utcnow() - parse_ts(lock["started_at"])).total_seconds() / 60
                except Exception:
                    pass
            if lock is None or age_min >= LOCK_STALE_MIN:
                if lock is not None:
                    note += f"stale lock from {lock.get('runner')} cleared;"
                _lock_payload[0] = {"run_id": run_id, "runner": runner, "started_at": iso(started)}
                lock_write(_lock_payload[0])
                time.sleep(LOCK_VERIFY_SEC)
                check = lock_read()
                if check is not None and check.get("run_id") == run_id:
                    break                      # it is ours
                note += "lost lock race;"       # someone else wrote after us - let them have it
            if time.monotonic() >= deadline:
                status = "LOCKED"
                holder = (lock or {}).get("runner", "unknown")
                note += f"lock held by {holder}" + (" (waited)" if waited else "") + ";"
                raise RunLocked()
            waited = True
            print(f"  lock held by {(lock or {}).get('runner')}; waiting 5 min...", flush=True)
            time.sleep(300)
        have_lock = True
        _last_lock_beat[0] = time.monotonic()
        pull_state()

        keys = all_keys()
        if yt is None and not keys:
            raise RuntimeError("NO_API_KEY: add YT_API_KEY (Colab Secrets, or GitHub repository secret)")
        yt = yt or YouTubeClient(keys)
        note += f"keys={yt.n_keys};"
        store = Store(run_id)
        tasks = store.load_tasks()
        if "source" not in tasks.columns:
            tasks["source"] = "daily"
        state = store.load_state()
        text_seen = store.load_text_seen()
        known = store.known_video_ids()

        # ---------------- 1. DISCOVER ----------------
        slog = store.read_csv("search_log.csv")
        if not slog.empty and "kind" not in slog.columns:
            slog["kind"] = "daily"
        ok = slog[slog["error"].isna()] if not slog.empty else slog
        daily_log = ok[ok["kind"] == "daily"] if not ok.empty else ok
        last_end = daily_log.groupby("company")["window_end"].max().to_dict() if not daily_log.empty else {}
        done_backfill = set()
        if not ok.empty:
            bf = ok[ok["kind"] == "backfill"]
            done_backfill = set(zip(bf["company"], bf["window_start"]))
        legacy = legacy_last_search()
        now = utcnow()
        now_iso = iso(now)
        gap_iso = iso(now - timedelta(hours=DAILY_SEARCH_MIN_GAP_HOURS))

        def window_start_for(c):
            if c in last_end:
                return last_end[c]
            if c in legacy and pd.notna(legacy[c]):
                return iso(legacy[c].to_pydatetime())
            return DEFAULT_WINDOW_START

        found, search_logs = [], []
        try:
            # 1a. daily: each company at most once per ~day, longest-waiting first
            for company in sorted(SP100_COMPANIES, key=window_start_for):
                ws = window_start_for(company)
                if ws > gap_iso:
                    continue
                results, log = search_company(yt, company, ws, now_iso, run_id, kind="daily")
                counts["searches_daily"] += 1
                search_logs.append(log)
                for v in results:
                    if v["video_id"] not in known:
                        known.add(v["video_id"]); found.append(v)
            # 1b. backfill: spare search calls -> older monthly windows, newest month first
            for ws, we in backfill_windows():
                for company in SP100_COMPANIES:
                    if (company, ws) in done_backfill:
                        continue
                    results, log = search_company(yt, company, ws, we, run_id, kind="backfill")
                    counts["searches_backfill"] += 1
                    search_logs.append(log)
                    for v in results:
                        if v["video_id"] not in known:
                            known.add(v["video_id"]); found.append(v)
        except (BudgetReached, SearchQuotaExceeded) as e:
            note += f"search_stop:{e.__class__.__name__};"
        store.append_csv("search_log.csv", search_logs)

        if found:
            try:
                details = pd.DataFrame(video_details(yt, [v["video_id"] for v in found]))
            except BudgetReached:
                details = pd.DataFrame()
            vdf = pd.DataFrame(found)
            if not details.empty:
                vdf = vdf.merge(details.drop(columns=["scraped_at"]), on="video_id", how="left")
            store.write_part("videos", vdf.to_dict("records"))
            new_tasks = pd.DataFrame([{
                "video_id": v["video_id"], "company": v["company"], "published_at": v["published_at"],
                "discovered_at": v["discovered_at"], "source": v["discovery_kind"], "status": "new",
                "first_pull_at": None, "next_poll_idx": 0, "last_polled_at": None, "attempts": 0}
                for v in found])
            tasks = pd.concat([tasks, new_tasks], ignore_index=True)
            store.save_tasks(tasks)
            counts["new_videos"] = int((new_tasks["source"] == "daily").sum())
            counts["backfill_videos"] = int((new_tasks["source"] == "backfill").sum())

        # ---------------- 2. PANEL ----------------
        now = utcnow()
        due_rows = []
        for idx, t in tasks[tasks["status"] == "panel"].iterrows():
            first = parse_ts(t["first_pull_at"])
            k = int(t["next_poll_idx"])
            if first is None or k >= len(POLL_DAYS):
                continue
            due_at = first + timedelta(days=POLL_DAYS[k]) - timedelta(hours=DUE_TOLERANCE_HOURS)
            if now >= due_at:
                due_rows.append((due_at, idx))
        due_rows.sort()  # most overdue first

        panel_start_units = yt.units
        yt.phase_limit = yt.units + PANEL_BUDGET * yt.n_keys
        vobs = []
        if due_rows:
            try:
                for r in video_details(yt, [tasks.at[i, "video_id"] for _, i in due_rows]):
                    r["run_id"] = run_id
                    vobs.append(r)
            except BudgetReached:
                pass
        n_done = 0
        for _, idx in due_rows:
            vid = tasks.at[idx, "video_id"]
            k = int(tasks.at[idx, "next_poll_idx"])
            label = f"d{POLL_DAYS[k]}"
            base_ctx = {"run_id": run_id, "scraped_at": iso(utcnow()), "poll_label": label,
                        "snapshot_id": f"{vid}:{label}"}
            vid_out = {"obs": [], "text": [], "state": {}}
            r1 = pull_threads(yt, vid, dict(base_ctx, pull_mode="repoll_time"), vid_out,
                              order="time", max_pages=REPOLL_TIME_PAGES, reply_policy="changed",
                              known_reply_counts=state.get(vid, {}), reply_refetch_max=REPLY_REFETCH_MAX)
            r2 = {"reason": None}
            if r1["reason"] != "budget":
                r2 = pull_threads(yt, vid, dict(base_ctx, pull_mode="relevance"), vid_out,
                                  order="relevance", max_pages=RELEVANCE_PAGES, reply_policy="none")
            if r1["reason"] == "budget" or r2["reason"] == "budget":
                note += "panel_budget_reached;"
                break  # this poll is not counted; it is retried next run
            for row in vid_out["obs"]:
                row["pull_complete"] = r1["complete"]
                row["pull_stop_reason"] = r1["reason"]
            out["obs"] += vid_out["obs"]
            out["text"] += new_text_only(vid_out["text"], text_seen.setdefault(vid, {}))
            state.setdefault(vid, {}).update(vid_out["state"])
            tasks.at[idx, "next_poll_idx"] = k + 1
            tasks.at[idx, "last_polled_at"] = iso(utcnow())
            if k + 1 >= len(POLL_DAYS) or r1["reason"] == "not_found":
                tasks.at[idx, "status"] = "retired"
                counts["retired"] += 1
                state.pop(vid, None)
                text_seen.pop(vid, None)
            counts["polls"] += 1
            n_done += 1
            beat(yt, counts)
            if n_done % FLUSH_EVERY_N_VIDEOS == 0:
                flush()
        store.write_part("video_obs", vobs)
        flush()
        panel_units = yt.units - panel_start_units

        # ---------------- 3. NEW VIDEOS (daily) -> join panel ----------------
        # ---------------- 4a. FILL: backfill videos (one pull, no panel) ----
        yt.phase_limit = yt.ceiling
        new_q = tasks[(tasks["status"] == "new") & (tasks["source"] == "daily")] \
            .sort_values("discovered_at", ascending=False)
        bf_q = tasks[(tasks["status"] == "new") & (tasks["source"] == "backfill")] \
            .sort_values("discovered_at")
        n_done = 0
        for queue, label, mode in [(new_q, "d0", "first_pull"), (bf_q, "single", "backfill_pull")]:
            for idx, t in queue.iterrows():
                vid = t["video_id"]
                r, vid_out, ctx = one_pull(yt, vid, label, mode, run_id)
                if r["reason"] == "budget":
                    ran_out_of_units = True
                    tasks.at[idx, "attempts"] = int(t["attempts"]) + 1
                    break  # partial pull discarded; redone next run under the same snapshot_id
                out["obs"] += vid_out["obs"]
                seen_v = {}
                out["text"] += new_text_only(vid_out["text"], seen_v)
                tasks.at[idx, "first_pull_at"] = ctx["scraped_at"]
                tasks.at[idx, "last_polled_at"] = ctx["scraped_at"]
                if r["reason"] in ("comments_disabled", "not_found"):
                    tasks.at[idx, "status"] = "no_comments"
                elif mode == "first_pull":
                    tasks.at[idx, "status"] = "panel"
                    state[vid] = dict(vid_out["state"])
                    text_seen[vid] = seen_v
                else:
                    tasks.at[idx, "status"] = "single_done"
                counts["first_pulls" if mode == "first_pull" else "backfill_pulls"] += 1
                n_done += 1
                beat(yt, counts)
                if not os.environ.get("QUIET"):
                    print(f"  {mode} {n_done}: {vid} -> {r['n_comments']} comments ({r['reason'] or 'complete'})")
                if n_done % FLUSH_EVERY_N_VIDEOS == 0:
                    flush()
            if ran_out_of_units:
                break
        flush()

        # ---------------- 4b. FILL: one-time refresh of v1 videos ----------------
        if LEGACY_REFRESH and not ran_out_of_units:
            done_legacy = set()
            lr = store.read_csv("legacy_refresh.csv")
            if not lr.empty:
                done_legacy = set(lr["video_id"].astype(str))
            legacy_rows = []
            for t in legacy_videos().itertuples():
                vid = str(t.video_id)
                if vid in done_legacy:
                    continue
                r, vid_out, ctx = one_pull(yt, vid, "legacy_refresh", "legacy_refresh", run_id)
                if r["reason"] == "budget":
                    ran_out_of_units = True
                    break
                out["obs"] += vid_out["obs"]
                out["text"] += new_text_only(vid_out["text"], {})
                legacy_rows.append({"video_id": vid, "company": getattr(t, "company", None),
                                    "refreshed_at": ctx["scraped_at"], "complete": r["complete"],
                                    "stop_reason": r["reason"], "n_comments": r["n_comments"],
                                    "run_id": run_id, "runner": runner})
                counts["legacy_refreshed"] += 1
                beat(yt, counts)
                if len(legacy_rows) % FLUSH_EVERY_N_VIDEOS == 0:
                    flush(); store.append_csv("legacy_refresh.csv", legacy_rows); legacy_rows = []
            flush()
            store.append_csv("legacy_refresh.csv", legacy_rows)

        # Alert if a co-author's runner went quiet (seen in last 7 days, absent 36h)
        try:
            runs_hist = store.read_csv("runs.csv")
            if not runs_hist.empty and {"runner", "started_at", "status"} <= set(runs_hist.columns):
                runs_hist["ts"] = pd.to_datetime(runs_hist["started_at"], errors="coerce", utc=True)
                active = runs_hist[(runs_hist["ts"] > utcnow() - timedelta(days=7)) & (runs_hist["status"] != "LOCKED")]
                recent = set(active[active["ts"] > utcnow() - timedelta(hours=36)]["runner"])
                for missing in sorted(set(active["runner"]) - recent - {runner}):
                    note += f"MISSING_RUNNER={missing};"
                    print(f"  WARNING: no successful run from {missing} in 36h", flush=True)
        except Exception:
            pass

        counts["queued_new"] = int(((tasks["status"] == "new") & (tasks["source"] == "daily")).sum())
        counts["queued_backfill"] = int(((tasks["status"] == "new") & (tasks["source"] == "backfill")).sum())
        status = "OK_QUOTA_USED" if ran_out_of_units else "OK_ALL_WORK_DONE"

    except RunLocked:
        pass
    except QuotaExceeded:
        status = "QUOTA_STOP"
        note += "youtube_says_quota_used_up;"
        try:
            if store is not None and tasks is not None:
                flush()
        except Exception:
            pass
    except (KeyboardInterrupt, SystemExit):
        status = "CANCELLED"
        note += "run_cancelled;"
        try:
            if store is not None and tasks is not None:
                flush()
        except Exception:
            pass
    except Exception as e:
        status = "ERROR"
        note += f"{e.__class__.__name__}:{str(e)[:160]};"
        traceback.print_exc()
    finally:
        finished = utcnow()
        if getattr(yt, "key_switches", 0):
            note += f"key_switches={yt.key_switches};"
        units = getattr(yt, "units", 0)
        search_calls = getattr(yt, "search_calls", 0)
        summary = dict(run_id=run_id, runner=runner, started_at=iso(started), finished_at=iso(finished),
                       minutes=round((finished - started).total_seconds() / 60, 1), status=status,
                       units_used=units, units_unused=max(0, getattr(yt, "ceiling", UNIT_CEILING) - units) if status != "LOCKED" else None,
                       panel_units=panel_units, search_calls=search_calls,
                       search_units=getattr(yt, "search_units", 0),
                       api_errors=getattr(yt, "errors", 0), note=note, **counts)
        try:
            if store is not None:
                store.append_csv("runs.csv", [summary])
                with open(os.path.join(V2_DIR, "status.json"), "w") as f:
                    json.dump(summary, f, indent=2)
        except Exception as e:
            print("could not write run log:", e)
        try:
            if have_lock:
                push_results(store, final=True)   # GitHub: copy new files + tracking to Drive (no-op in Colab)
        except Exception as e:
            summary["status"] = status = "ERROR"
            summary["note"] = note = note + f"upload_failed:{str(e)[:120]};"
            print("UPLOAD TO DRIVE FAILED:", e)
        try:
            if have_lock:
                cur = lock_read()
                if cur is None or cur.get("run_id") == run_id:
                    lock_remove()
                else:
                    print("lock now belongs to", cur.get("runner"), "- leaving it", flush=True)
        except Exception as e:
            print("could not remove lock:", e)
        try:
            append_public_log(summary)
        except Exception as e:
            print("could not write public log:", e)
        try:
            if DATA_DIR.startswith("/content/drive"):
                from google.colab import drive
                drive.flush_and_unmount()
        except Exception:
            pass
        keys = ["status", "runner", "units_used", "units_unused", "panel_units", "search_calls", "search_units",
                "searches_daily", "searches_backfill", "new_videos", "backfill_videos", "first_pulls",
                "polls", "retired", "backfill_pulls", "legacy_refreshed", "queued_new",
                "queued_backfill", "api_errors", "note"]
        print("\nSCRAPER_STATUS=" + status + " " +
              " ".join(f"{k}={summary.get(k) if summary.get(k) not in ('', None) else '-'}" for k in keys[1:]))
    return summary


if __name__ == "__main__":
    run()

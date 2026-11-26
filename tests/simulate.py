"""Simulate many days of daily runs against the fake API and check the rules hold.

    python tests/simulate.py                       # 66 days, 1 researcher, local storage
    python tests/simulate.py --runners 3           # 3 researchers, runs 4 hours apart
    python tests/simulate.py --remote              # store via rclone (a local folder acts as "Drive")

Checks (the run fails loudly if any is broken):
  1. Daily quota never exceeds the 9,800-unit ceiling.
  2. No run ends in ERROR.
  3. No duplicate rows: one row per (snapshot, pull mode, comment).
  4. Panel videos only ever get the labels d0, d1, d2, d3, d7, d14, d30, d60, each at most once.
  5. Videos are retired after day 60.
  6. Look-back (backfill) videos are pulled once ("single") and never re-polled.
  7. Each v1 video is refreshed exactly once ("legacy_refresh") and never re-polled.
  8. Every comment row carries the commenter's channel ID.
Needs: pandas, pyarrow (and rclone for --remote).
"""
import argparse
import glob
import os
import random
import shutil
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--days", type=int, default=66)
ap.add_argument("--runners", type=int, default=1)
ap.add_argument("--full-size", action="store_true", help="realistic comment volumes (slow)")
ap.add_argument("--remote", action="store_true", help="sync through rclone to a local 'drive' folder")
args = ap.parse_args()

root = os.path.join(HERE, f"_sim_{os.getpid()}")
shutil.rmtree(root, ignore_errors=True)
drive = os.path.join(root, "drive")            # plays the role of youtube_factcheck on Drive
work = os.path.join(root, "work") if args.remote else drive
os.makedirs(drive)
os.environ["SCRAPER_DATA_DIR"] = work
os.environ["SCRAPER_REMOTE"] = drive if args.remote else ""
os.environ["YT_API_KEY"] = "fake"
os.environ["SCRAPER_LOCK_VERIFY_SEC"] = "0"   # skip real-time waits in tests
sys.path.insert(0, os.path.dirname(HERE))
from scraper import youtube_scraper as S          # noqa: E402
from fake_youtube import FakeYouTube               # noqa: E402

# v1 files (read only): 40 old videos and two old searches
pd.DataFrame({"video_id": [f"legacy{i}" for i in range(40)], "company": "Apple",
              "published_at": [f"2024-01-{i % 28 + 1:02d}T00:00:00Z" for i in range(40)]}) \
    .to_csv(os.path.join(drive, "youtube_candidate_videos.csv"), index=False)
pd.DataFrame({"query": ["Apple", "Nike"], "completed_at": ["2026-08-28T05:00:00", "2026-08-27T22:48:35"]}) \
    .to_csv(os.path.join(drive, "completed_queries.csv"), index=False)
v1_before = {f: os.path.getmtime(os.path.join(drive, f)) for f in S.LEGACY_FILES}

random.seed(1)
NOW = [datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc)]
S.utcnow = lambda: NOW[0]
S.time.sleep = lambda *_: None
api = FakeYouTube(lambda: NOW[0], small=not args.full_size)

rows = []
for day in range(args.days):
    start = NOW[0]
    for k in range(args.runners):
        os.environ["RUNNER_NAME"] = f"researcher{k + 1}"
        NOW[0] = start + timedelta(hours=4 * k)
        api.new_day()                                  # each researcher: own key, own quota
        if args.remote:
            shutil.rmtree(work, ignore_errors=True)    # GitHub runners start empty every day
        rows.append(S.run(yt=S.YouTubeClient("fake", session=api)))
    NOW[0] = start + timedelta(days=1, minutes=random.randint(-30, 30))

df = pd.DataFrame(rows)
print(df.groupby("runner")[["units_used", "new_videos", "first_pulls", "polls", "retired",
                            "backfill_pulls", "legacy_refreshed"]].sum().to_string())

v2 = os.path.join(drive, "v2")
tasks = pd.read_parquet(os.path.join(v2, "tasks.parquet"))
obs = pd.concat([pd.read_parquet(p) for p in glob.glob(os.path.join(v2, "comment_obs", "**", "*.parquet"), recursive=True)])
lr = pd.read_csv(os.path.join(v2, "legacy_refresh.csv"))
txt = pd.concat([pd.read_parquet(p, columns=["comment_id", "comment_updated_at"])
                 for p in glob.glob(os.path.join(v2, "comment_text", "**", "*.parquet"), recursive=True)])
daily = set(tasks[tasks.source == "daily"].video_id)
backfill = set(tasks[tasks.source == "backfill"].video_id)
panel_obs = obs[obs.video_id.isin(daily)]
per_video = panel_obs.groupby(["video_id", "poll_label"])["snapshot_id"].nunique()

checks = {
    "1 quota ceiling respected": df["units_used"].max() <= S.UNIT_CEILING,
    "2 no ERROR runs": not (df["status"] == "ERROR").any(),
    "3 no duplicate rows": not obs.duplicated(["snapshot_id", "pull_mode", "comment_id"]).any(),
    "4 panel labels only d0..d60, once each": set(panel_obs.poll_label) <= {"d0", "d1", "d2", "d3", "d7", "d14", "d30", "d60"}
                                             and per_video.max() == 1,
    "5 videos retired after day 60": args.days < 62 or (tasks.status == "retired").any(),
    "6 backfill pulled once, never re-polled": set(obs[obs.video_id.isin(backfill)].poll_label) <= {"single"},
    "7 v1 refreshed once each": lr.video_id.is_unique and set(obs[obs.video_id.str.startswith("legacy")].poll_label) <= {"legacy_refresh"},
    "8 commenter IDs captured": obs["author_channel_id"].notna().all(),
    "9 v1 files untouched": all(os.path.getmtime(os.path.join(drive, f)) == t for f, t in v1_before.items()),
    "10 no lock left behind": not os.path.exists(os.path.join(v2, "run.lock")),
    "11 text stored once per comment version": not txt[~txt.comment_id.str.startswith("legacy")]
                                               .duplicated(["comment_id", "comment_updated_at"]).any(),
}
print(f"\n{len(df)} runs, {len(obs):,} comment rows, {len(txt):,} text rows, task status: {tasks.status.value_counts().to_dict()}")
for name, ok in checks.items():
    print(("PASS " if ok else "FAIL ") + name)
shutil.rmtree(root, ignore_errors=True)
sys.exit(0 if all(checks.values()) else 1)

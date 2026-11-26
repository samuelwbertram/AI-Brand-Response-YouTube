"""Two researchers can't write at once.

A fresh lock (another run in progress) -> the second run stops with LOCKED, changes nothing
and leaves the other run's lock in place. A stale lock (> 4 hours, e.g. a crashed run) is cleared.

    python tests/test_lock.py            # local storage
    python tests/test_lock.py --remote   # through rclone, as on GitHub
"""
import json
import os
import shutil
import sys
from datetime import timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
remote = "--remote" in sys.argv
root = os.path.join(HERE, f"_sim_lock_{os.getpid()}")
shutil.rmtree(root, ignore_errors=True)
drive = os.path.join(root, "drive")
work = os.path.join(root, "work") if remote else drive
os.makedirs(os.path.join(drive, "v2"))
os.environ.update(SCRAPER_DATA_DIR=work, SCRAPER_REMOTE=drive if remote else "", YT_API_KEY="fake",
                  RUNNER_NAME="researcher2")
os.environ["SCRAPER_LOCK_VERIFY_SEC"] = "0"   # skip real-time waits in tests
sys.path.insert(0, os.path.dirname(HERE))
from scraper import youtube_scraper as S  # noqa: E402
from fake_youtube import FakeYouTube       # noqa: E402

lock_file = os.path.join(drive, "v2", "run.lock")
api = FakeYouTube(S.utcnow, small=True)
ok = True

# 1. fresh lock held by someone else
with open(lock_file, "w") as f:
    json.dump({"run_id": "x", "runner": "researcher1", "started_at": S.iso(S.utcnow())}, f)
s = S.run(yt=S.YouTubeClient("fake", session=api))
ok &= s["status"] == "LOCKED" and os.path.exists(lock_file) and s["units_used"] == 0
print("fresh lock  ->", s["status"], "| other run's lock kept:", os.path.exists(lock_file))

# 2. stale lock (crashed 5 hours ago)
with open(lock_file, "w") as f:
    json.dump({"run_id": "x", "runner": "researcher1", "started_at": S.iso(S.utcnow() - timedelta(hours=5))}, f)
s = S.run(yt=S.YouTubeClient("fake", session=api))
ok &= s["status"].startswith("OK") and not os.path.exists(lock_file) and "stale lock" in s["note"]
print("stale lock  ->", s["status"], "| lock released after run:", not os.path.exists(lock_file))

shutil.rmtree(root, ignore_errors=True)
print("PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)

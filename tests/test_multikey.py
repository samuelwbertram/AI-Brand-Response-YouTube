"""Several API keys: the run uses one key until its day is spent, then the next.

Each key gets its own fake quota (as separate Google Cloud projects do). Checks:
  1. with 3 keys the run uses more than one key's ceiling and never breaks any single key's;
  2. a key that YouTube says is already spent is skipped and the run carries on;
  3. one key behaves exactly as before.
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
root = os.path.join(HERE, f"_sim_multikey_{os.getpid()}")
shutil.rmtree(root, ignore_errors=True)
os.makedirs(os.path.join(root, "v2"))
os.environ.update(SCRAPER_DATA_DIR=root, SCRAPER_REMOTE="", YT_API_KEY="fake", RUNNER_NAME="multikey",
                  SCRAPER_LOCK_VERIFY_SEC="0")
sys.path.insert(0, os.path.dirname(HERE))
from scraper import youtube_scraper as S  # noqa: E402
from fake_youtube import FakeYouTube       # noqa: E402


class PerKey:
    """Routes each call to a separate fake API (own quota) by the key in the request."""
    def __init__(self, keys, **kw):
        self.apis = {k: FakeYouTube(S.utcnow, **kw) for k in keys}

    def get(self, url, params, timeout=30):
        return self.apis[params["key"]].get(url, params, timeout)


ok = True
REAL_CEILING = S.UNIT_CEILING
S.UNIT_CEILING = 3000   # small per-key day so one run has to cross keys

# 1. three keys, plenty of work
keys = ["k1", "k2", "k3"]
api = PerKey(keys, unit_quota=3200)
yt = S.YouTubeClient(keys, session=api)
s = S.run(yt=yt)
used = {k: a.units_today + 100 * a.search_today for k, a in api.apis.items()}
c1 = s["status"].startswith("OK") and s["units_used"] > S.UNIT_CEILING and max(yt.key_units) <= S.UNIT_CEILING
c1 &= all(a.units_today <= a.unit_quota for a in api.apis.values())
print("3 keys       ->", s["status"], "| units", s["units_used"], "| per key", yt.key_units, "|", s["note"])
ok &= c1

# 2. first key already spent today (YouTube says quotaExceeded)
shutil.rmtree(root); os.makedirs(os.path.join(root, "v2"))
api = PerKey(keys, unit_quota=3200)
api.apis["k1"].units_today = 10_000
api.apis["k1"].search_today = 100
yt = S.YouTubeClient(keys, session=api)
s = S.run(yt=yt)
c2 = s["status"].startswith("OK") and yt.key_idx > 0 and s["units_used"] > 1000
print("key 1 spent  ->", s["status"], "| units", s["units_used"], "| per key", yt.key_units, "|", s["note"])
ok &= c2

# 3. single key unchanged
S.UNIT_CEILING = REAL_CEILING
shutil.rmtree(root); os.makedirs(os.path.join(root, "v2"))
api = PerKey(["k1"])
yt = S.YouTubeClient("k1", session=api)
s = S.run(yt=yt)
c3 = s["status"].startswith("OK") and s["units_used"] <= S.UNIT_CEILING and yt.key_switches == 0
print("1 key        ->", s["status"], "| units", s["units_used"], "|", s["note"])
ok &= c3

shutil.rmtree(root, ignore_errors=True)
print("PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)

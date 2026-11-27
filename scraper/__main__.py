"""Entry point:  python -m scraper

Exit code 0 for OK_QUOTA_USED, OK_ALL_WORK_DONE, QUOTA_STOP and LOCKED -
these are all normal ends of a run (QUOTA_STOP means YouTube's daily quota
ran out mid-run, which the panel design absorbs; the next run picks up the
queued work). Exit code 1 only for ERROR and other real failures, so GitHub
marks the run as failed and emails the owner.
"""
import sys
from .youtube_scraper import run

summary = run()
sys.exit(0 if summary.get("status") in ("OK_QUOTA_USED", "OK_ALL_WORK_DONE", "LOCKED", "SMOKE_OK", "QUOTA_STOP") else 1)

"""Entry point:  python -m scraper

Exit code 0 for OK_QUOTA_USED, OK_ALL_WORK_DONE and LOCKED (another run was in progress);
exit code 1 for QUOTA_STOP and ERROR, so GitHub marks the run as failed and emails the owner.
"""
import sys
from .youtube_scraper import run

summary = run()
sys.exit(0 if summary.get("status") in ("OK_QUOTA_USED", "OK_ALL_WORK_DONE", "LOCKED", "SMOKE_OK") else 1)

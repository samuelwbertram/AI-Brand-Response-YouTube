# AI Brand Response – YouTube Daily Panel

A daily scraper for the AI Brand Response project ("Calling Out AI Slop", target: *Journal of Marketing*). It collects YouTube comments on videos about S&P 100 brands. Each new video is re-collected on a fixed schedule, so like counts, replies and "top comment" rankings can be tracked over time. That panel feeds the difference-in-differences and sentiment analyses.

It runs every day at **10:47 am Melbourne time on GitHub's servers**, so no computer needs to be on. The data goes to the team's Google Drive folder and **never into this repository**.

> **Version 2.2 · 26 Nov 2026 · Maintainer: Sam Bertram** · [Setup tutorial](SETUP.md) · [Data dictionary](DATA.md) · [Change log](CHANGELOG.md) · [Daily run log](logs/run_log.md)

## What it does, every day

All runs follow the same fixed rules, in this order.

0. **Lock.** Only one run can write at a time. If another researcher's run is in progress, this run stops with `LOCKED` and changes nothing.
1. **Discover.** Searches each S&P 100 company name (the same queries as v1) for videos published **since that company's last search**. Each company is searched at most once a day. Spare search calls look back through **older months** (Jan 2023 – Aug 2026), one month per company at a time.
2. **Panel re-polls.** Every newly found video is re-collected at exactly **day 1, 2, 3, 7, 14, 30 and 60** after its first pull, then retired. Each re-poll records like and reply counts and the "top comments" rank (the visibility measure). The panel can use at most 4,000 units a day, so older videos can never crowd out new ones.
3. **New videos.** Each new video gets a first pull: comments plus all replies, up to the 10,000 newest, newest videos first. These videos then join the panel.
4. **Fill.** Leftover quota goes to one pull of each look-back video, then a **one-time refresh** of each v1 video (oldest first). Neither ever joins the panel, and no video is pulled twice.
5. **Report.** Prints one line starting `SCRAPER_STATUS=`, logs the run in Drive (`v2/runs.csv`) and adds a counts-only line to this repo's `logs/run_log_<runner>.md`.

Progress is **checkpointed to Drive every 10 minutes** (and the live log prints a heartbeat every 2), so a cancelled or crashed run loses at most the last few minutes; the next run continues from the last checkpoint. One side effect of a hard kill: the run's lock file stays on Drive for up to 45 minutes and an immediate manual re-run stops with `LOCKED` — wait, or re-run with the "Clear a stale run.lock" box ticked (only when you are sure no run is going).

Quota: up to 9,800 of the 10,000 daily units, plus up to 95 of the 100 daily search calls. Search calls have their own bucket under YouTube's current quota rules.

## Running it

**Daily (automatic):** nothing to do. The run starts by itself, and GitHub emails the repository owner if it fails.

**By hand:** GitHub → **Actions** → **Daily scrape** → **Run workflow**. Tick **"Smoke test only"** to just verify your key and Drive connection (~2 min). Don't do a real manual run within 3 hours of a scheduled one.

**First-time setup** (API key, Drive connection, secrets): follow **[SETUP.md](SETUP.md)**. Part A is for Sam's main run (about 20 minutes). Part B is for a co-author who runs their own copy with their own key.

**Backup:** [colab/](colab/) has a notebook that runs the same code by hand in Google Colab.

### Reading the daily status

| Status | Meaning |
|---|---|
| `OK_QUOTA_USED` | The full daily quota was used. The normal result. |
| `OK_ALL_WORK_DONE` | Everything was done before the quota ran out (see `units_unused`). |
| `LOCKED` | Another run held the lock for the whole 90-minute wait. Nothing changed. |
| `QUOTA_STOP` | YouTube said this key's quota was already used today. Marked as a failed run. |
| `ERROR` | Something broke. Marked as a failed run, with the error in the log. |

## Checks that it works

Every check uses a **fake YouTube API** (no keys, no quota, no Drive) and runs automatically on each code change (the **Tests** workflow).

- **`tests/simulate.py`** runs 66 simulated days for 1 or 3 researchers, syncing through rclone exactly as on GitHub. It checks: the quota ceiling is never exceeded; no duplicate rows; panel videos get only d0, d1, d2, d3, d7, d14, d30, d60, once each, then retire; look-back and v1 videos are pulled exactly once and never re-polled; commenter IDs are always captured; v1 files are never modified; no lock is left behind; comment text is stored once per version.

  ```
  pip install -r requirements.txt     # plus rclone for --remote
  python tests/simulate.py --days 66 --runners 3 --remote
  ```
- **`tests/test_lock.py`** checks that a second run started during another run stops and changes nothing, and that a stale lock from a crashed run (more than 4 hours old) is cleared.

Results of the last full simulation (26 Nov 2026): [examples/simulation_result.txt](examples/simulation_result.txt).

## Files

| Path | What |
|---|---|
| `scraper/youtube_scraper.py` | The scraper (all rules above). Settings are at the top of the file. |
| `scraper/__main__.py` | Entry point: `python -m scraper` |
| `.github/workflows/daily.yml` | The daily schedule (10:47 am Melbourne) and Drive connection |
| `.github/workflows/tests.yml` | Runs the checks on every code change |
| `tests/` | Fake YouTube API, 66-day simulation, lock test |
| `colab/` | Backup notebook that runs the same code in Colab |
| `examples/` | A sample daily report and the last simulation result |
| `logs/run_log_<runner>.md` | One counts-only line per run (keeps the schedule active) |
| `SETUP.md` | Step-by-step setup tutorial |
| `DATA.md` | What every data file and column in Drive holds |
| `CHANGELOG.md` | What changed in each version |

## Data and API terms

- **No data in this repository**, only code and counts. Comment data stays in the team's Drive folder.
- **Every researcher uses their own YouTube API key**, kept in their own repository secrets. Keys are never shared.
- YouTube's developer policies limit how long API data may be stored without refreshing it (30 days), and who it may be shared with. The team is checking the **YouTube Researcher Program** terms (official site: research.youtube) for research use.

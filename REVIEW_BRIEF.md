# Brief: review the AI-Brand-Response-YouTube data collection workflow

## What this is
A daily YouTube comment scraper for an academic marketing field study (target: Journal of Marketing). Repo: /home/claude/abr-youtube (also live at github.com/samuelwbertram/AI-Brand-Response-YouTube, public). Read, in order: README.md, SETUP.md, DATA.md, .github/workflows/daily.yml, scraper/youtube_scraper.py, tests/simulate.py.

## How it runs
- GitHub Actions, daily 10:47am Melbourne, on the owner's repo; each co-author (up to 2 more) optionally runs a fork at their own staggered time (2:47pm, 6:47pm) with their OWN YouTube API key and their OWN rclone Drive token as fork secrets. Everyone reads/writes ONE shared Google Drive folder (youtube_factcheck/v2) through rclone.
- Coordination: a run.lock file on Drive (stale after 4h); work tracked in tasks.parquet / search_log.csv / legacy_refresh.csv so no video or re-poll is ever done twice across runners; data written as immutable parquet part files; progress checkpointed to Drive every 10 min (data dirs first, tracking files last); comment text stored once per comment version.
- Panel design: new videos re-polled at days 1,2,3,7,14,30,60 then retired; panel capped at 4,000 units/run; spare quota goes to monthly look-back searches (one pull per video) and a one-time refresh of ~24k legacy v1 videos; hard ceiling 9,800 of 10,000 daily units; search.list has its own 100-call/day bucket.
- Scale expectations: ~100-150 new videos/day, ~50-400k comment rows/day; a 66-day 3-runner simulation produced ~5.9M rows in ~6,700 parquet part files. Google Drive free tier = 15 GB. Data must NEVER enter the public repo (YouTube API terms).

## Constraints
- Budget ~zero. Researchers are marketing academics, not engineers; co-author onboarding must stay simple (SETUP.md Part B).
- YouTube API terms: each researcher uses only their own key; stored data must be refreshed/deleted within 30 days (Researcher Program application pending, would relax this for research datasets).
- Public repo: no secrets, no data, counts-only run log committed daily (also keeps GitHub's 60-day schedule alive).

## Your task
From your assigned perspective, find the weaknesses that will actually bite in the next 3 months and propose concrete, cheap fixes. Prioritise top-5, each with: the failure scenario, how likely/costly, the fix, effort. Be specific to THIS code (quote line-level evidence where relevant). Mark anything unverified. Max ~700 words. Do not modify any files.

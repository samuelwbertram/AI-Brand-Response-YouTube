# Data dictionary – youtube_factcheck (Google Drive)

**Project:** AI Brand Response – YouTube field study · **Created:** 26 Nov 2026 · **Owner:** Sam Bertram
**Written by:** this repository (v2.2). The data lives in Google Drive only, never in this repository.

> Warning: Don't move, rename or delete files here. The daily runs depend on them.

---

## Old v1 data (Aug – Sep 2026): read only, never changed

| File | What it holds |
|---|---|
| youtube_candidate_videos.csv | Videos found by search, one row per video |
| youtube_comments.csv | Comments and replies, one pull per video, up to 10,000 newest. No commenter IDs or scrape timestamps |
| completed_queries.csv | Log of v1 searches |
| analysis/ | Muru's analysis files |

## New v2 data (from 27 Nov 2026), in `v2/`

| File / folder | What it holds | Key columns |
|---|---|---|
| comment_obs/ | One row per comment per snapshot. The main panel table | snapshot_id, poll_label (d0, d1, d2, d3, d7, d14, d30, d60, single, legacy_refresh), pull_mode, scraped_at, video_id, comment_id, parent_comment_id, author_channel_id, like_count, total_reply_count, rank (position under that sort order), pull_complete |
| comment_text/ | Comment text, stored when first seen and again if edited | comment_id, comment_text, comment_updated_at, first_seen_at |
| videos/ | Video details at discovery | company, search_query, search_rank, search_window_start/end, discovery_kind (daily / backfill), tags, topics, duration, stats |
| video_obs/ | Daily view, like and comment counts for panel videos | video_id, scraped_at, counts |
| tasks.parquet | Work tracker: each video's status and next re-poll | status (new, panel, retired, single_done, no_comments), next_poll_idx |
| search_log.csv | Every search: company, window, results | kind (daily / backfill) |
| legacy_refresh.csv | v1 videos already refreshed once | video_id, refreshed_at |
| runs.csv | One row per run: who, when, status, units used | runner, status, units_used, units_unused |
| status.json | The latest run's summary | |
| thread_state.parquet | Internal: last reply counts for panel videos | |
| text_state.parquet | Internal: which comment versions' text is already stored (panel videos) | |
| run.lock | Exists only while a run is in progress | |

## Analysis notes

- **Panel data** has `pull_mode` = first_pull, repoll_time or relevance, from daily-discovered videos only.
- **Visibility measure:** `rank` on rows where `pull_mode = relevance` is the comment's position under YouTube's "top comments" sort.
- **Disappeared comments:** a comment in one complete snapshot (`pull_complete = True`) that's missing from the next complete snapshot. YouTube doesn't say whether the author deleted it or a filter removed it.
- **Deduplication:** keep one row per (`snapshot_id`, `pull_mode`, `comment_id`). A crash can occasionally repeat one.
- **Files** are Parquet or CSV. Data dirs have monthly subfolders; `pd.read_parquet("v2/comment_obs")` reads them recursively.

## BigQuery copy (from 3 Dec 2026)

The workflow **YouTube – load into BigQuery** copies new v2 files (and the v1 files, once) into the
BigQuery dataset `ai-brand-response.youtube` after every daily scrape. Comment text gets Muru's
call-out flags on the way in (`loader/detect.py`, a port of `flag_ai_comments.R`). Views:
`videos`, `comments`, `callouts` (with the linked target), `responders` (brand-name and video-owner
replies) and `like_paths` (likes and replies at d0 / d7 / d30). Drive stays the master copy.

# Change log

| Date | Version | Change | By |
|---|---|---|---|
| Jul–Sep 2026 | v1 | Original Colab scraper: S&P 100 company-name searches (with query overrides), one pull per video (up to 10,000 newest comments + replies), CSVs in Drive. | Sam |
| 26 Nov 2026 | v2.0 | Daily panel: re-polls at days 1, 2, 3, 7, 14, 30, 60; commenter channel IDs; `scraped_at` on every row; "top comments" rank; sliding search windows; Parquet output in `v2/`; v1 files frozen. Colab only. Replaced the same day; never run. | Sam + Claude |
| 26 Nov 2026 | v2.1 | Fill phase (look-back monthly searches; one-time refresh of v1 videos, neither joins the panel); per-person settings in Colab Secrets; run lock so researchers never write at once; quota report (`units_used` / `units_unused`). Colab + Claude scheduled task. | Sam + Claude |
| 26 Nov 2026 | **v2.2** | Moved to GitHub: runs daily on GitHub Actions (10:47 am Melbourne), no computer needed. Drive sync through rclone (state in, new files out, never deletes). The lock works across GitHub and Colab. Counts-only public run log. Tests workflow (66-day, 3-researcher simulation + lock test). Each researcher runs their own fork with their own key. Comment text is stored once per comment version, not at every snapshot (about 3× less storage, since Drive's free tier is 15 GB). Progress checkpoints to Drive every 10 min, heartbeat log every 2 min, cancellation handled as a clean stop. | Sam + Claude |

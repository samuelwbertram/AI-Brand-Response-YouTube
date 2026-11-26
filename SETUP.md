# Setup tutorial

**Version 2.2 · 26 Nov 2026**

- **Part A:** Sam's main daily run (about 20 minutes, once).
- **Part B:** a co-author running their own copy with their own key (about 20 minutes, once).
- **Part C:** changing the run time, pausing, checking.

You'll need: a computer with a web browser, the Google account that owns or can edit the `youtube_factcheck` Drive folder, and a GitHub account.

> Your API key and Drive token are **passwords**. Paste them only into GitHub's *Secrets* page (step A4). Never put them in code, chat, email or the notebook.

---

## Part A: Sam's main run

### A1. Get a YouTube Data API key (5 min)
1. Go to **console.cloud.google.com** and sign in with your Google account.
2. Create a project, e.g. `ai-brand-response-youtube`.
3. **APIs & Services → Library**, search **YouTube Data API v3**, then **Enable**.
4. **APIs & Services → Credentials → Create credentials → API key.** Copy it.
5. Click the new key, then **Restrict key → YouTube Data API v3 → Save**.

### A2. Get a Google Drive token with rclone (5 min)
rclone is the tool that copies files between GitHub and your Drive.
1. Install rclone on your computer, following the steps on **rclone.org/install** (rclone's official site).
2. Open a terminal (Mac: *Terminal*; Windows: *Command Prompt*) and run:
   ```
   rclone authorize "drive"
   ```
3. A browser window opens. Sign in with the Google account that has the `youtube_factcheck` folder and click **Allow**.
4. Back in the terminal, rclone prints a token between two marker lines. Copy **only the token**, starting at `{` and ending at `}`.

This token lets the daily run read and write your Google Drive. Treat it like a password.

### A3. Find the Drive folder ID (1 min)
Open the `youtube_factcheck` folder in Google Drive. The address ends in `/folders/XXXXXXXX`. The `XXXXXXXX` part is the folder ID. Copy it.

### A4. Add four secrets to the repository (3 min)
On GitHub, go to the repository → **Settings → Secrets and variables → Actions → New repository secret**. Add each of these:

| Name | Value |
|---|---|
| `YT_API_KEY` | your API key from A1 |
| `RCLONE_DRIVE_TOKEN` | the token from A2 (the whole `{...}`) |
| `DRIVE_FOLDER_ID` | the folder ID from A3 |
| `RUNNER_NAME` | your first name, e.g. `Sam` |

### A5. Do a first run by hand (5–90 min)
1. Repository → **Actions** → **Daily scrape** → **Run workflow** → **Run workflow**.
2. Click the run as it starts. A green tick means it worked. Open **Run the scraper**; the last line starts with `SCRAPER_STATUS=OK...`.
3. Check Drive: `youtube_factcheck/v2/` now exists with `runs.csv`, `tasks.parquet` and `comment_obs/`.

From then on, it runs every day at **10:47 am Melbourne time**. If a run fails, GitHub emails you.

### A6. Turn off the old Colab schedule
Once A5 works, the Claude scheduled task that ran the Colab notebook isn't needed: ask Claude to switch off **"YouTube Scraper v2.1 – daily run (Sam, 10:47am)"**. Two daily runners would only bump into each other's lock.

---

## Part B: a co-author running their own copy

Every researcher uses **their own** API key, kept in **their own** copy of this repository. No one's key ever passes through anyone else.

1. **Accept Sam's share** of the Google Drive folder `youtube_factcheck` (Editor access).
2. **Copy the repository:** open the repository on GitHub, click **Fork**, then **Create fork**.
3. **Switch on the schedule:** in your fork, go to **Actions**, click **I understand my workflows, go ahead and enable them**, then open **Daily scrape** and click **Enable workflow**.
4. **Pick your run time** (keep it 3+ hours from everyone else's):
   - In your fork, open `.github/workflows/daily.yml`, click the pencil icon, and change `"47 10 * * *"` to your time, written as `minute hour`. Example: `"47 14 * * *"` is 2:47 pm.
   - Commit the change. Then tell Sam your time so he can add it to the table below.
5. **Do steps A1–A5** in your own fork, with your own key and your own Google account:
   - **A3:** use the folder ID of the *shared* `youtube_factcheck` folder. Open it from **Shared with me**; the ID is the same for everyone.
   - **A4:** set `RUNNER_NAME` to your first name.

### Who runs when (Melbourne time)

| Researcher | Daily run | Repository | Since |
|---|---|---|---|
| Sam Bertram | 10:47 am | samuelwbertram/AI-Brand-Response-YouTube | (first run date) |
| Co-author 2 | (e.g. 2:47 pm) | their fork | |
| Co-author 3 | (e.g. 6:47 pm) | their fork | |

---

## Part C: everyday use

- **See what happened:** [logs/run_log.md](logs/run_log.md) shows one line per run. Drive `v2/runs.csv` has full detail.
- **Pause:** Actions → Daily scrape → **⋯** → **Disable workflow**. Re-enable it the same way.
- **Change settings** (quota ceiling, panel days, companies): edit the top of `scraper/youtube_scraper.py`. The Tests workflow re-checks the rules automatically. Record every change in [CHANGELOG.md](CHANGELOG.md).
- **The schedule stopped by itself?** GitHub disables schedules in public repositories after 60 days with no activity. The daily run-log commit prevents this. If it happens anyway, re-enable it as in "Pause".
- **Token expired** (status `ERROR` with `RCLONE_FAILED`): redo A2 and replace the `RCLONE_DRIVE_TOKEN` secret.

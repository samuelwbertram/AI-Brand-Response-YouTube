# Setup tutorial

**Version 2.3 · 26 Nov 2026**

- **Part A:** the owner's main daily run (~20 minutes, once).
- **Part B:** a co-author running their own copy with their own key (~25 minutes, once).
- **Part C:** everyday use and troubleshooting.

You'll need: a computer with a web browser, a Google account with Editor access to the shared `youtube_factcheck` Drive folder, and a GitHub account.

> Your API key and Drive token are **passwords**. Paste them only into GitHub's *Secrets* page. Never put them in code, chat, email or a notebook.
>
> **What the Drive token grants, plainly:** the token from step A2 lets the daily run read and write your **entire Google Drive**, not just our folder — our code only ever touches `youtube_factcheck`, and the token lives encrypted in GitHub Secrets, but that is the scope you are authorising. If that bothers you, do the setup with a Google account you keep just for this project.

---

## Part A: the owner's run

### A1. Get a YouTube Data API key (5 min)
> ⚠️ Google Cloud requires **2-step verification** on your Google account before you can use the console (enforced since Jan 2026). If you don't have 2SV and don't want it, you can reuse an existing key you already have — you just can't create or edit keys until 2SV is on.
1. Go to **console.cloud.google.com** and sign in.
2. Create a project, e.g. `ai-brand-response-youtube`.
3. **APIs & Services → Library**, search **YouTube Data API v3**, then **Enable**.
4. **APIs & Services → Credentials → Create credentials → API key.** Copy it.
5. Click the new key, then **Restrict key → YouTube Data API v3 → Save**.

### A2. Get a Google Drive token with rclone (5 min)
1. Install rclone:
   - **Windows:** press the Windows key, type `powershell`, Enter, then run `winget install Rclone.Rclone` — close and reopen PowerShell afterwards.
   - **Mac:** in Terminal run `brew install rclone`.
2. Run: `rclone authorize "drive"`
3. A browser opens — sign in with the Google account that has the `youtube_factcheck` folder and click **Allow**.
4. Back in the terminal, copy **only the token**: everything from `{` to `}` between the two "paste" marker lines.

### A3. Find the Drive folder ID (1 min)
Open the `youtube_factcheck` folder in Google Drive (co-authors: from *Shared with me*). The address ends `/folders/XXXXXXXX` — copy the `XXXXXXXX` part. It's the same ID for everyone on the team.

### A4. Add four secrets to the repository (3 min)
Repository → **Settings → Secrets and variables → Actions → New repository secret**, four times:

| Name | Value |
|---|---|
| `YT_API_KEY` | your API key from A1 |
| `RCLONE_DRIVE_TOKEN` | the whole `{...}` token from A2 |
| `DRIVE_FOLDER_ID` | the folder ID from A3 |
| `RUNNER_NAME` | your first name |

### A5. Smoke test, then first run
1. **Actions → Daily scrape → Run workflow**, tick **"Smoke test only"**, run. ~2 minutes; green tick + a log line `SCRAPER_STATUS=SMOKE_OK` means your key and Drive connection both work, for ~1 quota unit.
2. Run it again with the box unticked for a real run (the first one is long: up to a few hours).

From then on it runs daily on its schedule with your computer off. GitHub emails **the repository's owner** (you, for your own fork) if a run fails.

---

## Part B0: the quick way for a co-author — add your key to Sam's run (~10 min)

No GitHub, no terminal. Your key is added to Sam's daily run, which uses each key in turn, so every key adds a full day of quota.

1. **Make a key** (step A1 above, with your own Google account). Google asks you to turn on 2-step verification first.
2. **Give it to Sam privately.** Paste it into a new Google Doc and share that Doc with Sam only. Don't email it.
3. **Sam adds it** as a repository secret: `YT_API_KEY_2` (or `YT_API_KEY_3`), then deletes the Doc.

That's all. If you ever want to stop, delete the key in Google Cloud (APIs & Services → Credentials) and tell Sam.

## Part B: a co-author running their own copy

Every researcher uses **their own** API key and Drive token, kept in **their own** fork. Nobody's credentials ever pass through anyone else. The shared Drive tracking files mean your run picks up wherever the previous person's stopped — nothing is collected twice.

**Do the steps in this order** (it avoids a half-configured schedule firing and emailing you failures):

1. **Accept the Drive share** of `youtube_factcheck` (Editor) and add a shortcut: *Shared with me* → right-click the folder → **Organize → Add shortcut → My Drive**. Don't rename it.
2. **Fork the repository:** open it on GitHub → **Fork** → Create fork.
3. **Get your credentials:** steps **A1** (your own key — note the 2SV warning) and **A2** (your own token, your own Google account).
4. **Add the four secrets in your fork** — step A4, with `RUNNER_NAME` = your first name, and `DRIVE_FOLDER_ID` from A3 (same shared folder).
5. **Enable workflows in your fork:** **Actions** tab → "I understand my workflows, go ahead and enable them" → open **Daily scrape** → **Enable workflow**.
6. **Smoke test:** step A5.1 in your fork. `SCRAPER_STATUS=SMOKE_OK` = you're configured.
7. **Set your run time.** In your fork, open `.github/workflows/daily.yml`, click the pencil, and replace the line `- cron: "47 10 * * *"` with **exactly one** of:
   - `- cron: "47 14 * * *"` (2:47 pm Melbourne)
   - `- cron: "47 18 * * *"` (6:47 pm Melbourne)
   Change nothing else — in particular leave the `timezone:` line exactly as it is. Commit.
8. **Tell the owner your time** so the team table stays right. Done — your runs now happen daily, computer off.

**Keeping your fork updated:** when the owner improves the scraper, use your fork's **Sync fork → Update branch** (merge). Never choose **Discard commits** — that would throw away your cron time and your run logs.

### Who runs when (Melbourne time)

| Researcher | Daily run | Repository |
|---|---|---|
| Sam Bertram | 10:47 am | samuelwbertram/AI-Brand-Response-YouTube |
| Co-author 2 | 2:47 pm | their fork |
| Co-author 3 | 6:47 pm | their fork |

---

## Part C: everyday use and troubleshooting

- **See what happened:** `logs/run_log_<name>.md` in each person's repo (one counts-only line per run), or Drive `v2/runs.csv` for everyone's runs in one table.
- **Pause:** Actions → Daily scrape → **⋯** → Disable workflow.
- **Change settings:** edit the top of `scraper/youtube_scraper.py` (owner's repo); the Tests workflow re-checks all collection rules automatically. Record changes in CHANGELOG.md.

| Status in the log | Meaning | Who does what |
|---|---|---|
| `OK_QUOTA_USED` / `OK_ALL_WORK_DONE` | Normal. | Nothing. |
| `SMOKE_OK` | Setup check passed. | Run for real. |
| `LOCKED` | Another run held the lock for the whole 90-min wait. | Usually nothing — tomorrow self-heals. Recurring: move your cron time further from others'. |
| `QUOTA_STOP` | YouTube says this key's quota was already spent today. | Key owner: check nothing else uses your key. |
| `MISSING_RUNNER=<name>` in the owner's report | That person's run hasn't succeeded in 36 h. | Owner pings them; they check their fork's Actions page. |
| `ERROR` with `RCLONE_FAILED` | Drive token problem (expired/revoked). | Key owner: redo A2, replace the `RCLONE_DRIVE_TOKEN` secret. |
| `ERROR` (anything else) | Something broke. | Send the run link to Sam. |
| Stale lock blocking a manual re-run | A crashed run's lock lives ≤45 min. | Wait, or re-run with **"Clear a stale run.lock"** ticked (only if sure no run is going). |
| Schedule stopped by itself | GitHub disables schedules after 60 days without repo activity; the daily log commit prevents this. | Re-enable under Actions. |

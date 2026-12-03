"""Load the YouTube scraper's Drive files into BigQuery (dataset `youtube`), a few at a time.

Each run:
  1. lists the v2 parquet files on Drive (comment_obs, comment_text, videos, video_obs);
  2. asks BigQuery which files it already holds (every row carries `_file`);
  3. downloads only the missing files, in batches, and appends them;
     comment text gets Muru's call-out flags (loader/detect.py) on the way in;
  4. once only: loads the old v1 files (youtube_comments.csv, youtube_candidate_videos.csv);
  5. (re)creates the views in sql/bigquery_views.sql.

A missed or failed run catches up on the next one. Nothing is loaded twice: a batch is one
BigQuery load job, so it lands whole or not at all. The v1 comments go to a staging table
first and are swapped in only when complete.

Run: python -m loader.bq_load   (needs Google credentials and the `gdrive:` rclone remote,
whose root is the youtube_factcheck folder)
Re-flag everything after changing detect.py: BQ_REFLAG=1 python -m loader.bq_load
"""
import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd
from google.cloud import bigquery

from loader import detect

PROJECT = os.environ.get("GCP_PROJECT", "ai-brand-response")
DATASET = os.environ.get("BQ_DATASET", "youtube")
LOCATION = os.environ.get("BQ_LOCATION", "australia-southeast1")
REMOTE = os.environ.get("RCLONE_REMOTE", "gdrive:")
BATCH_FILES = int(os.environ.get("BQ_BATCH_FILES", "400"))
TIME_BUDGET_MIN = float(os.environ.get("BQ_TIME_BUDGET_MIN", "300"))
V1_CHUNK_ROWS = 300_000
ROOT = Path(__file__).resolve().parents[1]

# BigQuery table <- Drive folder (under v2/)
SOURCES = {
    "raw_comment_text": "v2/comment_text",
    "raw_comment_obs": "v2/comment_obs",
    "raw_videos": "v2/videos",
    "raw_video_obs": "v2/video_obs",
}
EMPTY_LOG = "_empty_files"

START = time.time()
client = bigquery.Client(project=PROJECT, location=LOCATION)
DS = f"{PROJECT}.{DATASET}"


def log(msg):
    print(f"[{time.time() - START:7.0f}s] {msg}", flush=True)


def out_of_time():
    return (time.time() - START) / 60 > TIME_BUDGET_MIN


def rclone(*args):
    args = (*args, "--tpslimit", "8", "--retries", "10", "--low-level-retries", "30")
    r = subprocess.run(["rclone", *args], text=True, capture_output=True)
    if r.returncode != 0:
        print(f"rclone {' '.join(args[:2])} failed:\n{r.stderr[-3000:]}", flush=True)
        raise subprocess.CalledProcessError(r.returncode, r.args, r.stdout, r.stderr)
    return r


def table_exists(name):
    try:
        client.get_table(f"{DS}.{name}")
        return True
    except Exception:
        return False


def query_set(sql):
    return {r[0] for r in client.query(sql).result()}


def loaded_files(table):
    have = set()
    if table_exists(table):
        have |= query_set(f"SELECT DISTINCT _file FROM `{DS}.{table}`")
    if table_exists(EMPTY_LOG):
        have |= query_set(f"SELECT _file FROM `{DS}.{EMPTY_LOG}` WHERE tbl = '{table}'")
    return have


def drive_files(folder):
    try:
        # --min-age: skip files a scrape may still be writing
        out = rclone("lsf", "-R", "--fast-list", "--files-only", "--min-age", "30m",
                     "--include", "*.parquet", f"{REMOTE}{folder}").stdout
    except subprocess.CalledProcessError as e:
        if "directory not found" in (e.stderr or ""):
            return []
        raise
    return sorted(f"{folder}/{p}" for p in out.splitlines() if p.strip())


BQ_TO_PANDAS = {"INTEGER": "Int64", "INT64": "Int64", "FLOAT": "float64", "FLOAT64": "float64",
                "BOOLEAN": "boolean", "BOOL": "boolean", "STRING": "string"}


def conform(df, table):
    """Match column types to the existing table so a batch never fails on int-vs-float etc."""
    if not table_exists(table):
        return df
    for f in client.get_table(f"{DS}.{table}").schema:
        want = BQ_TO_PANDAS.get(f.field_type)
        if f.name in df and want:
            try:
                if want == "string":
                    df[f.name] = df[f.name].astype("string")
                elif want == "boolean":
                    df[f.name] = df[f.name].astype("boolean")
                else:
                    df[f.name] = pd.to_numeric(df[f.name], errors="coerce").astype(want)
            except (TypeError, ValueError):
                df[f.name] = df[f.name].astype("string")
    return df


def tidy(df):
    """All-null columns carry no type (BigQuery fills NULL); mixed object columns become text."""
    df = df[[c for c in df.columns if df[c].notna().any() or c == "_file"]]
    for c in df.columns:
        if df[c].dtype == object:
            kinds = {type(v) for v in df[c].dropna().head(5000)}
            if kinds and kinds <= {int, float}:
                df[c] = pd.to_numeric(df[c], errors="coerce")
            elif kinds != {bool}:
                df[c] = df[c].astype("string")
    return df


def read_batch(local_root, rels, table):
    frames, empty = [], []
    for rel in rels:
        df = pd.read_parquet(local_root / rel)
        if df.empty:
            empty.append(rel)
            continue
        df["_file"] = rel
        frames.append(df)
    if not frames:
        return None, empty
    df = pd.concat(frames, ignore_index=True)
    if table == "raw_comment_text":
        df = detect.add_flags(df)
    return conform(tidy(df), table), empty


def append(df, table, truncate=False):
    cfg = bigquery.LoadJobConfig(
        write_disposition="WRITE_TRUNCATE" if truncate else "WRITE_APPEND",
        schema_update_options=None if truncate else ["ALLOW_FIELD_ADDITION", "ALLOW_FIELD_RELAXATION"])
    client.load_table_from_dataframe(df, f"{DS}.{table}", job_config=cfg).result()


def log_empty(table, rels):
    if rels:
        append(pd.DataFrame({"tbl": table, "_file": rels, "logged_at": pd.Timestamp.now(tz="UTC")}),
               EMPTY_LOG)


def load_folder(table, folder, tmp):
    todo = sorted(set(drive_files(folder)) - loaded_files(table))
    log(f"{table}: {len(todo)} new files on Drive")
    rows = 0
    for i in range(0, len(todo), BATCH_FILES):
        if out_of_time():
            log(f"{table}: time budget reached, {len(todo) - i} files left for the next run")
            return rows, False
        batch = todo[i:i + BATCH_FILES]
        local = tmp / table
        shutil.rmtree(local, ignore_errors=True)
        local.mkdir(parents=True)
        lst = tmp / "files.txt"
        lst.write_text("\n".join(r[len(folder) + 1:] for r in batch) + "\n")
        rclone("copy", f"{REMOTE}{folder}", str(local / folder), "--files-from", str(lst),
               "--transfers", "8", "--checkers", "8")
        df, empty = read_batch(local, batch, table)
        if df is not None:
            append(df, table)
            rows += len(df)
        log_empty(table, empty)
        log(f"{table}: batch {i // BATCH_FILES + 1}: {len(batch)} files, {0 if df is None else len(df)} rows")
    return rows, True


def load_v1(tmp):
    """The Aug-Sep 2026 v1 files, loaded once. Text columns stay text; views cast them."""
    done = 0
    if not table_exists("raw_v1_videos"):
        rclone("copy", f"{REMOTE}youtube_candidate_videos.csv", str(tmp))
        df = pd.read_csv(tmp / "youtube_candidate_videos.csv", dtype=str, keep_default_na=False,
                         na_values=[""])
        df["_file"] = "youtube_candidate_videos.csv"
        append(df.astype("string"), "raw_v1_videos", truncate=True)
        log(f"raw_v1_videos: {len(df)} rows")
        done += len(df)
    if not table_exists("raw_v1_comments"):
        log("raw_v1_comments: downloading youtube_comments.csv (about 700 MB)")
        rclone("copy", f"{REMOTE}youtube_comments.csv", str(tmp))
        stage = "raw_v1_comments_staging"
        first = True
        bad = []   # malformed lines (e.g. a stray quote) are skipped and counted, not loaded
        for chunk in pd.read_csv(tmp / "youtube_comments.csv", dtype=str, keep_default_na=False,
                                 na_values=[""], chunksize=V1_CHUNK_ROWS, engine="python",
                                 on_bad_lines=lambda line: bad.append(1)):
            chunk = detect.add_flags(chunk, reply_col="is_reply")
            chunk["_file"] = "youtube_comments.csv"
            for c in chunk.columns:
                if c not in detect.FLAG_COLUMNS[:4]:
                    chunk[c] = chunk[c].astype("string")
            append(chunk, stage, truncate=first)
            first = False
            done += len(chunk)
            log(f"raw_v1_comments: {done:,} rows staged")
        client.query(f"CREATE OR REPLACE TABLE `{DS}.raw_v1_comments` AS SELECT * FROM `{DS}.{stage}`").result()
        client.delete_table(f"{DS}.{stage}", not_found_ok=True)
        (tmp / "youtube_comments.csv").unlink(missing_ok=True)
        log(f"raw_v1_comments: swapped in ({len(bad)} malformed lines skipped)")
    return done


def reflag():
    """Re-apply detect.py to stored text (after the rules change). Rebuilds both text tables."""
    for table, kw in (("raw_comment_text", {}), ("raw_v1_comments", {"reply_col": "is_reply"})):
        if not table_exists(table):
            continue
        df = client.query(f"SELECT * FROM `{DS}.{table}`").to_dataframe()
        df = detect.add_flags(df, **kw)
        append(df, table, truncate=True)
        log(f"{table}: re-flagged {len(df):,} rows")


def make_views():
    sql = (ROOT / "sql" / "bigquery_views.sql").read_text().replace("{ds}", DS)
    for stmt in [s.strip() for s in sql.split(";")]:
        body = "\n".join(l for l in stmt.splitlines() if not l.strip().startswith("--")).strip()
        if body:
            try:
                client.query(body).result()
            except Exception as e:      # e.g. a raw table the first runs haven't reached yet
                log(f"view skipped: {body.splitlines()[0][:80]} -> {str(e)[:300]}")
    log("views refreshed")


def main():
    ds = bigquery.Dataset(DS)
    ds.location = LOCATION
    client.create_dataset(ds, exists_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="bqload-"))
    summary, complete = {}, True
    try:
        for table, folder in SOURCES.items():
            rows, finished = load_folder(table, folder, tmp)
            summary[table] = rows
            complete &= finished
            if not finished:
                break
        if complete and not out_of_time():
            summary["v1 (once)"] = load_v1(tmp)
        if os.environ.get("BQ_REFLAG") == "1":
            reflag()
        make_views()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"done: {summary}; {'all caught up' if complete else 'more to load next run'}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(f"### YouTube BigQuery load {dt.date.today()}\n\n")
            for t, n in summary.items():
                f.write(f"- {t}: {n:,} new rows\n")
            f.write(f"\n{'All caught up.' if complete else 'Time budget reached; the next run continues.'}\n")


if __name__ == "__main__":
    sys.exit(main())

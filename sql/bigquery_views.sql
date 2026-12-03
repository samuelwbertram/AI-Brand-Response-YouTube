-- AI Brand Response - YouTube data: BigQuery views (dataset `youtube`).
-- The loader (loader/bq_load.py) runs this file after every load. {ds} = project.dataset.
-- Call-out flags come from loader/detect.py, a port of Muru's flag_ai_comments.R.
-- They are keyword matches, not yet checked by hand.

-- videos: one row per video, v2 (daily discovery) first, then the old v1 candidates
CREATE OR REPLACE VIEW `{ds}.videos` AS
WITH v2 AS (
  SELECT 'v2' AS source, video_id, company, search_query, title, channel_id, channel_title,
         SAFE_CAST(published_at AS TIMESTAMP) AS published_at
  FROM `{ds}.raw_videos` WHERE TRUE
  QUALIFY ROW_NUMBER() OVER (PARTITION BY video_id ORDER BY discovered_at) = 1),
v1 AS (
  SELECT 'v1' AS source, video_id, company, search_query, title, channel_id, channel_title,
         SAFE_CAST(published_at AS TIMESTAMP) AS published_at
  FROM `{ds}.raw_v1_videos` WHERE video_id NOT IN (SELECT video_id FROM v2)
  QUALIFY ROW_NUMBER() OVER (PARTITION BY video_id) = 1)
SELECT * FROM v2 UNION ALL SELECT * FROM v1;

-- comments: one row per comment, its latest observation and latest text, v2 first, then v1
CREATE OR REPLACE VIEW `{ds}.comments` AS
WITH o AS (
  SELECT * FROM `{ds}.raw_comment_obs` WHERE TRUE
  QUALIFY ROW_NUMBER() OVER (PARTITION BY comment_id ORDER BY scraped_at DESC) = 1),
t AS (
  SELECT * FROM `{ds}.raw_comment_text` WHERE TRUE
  QUALIFY ROW_NUMBER() OVER (PARTITION BY comment_id ORDER BY comment_updated_at DESC, first_seen_at DESC) = 1),
v2 AS (
  SELECT 'v2' AS source, o.video_id, o.comment_id, o.parent_comment_id,
         SAFE_CAST(CAST(o.is_reply AS STRING) AS BOOL) AS is_reply,
         o.author_display_name AS author, o.author_channel_id,
         SAFE_CAST(o.comment_published_at AS TIMESTAMP) AS published_at,
         SAFE_CAST(o.like_count AS INT64) AS like_count,
         SAFE_CAST(o.total_reply_count AS INT64) AS reply_count,
         t.comment_text, t.ai_mention, t.accuse_video, t.ai_disclosed, t.accuse_comment,
         t.accuse_kind, t.accuse_conf, t.accuse_scope, t.accuse_rules
  FROM o LEFT JOIN t USING (comment_id)),
v1 AS (
  SELECT 'v1', video_id, comment_id, NULLIF(parent_comment_id, ''),
         LOWER(is_reply) IN ('true', '1'),
         comment_author, CAST(NULL AS STRING),
         SAFE_CAST(comment_published_at AS TIMESTAMP),
         SAFE_CAST(SAFE_CAST(comment_like_count AS FLOAT64) AS INT64),
         SAFE_CAST(SAFE_CAST(total_reply_count AS FLOAT64) AS INT64),
         comment_text, ai_mention, accuse_video, ai_disclosed, accuse_comment,
         accuse_kind, accuse_conf, accuse_scope, accuse_rules
  FROM `{ds}.raw_v1_comments`
  WHERE comment_id NOT IN (SELECT comment_id FROM v2)
  QUALIFY ROW_NUMBER() OVER (PARTITION BY comment_id) = 1)
SELECT c.*, v.company, v.channel_id AS video_channel_id, v.channel_title AS video_channel_title,
       COALESCE(c.parent_comment_id, c.comment_id) AS thread_id
FROM (SELECT * FROM v2 UNION ALL SELECT * FROM v1) c
LEFT JOIN `{ds}.videos` v USING (video_id);

-- callouts: comments calling another comment or commenter AI or a bot, linked to their target.
--   Muru's rule: a reply starting with @handle targets the latest earlier comment in the thread
--   by that handle, otherwise the thread's top-level comment. Top-level call-outs have no target.
CREATE OR REPLACE VIEW `{ds}.callouts` AS
WITH c AS (SELECT * FROM `{ds}.comments` WHERE accuse_comment),
th AS (
  SELECT comment_id, thread_id, published_at,
         LOWER(REGEXP_REPLACE(IFNULL(author, ''), r'^@', '')) AS handle
  FROM `{ds}.comments`
  WHERE thread_id IN (SELECT thread_id FROM c)),
m AS (
  SELECT c.comment_id, t.comment_id AS target_comment_id
  FROM c JOIN th t ON t.thread_id = c.thread_id AND t.comment_id != c.comment_id
                  AND t.published_at <= c.published_at
  WHERE c.is_reply AND LENGTH(t.handle) > 0
    AND STARTS_WITH(LOWER(REGEXP_EXTRACT(c.comment_text, r'^\W*@(\S+)')), t.handle)
  QUALIFY ROW_NUMBER() OVER (PARTITION BY c.comment_id ORDER BY t.published_at DESC) = 1)
SELECT c.*,
       CASE WHEN m.target_comment_id IS NOT NULL THEN m.target_comment_id
            WHEN c.is_reply THEN c.parent_comment_id END AS target_comment_id,
       CASE WHEN m.target_comment_id IS NOT NULL THEN '@mention'
            WHEN c.is_reply THEN 'parent' END AS target_link
FROM c LEFT JOIN m USING (comment_id);

-- responders: replies, marked is_brand when the handle is the company name, or name + help/support/official...
--   is_creator when the reply comes from the video's own channel. is_brand is a name match, not a
--   verified brand channel: check by hand before citing.
CREATE OR REPLACE VIEW `{ds}.responders` AS
SELECT comment_id, thread_id, published_at, author, author_channel_id, comment_text, company,
       REGEXP_CONTAINS(
         REGEXP_REPLACE(LOWER(IFNULL(author, '')), r'[^a-z0-9]', ''),
         CONCAT('^', REGEXP_REPLACE(LOWER(IFNULL(company, '#')), r'[^a-z0-9]', ''),
                '(help|support|official|news|us|usa|inc|tv|cares|care|global|corp|co|team|hq)?$')) AS is_brand,
       author_channel_id IS NOT NULL AND author_channel_id = video_channel_id AS is_creator
FROM `{ds}.comments`
WHERE is_reply;

-- like_paths: v2 panel comments, likes and replies at the first pull (d0) and each re-poll
CREATE OR REPLACE VIEW `{ds}.like_paths` AS
SELECT comment_id, ANY_VALUE(video_id) AS video_id,
       MAX(IF(poll_label = 'd0', like_count, NULL)) AS likes_d0,
       MAX(IF(poll_label = 'd1', like_count, NULL)) AS likes_d1,
       MAX(IF(poll_label = 'd2', like_count, NULL)) AS likes_d2,
       MAX(IF(poll_label = 'd3', like_count, NULL)) AS likes_d3,
       MAX(IF(poll_label = 'd7', like_count, NULL)) AS likes_d7,
       MAX(IF(poll_label = 'd14', like_count, NULL)) AS likes_d14,
       MAX(IF(poll_label = 'd30', like_count, NULL)) AS likes_d30,
       MAX(IF(poll_label = 'd60', like_count, NULL)) AS likes_d60,
       MAX(IF(poll_label = 'd0', SAFE_CAST(total_reply_count AS INT64), NULL)) AS replies_d0,
       MAX(IF(poll_label = 'd1', SAFE_CAST(total_reply_count AS INT64), NULL)) AS replies_d1,
       MAX(IF(poll_label = 'd2', SAFE_CAST(total_reply_count AS INT64), NULL)) AS replies_d2,
       MAX(IF(poll_label = 'd3', SAFE_CAST(total_reply_count AS INT64), NULL)) AS replies_d3,
       MAX(IF(poll_label = 'd7', SAFE_CAST(total_reply_count AS INT64), NULL)) AS replies_d7,
       MAX(IF(poll_label = 'd14', SAFE_CAST(total_reply_count AS INT64), NULL)) AS replies_d14,
       MAX(IF(poll_label = 'd30', SAFE_CAST(total_reply_count AS INT64), NULL)) AS replies_d30,
       MAX(IF(poll_label = 'd60', SAFE_CAST(total_reply_count AS INT64), NULL)) AS replies_d60
FROM `{ds}.raw_comment_obs`
WHERE pull_mode IN ('first_pull', 'repoll_time')
GROUP BY comment_id

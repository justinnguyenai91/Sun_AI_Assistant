-- replay_export.sql -- read-only export of real chat turns for offline replay.
--
-- Usage (one JSON object per line on stdout):
--   psql -v exclude_ilike='%test%,%bot%' -At -f Tools/replay_export.sql > turns.jsonl
--
-- Each row is one user turn plus the next assistant turn in the same
-- conversation (its stored response_json / execution_plan / result_rows).
-- Accounts matching any comma-separated ILIKE pattern in the psql variable
-- exclude_ilike are left out; no account name is stored in this file.
WITH params AS (
    SELECT string_to_array(:'exclude_ilike', ',') AS pats
)
SELECT row_to_json(o)
FROM (
    SELECT
        m.id AS message_id,
        m.conversation_id AS conversation_id,
        c.session_id AS session_id,
        c.user_id AS user_id,
        c.factory_code AS factory_code,
        c.locale AS locale,
        m.content AS question,
        m.query_type AS query_type,
        m.entity AS entity,
        m.created_at AS created_at,
        m.request_id AS request_id,
        an.assistant AS assistant
    FROM messages m
    JOIN conversations c ON c.id = m.conversation_id
    LEFT JOIN LATERAL (
        SELECT json_build_object(
            'content', a.content,
            'response_json', a.response_json,
            'execution_plan', a.execution_plan,
            'result_rows', a.result_rows,
            'created_at', a.created_at,
            'request_id', a.request_id
        ) AS assistant
        FROM messages a
        WHERE a.conversation_id = m.conversation_id
          AND a.role = 'assistant'
          AND (a.created_at, a.id) > (m.created_at, m.id)
        ORDER BY a.created_at, a.id
        LIMIT 1
    ) an ON true
    CROSS JOIN params p
    WHERE m.role = 'user'
      AND NOT EXISTS (
          SELECT 1
          FROM unnest(p.pats) AS pat
          WHERE btrim(pat) <> ''
            AND c.user_id ILIKE btrim(pat)
      )
    ORDER BY m.conversation_id, m.created_at, m.id
) o;

-- Khao sat nguoi dung Sun (B45). Schema rieng `khaosat` trong sun_postgres (khong dung sun_dw).
-- Chi chay khi goi ro Khaosat.db.tao_schema(conn): API khong tu tao bang de khong lo tay tao schema tren DB sai.
-- Chu san pham chot: KHONG luu email / so dien thoai -> khong co cot nao cho hai thu do; chu tu go da che o db.che().
CREATE SCHEMA IF NOT EXISTS khaosat;

-- Moi vong mot link_key. B49b: link tron (khong ?k=) vao vong DANG MO mo sau cung; link cu ?k=<link_key> van
-- chay (vao dung vong do). Lam tiep bai theo token, vong lay tu bai.
CREATE TABLE IF NOT EXISTS khaosat.round (
    id         serial PRIMARY KEY,
    name       text NOT NULL,
    opened_at  timestamptz NOT NULL DEFAULT now(),
    closed_at  timestamptz,
    link_key   text NOT NULL UNIQUE
);

-- token la khoa lam tiep bai (B46 giu trong localStorage); id noi bo khong ra ngoai de khong doan duoc bai nguoi khac.
CREATE TABLE IF NOT EXISTS khaosat.respondent (
    id          bigserial PRIMARY KEY,
    token       uuid NOT NULL UNIQUE,
    round_id    integer NOT NULL REFERENCES khaosat.round(id),
    name        text NOT NULL,
    job_title   text NOT NULL,
    level       text NOT NULL,
    factory     text NOT NULL,   -- B49b: mot hoac nhieu nha may, noi phay theo thu tu YAML ("TMS,DJVN")
    lang        text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- item: '' voi cau thuong; voi cau repeat_for top3 (K1-CACH-LAY) la id cau need3 dang hoi lai.
-- Khoa chinh (nguoi, cau, muc) -> autosave gui lai bao nhieu lan cung chi mot dong (ON CONFLICT DO UPDATE).
CREATE TABLE IF NOT EXISTS khaosat.answer (
    respondent_id  bigint NOT NULL REFERENCES khaosat.respondent(id),
    question_id    text NOT NULL,
    item           text NOT NULL DEFAULT '',
    value_num      numeric,
    value_text     text,
    answered_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (respondent_id, question_id, item)
);

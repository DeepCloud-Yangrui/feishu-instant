-- V2.1 R2 即时调度专用新库，不对历史数据库执行。
-- 只保存归属、受控资源代号、日期、状态和引用。禁止记录消息原文、图片和凭证。
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
BEGIN;
CREATE TABLE messages (
    id INTEGER PRIMARY KEY,
    tenant TEXT NOT NULL,
    app TEXT NOT NULL,
    chat TEXT NOT NULL,
    actor TEXT NOT NULL,
    mid TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'chat' CHECK (source='chat'),
    received_at INTEGER NOT NULL,
    decision TEXT NOT NULL,
    UNIQUE (tenant,app,mid)
);
CREATE TABLE jobs (
    id TEXT PRIMARY KEY NOT NULL,
    origin INTEGER NOT NULL UNIQUE REFERENCES messages(id),
    skill TEXT NOT NULL CHECK(skill IN ('weekly','sales','compare')),
    scope TEXT NOT NULL CHECK(scope IN ('team','store_a')),
    anchor TEXT NOT NULL,  -- 原消息所在北京时间自然日
    lane TEXT NOT NULL CHECK(lane IN ('read','analysis')),
    state TEXT NOT NULL CHECK(state IN
        ('QUEUED','RUNNING','SUCCEEDED','NO_DATA','FAILED','CANCELLED','DENIED')),
    attempt INTEGER NOT NULL DEFAULT 0 CHECK(attempt >= 0),
    lease_until INTEGER,
    result_ref TEXT,
    CHECK ((state='RUNNING' AND lease_until IS NOT NULL AND attempt>0)
        OR (state<>'RUNNING' AND lease_until IS NULL)),
    CHECK ((skill='weekly' AND scope='team' AND lane='read')
        OR (skill='sales' AND scope='store_a' AND lane='read')
        OR (skill='compare' AND scope='store_a' AND lane='analysis'))
);
CREATE INDEX queue_idx ON jobs(lane,state,origin);
CREATE TABLE outbox (
    id INTEGER PRIMARY KEY,
    origin INTEGER NOT NULL REFERENCES messages(id),
    kind TEXT NOT NULL CHECK(kind IN ('ACCEPTED','FINAL','CONTROL')),
    code TEXT NOT NULL,
    reply_uuid TEXT NOT NULL UNIQUE,
    delivery TEXT NOT NULL DEFAULT 'PENDING'
        CHECK(delivery IN ('PENDING','SENDING','SENT','REVIEW','SKIPPED')),
    remote_id TEXT,
    UNIQUE(origin,kind)
);
CREATE INDEX send_idx ON outbox(delivery,id);
COMMIT;

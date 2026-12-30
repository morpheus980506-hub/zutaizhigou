CREATE SCHEMA IF NOT EXISTS zc_lab;
CREATE TABLE IF NOT EXISTS zc_lab.events (
 event_id uuid PRIMARY KEY,
 gateway_id text NOT NULL,
 device_id text NOT NULL,
 sequence bigint NOT NULL CHECK (sequence >= 0),
 source_at timestamptz NOT NULL,
 received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 payload jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS events_source_time ON zc_lab.events (source_at DESC);
CREATE TABLE IF NOT EXISTS zc_lab.readings (
 event_id uuid NOT NULL REFERENCES zc_lab.events(event_id),
 device_id text NOT NULL,
 tag text NOT NULL,
 value double precision NOT NULL,
 unit text NOT NULL,
 quality text NOT NULL CHECK (quality IN ('good','bad','uncertain')),
 source_at timestamptz NOT NULL,
 alarm boolean,
 PRIMARY KEY (event_id, tag)
);
CREATE INDEX IF NOT EXISTS readings_time ON zc_lab.readings(device_id, tag, source_at DESC);
CREATE TABLE IF NOT EXISTS zc_lab.latest (
 device_id text NOT NULL,
 tag text NOT NULL,
 event_id uuid NOT NULL REFERENCES zc_lab.events(event_id),
 value double precision NOT NULL,
 unit text NOT NULL,
 quality text NOT NULL CHECK (quality IN ('good','bad','uncertain')),
 source_at timestamptz NOT NULL,
 sequence bigint NOT NULL,
 alarm boolean,
 PRIMARY KEY (device_id, tag)
);
CREATE TABLE IF NOT EXISTS zc_lab.rejected (
 digest text PRIMARY KEY,
 reason text NOT NULL,
 occurrences bigint NOT NULL DEFAULT 1,
 last_seen timestamptz NOT NULL DEFAULT clock_timestamp()
);

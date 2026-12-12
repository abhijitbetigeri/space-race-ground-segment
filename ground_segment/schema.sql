-- Ground segment store. Every table that holds stream data is keyed so that
-- replaying the same packet (WebSocket replay, HTTP backfill) changes nothing.
-- Times are unix seconds (REAL).

CREATE TABLE IF NOT EXISTS stream_cursor (
    id              INTEGER PRIMARY KEY CHECK (id = 1),
    stream_epoch    INTEGER NOT NULL DEFAULT 0,
    last_seq        INTEGER NOT NULL DEFAULT 0,
    updated_at      REAL,
    last_packet_at  REAL
);

CREATE TABLE IF NOT EXISTS stream_packets (
    stream_epoch  INTEGER NOT NULL,
    seq           INTEGER NOT NULL,
    tick          INTEGER NOT NULL,
    kind          TEXT    NOT NULL,
    payload_json  TEXT    NOT NULL,
    received_at   REAL    NOT NULL,
    PRIMARY KEY (stream_epoch, seq)
);
CREATE INDEX IF NOT EXISTS idx_packets_kind_tick ON stream_packets (stream_epoch, kind, tick DESC);

-- telemetry_pulse: one row per tick.
CREATE TABLE IF NOT EXISTS telemetry (
    stream_epoch                 INTEGER NOT NULL,
    tick                         INTEGER NOT NULL,
    seq                          INTEGER NOT NULL,
    cash                         REAL,
    credit_debt                  REAL,
    beamed_power_revenue_usd     REAL,
    orbital_compute_revenue_usd  REAL,
    home_spaceport_id            TEXT,
    weather_clearance            TEXT,
    wind_shear_ms                REAL,
    cloud_cover                  REAL,
    lightning_risk               REAL,
    next_clear_eta_ticks         INTEGER,
    in_transit_count             INTEGER,
    command_queue_len            INTEGER,
    assembly_count               INTEGER,
    raw_json                     TEXT NOT NULL,
    received_at                  REAL NOT NULL,
    PRIMARY KEY (stream_epoch, tick)
);

-- action_receipt
CREATE TABLE IF NOT EXISTS action_receipts (
    stream_epoch          INTEGER NOT NULL,
    seq                   INTEGER NOT NULL,
    tick                  INTEGER NOT NULL,
    ok                    INTEGER,
    summary               TEXT,
    created_id            TEXT,
    command_id            TEXT,
    target_node           TEXT,
    queued_for_pass_tick  INTEGER,
    execute_tick          INTEGER,
    raw_json              TEXT NOT NULL,
    received_at           REAL NOT NULL,
    PRIMARY KEY (stream_epoch, seq)
);
CREATE INDEX IF NOT EXISTS idx_receipts_tick ON action_receipts (stream_epoch, tick);
CREATE INDEX IF NOT EXISTS idx_receipts_created ON action_receipts (created_id);

-- command_queued
CREATE TABLE IF NOT EXISTS command_queue (
    stream_epoch          INTEGER NOT NULL,
    seq                   INTEGER NOT NULL,
    tick                  INTEGER NOT NULL,
    command_id            TEXT,
    target_node           TEXT,
    queued_tick           INTEGER,
    queued_for_pass_tick  INTEGER,
    execute_tick          INTEGER,
    raw_json              TEXT NOT NULL,
    received_at           REAL NOT NULL,
    PRIMARY KEY (stream_epoch, seq)
);

-- recon_geoscan: one row per cell.
CREATE TABLE IF NOT EXISTS geoscan_cells (
    stream_epoch       INTEGER NOT NULL,
    body_id            TEXT    NOT NULL,
    lat_deg            REAL    NOT NULL,
    lon_deg            REAL    NOT NULL,
    scanned_tick       INTEGER NOT NULL,
    seq                INTEGER NOT NULL,
    noise_sigma        REAL,
    grades_json        TEXT,
    terrain_slope_deg  REAL,
    boulder_hazard     REAL,
    horizon_sun_mask   REAL,
    co2_atm_available  INTEGER,
    raw_json           TEXT NOT NULL,
    PRIMARY KEY (stream_epoch, body_id, lat_deg, lon_deg, scanned_tick)
);

-- assay_discovery
CREATE TABLE IF NOT EXISTS assays (
    stream_epoch       INTEGER NOT NULL,
    seq                INTEGER NOT NULL,
    tick               INTEGER NOT NULL,
    node_id            TEXT,
    survey_level       INTEGER,
    direct_survey      INTEGER,
    deposits_json      TEXT,
    discovered_quirk   TEXT,
    raw_json           TEXT NOT NULL,
    received_at        REAL NOT NULL,
    PRIMARY KEY (stream_epoch, seq)
);

-- flight_playback: raw_json keeps the whole packet, including the trace.
CREATE TABLE IF NOT EXISTS flight_logs (
    stream_epoch          INTEGER NOT NULL,
    flight_id             TEXT    NOT NULL,
    seq                   INTEGER NOT NULL,
    tick                  INTEGER NOT NULL,
    assembly_id           TEXT,
    phase                 TEXT,
    outcome               TEXT,
    diagnostic            TEXT,
    achieved_apoapsis_m   REAL,
    achieved_periapsis_m  REAL,
    raw_json              TEXT NOT NULL,
    received_at           REAL NOT NULL,
    PRIMARY KEY (stream_epoch, flight_id)
);
CREATE INDEX IF NOT EXISTS idx_flights_assembly ON flight_logs (stream_epoch, assembly_id, seq DESC);

-- order_fill
CREATE TABLE IF NOT EXISTS order_fills (
    stream_epoch  INTEGER NOT NULL,
    seq           INTEGER NOT NULL,
    tick          INTEGER NOT NULL,
    trade_id      TEXT,
    node_id       TEXT,
    commodity     TEXT,
    buyer_id      TEXT,
    seller_id     TEXT,
    price         REAL,
    quantity      REAL,
    raw_json      TEXT NOT NULL,
    received_at   REAL NOT NULL,
    PRIMARY KEY (stream_epoch, seq)
);

-- event
CREATE TABLE IF NOT EXISTS events (
    stream_epoch  INTEGER NOT NULL,
    seq           INTEGER NOT NULL,
    tick          INTEGER NOT NULL,
    severity      TEXT,
    category      TEXT,
    message       TEXT,
    raw_json      TEXT NOT NULL,
    received_at   REAL NOT NULL,
    PRIMARY KEY (stream_epoch, seq)
);

-- dm_received
CREATE TABLE IF NOT EXISTS dms (
    stream_epoch  INTEGER NOT NULL,
    seq           INTEGER NOT NULL,
    tick          INTEGER NOT NULL,
    message_id    TEXT,
    sender_id     TEXT,
    recipient_id  TEXT,
    topic         TEXT,
    body          TEXT,
    raw_json      TEXT NOT NULL,
    received_at   REAL NOT NULL,
    PRIMARY KEY (stream_epoch, seq)
);

-- Epoch resets and ranges the server evicted before we could read them.
CREATE TABLE IF NOT EXISTS stream_gaps (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    stream_epoch  INTEGER NOT NULL,
    kind          TEXT    NOT NULL,          -- 'evicted' | 'epoch_reset'
    from_seq      INTEGER,
    to_seq        INTEGER,
    detail_json   TEXT,
    recorded_at   REAL    NOT NULL
);

-- Frames we could not parse or project; nothing received is thrown away.
CREATE TABLE IF NOT EXISTS bad_frames (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    reason       TEXT NOT NULL,
    raw          TEXT NOT NULL,
    received_at  REAL NOT NULL
);

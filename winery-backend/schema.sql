-- Winery AI Analyst: consolidated database schema (alcohol vertical).
--
-- Apply once to a fresh database as the owner role:
--     createdb winery_demo
--     psql "postgresql://<owner>@localhost:5432/winery_demo" -f schema.sql
--
-- Creates: core tables (sessions, events), tenant tables (club_members,
-- products, orders, shipments) protected by row-level security, operator
-- tables (ip_quota, leads), and the non-privileged `demo_app` role the API
-- connects as. Row-level security plus a NOSUPERUSER/NOBYPASSRLS role is the
-- isolation spine: every tenant row is filtered by the app.session_id GUC.

BEGIN;

-- ============================================================
-- Core: sessions + events (operator tables, no RLS).
-- ============================================================

-- One row per demo visit.
CREATE TABLE IF NOT EXISTS sessions (
    id            UUID        PRIMARY KEY,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_active   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    vertical      TEXT        NOT NULL,
    referrer_tag  TEXT,
    country       TEXT,
    expires_at    TIMESTAMPTZ NOT NULL,
    ip            INET
);
CREATE INDEX IF NOT EXISTS sessions_expires_at_idx ON sessions (expires_at);
CREATE INDEX IF NOT EXISTS sessions_ip_idx         ON sessions (ip);

-- Every question asked, SQL executed, error, and token-usage record.
CREATE TABLE IF NOT EXISTS events (
    id          BIGSERIAL   PRIMARY KEY,
    session_id  UUID        NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ts          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    type        TEXT        NOT NULL,
    payload     JSONB       NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS events_session_id_ts_idx   ON events (session_id, ts);
CREATE INDEX IF NOT EXISTS events_session_type_ts_idx ON events (session_id, type, ts);

-- ============================================================
-- Tenant data (alcohol vertical). Generalized across wine / beer / spirit
-- producers. Every table is session-scoped and RLS-isolated below.
-- ============================================================

CREATE TABLE IF NOT EXISTS club_members (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,

    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    email           TEXT NOT NULL,
    phone           TEXT,

    tier            TEXT NOT NULL CHECK (tier IN ('standard', 'reserve', 'founder')),
    status          TEXT NOT NULL CHECK (status IN ('active', 'paused', 'cancelled')),

    joined_at       TIMESTAMPTZ NOT NULL,
    cancelled_at    TIMESTAMPTZ,
    paused_until    DATE,

    shipping_state  TEXT NOT NULL,
    shipping_city   TEXT,

    notes           TEXT,

    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS club_members_session_idx        ON club_members (session_id);
CREATE INDEX IF NOT EXISTS club_members_session_status_idx ON club_members (session_id, status);
CREATE INDEX IF NOT EXISTS club_members_session_joined_idx ON club_members (session_id, joined_at);

CREATE TABLE IF NOT EXISTS products (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,

    sku             TEXT NOT NULL,
    name            TEXT NOT NULL,

    type            TEXT NOT NULL CHECK (type IN ('wine', 'beer', 'spirit')),
    category        TEXT,
    subtype         TEXT,

    vintage         INTEGER,
    abv             NUMERIC(4,2),
    volume_ml       INTEGER,
    unit            TEXT CHECK (unit IN ('bottle', 'can', 'keg', 'growler')),

    price           NUMERIC(8,2) NOT NULL,
    stock_units     INTEGER NOT NULL DEFAULT 0,

    released_at     DATE,

    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    UNIQUE (session_id, sku)
);
CREATE INDEX IF NOT EXISTS products_session_idx         ON products (session_id);
CREATE INDEX IF NOT EXISTS products_session_type_idx    ON products (session_id, type);
CREATE INDEX IF NOT EXISTS products_session_subtype_idx ON products (session_id, subtype);

CREATE TABLE IF NOT EXISTS orders (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,

    member_id       UUID REFERENCES club_members(id),
    channel         TEXT NOT NULL CHECK (channel IN ('onsite', 'dtc_web', 'club_shipment', 'phone')),

    order_date      TIMESTAMPTZ NOT NULL,

    subtotal        NUMERIC(10,2) NOT NULL,
    shipping        NUMERIC(10,2) NOT NULL DEFAULT 0,
    tax             NUMERIC(10,2) NOT NULL DEFAULT 0,
    total           NUMERIC(10,2) NOT NULL,

    items           JSONB NOT NULL,

    status          TEXT NOT NULL CHECK (status IN ('paid', 'refunded', 'cancelled')),
    shipping_state  TEXT,

    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS orders_session_idx         ON orders (session_id);
CREATE INDEX IF NOT EXISTS orders_session_member_idx  ON orders (session_id, member_id);
CREATE INDEX IF NOT EXISTS orders_session_date_idx    ON orders (session_id, order_date);
CREATE INDEX IF NOT EXISTS orders_session_channel_idx ON orders (session_id, channel);

CREATE TABLE IF NOT EXISTS shipments (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,

    member_id       UUID NOT NULL REFERENCES club_members(id),
    release_name    TEXT NOT NULL,

    scheduled_date  DATE NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('scheduled', 'sent', 'skipped', 'failed')),

    total           NUMERIC(10,2) NOT NULL DEFAULT 0,
    items           JSONB NOT NULL DEFAULT '[]'::jsonb,

    sent_at         TIMESTAMPTZ,
    skip_reason     TEXT,

    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS shipments_session_idx         ON shipments (session_id);
CREATE INDEX IF NOT EXISTS shipments_session_member_idx  ON shipments (session_id, member_id);
CREATE INDEX IF NOT EXISTS shipments_session_release_idx ON shipments (session_id, release_name);
CREATE INDEX IF NOT EXISTS shipments_session_status_idx  ON shipments (session_id, status);

-- ============================================================
-- Row-level security. LLM-generated SQL runs inside a read-only transaction
-- with the app.session_id GUC set; the policy filters every row so one
-- session can never read another session's data. FORCE applies RLS even to
-- the table owner.
-- ============================================================

ALTER TABLE club_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE club_members FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS club_members_session_isolation ON club_members;
CREATE POLICY club_members_session_isolation ON club_members
    USING      (session_id::text = current_setting('app.session_id', true))
    WITH CHECK (session_id::text = current_setting('app.session_id', true));

ALTER TABLE products ENABLE ROW LEVEL SECURITY;
ALTER TABLE products FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS products_session_isolation ON products;
CREATE POLICY products_session_isolation ON products
    USING      (session_id::text = current_setting('app.session_id', true))
    WITH CHECK (session_id::text = current_setting('app.session_id', true));

ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE orders FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS orders_session_isolation ON orders;
CREATE POLICY orders_session_isolation ON orders
    USING      (session_id::text = current_setting('app.session_id', true))
    WITH CHECK (session_id::text = current_setting('app.session_id', true));

ALTER TABLE shipments ENABLE ROW LEVEL SECURITY;
ALTER TABLE shipments FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS shipments_session_isolation ON shipments;
CREATE POLICY shipments_session_isolation ON shipments
    USING      (session_id::text = current_setting('app.session_id', true))
    WITH CHECK (session_id::text = current_setting('app.session_id', true));

-- ============================================================
-- Operator tables: per-IP rate limit + lead capture (no RLS, backend-only).
-- ============================================================

CREATE TABLE IF NOT EXISTS ip_quota (
    ip                INET        PRIMARY KEY,
    day_count         INT         NOT NULL DEFAULT 0,
    day_window_start  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    first_seen        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS leads (
    id            BIGSERIAL   PRIMARY KEY,
    email         TEXT        NOT NULL,
    name          TEXT,
    ip            INET,
    source        TEXT,                         -- referrer_tag from the URL
    slack_status  TEXT,                         -- pending | sent | failed | NULL
    captured_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    notes         TEXT
);
CREATE INDEX IF NOT EXISTS leads_email_idx       ON leads (email);
CREATE INDEX IF NOT EXISTS leads_captured_at_idx ON leads (captured_at DESC);
-- Idempotency: same email + same source collapses into one row.
CREATE UNIQUE INDEX IF NOT EXISTS leads_email_source_uniq ON leads (email, COALESCE(source, ''));
CREATE INDEX IF NOT EXISTS leads_slack_status_idx ON leads (slack_status) WHERE slack_status IS NOT NULL;

-- ============================================================
-- Application role: demo_app (NOSUPERUSER, NOBYPASSRLS).
-- Postgres bypasses RLS for superusers and for any BYPASSRLS role, so the
-- API must run as a vanilla role for session isolation to hold. The backend
-- boots with a startup assertion that this role cannot bypass RLS.
-- ============================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'demo_app') THEN
        CREATE ROLE demo_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO demo_app;

-- Sessions / events: backend needs read + write (cleanup, logging).
GRANT SELECT, INSERT, UPDATE, DELETE ON sessions TO demo_app;
GRANT SELECT, INSERT                 ON events   TO demo_app;

-- Tenant tables: backend seeds with INSERT/UPDATE/DELETE; LLM queries are
-- SELECT inside a READ ONLY transaction (writes rejected by the transaction).
GRANT SELECT, INSERT, UPDATE, DELETE ON club_members TO demo_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON products     TO demo_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON orders       TO demo_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON shipments    TO demo_app;

-- Operator tables.
GRANT SELECT, INSERT, UPDATE ON ip_quota TO demo_app;
GRANT SELECT, INSERT, UPDATE ON leads    TO demo_app;

-- Sequences for BIGSERIAL inserts (events, leads), now and in the future.
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO demo_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO demo_app;

COMMIT;

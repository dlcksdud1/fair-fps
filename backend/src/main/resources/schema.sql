CREATE TABLE IF NOT EXISTS security_events (
  id BIGSERIAL PRIMARY KEY,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  mode VARCHAR(16) NOT NULL,
  player_id VARCHAR(64),
  event_type VARCHAR(64) NOT NULL,
  detail VARCHAR(512) NOT NULL,
  ip_address INET
);

CREATE TABLE IF NOT EXISTS player_sessions (
  session_id VARCHAR(32) PRIMARY KEY,
  token_hash CHAR(64) UNIQUE NOT NULL,
  display_name VARCHAR(24) NOT NULL,
  issued_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  last_seen TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  last_ip INET,
  banned_at TIMESTAMPTZ,
  ban_reason VARCHAR(512)
);

CREATE TABLE IF NOT EXISTS ip_bans (
  ip_address INET PRIMARY KEY,
  banned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  reason VARCHAR(512) NOT NULL,
  created_by_session_id VARCHAR(32)
);

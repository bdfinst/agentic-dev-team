-- Nightly maintenance for sessions, audit entries and dormant users.

CREATE TABLE users (
  id integer PRIMARY KEY,
  email varchar(120) NOT NULL,
  status varchar(16) NOT NULL,
  last_login_at timestamp NULL
);

CREATE TABLE sessions (
  id integer PRIMARY KEY,
  user_id integer NOT NULL,
  token varchar(64) NOT NULL,
  expires_at timestamp NOT NULL,
  revoked_at timestamp NULL
);

CREATE TABLE sessions_archive (
  id integer PRIMARY KEY,
  user_id integer NULL,
  token varchar(64) NOT NULL,
  expires_at timestamp NOT NULL,
  revoked_at timestamp NULL
);

CREATE TABLE audit_log (
  id integer PRIMARY KEY,
  actor varchar(40) NOT NULL,
  action varchar(40) NOT NULL,
  created_at timestamp NOT NULL
);

CREATE TABLE audit_archive (
  id integer PRIMARY KEY,
  actor varchar(40) NOT NULL,
  action varchar(40) NOT NULL,
  created_at timestamp NOT NULL
);

-- Archive expired sessions before they are purged.
INSERT INTO sessions_archive (id, user_id, token, expires_at, revoked_at)
SELECT id, user_id, token, expires_at, revoked_at FROM sessions WHERE expires_at < '2026-01-01';

-- Archive old audit entries.
INSERT INTO audit_archive (id, actor, action, created_at)
SELECT id, actor, action, created_at FROM audit_log WHERE created_at < '2025-01-01';

-- Purge expired sessions.
DELETE FROM sessions WHERE expires_at < '2026-01-01';

-- Purge archived audit entries.
DELETE FROM audit_log WHERE created_at < '2025-01-01';

-- Mark users that have not logged in this year as dormant.
UPDATE users SET status = 'dormant' WHERE last_login_at < '2026-01-01';

-- Revoke the sessions of one user.
UPDATE sessions SET revoked_at = '2026-01-02 02:00:00' WHERE revoked_at IS NULL AND user_id = 4;

-- Log this run in the audit table.
INSERT INTO audit_log (id, actor, action, created_at) VALUES (9001, 'nightly-job', 'purge-sessions', '2026-01-02 02:00:00');

-- Sessions that were never archived.
SELECT s.id FROM sessions s WHERE NOT EXISTS (SELECT 1 FROM sessions_archive a WHERE a.user_id = s.user_id);

-- Sessions with their user.
SELECT s.id, u.email FROM sessions s JOIN users u ON u.id = s.user_id;

-- Dormant users.
SELECT id, email FROM users WHERE status = 'dormant';

-- Action counts.
SELECT action, COUNT(*) AS runs FROM audit_log GROUP BY action;

CREATE VIEW live_sessions AS
SELECT id, user_id, expires_at FROM sessions WHERE revoked_at IS NULL;

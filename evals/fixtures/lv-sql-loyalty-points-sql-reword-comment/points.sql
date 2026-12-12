-- Loyalty points ledger and reward redemptions.

CREATE TABLE members (
  id integer PRIMARY KEY,
  email varchar(120) NOT NULL,
  tier varchar(10) NOT NULL,
  joined_at timestamp NOT NULL,
  left_at timestamp NULL
);

CREATE TABLE point_events (
  id integer PRIMARY KEY,
  member_id integer NOT NULL,
  points integer NOT NULL,
  reason varchar(40) NOT NULL,
  earned_at timestamp NOT NULL,
  voucher_id integer NULL
);

CREATE TABLE redemptions (
  id integer PRIMARY KEY,
  member_id integer NOT NULL,
  reward_code varchar(16) NOT NULL,
  points integer NOT NULL,
  redeemed_at timestamp NOT NULL
);

CREATE TABLE redemptions_archive (
  id integer PRIMARY KEY,
  member_id integer NOT NULL,
  reward_code varchar(16) NOT NULL,
  points integer NOT NULL,
  redeemed_at timestamp NOT NULL
);

-- Archive old redemptions.
INSERT INTO redemptions_archive (id, member_id, reward_code, points, redeemed_at)
SELECT id, member_id, reward_code, points, redeemed_at FROM redemptions WHERE redeemed_at < '2025-01-01';

-- Purge old redemptions.
DELETE FROM redemptions WHERE redeemed_at < '2025-01-01';

-- Promote long-standing bronze members.
UPDATE members SET tier = 'silver' WHERE tier = 'bronze' AND joined_at < '2024-01-01';

-- Members that have not left.
SELECT id, email FROM members WHERE left_at IS NULL;

-- Members per tier.
SELECT tier, COUNT(*) AS member_count FROM members GROUP BY tier;

-- Redemptions that no voucher event points at.
SELECT r.id FROM redemptions r WHERE NOT EXISTS (SELECT 1 FROM point_events e WHERE e.voucher_id = r.id);

-- Members that earned at least one point event.
SELECT m.id, m.email FROM members m WHERE EXISTS (SELECT 1 FROM point_events e WHERE e.member_id = m.id);

-- Points earned by members.
SELECT m.email, e.points FROM members m JOIN point_events e ON e.member_id = m.id;

-- Points granted at signup.
SELECT id, points FROM point_events WHERE reason = 'signup';

-- Gift redemptions.
SELECT id, points FROM redemptions WHERE reward_code LIKE 'GIFT%';

-- One reward code.
SELECT id, points FROM redemptions WHERE reward_code = '4410';

CREATE VIEW active_members AS
SELECT id, email, tier FROM members WHERE left_at IS NULL;

-- Relationship database schema (SQLite). Applied by init_db.py; safe to re-run.

-- ---- mail index: headers only, never bodies --------------------------------
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY,
  date TEXT,            -- UTC 'YYYY-MM-DD HH:MM:SS'
  from_email TEXT, from_name TEXT, subject TEXT,
  list_id TEXT,         -- List-Id header; empty = not a mailing list
  labels TEXT,          -- X-Gmail-Labels (or folder name)
  thread_id TEXT,       -- X-GM-THRID when present (real threading), else Message-ID
  direction TEXT,       -- 'sent' if the sender is one of YOUR addresses, else 'received'
  mailbox TEXT);        -- label of the export this row came from
CREATE TABLE IF NOT EXISTS participants(
  message_id INTEGER, email TEXT, role TEXT,   -- role: from | to | cc
  name TEXT);                                  -- display name as written in that header
CREATE INDEX IF NOT EXISTS ix_part_email  ON participants(email);
CREATE INDEX IF NOT EXISTS ix_part_msg    ON participants(message_id);
CREATE INDEX IF NOT EXISTS ix_msg_from    ON messages(from_email);
CREATE INDEX IF NOT EXISTS ix_msg_thread  ON messages(thread_id);
CREATE INDEX IF NOT EXISTS ix_msg_mailbox ON messages(mailbox);

-- ---- people ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS people(
  pid INTEGER PRIMARY KEY,
  name TEXT, primary_email TEXT, org TEXT, title TEXT,
  record_type TEXT DEFAULT 'person',   -- person | org | bulk | self
  engagement TEXT,                     -- DERIVED label (Active/Recent/.../NO-CONTACT); never a taught rating
  first_seen TEXT, last_seen TEXT,
  you_emailed INTEGER DEFAULT 0,       -- RAW counts: include blasts. Do not rank on these.
  they_emailed INTEGER DEFAULT 0,
  meetings INTEGER DEFAULT 0,          -- calendar events shared
  in_phone_contacts INTEGER DEFAULT 0, -- saved in the user's phone: strong warmth signal
  phone_note TEXT,                     -- the user's own note from the contact card
  verified TEXT,                       -- 'YYYY-MM' when role confirmed on the open web
  verify_note TEXT);
CREATE TABLE IF NOT EXISTS person_emails(pid INTEGER, email TEXT, stale INTEGER DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS ux_pe_email ON person_emails(email);  -- one address, one record
CREATE INDEX IF NOT EXISTS ix_pe_pid ON person_emails(pid);
CREATE TABLE IF NOT EXISTS person_phones(pid INTEGER, phone TEXT, phone_type TEXT, source TEXT);
CREATE INDEX IF NOT EXISTS ix_pp_pid ON person_phones(pid);
CREATE TABLE IF NOT EXISTS memberships(pid INTEGER, list TEXT);

-- ---- facts with provenance -----------------------------------------------------
-- source, highest trust first:
--   user-taught > internal-evidence > observed:<channel> > web > directory:<name> > rule:<keyword>
CREATE TABLE IF NOT EXISTS tags(pid INTEGER, tag TEXT, tag_type TEXT, source TEXT);
CREATE INDEX IF NOT EXISTS ix_tags_pid ON tags(pid);

-- ---- derived caches (rebuilt by build_1to1.py) -----------------------------------
CREATE TABLE IF NOT EXISTS msg_1to1(message_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS person_1to1(pid INTEGER PRIMARY KEY, out_1to1 INTEGER, in_1to1 INTEGER, last_1to1 TEXT);

-- ---- observed behaviour from outreach the user actually sent -----------------------
CREATE TABLE IF NOT EXISTS outreach_events(
  pid INTEGER, campaign TEXT, event_type TEXT, detail TEXT, event_date TEXT, source TEXT);

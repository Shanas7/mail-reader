-- Database layout of the first version, used to test upgrading.
CREATE TABLE IF NOT EXISTS accounts(
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, username TEXT NOT NULL, host TEXT NOT NULL, port INTEGER NOT NULL,
  uidvalidity INTEGER NOT NULL DEFAULT 0, last_uid INTEGER NOT NULL DEFAULT 0, last_checked REAL);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  message_id TEXT NOT NULL, from_name TEXT NOT NULL, from_addr TEXT NOT NULL, subject TEXT NOT NULL,
  sent REAL NOT NULL, text TEXT NOT NULL, preview TEXT NOT NULL, unread INTEGER NOT NULL,
  attachments TEXT NOT NULL, codes_hidden INTEGER NOT NULL,
  grp TEXT NOT NULL, sure INTEGER NOT NULL, reasons TEXT NOT NULL, wants_reply INTEGER NOT NULL,
  due REAL, due_has_time INTEGER NOT NULL, due_kind TEXT NOT NULL, due_quote TEXT NOT NULL,
  reviewed INTEGER NOT NULL DEFAULT 0, corrected_from TEXT,
  UNIQUE(account_id, message_id));
CREATE INDEX IF NOT EXISTS messages_sent ON messages(sent);
CREATE TABLE IF NOT EXISTS sender_rules(addr TEXT PRIMARY KEY, grp TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS blocked(addr TEXT PRIMARY KEY, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY, started REAL NOT NULL, finished REAL, ok INTEGER, counts TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS steps(
  id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  at REAL NOT NULL, stage TEXT NOT NULL, level TEXT NOT NULL, detail TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
  subject, from_name, from_addr, text, content='messages', content_rowid='id', tokenize="unicode61 categories 'L* N* Co M*'");
CREATE TRIGGER IF NOT EXISTS search_add AFTER INSERT ON messages BEGIN
  INSERT INTO search(rowid, subject, from_name, from_addr, text) VALUES(new.id, new.subject, new.from_name, new.from_addr, new.text);
END;
CREATE TRIGGER IF NOT EXISTS search_remove AFTER DELETE ON messages BEGIN
  INSERT INTO search(search, rowid, subject, from_name, from_addr, text)
  VALUES('delete', old.id, old.subject, old.from_name, old.from_addr, old.text);
END;

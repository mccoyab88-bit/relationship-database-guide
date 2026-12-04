"""Seal the do-not-contact list, then prove it is sealed. Run after EVERY merge, dedupe or ingest:
a merge can silently re-attach tags to a sealed record, or create a new unsealed copy of one.

config/do_not_contact.txt holds one entry per line: an email address or an exact full name.
Every record holding a listed address, or sharing a listed name, is tagged 'no-contact',
stripped of all other tags and marked engagement='NO-CONTACT'. Exits non-zero on any leak.

Usage: python scripts/no_contact.py"""
import sys
from common import connect, read_list, name_key, no_contact_pids

con = connect(); c = con.cursor()
entries = read_list("do_not_contact.txt")
emails = {e for e in entries if "@" in e}
names = {name_key(e) for e in entries if "@" not in e} - {None}

pids = set(no_contact_pids(con))
for e in emails:
    pids |= {r[0] for r in c.execute("SELECT pid FROM person_emails WHERE email=?", (e,))}
for pid, nm in c.execute("SELECT pid,name FROM people WHERE record_type<>'self'").fetchall():
    if name_key(nm) in names:
        pids.add(pid)

stripped = 0
for pid in pids:
    stripped += c.execute("DELETE FROM tags WHERE pid=? AND tag<>'no-contact'", (pid,)).rowcount
    if not c.execute("SELECT 1 FROM tags WHERE pid=? AND tag='no-contact'", (pid,)).fetchone():
        c.execute("INSERT INTO tags(pid,tag,tag_type,source) VALUES(?,?,?,?)", (pid, "no-contact", "status", "user-taught"))
    c.execute("UPDATE people SET engagement='NO-CONTACT' WHERE pid=?", (pid,))
con.commit()
print(f"sealed records: {len(pids)} | stray tags stripped: {stripped}")

# ---- verify: no sealed record may appear in any contact view --------------------------------
leaks = []
views = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='view' AND name<>'v_no_contact'")]
for v in views:
    cols = [r[1] for r in c.execute(f"PRAGMA table_info({v})")]
    if "pid" in cols and pids:
        n = c.execute(f"SELECT COUNT(*) FROM {v} WHERE pid IN ({','.join(map(str, pids))})").fetchone()[0]
        if n:
            leaks.append(f"{v}: {n}")
if leaks:
    print("!! LEAK: sealed records visible in", leaks); sys.exit(1)
print(f"verified: 0 sealed records in {len(views)} views")

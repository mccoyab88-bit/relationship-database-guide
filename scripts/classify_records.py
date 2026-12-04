"""Sort records into person / org / bulk so that newsletters, shared inboxes and machines stop
posing as people. Dry-run by default.

  bulk : every address on the record is a role/no-reply/relay address and the user never wrote to it
  org  : a role address the user HAS written to, a display name shaped like an organisation,
         or a display name shared by 3+ records the user never wrote to (a newsletter cluster)
  person : everything else (this script only ever moves records OUT of 'person';
           moving one back is a manual correction)

Records carrying taught or verified facts, or saved in the user's phone, are never reclassified.

Usage: python scripts/classify_records.py [--apply]"""
import sys, collections
from common import connect, is_role, looks_personal, ORGWORD

APPLY = "--apply" in sys.argv
con = connect(); c = con.cursor()
protect = {r[0] for r in c.execute(
    "SELECT pid FROM tags WHERE source IN ('user-taught','web','internal-evidence') OR source LIKE 'directory:%' "
    "UNION SELECT pid FROM people WHERE in_phone_contacts=1 OR verified IS NOT NULL")}
emails = collections.defaultdict(list)
for pid, em in c.execute("SELECT pid,email FROM person_emails"):
    emails[pid].append(em)
rows = c.execute("SELECT pid,name,you_emailed FROM people WHERE record_type='person'").fetchall()

cluster = collections.Counter(r["name"].strip().lower() for r in rows if not r["you_emailed"] and r["name"])
change = {}
for r in rows:
    pid, nm, you = r["pid"], (r["name"] or "").strip(), r["you_emailed"] or 0
    if pid in protect:
        continue
    ems = emails.get(pid, [])
    all_role = bool(ems) and all(is_role(e) for e in ems)
    if all_role and you == 0:
        change[pid] = "bulk"
    elif all_role:
        change[pid] = "org"
    elif nm and "@" not in nm and (ORGWORD.search(nm) or len(nm.split()) > 5):
        change[pid] = "org"
    elif you == 0 and nm and "@" not in nm and cluster[nm.lower()] >= 3:
        change[pid] = "org"

for t, n in sorted(collections.Counter(change.values()).items()):
    print(f"  person -> {t:<5} {n:,}")
if APPLY:
    for pid, t in change.items():
        c.execute("UPDATE people SET record_type=? WHERE pid=?", (t, pid))
    con.commit()
    print("applied.", dict(c.execute("SELECT record_type, COUNT(*) FROM people GROUP BY 1").fetchall()))
else:
    print("(dry run: nothing written; re-run with --apply)")
    for pid in list(change)[:20]:
        r = c.execute("SELECT name,primary_email FROM people WHERE pid=?", (pid,)).fetchone()
        print(f"    {(r[0] or '')[:40]:40} <{r[1]}> -> {change[pid]}")

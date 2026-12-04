"""Create or extend the people table from the mail index.

One record per address to begin with; merging comes later (dedupe.py), after names are resolved.
Incremental and safe to re-run: addresses already attached to a record are left where they are,
so merges, corrections and taught facts survive a re-index or a newly added mailbox.

Usage: python scripts/build_people.py"""
import re, datetime, collections
from common import connect, read_list, clean_name, looks_personal, is_role, local_part

con = connect(); c = con.cursor()
SELF = read_list("self_emails.txt")
NOW = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

# ---- 1. the user's own record -------------------------------------------------------
me = c.execute("SELECT pid FROM people WHERE record_type='self' ORDER BY pid LIMIT 1").fetchone()
if me:
    me = me[0]
else:
    c.execute("INSERT INTO people(name,record_type) VALUES('(me)','self')"); me = c.lastrowid
for e in sorted(SELF):
    owner = c.execute("SELECT pe.pid, p.record_type FROM person_emails pe JOIN people p ON p.pid=pe.pid "
                      "WHERE pe.email=?", (e,)).fetchone()
    if owner is None:
        c.execute("INSERT INTO person_emails(pid,email) VALUES(?,?)", (me, e))
    elif owner[1] != "self":
        print(f"!! self address {e} was sitting on contact record pid {owner[0]}; moved to the self record")
        c.execute("UPDATE person_emails SET pid=? WHERE email=?", (me, e))

# ---- 2. per-address statistics (one pass; never query per address) ---------------------
stats = {}
for em, you, they, first, last in c.execute(
        """SELECT p.email,
                  SUM(CASE WHEN m.direction='sent' AND p.role IN ('to','cc') THEN 1 ELSE 0 END),
                  SUM(CASE WHEN m.direction='received' AND p.role='from' THEN 1 ELSE 0 END),
                  MIN(CASE WHEN m.date<>'' THEN m.date END),
                  MAX(CASE WHEN m.date<>'' AND m.date<=? THEN m.date END)
           FROM participants p JOIN messages m ON m.id=p.message_id GROUP BY p.email""", (NOW,)):
    stats[em] = (you or 0, they or 0, (first or "")[:10], (last or "")[:10])

names = collections.defaultdict(collections.Counter)
for em, nm, n in c.execute("SELECT email,name,COUNT(*) FROM participants WHERE COALESCE(name,'')<>'' GROUP BY 1,2"):
    nm = clean_name(nm)
    if nm and "@" not in nm and nm.lower() != local_part(em):
        names[em][nm] += n

def best_name(em):
    """Most frequent human-shaped display name; else most frequent of any shape; else from the address."""
    cands = names.get(em)
    if cands:
        personal = [(n, k) for k, n in cands.items() if looks_personal(k)]
        return max(personal)[1] if personal else cands.most_common(1)[0][0]
    m = re.match(r"^([a-z]{2,})[._]([a-z]{2,})$", local_part(em))
    if m and not is_role(em):
        return f"{m.group(1).title()} {m.group(2).title()}"      # jane.doe@ -> "Jane Doe"
    return em

# ---- 3. a record for every address not yet attached to one -----------------------------
known = {r[0] for r in c.execute("SELECT email FROM person_emails")}
new = 0
for em in stats:
    if em in known:
        continue
    c.execute("INSERT INTO people(name,primary_email,record_type) VALUES(?,?,'person')", (best_name(em), em))
    c.execute("INSERT INTO person_emails(pid,email) VALUES(?,?)", (c.lastrowid, em))
    new += 1

# ---- 4. refresh raw counts / dates / primary address for every record -------------------
by_pid = collections.defaultdict(list)
for pid, em in c.execute("SELECT pid,email FROM person_emails").fetchall():   # fetchall: cursor is reused below
    by_pid[pid].append(em)
renamed = 0
for pid, ems in by_pid.items():
    st = [(e,) + stats.get(e, (0, 0, "", "")) for e in ems]
    you, they = sum(x[1] for x in st), sum(x[2] for x in st)
    firsts, lasts = [x[3] for x in st if x[3]], [x[4] for x in st if x[4]]
    primary = max(st, key=lambda x: (not is_role(x[0]), x[4], x[1] + x[2]))[0]   # personal, then most recent
    c.execute("UPDATE people SET you_emailed=?, they_emailed=?, first_seen=?, last_seen=?, primary_email=? WHERE pid=?",
              (you, they, min(firsts) if firsts else None, max(lasts) if lasts else None, primary, pid))
    cur = c.execute("SELECT name FROM people WHERE pid=?", (pid,)).fetchone()[0] or ""
    if "@" in cur or " " not in cur.strip():                      # still an address fragment: try again
        better = best_name(primary)
        if better != cur and "@" not in better:
            c.execute("UPDATE people SET name=? WHERE pid=? AND record_type<>'self'", (better, pid)); renamed += 1
con.commit()
print(f"addresses seen: {len(stats):,} | new records: {new:,} | names recovered for existing records: {renamed:,}")
print("records:", dict(c.execute("SELECT record_type, COUNT(*) FROM people GROUP BY 1").fetchall()))
frag = c.execute("SELECT COUNT(*) FROM people WHERE record_type='person' AND (name LIKE '%@%' OR name NOT LIKE '% %')").fetchone()[0]
print(f"records still named by an address fragment: {frag:,}")

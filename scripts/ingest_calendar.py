"""Count shared calendar events per attendee from one or more .ics exports and store the total
in people.meetings. Pass ALL calendar files in one call: the column is recomputed from scratch.

Usage: python scripts/ingest_calendar.py personal.ics work.ics"""
import sys, re, collections
from common import connect, read_list

if len(sys.argv) < 2:
    sys.exit(__doc__)
SELF = read_list("self_emails.txt")
MAIL = re.compile(r"mailto:([\w.+\-']+@[\w.\-]+\.\w+)", re.I)
count = collections.Counter(); events = 0
for path in sys.argv[1:]:
    raw = re.sub(r"\r?\n[ \t]", "", open(path, encoding="utf-8", errors="replace").read())   # unfold lines
    for ev in raw.split("BEGIN:VEVENT")[1:]:
        events += 1
        for e in {m.group(1).lower() for m in MAIL.finditer(ev.split("END:VEVENT")[0])} - SELF:
            count[e] += 1
con = connect(); c = con.cursor()
owner = dict(c.execute("SELECT email,pid FROM person_emails").fetchall())
per_pid = collections.Counter(); unmatched = 0
for e, n in count.items():
    if e in owner: per_pid[owner[e]] += n
    else: unmatched += 1
c.execute("UPDATE people SET meetings=0")
c.executemany("UPDATE people SET meetings=? WHERE pid=?", [(n, pid) for pid, n in per_pid.items()])
con.commit()
print(f"{events:,} events | {len(count):,} attendee addresses | meetings set on {len(per_pid):,} people | "
      f"{unmatched:,} attendee addresses not in the database")

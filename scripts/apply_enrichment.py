"""Write web-verification results into the database. Dry-run by default.

data/enrich_results.csv columns:  pid,name,org,title,note,status
  status = verified      current org/title confirmed by a source -> overwrites org/title, sets
                         people.verified='YYYY-MM' and tag 'verified' (source 'web')
  status = needs-review  searched, but no confident match or the role visibly ended -> tag
                         'needs-review' and a note. Existing org/title are NOT touched: not finding
                         someone is not evidence that what you had was wrong.
Never add a row for a person who was not actually searched (tool error, out of credits): they would
be skipped forever. Records with user-taught facts are never overwritten by web results.

Usage: python scripts/apply_enrichment.py [--apply]"""
import sys, csv, os, datetime
from common import connect, DATA, add_tag

APPLY = "--apply" in sys.argv
STAMP = datetime.date.today().strftime("%Y-%m")
con = connect(); c = con.cursor()
taught = {r[0] for r in c.execute("SELECT pid FROM tags WHERE source='user-taught' AND tag_type IN ('role','org','correction')")}
nv = nr = protected = missing = 0
with open(os.path.join(DATA, "enrich_results.csv"), encoding="utf-8-sig", newline="") as f:
    for r in csv.DictReader(f):
        pid = int(r["pid"])
        if not c.execute("SELECT 1 FROM people WHERE pid=?", (pid,)).fetchone():
            missing += 1; continue                       # merged away since the search: harmless
        if r["status"].strip().lower() == "verified":
            if pid in taught:
                protected += 1; continue
            nv += 1
            if APPLY:
                c.execute("UPDATE people SET org=?, title=?, verified=?, verify_note=? WHERE pid=?",
                          (r["org"], r["title"], STAMP, r["note"], pid))
                c.execute("DELETE FROM tags WHERE pid=? AND tag='needs-review'", (pid,))
                add_tag(con, pid, "verified", "status", "web")
        else:
            nr += 1
            if APPLY and not c.execute("SELECT verified FROM people WHERE pid=?", (pid,)).fetchone()[0]:
                c.execute("UPDATE people SET verify_note=? WHERE pid=?", (r["note"], pid))
                add_tag(con, pid, "needs-review", "status", "web")
if APPLY:
    con.commit()
print(f"{'applied' if APPLY else '(dry run) would apply'}: {nv} verified, {nr} needs-review | "
      f"{protected} kept as user-taught | {missing} pids no longer exist")
print("verified people in database:", c.execute("SELECT COUNT(*) FROM people WHERE verified IS NOT NULL").fetchone()[0])

"""Rule-based tagging from config/taxonomy.csv, with provenance. Re-runnable: it replaces only
the tags it created itself (source 'rule:...'); taught and verified tags are never touched.

taxonomy.csv columns: keyword, tag, tag_type      (tag_type: issue | role | funder | ...)
  issue rules match against org + title + email domains + list memberships
  other rules match against org + title only (list membership says nothing about someone's job)

Rules only fire on clear evidence. People with an org or title but no matching rule are written
to data/review/tags-to-confirm.csv for the user (or a web lookup); they are not guessed.

Usage: python scripts/apply_tags.py"""
import csv, os, collections
from common import connect, out_path, CONFIG, domain, no_contact_pids

rules = []
with open(os.path.join(CONFIG, "taxonomy.csv"), encoding="utf-8-sig", newline="") as f:
    for r in csv.DictReader(f):
        if (r.get("keyword") or "").strip() and not r["keyword"].startswith("#"):
            rules.append((r["keyword"].strip().lower(), r["tag"].strip(), (r.get("tag_type") or "issue").strip()))
con = connect(); c = con.cursor()
blocked = no_contact_pids(con)
doms, lists = collections.defaultdict(set), collections.defaultdict(set)
for pid, em in c.execute("SELECT pid,email FROM person_emails"): doms[pid].add(domain(em))
for pid, l in c.execute("SELECT pid,list FROM memberships"): lists[pid].add(l or "")
c.execute("DELETE FROM tags WHERE source LIKE 'rule:%'")
n = 0; unconfirmed = []
for r in c.execute("SELECT p.pid,p.name,p.org,p.title,COALESCE(k.out_1to1,0) o FROM people p "
                   "LEFT JOIN person_1to1 k ON k.pid=p.pid WHERE p.record_type='person'").fetchall():
    if r["pid"] in blocked:
        continue
    job = f"{r['org'] or ''} {r['title'] or ''}".lower()
    wide = " ".join([job, " ".join(doms[r["pid"]]), " ".join(lists[r["pid"]])]).lower()
    seen = {t[0] for t in c.execute("SELECT tag FROM tags WHERE pid=?", (r["pid"],))}
    hit = False
    for kw, tag, typ in rules:
        if kw in (wide if typ == "issue" else job):
            hit = True
            if tag not in seen:
                c.execute("INSERT INTO tags(pid,tag,tag_type,source) VALUES(?,?,?,?)", (r["pid"], tag, typ, "rule:" + kw))
                seen.add(tag); n += 1
    if not hit and job.strip() and r["o"] >= 2:
        unconfirmed.append([r["name"], r["org"], r["title"], r["o"]])
con.commit()
with open(out_path("tags-to-confirm.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["name", "org", "title", "sent_1to1"]); w.writerows(unconfirmed)
print(f"{len(rules)} rules | {n:,} tags applied | {len(unconfirmed):,} people with a job but no tag -> tags-to-confirm.csv")

"""Print the next batch of people whose current role should be verified on the open web.

Queue = real, human-named people the user has genuinely written to (>= --min-sent 1:1 messages),
not yet verified, not already processed, ranked by genuine exchange volume.
data/enrich_results.csv is the resume token: anyone listed there is skipped, so no search is
ever repeated across sessions.

The output deliberately contains NO email addresses or phone numbers: only the name plus public
hints (known org/title, employer domain). That is all a web search may be given.

Usage: python scripts/enrich_queue.py [BATCH_NUMBER] [--size 50] [--min-sent 2]"""
import sys, csv, os, argparse
from common import connect, DATA, looks_personal, domain, CONSUMER

ap = argparse.ArgumentParser()
ap.add_argument("batch", nargs="?", type=int, default=1)
ap.add_argument("--size", type=int, default=50); ap.add_argument("--min-sent", type=int, default=2)
a = ap.parse_args()
RESULTS = os.path.join(DATA, "enrich_results.csv")
done = set()
if os.path.exists(RESULTS):
    with open(RESULTS, encoding="utf-8-sig", newline="") as f:
        done = {int(r["pid"]) for r in csv.DictReader(f) if (r.get("pid") or "").strip().isdigit()}
con = connect(); c = con.cursor()
skip = {r[0] for r in c.execute(
    "SELECT pid FROM tags WHERE tag IN ('no-contact','personal-contact','deceased','verified') "
    "OR source IN ('user-taught','web')")}
cand = []
for r in c.execute("""SELECT p.pid,p.name,p.org,p.title,p.primary_email,p.meetings,p.phone_note,
                             k.out_1to1 o, k.in_1to1 i, k.last_1to1 last
                      FROM people p JOIN person_1to1 k ON k.pid=p.pid
                      WHERE p.record_type='person' AND p.verified IS NULL
                        AND COALESCE(p.engagement,'') NOT LIKE 'NO-CONTACT%' AND k.out_1to1 >= ?""", (a.min_sent,)):
    if r["pid"] in done or r["pid"] in skip or not looks_personal(r["name"]):
        continue
    d = domain(r["primary_email"])
    cand.append((r["o"] * 2 + r["i"] + (r["meetings"] or 0) * 2, r["pid"], r["name"], r["o"], r["i"],
                 (r["last"] or "")[:10], " | ".join(x for x in (r["org"], r["title"], r["phone_note"],
                                                                 d if d not in CONSUMER else "") if x)))
cand.sort(reverse=True)
s = (a.batch - 1) * a.size
print(f"queue: {len(cand):,} people | already processed: {len(done):,} | batch {a.batch}: ranks {s + 1}-{min(s + a.size, len(cand))}")
print("rank|pid|name|sent/received 1:1|last 1:1|public hints")
for n, (score, pid, name, o, i, last, hint) in enumerate(cand[s:s + a.size], s + 1):
    print(f"{n}|{pid}|{name}|{o}/{i}|{last}|{hint[:90]}")

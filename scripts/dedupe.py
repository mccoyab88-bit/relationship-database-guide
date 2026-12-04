"""Find and merge duplicate person records. Run AFTER names are resolved (naming creates new
duplicate pairs) and again after every ingest. Dry-run by default.

Candidates: person records whose names share the same first+last key.
  corroborated   -> merged with --apply. Evidence: a shared phone number, the same address
                    local part (jane.doe@old.example / jane.doe@new.example), the same non-consumer
                    domain, or one side with no email at all (a phone-only contact card).
  uncorroborated -> written to data/review/duplicate-review.csv for a human Y/N. Same name is
                    usually the same person across a job change, but two different people who
                    share a name will be silently fused if you merge on name alone.
                    Apply the answers with:  --decisions data/review/duplicate-review.csv
Never merged: do-not-contact records; a role-address-only record with a personal one.

Usage: python scripts/dedupe.py [--apply] [--decisions FILE]"""
import sys, csv, json, re, datetime, collections, itertools
from common import (connect, out_path, name_key, looks_personal, is_role, local_part, domain,
                    CONSUMER, phone_key, no_contact_pids)

APPLY = "--apply" in sys.argv
DECISIONS = sys.argv[sys.argv.index("--decisions") + 1] if "--decisions" in sys.argv else None
con = connect(); c = con.cursor()
blocked = no_contact_pids(con)

emails, phones = collections.defaultdict(list), collections.defaultdict(set)
for pid, em in c.execute("SELECT pid,email FROM person_emails"): emails[pid].append(em)
for pid, ph in c.execute("SELECT pid,phone FROM person_phones"):
    if phone_key(ph): phones[pid].add(phone_key(ph))
traffic = {pid: (o or 0, i or 0) for pid, o, i in c.execute("SELECT pid,out_1to1,in_1to1 FROM person_1to1")}
names = dict(c.execute("SELECT pid,name FROM people WHERE record_type='person'").fetchall())

groups = collections.defaultdict(list)
for pid, nm in names.items():
    if looks_personal(nm) and name_key(nm):
        groups[name_key(nm)].append(pid)

def linked(a, b):
    if not emails[a] or not emails[b]: return "one side has no email"
    if phones[a] & phones[b]: return "shared phone"
    la = {re.sub(r"[^a-z0-9]", "", local_part(e)) for e in emails[a]}
    lb = {re.sub(r"[^a-z0-9]", "", local_part(e)) for e in emails[b]}
    if any(len(x) >= 5 for x in la & lb): return "same address local part"
    da = {domain(e) for e in emails[a]} - CONSUMER
    if da & ({domain(e) for e in emails[b]} - CONSUMER): return "same organisation domain"
    return None

def survivor(pids):
    return max(pids, key=lambda p: (sum(traffic.get(p, (0, 0))), len(emails[p]), -p))

plan, review, skipped = [], [], []          # plan: (survivor, [losers], why)
for key, pids in groups.items():
    if len(pids) < 2:
        continue
    if any(p in blocked for p in pids):
        skipped.append((key, "do-not-contact record involved")); continue
    role_only = [bool(emails[p]) and all(is_role(e) for e in emails[p]) for p in pids]
    if any(role_only) and not all(role_only):
        skipped.append((key, "role-address record vs personal record")); continue
    parent = {p: p for p in pids}
    def find(x):
        while parent[x] != x: x = parent[x]
        return x
    why = {}
    for a, b in itertools.combinations(pids, 2):
        w = linked(a, b)
        if w == "one side has no email" and len(pids) > 2:
            w = None                             # a phone-only card must not bridge two email records
        if w:
            parent[find(a)] = find(b); why[key] = w
    comps = collections.defaultdict(list)
    for p in pids: comps[find(p)].append(p)
    for members in comps.values():
        if len(members) > 1:
            s = survivor(members)
            plan.append((s, [p for p in members if p != s], why[key]))
    if len(comps) > 1:
        review.append(sorted(survivor(m) for m in comps.values()))

if DECISIONS:                                # human answers: merge rows marked Y
    plan = []
    with open(DECISIONS, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r.get("decision") or "").strip().upper().startswith("Y"):
                pids = [int(x) for x in r["pids"].split(";") if int(x) in names and int(x) not in blocked]
                if len(pids) > 1:
                    s = survivor(pids); plan.append((s, [p for p in pids if p != s], "user-taught"))
else:
    with open(out_path("duplicate-review.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["decision", "name", "pids", "addresses_by_pid", "sent_1to1_by_pid"])
        for pids in sorted(review, key=lambda ps: -sum(traffic.get(p, (0, 0))[0] for p in ps)):
            w.writerow(["", names[pids[0]], ";".join(map(str, pids)),
                        " | ".join(f"{p}: {', '.join(emails[p]) or '-'}" for p in pids),
                        " | ".join(f"{p}: {traffic.get(p, (0, 0))[0]}" for p in pids)])

print(f"same-name groups: {sum(1 for g in groups.values() if len(g) > 1)} | "
      f"merges planned: {len(plan)} | need a human decision: {len(review)} | skipped: {len(skipped)}")
for key, why in skipped[:10]: print(f"   skipped {key}: {why}")
for s, losers, why in plan[:15]: print(f"   merge {losers} -> {s}  {names.get(s)}  ({why})")

if not (APPLY or DECISIONS):
    print("(dry run: nothing written; re-run with --apply)"); sys.exit()

# ---- merge ---------------------------------------------------------------------------------
cols = [(r[1], (r[2] or "").upper()) for r in c.execute("PRAGMA table_info(people)")]
child = [t for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
         if t not in ("people", "person_1to1") and "pid" in [r[1] for r in c.execute(f"PRAGMA table_info({t})")]]
SUM = {"you_emailed", "they_emailed", "meetings"}
rollback = {"ts": datetime.datetime.now().isoformat(), "merges": []}
for s, losers, why in plan:
    srow = dict(c.execute("SELECT * FROM people WHERE pid=?", (s,)).fetchone())
    entry = {"survivor_before": srow, "why": why, "losers": []}
    upd = dict(srow)
    for lp in losers:
        lrow = dict(c.execute("SELECT * FROM people WHERE pid=?", (lp,)).fetchone())
        kids = {t: [dict(r) for r in c.execute(f"SELECT * FROM {t} WHERE pid=?", (lp,))] for t in child}
        entry["losers"].append({"row": lrow, "children": kids})
        for col, typ in cols:
            a, b = upd[col], lrow[col]
            if col in ("pid", "record_type"): continue
            if col == "name":
                if ("@" in (a or "") or " " not in (a or "").strip()) and b: upd[col] = b
            elif col in SUM: upd[col] = (a or 0) + (b or 0)
            elif "INT" in typ: upd[col] = max(a or 0, b or 0)
            elif col == "first_seen": upd[col] = min([x for x in (a, b) if x], default=None)
            elif col == "last_seen":  upd[col] = max([x for x in (a, b) if x], default=None)
            elif not (a or "").strip() and b: upd[col] = b            # fill blanks, never overwrite
        for t in child:
            c.execute(f"UPDATE {t} SET pid=? WHERE pid=?", (s, lp))
        c.execute("DELETE FROM people WHERE pid=?", (lp,))
        c.execute("DELETE FROM person_1to1 WHERE pid=?", (lp,))
    sets = ", ".join(f"{k}=?" for k in upd if k != "pid")
    c.execute(f"UPDATE people SET {sets} WHERE pid=?", [v for k, v in upd.items() if k != "pid"] + [s])
    rollback["merges"].append(entry)
c.execute("DELETE FROM tags WHERE rowid NOT IN (SELECT MIN(rowid) FROM tags GROUP BY pid, tag)")
seen = set()
for rowid, pid, ph in c.execute("SELECT rowid,pid,phone FROM person_phones ORDER BY rowid").fetchall():
    k = (pid, phone_key(ph) or ph)
    if k in seen: c.execute("DELETE FROM person_phones WHERE rowid=?", (rowid,))
    seen.add(k)
con.commit()
rb = out_path("merge-rollback-%s.json" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
json.dump(rollback, open(rb, "w", encoding="utf-8"), default=str)
print(f"merged {sum(len(l) for _, l, _ in plan)} records into {len(plan)} survivors. rollback: {rb}")
print("NOW RUN: build_1to1.py, no_contact.py, build_views.py")

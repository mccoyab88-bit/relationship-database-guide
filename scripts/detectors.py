"""Data-quality detectors. Each writes a review CSV to data/review/ and changes nothing,
except --apply-blast (see below). Run after build_1to1.py.

1. gatekeeper-review.csv    An address filed under the wrong person. Evidence: mail sent FROM the
                            address carries a display name that does not match the record's name
                            (typically an assistant's address sitting on their boss's record).
2. blast-senders-review.csv One mailbox sending under many display names: a mass-mail platform.
                            Whatever name was indexed first became a fake 'person'.
3. role-address-review.csv  A shared inbox (info@, press@) that is a named person's ONLY or
                            primary address: outreach would reach the inbox, not the person.
4. shared-phones-review.csv One phone number on 3+ people: an office switchboard, not a cell.

Usage: python scripts/detectors.py [--apply-blast]
  --apply-blast reclassifies a blast-platform record to 'bulk' ONLY when the platform address is
  its sole address and the user never wrote to it. Everything else stays for human review."""
import sys, csv, re, collections
from common import connect, out_path, name_tokens, looks_personal, is_role, local_part, phone_key

con = connect(); c = con.cursor()
def write(name, rows):
    if rows:
        with open(out_path(name), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    print(f"{len(rows):>6}  {name}")

people = {r["pid"]: r for r in c.execute("SELECT pid,name,primary_email,org,record_type FROM people")}
owner = dict(c.execute("SELECT email,pid FROM person_emails").fetchall())
n_addr = collections.Counter(owner.values())
out1 = dict(c.execute("SELECT pid,out_1to1 FROM person_1to1").fetchall())
header_names = collections.defaultdict(collections.Counter)    # address -> display names it SENDS under
for em, nm, n in c.execute("SELECT from_email,from_name,COUNT(*) FROM messages "
                           "WHERE COALESCE(from_name,'')<>'' AND COALESCE(from_email,'')<>'' GROUP BY 1,2"):
    header_names[em][nm] += n
by_name = collections.defaultdict(list)
for pid, r in people.items():
    if r["record_type"] == "person" and r["name"]:
        by_name[" ".join(sorted(name_tokens(r["name"])))].append(pid)

def name_match(a, b):
    ta, tb = set(name_tokens(a)), set(name_tokens(b))
    if not ta or not tb or ta & tb:
        return True                                   # cannot judge, or shares a token
    return any(len(x) >= 3 and len(y) >= 3 and (x.startswith(y) or y.startswith(x)) for x in ta for y in tb)

# ---- 1. gatekeepers ---------------------------------------------------------------------
gate = []
for em, pid in owner.items():
    r = people.get(pid)
    if not r or r["record_type"] != "person" or not r["name"] or em not in header_names:
        continue
    top, topn = header_names[em].most_common(1)[0]
    if name_match(r["name"], top) or re.search(r"\bvia\b|\.\.\.", top, re.I):
        continue
    lp = local_part(em)
    lp_record = any(t[:4] in lp for t in name_tokens(r["name"]) if len(t) >= 4)
    lp_header = any(t[:4] in lp for t in name_tokens(top) if len(t) >= 4)
    others = [p for p in by_name.get(" ".join(sorted(name_tokens(top))), []) if p != pid]
    if is_role(em) or not looks_personal(top):
        kind = "ROLE-OR-ORG ADDRESS on a person record"
    elif "@" in r["name"] or not looks_personal(r["name"]):
        kind = "RECORD NEEDS A NAME (header supplies it)"
    elif lp_header or others:
        kind = "GATEKEEPER: address belongs to a different named person"
    else:
        kind = "NAME MISMATCH (unclassified)"
    score = 3 * lp_header + 2 * (not lp_record) + 2 * bool(others) + (topn >= 3) + 2 * (n_addr[pid] == 1)
    gate.append({"decision": "", "score": score, "kind": kind, "pid": pid, "record_name": r["name"],
                 "address": em, "header_name": top, "header_msgs": topn,
                 "record_has_other_addresses": "Y" if n_addr[pid] > 1 else "N",
                 "header_name_exists_as_pid": ";".join(map(str, others[:3]))})
gate.sort(key=lambda x: (not x["kind"].startswith("GATEKEEPER"), -x["score"]))
write("gatekeeper-review.csv", gate)

# ---- 2. blast platforms -----------------------------------------------------------------
blast = []
for em, names in header_names.items():
    msgs = sum(names.values())
    if len(names) >= 5 and msgs >= 8 and em in owner:
        pid = owner[em]; r = people[pid]
        blast.append({"distinct_names": len(names), "messages": msgs, "address": em, "pid": pid,
                      "record_name": r["name"], "record_type": r["record_type"],
                      "sent_1to1": out1.get(pid, 0) or 0, "addresses_on_record": n_addr[pid],
                      "sample_names": " | ".join(n for n, _ in names.most_common(5))[:180]})
blast.sort(key=lambda x: -x["distinct_names"])
write("blast-senders-review.csv", blast)
if "--apply-blast" in sys.argv:
    hit = [b["pid"] for b in blast if b["record_type"] == "person" and b["addresses_on_record"] == 1 and not b["sent_1to1"]]
    c.executemany("UPDATE people SET record_type='bulk' WHERE pid=?", [(p,) for p in hit]); con.commit()
    print(f"        reclassified {len(hit)} platform-only records to 'bulk'")

# ---- 3. role address as a named person's primary / only address ---------------------------
role = [{"pid": pid, "name": r["name"], "primary_email": r["primary_email"],
         "only_address": "Y" if n_addr[pid] == 1 else "N", "sent_1to1": out1.get(pid, 0) or 0}
        for pid, r in people.items()
        if r["record_type"] == "person" and looks_personal(r["name"]) and r["primary_email"] and is_role(r["primary_email"])]
write("role-address-review.csv", sorted(role, key=lambda x: -x["sent_1to1"]))

# ---- 4. switchboard numbers ---------------------------------------------------------------
holders = collections.defaultdict(set)
for pid, ph in c.execute("SELECT pid,phone FROM person_phones"):
    if phone_key(ph): holders[phone_key(ph)].add(pid)
shared = [{"phone_last4": k[-4:], "people": len(p), "pids": ";".join(map(str, sorted(p)))}
          for k, p in holders.items() if len(p) >= 3]
write("shared-phones-review.csv", shared)

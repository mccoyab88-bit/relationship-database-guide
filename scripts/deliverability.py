"""Grade every person's email address BEFORE any bulk send, without sending or probing anything.

Evidence, strongest first:
  1. the domain cannot receive mail          (data/review/domain_status.csv from check_domains.py)
  2. the address already bounced for the user (data/review/bounced_addresses.csv from scan_bounces.py)
  3. employer revocation: the address is on an organisation's domain, but the person's VERIFIED
     current employer is a different organisation. DNS says the domain is fine and old inbound mail
     looks like proof of life, yet the mailbox died the day they left.
  4. proof of life: when that address last wrote to the user.

Verdicts (data/review/email-deliverability.csv, one row per address):
  DO NOT SEND        dead domain, no mail route, hard bounce, or employer address for a role known to have ended
  EMPLOYER MISMATCH  on a domain that is not the person's verified employer: probably revoked, verify first
  RISKY              flagged stale, or last wrote more than 3 years ago
  UNPROVEN           never wrote to the user: no evidence either way
  LIKELY OK          wrote 1-3 years ago
  SAFE               wrote within the last 12 months

--apply sets person_emails.stale=1 for DO NOT SEND rows only. EMPLOYER MISMATCH is never auto-flagged:
a second job or a board seat looks exactly like a departure.

Do NOT extend this with SMTP RCPT probing from the user's machine: large providers accept everything
at SMTP time (false 'valid'), and probing at volume gets the sender blocklisted.

Usage: python scripts/deliverability.py [--apply]"""
import sys, csv, os, re, datetime, collections
from common import connect, out_path, domain, CONSUMER, name_tokens, deaccent

APPLY = "--apply" in sys.argv
con = connect(); c = con.cursor()

def load(name, key, val):
    p = out_path(name)
    if not os.path.exists(p):
        print(f"   (no {name}: that evidence is skipped)"); return {}
    with open(p, encoding="utf-8", newline="") as f:
        return {r[key]: r[val] for r in csv.DictReader(f)}
dom_status = load("domain_status.csv", "domain", "status")
bounced = load("bounced_addresses.csv", "address", "dsn_mentions")

ORG_STOP = {"the", "of", "for", "and", "inc", "llc", "llp", "co", "corp", "company", "group", "national", "american",
            "america", "united", "states", "new", "org", "association", "center", "centre", "institute", "project",
            "foundation", "fund", "committee", "council", "office", "department", "dept", "initiative", "partners",
            "strategies", "strategy", "consulting", "solutions", "services", "global", "international", "former"}
TLD = {"com", "org", "net", "us", "io", "co", "gov", "edu", "mil", "info", "news", "me", "ai", "app", "email", "mail",
       "uk", "ca", "au", "de", "fr", "eu", "www", "mx", "smtp", "my", "e"}
def words(s):
    return [t for t in re.sub(r"[^a-z0-9]+", " ", deaccent(s or "").lower()).split() if t]

def employer_matches(org, title, dom):
    """True when the domain plausibly belongs to the person's current employer. Errs toward True:
    token equality is not enough, because of compound domains (dailyplanet.com), abbreviations
    (mit.edu) and acronyms (aclu.org)."""
    ot = [t for t in words(f"{org} {title}") if t not in ORG_STOP and len(t) > 2]
    dt = [x for p in dom.lower().split(".") if p not in TLD for x in re.split(r"[-_]", p) if x]
    if not ot or not dt:
        return True                                              # cannot judge: do not flag
    dom_flat, org_flat, all_org = "".join(dt), "".join(ot), "".join(words(f"{org} {title}"))
    if any(len(a) >= 4 and a in dom_flat for a in ot): return True          # org word inside the domain
    for b in dt:
        if len(b) >= 3 and (any(len(a) >= 4 and a.startswith(b) for a in ot) or b in all_org): return True
        if any(len(os.path.commonprefix([a, b])) >= 5 for a in ot): return True   # senator / senate
    if org_flat in dom_flat or dom_flat in org_flat or dom_flat in all_org: return True
    for toks in (ot, [t for t in words(f"{org} {title}") if t not in ("the", "of", "for", "and")]):
        acronym = "".join(t[0] for t in toks)                             # aclu.org, mit.edu
        if len(acronym) >= 2 and any(b == acronym or b.startswith(acronym) for b in dt): return True
    return False

last_in = dict(c.execute("SELECT from_email, MAX(date) FROM messages WHERE direction='received' AND date<>'' GROUP BY 1"))
sent = dict(c.execute("SELECT pid, out_1to1 FROM person_1to1"))
today = datetime.date.today()
rows = []
for r in c.execute("""SELECT p.pid,p.name,p.org,p.title,p.verified,p.verify_note,pe.email,COALESCE(pe.stale,0) stale
                      FROM people p JOIN person_emails pe ON pe.pid=p.pid
                      WHERE p.record_type='person' AND COALESCE(p.engagement,'') NOT LIKE 'NO-CONTACT%'""").fetchall():
    em, dom = r["email"], domain(r["email"])
    ds = dom_status.get(dom, "MX_OK" if dom in CONSUMER else "")
    last = (last_in.get(em) or "")[:10]
    years = (today - datetime.date.fromisoformat(last)).days / 365.25 if last else None
    mismatch = ""
    if r["verified"] and (r["org"] or "").strip() and dom and dom not in CONSUMER:
        own_name = any(t in dom.replace(".", "").replace("-", "") for t in name_tokens(r["name"]) if len(t) > 3)
        if not own_name and not employer_matches(r["org"], r["title"] or "", dom):
            note = f"{r['org']} {r['verify_note'] or ''}".lower()
            mismatch = "HIGH" if re.search(r"\(former\)|\bformer\b|\bleft\b|\buntil\b|\bended\b", note) else "MEDIUM"
    if ds in ("NXDOMAIN", "NO_MAIL"):   verdict, why = "DO NOT SEND", f"domain cannot receive mail ({ds})"
    elif em in bounced:                 verdict, why = "DO NOT SEND", "hard bounce found in the user's own mail"
    elif mismatch == "HIGH":            verdict, why = "DO NOT SEND", "employer address for a role recorded as ended"
    elif mismatch:                      verdict, why = "EMPLOYER MISMATCH", "domain is not the verified current employer"
    elif r["stale"]:                    verdict, why = "RISKY", "flagged stale"
    elif years is None:                 verdict, why = "UNPROVEN", "never wrote to the user"
    elif years <= 1:                    verdict, why = "SAFE", "wrote within 12 months"
    elif years <= 3:                    verdict, why = "LIKELY OK", "wrote 1-3 years ago"
    else:                               verdict, why = "RISKY", "last wrote more than 3 years ago"
    rows.append({"verdict": verdict, "reason": why, "pid": r["pid"], "name": r["name"], "org": r["org"] or "",
                 "address": em, "domain_status": ds, "last_wrote_to_you": last, "sent_1to1": sent.get(r["pid"], 0) or 0})
ORDER = ["DO NOT SEND", "EMPLOYER MISMATCH", "RISKY", "UNPROVEN", "LIKELY OK", "SAFE"]
rows.sort(key=lambda x: (ORDER.index(x["verdict"]), -x["sent_1to1"]))
if rows:
    with open(out_path("email-deliverability.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
count = collections.Counter(x["verdict"] for x in rows)
for v in ORDER:
    print(f"  {count[v]:>7,}  {v}")
if APPLY:
    n = sum(c.execute("UPDATE person_emails SET stale=1 WHERE email=? AND COALESCE(stale,0)=0", (x["address"],)).rowcount
            for x in rows if x["verdict"] == "DO NOT SEND")
    con.commit(); print(f"flagged stale: {n:,} addresses")
else:
    print("(dry run: stale flags not written; re-run with --apply)")

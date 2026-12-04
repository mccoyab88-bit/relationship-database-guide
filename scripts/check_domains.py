"""Check whether each email domain in the database can receive mail at all (DNS only).
No mail is sent and no mail server is contacted. Resumable: finished domains are skipped.

Requires:  pip install dnspython
Output: data/review/domain_status.csv  (domain, status)
  MX_OK      has mail servers
  A_ONLY     no MX record but the name resolves (mail may still be accepted; treat as weak)
  NO_MAIL    resolves, but publishes a null MX or has no usable mail route
  NXDOMAIN   the domain no longer exists
  ERROR      lookup failed (timeout etc.); re-run later, do not treat as dead

Usage: python scripts/check_domains.py [MAX_DOMAINS_THIS_RUN]"""
import sys, csv, os
from common import connect, out_path, domain, CONSUMER
try:
    import dns.resolver, dns.exception
except ImportError:
    sys.exit("dnspython is not installed. Run: pip install dnspython")

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 10**9
PATH = out_path("domain_status.csv")
done = {}
if os.path.exists(PATH):
    with open(PATH, encoding="utf-8", newline="") as f:
        done = {r["domain"]: r["status"] for r in csv.DictReader(f) if r["status"] != "ERROR"}
con = connect()
doms = sorted({domain(e) for (e,) in con.execute(
    "SELECT pe.email FROM person_emails pe JOIN people p ON p.pid=pe.pid WHERE p.record_type='person'")} - {""})
res = dns.resolver.Resolver(); res.timeout = 3; res.lifetime = 6

def check(d):
    try:
        mx = res.resolve(d, "MX")
        hosts = [str(r.exchange).rstrip(".") for r in mx]
        return "NO_MAIL" if hosts in ([""], ["."]) or not any(hosts) else "MX_OK"
    except dns.resolver.NXDOMAIN:
        return "NXDOMAIN"
    except dns.resolver.NoAnswer:
        try:
            res.resolve(d, "A"); return "A_ONLY"
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            return "NO_MAIL"
        except dns.exception.DNSException:
            return "ERROR"
    except dns.exception.DNSException:
        return "ERROR"

# Guard: in a sandbox without real DNS every lookup "fails", which would mark every domain dead.
try:
    res.resolve("gmail.com", "MX")
except dns.exception.DNSException:
    sys.exit("DNS lookups do not work in this environment (gmail.com has no MX here). "
             "Run this script somewhere with normal internet access; nothing was written.")

n = 0
for d in doms:
    if d in done:
        continue
    if n >= LIMIT:
        break
    done[d] = "MX_OK" if d in CONSUMER else check(d); n += 1
with open(PATH, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["domain", "status"]); w.writerows(sorted(done.items()))
import collections
print(f"{len(done):,} of {len(doms):,} domains checked:", dict(collections.Counter(done.values())))

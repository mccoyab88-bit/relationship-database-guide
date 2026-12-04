"""Find addresses that have ALREADY bounced for the user, by reading delivery-failure notices
(RFC 3464 DSNs) inside the raw mbox. No mail is sent and nothing is probed.

Resumable: scans BYTES_THIS_RUN bytes per call and keeps its position in a state file, so a huge
mbox can be processed in several short calls. Repeat until it reports 100%.

Usage: python scripts/scan_bounces.py /path/to/mail.mbox [BYTES_THIS_RUN]
Output: data/review/bounced_addresses.csv (address, dsn_mentions)"""
import re, sys, os, json, csv, collections
from common import out_path

if len(sys.argv) < 2:
    sys.exit(__doc__)
MBOX = sys.argv[1]
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 1_000_000_000
STATE = out_path("bounce_scan_state.json")
state = json.load(open(STATE)) if os.path.exists(STATE) else {}
st = state.get(MBOX, {"offset": 0})
hits = collections.Counter(state.get("hits", {}))
PATTERNS = [
    re.compile(rb"(?i)Final-Recipient:\s*rfc822;\s*<?([^\s<>@]+@[^\s<>,;]+)"),
    re.compile(rb"(?i)Original-Recipient:\s*rfc822;\s*<?([^\s<>@]+@[^\s<>,;]+)"),
    re.compile(rb"(?i)Your message wasn't delivered to\s*<?([^\s<>@]+@[^\s<>,;]+)"),
    re.compile(rb"(?im)^\s*<([^\s<>@]+@[^\s<>,;]+)>:\s*(?:host|Name service)"),
]
size = os.path.getsize(MBOX); pos = st["offset"]; end = min(size, pos + LIMIT)
CHUNK, OVERLAP, tail = 8 * 1024 * 1024, 4096, b""
with open(MBOX, "rb") as f:
    f.seek(pos)
    while pos < end:
        chunk = f.read(min(CHUNK, end - pos))
        if not chunk:
            break
        pos += len(chunk)
        buf = tail + chunk
        for p in PATTERNS:
            for m in p.finditer(buf):
                if m.end() <= len(tail):
                    continue                              # lies wholly in the overlap: counted last time
                a = m.group(1).decode("utf-8", "ignore").strip().lower().rstrip(".,;>")
                if 3 < len(a) < 120 and a.count("@") == 1:
                    hits[a] += 1
        tail = buf[-OVERLAP:]
state[MBOX] = {"offset": pos}; state["hits"] = dict(hits)
json.dump(state, open(STATE, "w"))
with open(out_path("bounced_addresses.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["address", "dsn_mentions"]); w.writerows(hits.most_common())
print(f"scanned {pos:,} / {size:,} bytes ({100 * pos / max(size, 1):.1f}%) | bounced addresses so far: {len(hits):,}")

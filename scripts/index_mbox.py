"""Stream an mbox file (any size) and index message HEADERS into messages/participants.
Bodies are never stored. Idempotent: re-running for the same label replaces that label's rows.

Usage: python scripts/index_mbox.py /path/to/All-mail.mbox personal
       (label = short name for this mailbox: personal, work, ...)

Requires config/self_emails.txt (every address the user has ever sent from, one per line).
A missing self address is the costliest mistake in this pipeline: the user's own sent mail is
then filed as 'received' and the user becomes the top-ranked contact in their own database."""
import sys, re, datetime, email.utils
from email.parser import BytesParser
from email import policy
from email.header import decode_header, make_header
from common import connect, read_list, RELAY_DOMAINS

if len(sys.argv) < 3:
    sys.exit(__doc__)
MBOX, LABEL = sys.argv[1], sys.argv[2]
SELF = read_list("self_emails.txt")
if not SELF:
    sys.exit("config/self_emails.txt is empty. List the user's own addresses first.")

con = connect(); c = con.cursor()
c.execute("PRAGMA synchronous=OFF")
old = [r[0] for r in c.execute("SELECT id FROM messages WHERE mailbox=?", (LABEL,))]
if old:
    c.executemany("DELETE FROM participants WHERE message_id=?", [(i,) for i in old])
    c.execute("DELETE FROM messages WHERE mailbox=?", (LABEL,)); con.commit()
    print(f"[reset] cleared {len(old):,} earlier '{LABEL}' rows")
mid = c.execute("SELECT COALESCE(MAX(id),0) FROM messages").fetchone()[0]

SEP = re.compile(rb"(?m)^From \S+ .*\d{4}\r?\n")   # mbox separator: "From <id> <date ending in a year>"
PARSER = BytesParser(policy=policy.compat32)      # compat32 never raises on malformed headers

def dec(v):
    try:
        return str(make_header(decode_header(str(v)))) if v else ""
    except Exception:
        return str(v or "")

def addrs(v):
    out = []
    try:
        for nm, em in email.utils.getaddresses([dec(v)]):
            em = em.strip().lower().strip("<>'\"")
            if em.count("@") == 1 and " " not in em:
                out.append((re.sub(r"\s+", " ", nm).strip()[:120], em))
    except Exception:
        pass
    return out

msgs, parts, n, n_sent = [], [], 0, 0
def flush():
    c.executemany("INSERT INTO messages(id,date,from_email,from_name,subject,list_id,labels,thread_id,"
                  "direction,mailbox) VALUES(?,?,?,?,?,?,?,?,?,?)", msgs)
    c.executemany("INSERT INTO participants(message_id,email,role,name) VALUES(?,?,?,?)", parts)
    con.commit(); msgs.clear(); parts.clear()

def handle(block):
    global mid, n, n_sent
    nl = block.find(b"\n")
    if nl < 0:
        return
    hdrs = block[nl + 1:]
    end = min([i for i in (hdrs.find(b"\n\n"), hdrs.find(b"\r\n\r\n")) if i >= 0], default=-1)
    if end >= 0:
        hdrs = hdrs[:end]
    if not hdrs.strip():
        return
    try:
        m = PARSER.parsebytes(hdrs, headersonly=True)
    except Exception:
        return
    frm = addrs(m.get("From"))
    # Mailing lists rewrite From ("Jane via Group <group@...>"): recover the real sender.
    if not frm or frm[0][1].endswith(RELAY_DOMAINS) or "mailer-daemon" in frm[0][1]:
        for h in ("X-Original-From", "X-Original-Sender", "Reply-To", "Sender"):
            alt = [a for a in addrs(m.get(h)) if not a[1].endswith(RELAY_DOMAINS)]
            if alt:
                nm = alt[0][0] or (frm[0][0] if frm else "")
                frm = [(nm, alt[0][1])]
                break
    if not frm and not m.get("Message-ID"):
        return                                    # not a real message (false separator in a body)
    fname, femail = frm[0] if frm else ("", "")
    iso = ""
    try:
        iso = email.utils.parsedate_to_datetime(m.get("Date")).astimezone(
            datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        pass
    direction = "sent" if femail in SELF else "received"
    mid += 1; n += 1; n_sent += direction == "sent"
    msgs.append((mid, iso, femail, fname, dec(m.get("Subject")).replace("\n", " ")[:300],
                 dec(m.get("List-Id"))[:120], dec(m.get("X-Gmail-Labels"))[:200],
                 (m.get("X-GM-THRID") or m.get("Message-ID") or "").strip()[:120], direction, LABEL))
    seen = set()
    if femail:
        parts.append((mid, femail, "from", fname)); seen.add(("from", femail))
    for role, hdr in (("to", "To"), ("cc", "Cc")):
        for nm, em in addrs(m.get(hdr)):
            if (role, em) not in seen:
                parts.append((mid, em, role, nm)); seen.add((role, em))
    if len(msgs) >= 2000:
        flush()

buf, CHUNK = b"", 8 * 1024 * 1024
with open(MBOX, "rb") as f:
    while True:
        chunk = f.read(CHUNK)
        if not chunk:
            break
        buf += chunk
        starts = [x.start() for x in SEP.finditer(buf)]
        if len(starts) >= 2:
            for i in range(len(starts) - 1):
                handle(buf[starts[i]:starts[i + 1]])
            buf = buf[starts[-1]:]
    starts = [x.start() for x in SEP.finditer(buf)]
    for i, s in enumerate(starts):
        handle(buf[s:starts[i + 1] if i + 1 < len(starts) else len(buf)])
flush()
print(f"indexed {n:,} messages as '{LABEL}' ({n_sent:,} sent / {n - n_sent:,} received)")
if n and n_sent == 0:
    print("!! zero SENT messages: config/self_emails.txt is probably missing an address. Fix it and re-run.")

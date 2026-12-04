"""Separate genuine one-to-one correspondence from blast traffic, then derive engagement.

Raw message counts are dominated by newsletters and campaign mail, much of which carries no
List-Id header. A message counts as genuine 1:1 only when ALL of these hold:
  - no List-Id header and no 'list' label
  - the sender's local part is not a role / no-reply alias
  - at most 3 addresses on the message (from + to + cc)
Messages to or from a role address on the contact's side are excluded too.

Creates msg_1to1 and person_1to1(pid, out_1to1, in_1to1, last_1to1), and re-derives
people.engagement. Re-run after every re-index, merge or new mailbox. Takes seconds.

IMPORTANT: in_1to1 alone is NOT a relationship. A newsletter sent from a personal-looking
address to one recipient passes every test above. Treat a contact as real only when
out_1to1 >= 1, i.e. the user wrote to them at least once.

Usage: python scripts/build_1to1.py"""
import datetime
from common import connect, is_role

con = connect(); c = con.cursor()
c.execute("PRAGMA synchronous=OFF")

n_parts = dict(c.execute("SELECT message_id, COUNT(*) FROM participants GROUP BY message_id"))
keep = [(mid,) for mid, fe, lid, lab in c.execute("SELECT id, from_email, list_id, labels FROM messages")
        if not lid and "list" not in (lab or "").lower() and not is_role(fe) and n_parts.get(mid, 99) <= 3]
c.execute("DELETE FROM msg_1to1")
c.executemany("INSERT OR IGNORE INTO msg_1to1(message_id) VALUES(?)", keep)

c.execute("DROP TABLE IF EXISTS role_addr")
c.execute("CREATE TEMP TABLE role_addr(email TEXT PRIMARY KEY)")
c.executemany("INSERT OR IGNORE INTO role_addr VALUES(?)",
              [(e,) for (e,) in c.execute("SELECT email FROM person_emails").fetchall() if is_role(e)])

c.execute("DELETE FROM person_1to1")
c.execute("""INSERT INTO person_1to1(pid, out_1to1, in_1to1, last_1to1)
  SELECT pe.pid,
         COUNT(DISTINCT CASE WHEN m.direction='sent'  THEN m.id END),
         COUNT(DISTINCT CASE WHEN m.direction<>'sent' THEN m.id END),
         MAX(m.date)
  FROM person_emails pe
  JOIN people pp      ON pp.pid = pe.pid AND pp.record_type <> 'self'
  JOIN participants p ON p.email = pe.email
  JOIN msg_1to1 k     ON k.message_id = p.message_id
  JOIN messages m     ON m.id = p.message_id
  WHERE pe.email NOT IN (SELECT email FROM role_addr)
  GROUP BY pe.pid""")

# ---- engagement: a label derived from DIRECT contact only (never from inbound-only mail) ----
today = datetime.date.today()
def label(out, meetings, last, inbound, in_phone, current):
    if out or meetings:
        if not last:
            return "Met (no email)"
        days = (today - datetime.date.fromisoformat(last[:10])).days
        if days <= 120 and (out + meetings) >= 3: return "Active"
        if days <= 270:  return "Recent"
        if days <= 550:  return "Fading"
        if days <= 1100: return "Dormant"
        return "Cold"
    if in_phone:
        return "Phone contact"
    if inbound:
        return "Ambient (inbound only)"
    return current if (current or "").startswith("Directory") else "No direct contact"
rows = c.execute("""SELECT p.pid, COALESCE(k.out_1to1,0), COALESCE(p.meetings,0), k.last_1to1,
                           COALESCE(k.in_1to1,0) + COALESCE(p.they_emailed,0), p.in_phone_contacts, p.engagement
                    FROM people p LEFT JOIN person_1to1 k ON k.pid=p.pid
                    WHERE p.record_type='person' AND COALESCE(p.engagement,'') NOT LIKE 'NO-CONTACT%'""").fetchall()
c.executemany("UPDATE people SET engagement=? WHERE pid=?", [(label(*r[1:]), r[0]) for r in rows])
con.commit()

total = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
both = c.execute("SELECT COUNT(*) FROM person_1to1 WHERE out_1to1>=1").fetchone()[0]
inbound_only = c.execute("SELECT COUNT(*) FROM person_1to1 WHERE out_1to1=0").fetchone()[0]
print(f"genuine 1:1 messages: {len(keep):,} of {total:,}")
print(f"people the user has written to 1:1: {both:,}   inbound-only (not relationships): {inbound_only:,}")
print("largest raw-vs-genuine gaps (records inflated by blast traffic):")
for r in c.execute("""SELECT p.name, p.you_emailed+p.they_emailed raw, COALESCE(k.out_1to1,0)+COALESCE(k.in_1to1,0) real
     FROM people p LEFT JOIN person_1to1 k ON k.pid=p.pid WHERE p.record_type='person'
     ORDER BY raw-real DESC LIMIT 8"""):
    print(f"   {(r[0] or '')[:36]:36} raw={r[1]:<6} genuine={r[2]}")

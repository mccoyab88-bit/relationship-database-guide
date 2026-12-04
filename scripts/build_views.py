"""(Re)build the query views. Run after any schema or data change.

Every v_* view returns real people only and excludes do-not-contact records, so ordinary
queries cannot surface a sealed record or a newsletter. Raw SQL against `people` has neither
guarantee: add  record_type='person' AND COALESCE(engagement,'') NOT LIKE 'NO-CONTACT%'  yourself.

A view v_tag_<tag> is generated for every tag of type 'issue', 'role' or 'funder'.

Usage: python scripts/build_views.py"""
import re
from common import connect

con = connect(); c = con.cursor()
for (v,) in c.execute("SELECT name FROM sqlite_master WHERE type='view'").fetchall():
    c.execute(f"DROP VIEW IF EXISTS {v}")
cols = [r[1] for r in c.execute("PRAGMA table_info(people)")]
V = {
 "v_people": f"""SELECT {', '.join('p.' + x for x in cols)},
     COALESCE(k.out_1to1,0) AS out_1to1, COALESCE(k.in_1to1,0) AS in_1to1, k.last_1to1,
     (SELECT group_concat(tag, '; ') FROM tags t WHERE t.pid = p.pid) AS tags
   FROM people p LEFT JOIN person_1to1 k ON k.pid = p.pid
   WHERE p.record_type = 'person' AND COALESCE(p.engagement,'') NOT LIKE 'NO-CONTACT%'
     AND p.pid NOT IN (SELECT pid FROM tags WHERE tag = 'no-contact')""",
 "v_relationships": "SELECT * FROM v_people WHERE out_1to1 >= 1 OR meetings >= 1 OR in_phone_contacts = 1 "
                    "ORDER BY out_1to1 + in_1to1 DESC",
 "v_warm": "SELECT * FROM v_people WHERE engagement IN ('Active','Recent') ORDER BY last_1to1 DESC",
 "v_has_phone": "SELECT p.*, (SELECT group_concat(phone, '; ') FROM person_phones ph WHERE ph.pid = p.pid) AS phones "
                "FROM v_people p WHERE EXISTS (SELECT 1 FROM person_phones ph WHERE ph.pid = p.pid)",
 "v_no_contact": "SELECT pid, name, primary_email, org FROM people WHERE engagement LIKE 'NO-CONTACT%' "
                 "OR pid IN (SELECT pid FROM tags WHERE tag = 'no-contact')",
 "v_self": "SELECT pe.email FROM person_emails pe JOIN people p ON p.pid = pe.pid WHERE p.record_type = 'self'",
}
for (tag,) in c.execute("SELECT DISTINCT tag FROM tags WHERE tag_type IN ('issue','role','funder')").fetchall():
    name = "v_tag_" + re.sub(r"[^a-z0-9]+", "_", tag.lower()).strip("_")
    V[name] = (f"SELECT * FROM v_people WHERE pid IN (SELECT pid FROM tags WHERE tag = '{tag.replace(chr(39), chr(39) * 2)}') "
               "ORDER BY out_1to1 + in_1to1 DESC")
for name, sql in V.items():
    c.execute(f"CREATE VIEW {name} AS {sql}")
con.commit()
for name in V:
    print(f"  {name:28} {c.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0]:,}")

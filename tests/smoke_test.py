"""End-to-end smoke test on synthetic data. Run this BEFORE touching real exports:

    python tests/smoke_test.py            (add --keep to leave the temp folder for inspection)

It builds a tiny fake mailbox, contact card file, calendar, roster and X archive in a temp folder,
runs every pipeline script against it, and asserts the outcomes the guide promises (blast mail is
not a relationship, do-not-contact stays sealed, an uncorroborated same-name pair is not merged...).
Nothing here touches your real data. Every name and address below is invented.
"""
import os, sys, json, csv, sqlite3, subprocess, tempfile, datetime, email.utils, shutil

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(REPO, "scripts")
T = tempfile.mkdtemp(prefix="rdb-smoke-")
DATA, CONF, SRC = os.path.join(T, "data"), os.path.join(T, "config"), os.path.join(T, "exports")
for d in (DATA, CONF, SRC, os.path.join(DATA, "review")):
    os.makedirs(d)
ENV = dict(os.environ, RDB_DATA=DATA, RDB_CONFIG=CONF, PYTHONIOENCODING="utf-8")
ENV.pop("DBPATH", None)
DB = os.path.join(DATA, "network.db")
NOW = datetime.datetime.now(datetime.timezone.utc)

def run(script, *args, ok=(0,)):
    p = subprocess.run([sys.executable, os.path.join(S, script), *args], env=ENV, capture_output=True, text=True)
    if p.returncode not in ok:
        print(p.stdout, p.stderr); raise SystemExit(f"FAILED: {script} {' '.join(args)}")
    return p.stdout

def q(sql, *a):
    con = sqlite3.connect(DB); r = con.execute(sql, a).fetchall(); con.close(); return r

checks = []
def check(label, cond):
    checks.append((label, bool(cond))); print(("  ok   " if cond else "  FAIL ") + label)

# ------------------------------------------------------------------ config
open(os.path.join(CONF, "self_emails.txt"), "w").write("# my addresses\nme@example.com\nme@work.example\n")
open(os.path.join(CONF, "do_not_contact.txt"), "w").write("Bad Actor\nbadactor@example.net\n")
open(os.path.join(CONF, "taxonomy.csv"), "w").write(
    "keyword,tag,tag_type\nacme,widgets,issue\nglobex,widgets,issue\ndirector,leadership,role\n")

# ------------------------------------------------------------------ mailbox
msgs = []
def msg(frm, to, days_ago, subj="hello", cc=None, extra=None, body="Hi there.\n"):
    d = NOW - datetime.timedelta(days=days_ago, minutes=len(msgs))
    h = [f"From {len(msgs) + 1}@xxx {d.strftime('%a %b %d %H:%M:%S +0000 %Y')}",
         f"Message-ID: <m{len(msgs) + 1}@fixture>", f"X-GM-THRID: {len(msgs) + 1}",
         f"Date: {email.utils.format_datetime(d)}", f"From: {frm}", f"To: {to}", f"Subject: {subj}"]
    if cc: h.append(f"Cc: {cc}")
    h += extra or []
    msgs.append("\n".join(h) + "\n\n" + body + "\n")

ME = "Me Myself <me@example.com>"
for i in range(3): msg(ME, "Jane Doe <jane.doe@acme.example>", 10 + i)                      # real 1:1, both ways
for i in range(2): msg("Jane Doe <jane.doe@acme.example>", ME, 9 + i)
for i in range(5): msg("The Daily Brief <news@brief.example>", ME, 5 + i, extra=["List-Id: <brief.example>"])
for i in range(6): msg("Senator Big <info@campaign.example>", ME, 20 + i, "Chip in")   # blast, no List-Id
for i in range(4): msg("Sam Writer <sam@letters.example>", ME, 30 + i, "My weekly letter")  # inbound-only
for i, nm in enumerate(["Ann One", "Bob Two", "Cy Three", "Di Four", "Ed Five", "Flo Six", "Ann One", "Bob Two", "Cy Three"]):
    msg(f"{nm} <platform@massmail.example>", ME, 40 + i, "Sign now")                    # one mailbox, many names
for i in range(3): msg(ME, "Big Boss <assistant.amy@firm.example>", 50 + i)            # boss filed on assistant's address
for i in range(2): msg("Amy Assistant <assistant.amy@firm.example>", ME, 49 + i)
for i in range(2): msg(ME, "John Smith <john.smith@oldjob.example>", 900 + i)          # same person, job change
msg("John Smith <john.smith@oldjob.example>", ME, 899)
for i in range(2): msg(ME, "John Smith <john.smith@newjob.example>", 60 + i)
msg("John Smith <john.smith@newjob.example>", ME, 59)
for i in range(2): msg(ME, "Pat Lee <pat@alpha.example>", 100 + i)                     # same name, no corroboration
msg("Pat Lee <pat@alpha.example>", ME, 99)
for i in range(2): msg(ME, "Pat Lee <plee@beta.example>", 200 + i)
msg("Pat Lee <plee@beta.example>", ME, 199)
msg("'Carla Gomez' via Team List <teamlist@googlegroups.com>", "teamlist@googlegroups.com", 70, "list post",
    extra=["List-Id: <teamlist.googlegroups.com>", "X-Original-From: Carla Gomez <carla@ngo.example>"])
msg(ME, "A One <a1@x.example>, B Two <b2@x.example>", 80, "group thread",
    cc="C Three <c3@x.example>, D Four <d4@x.example>")                                 # 5 participants: not 1:1
msg(ME, "Dead Person <dead.person@gone.example>", 400)
msg("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", ME, 400, "Delivery Status Notification (Failure)",
    body="Final-Recipient: rfc822; dead.person@gone.example\nAction: failed\nStatus: 5.1.1\n")
for i in range(2): msg(ME, "Bad Actor <badactor@example.net>", 300 + i)                # do-not-contact, two addresses
msg("Bad Actor <bad@other.example>", ME, 299)
msg(ME, "Bad Actor <bad@other.example>", 298)
msg(ME, '"Nguyen, Linh" <linh@uni.example>', 15); msg(ME, '"Nguyen, Linh" <linh@uni.example>', 14)
msg(ME, "first.last@place.example", 16); msg(ME, "first.last@place.example", 17)        # no display name
msg(ME, "info@smallorg.example", 18); msg(ME, "info@smallorg.example", 19)              # shared inbox I wrote to
msg(ME, "=?UTF-8?B?Sm9zw6kgw4FsdmFyZXo=?= <jose@casa.example>", 12)                     # encoded display name
msg("Me At Work <me@work.example>", "Jane Doe <jane.doe@acme.example>", 8, body="From here on, the body tries to look like a separator.\n")
open(os.path.join(SRC, "mail.mbox"), "w", encoding="utf-8").write("".join(msgs))

# ------------------------------------------------------------------ other sources
open(os.path.join(SRC, "contacts.vcf"), "w", encoding="utf-8").write(
    "BEGIN:VCARD\nVERSION:3.0\nFN:Jane Doe\nEMAIL;TYPE=INTERNET:jane.doe@acme.example\nTEL;TYPE=CELL:+1 (555) 010-1234\nEND:VCARD\n"
    "BEGIN:VCARD\nVERSION:3.0\nFN:Omar Farouk\nORG:Union organizer\\, met at conference;\nTEL;TYPE=CELL:555-010-9999\nEND:VCARD\n"
    "BEGIN:VCARD\nVERSION:3.0\nFN:Pat Lee\nTEL;TYPE=CELL:555-010-7777\nEND:VCARD\n")
open(os.path.join(SRC, "cal.ics"), "w").write(
    "BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Coffee\nATTENDEE;CN=Jane:mailto:jane.doe@acme.example\n"
    "ATTENDEE;CN=Me:mailto:me@example.com\nATTENDEE:mailto:stranger@nowhere.example\nEND:VEVENT\nEND:VCALENDAR\n")
open(os.path.join(SRC, "roster.csv"), "w").write(
    "name,email,org,title\nJane Doe,,Acme,\nNew Member,new.member@club.example,Club,Treasurer\n")

def ytd(name, var, items):
    os.makedirs(os.path.join(SRC, "x", "data"), exist_ok=True)
    open(os.path.join(SRC, "x", "data", name + ".js"), "w").write(f"window.YTD.{var}.part0 = " + json.dumps(items))
ytd("account", "account", [{"account": {"accountId": "100", "username": "me_myself"}}])
ytd("follower", "follower", [{"follower": {"accountId": i}} for i in ("201", "202", "203")])
ytd("following", "following", [{"following": {"accountId": i}} for i in ("201", "202", "204")])
mc = lambda s, r, d: {"messageCreate": {"senderId": s, "recipientId": r, "createdAt": d + "T10:00:00.000Z"}}
ytd("direct-messages", "direct_messages", [{"dmConversation": {"conversationId": "100-201", "messages": [
    mc("100", "201", "2025-01-02"), mc("201", "100", "2025-01-03"), mc("100", "201", "2025-02-01")]}}])
ytd("tweets", "tweets", [{"tweet": {"full_text": "@janedoe hi @pat_lee", "created_at": "Wed Oct 10 20:19:24 +0000 2018",
    "in_reply_to_user_id_str": "201", "in_reply_to_screen_name": "janedoe", "entities": {"user_mentions": [
        {"id_str": "201", "screen_name": "janedoe", "name": "Jane Doe"}, {"id_str": "202", "screen_name": "pat_lee", "name": "Pat Lee"}]}}}])

# ------------------------------------------------------------------ pipeline
print("workspace:", T)
run("init_db.py")
out = run("index_mbox.py", os.path.join(SRC, "mail.mbox"), "personal")
check("every fixture message indexed", q("SELECT COUNT(*) FROM messages")[0][0] == len(msgs))
check("mail from both self addresses counts as sent",
      q("SELECT COUNT(*) FROM messages WHERE direction='sent' AND from_email='me@work.example'")[0][0] == 1)
check("list post attributed to the real sender, not the list address",
      q("SELECT from_email FROM messages WHERE subject='list post'")[0][0] == "carla@ngo.example")
run("index_mbox.py", os.path.join(SRC, "mail.mbox"), "personal")
check("re-indexing the same mailbox does not duplicate it", q("SELECT COUNT(*) FROM messages")[0][0] == len(msgs))

run("build_people.py")
name = lambda e: q("SELECT p.name FROM people p JOIN person_emails pe ON pe.pid=p.pid WHERE pe.email=?", e)[0][0]
rtype = lambda e: q("SELECT p.record_type FROM people p JOIN person_emails pe ON pe.pid=p.pid WHERE pe.email=?", e)[0][0]
check("'Last, First' display name flipped", name("linh@uni.example") == "Linh Nguyen")
check("name recovered from a first.last address", name("first.last@place.example") == "First Last")
check("encoded display name decoded", name("jose@casa.example") == "José Álvarez")
check("both self addresses sit on the single self record",
      q("SELECT COUNT(DISTINCT pe.pid), COUNT(*) FROM person_emails pe JOIN people p ON p.pid=pe.pid WHERE p.record_type='self'")[0] == (1, 2))
run("build_people.py")
check("build_people is idempotent", q("SELECT COUNT(*) FROM people")[0][0] == q("SELECT COUNT(DISTINCT pid) FROM person_emails")[0][0])

run("classify_records.py", "--apply")
check("newsletter and campaign senders are not people",
      rtype("news@brief.example") == "bulk" and rtype("info@campaign.example") == "bulk")
check("a shared inbox the user wrote to becomes an org", rtype("info@smallorg.example") == "org")
check("real correspondents stay people", rtype("jane.doe@acme.example") == "person" and rtype("sam@letters.example") == "person")

run("build_1to1.py")
o = lambda e: (q("SELECT k.out_1to1,k.in_1to1 FROM person_1to1 k JOIN person_emails pe ON pe.pid=k.pid WHERE pe.email=?", e) or [(0, 0)])[0]
check("genuine two-way correspondence counted", o("jane.doe@acme.example") == (4, 2))
check("inbound-only letter writer has in>0, out=0 (not a relationship)", o("sam@letters.example") == (0, 4))
check("campaign blast without List-Id scores zero 1:1", o("info@campaign.example") == (0, 0))
check("5-person thread is not 1:1", o("a1@x.example") == (0, 0))
eng = lambda e: q("SELECT p.engagement FROM people p JOIN person_emails pe ON pe.pid=p.pid WHERE pe.email=?", e)[0][0]
check("engagement derived from direct contact only", eng("jane.doe@acme.example") == "Active" and eng("sam@letters.example").startswith("Ambient"))

run("ingest_contacts.py", os.path.join(SRC, "contacts.vcf"), "--label", "phone", "--phone-contacts", "--apply")
check("phone contact matched by email and flagged",
      q("SELECT p.in_phone_contacts FROM people p JOIN person_emails pe ON pe.pid=p.pid WHERE pe.email='jane.doe@acme.example'")[0][0] == 1)
check("phone-only contact created with the user's note",
      q("SELECT phone_note FROM people WHERE name='Omar Farouk'")[0][0].startswith("Union organizer, met"))
check("ambiguous name (two Pat Lees) queued, not applied",
      os.path.exists(os.path.join(DATA, "review", "phone-ambiguous.csv")) and q("SELECT COUNT(*) FROM person_phones WHERE phone LIKE '%7777'")[0][0] == 0)
run("ingest_calendar.py", os.path.join(SRC, "cal.ics"))
check("calendar meeting counted", q("SELECT p.meetings FROM people p JOIN person_emails pe ON pe.pid=p.pid WHERE pe.email='jane.doe@acme.example'")[0][0] == 1)
run("ingest_contacts.py", os.path.join(SRC, "roster.csv"), "--label", "club-2024", "--tag", "club", "--apply")
check("roster: existing person tagged by unique name, new member created",
      q("SELECT COUNT(*) FROM tags WHERE tag='club' AND source='directory:club-2024'")[0][0] == 2)

out = run("dedupe.py")
check("dedupe dry run writes nothing", q("SELECT COUNT(*) FROM people WHERE name='John Smith'")[0][0] == 2)
run("dedupe.py", "--apply")
check("corroborated duplicate merged (same local part across a job change)",
      q("SELECT COUNT(*) FROM people WHERE name='John Smith'")[0][0] == 1
      and q("SELECT COUNT(*) FROM person_emails pe JOIN people p ON p.pid=pe.pid WHERE p.name='John Smith'")[0][0] == 2)
check("uncorroborated same-name pair NOT merged; sent to review",
      q("SELECT COUNT(*) FROM people WHERE name='Pat Lee'")[0][0] == 2
      and "Pat Lee" in open(os.path.join(DATA, "review", "duplicate-review.csv"), encoding="utf-8").read())
check("merge wrote a rollback file", any(f.startswith("merge-rollback") for f in os.listdir(os.path.join(DATA, "review"))))
run("build_1to1.py")
check("merged record carries both jobs' correspondence", o("john.smith@newjob.example") == (4, 2))

run("build_views.py")
run("no_contact.py")
check("do-not-contact sealed across BOTH of the person's records",
      q("SELECT COUNT(*) FROM v_no_contact")[0][0] == 2 and q("SELECT COUNT(*) FROM v_people WHERE name='Bad Actor'")[0][0] == 0)
con = sqlite3.connect(DB)
con.execute("INSERT INTO tags(pid,tag,tag_type,source) SELECT pid,'widgets','issue','rule:test' FROM v_no_contact LIMIT 1")
con.execute("UPDATE people SET engagement='Active' WHERE pid IN (SELECT pid FROM tags WHERE tag='no-contact')"); con.commit(); con.close()
run("no_contact.py")
check("re-seal strips a tag and engagement that crept back",
      q("SELECT COUNT(*) FROM tags WHERE tag<>'no-contact' AND pid IN (SELECT pid FROM v_no_contact)")[0][0] == 0
      and q("SELECT COUNT(*) FROM v_people WHERE name='Bad Actor'")[0][0] == 0)

run("detectors.py")
rev = lambda f: list(csv.DictReader(open(os.path.join(DATA, "review", f), encoding="utf-8")))
g = rev("gatekeeper-review.csv")
check("gatekeeper found: assistant's address on the boss's record",
      any(r["address"] == "assistant.amy@firm.example" and r["kind"].startswith("GATEKEEPER") for r in g))
check("blast platform found (one address, many display names)",
      any(r["address"] == "platform@massmail.example" for r in rev("blast-senders-review.csv")))
run("detectors.py", "--apply-blast")
check("platform-only record reclassified to bulk", rtype("platform@massmail.example") == "bulk")

run("apply_tags.py")
check("rule tag applied with provenance",
      q("SELECT source FROM tags t JOIN person_emails pe ON pe.pid=t.pid WHERE pe.email='jane.doe@acme.example' AND tag='widgets'")[0][0] == "rule:acme")

out = run("enrich_queue.py")
check("verification queue lists real correspondents and leaks no addresses",
      "Jane Doe" in out and "John Smith" in out and "@" not in out and "Sam Writer" not in out and "Bad Actor" not in out)
jane = q("SELECT pid FROM person_emails WHERE email='jane.doe@acme.example'")[0][0]
john = q("SELECT pid FROM person_emails WHERE email='john.smith@newjob.example'")[0][0]
linh = q("SELECT pid FROM person_emails WHERE email='linh@uni.example'")[0][0]
with open(os.path.join(DATA, "enrich_results.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["pid", "name", "org", "title", "note", "status"])
    w.writerow([jane, "Jane Doe", "Globex Corporation", "Director", "Company site; left Acme in 2025", "verified"])
    w.writerow([john, "John Smith", "Newjob Inc", "Analyst", "Staff page", "verified"])
    w.writerow([linh, "Linh Nguyen", "", "", "Common name; no confident match", "needs-review"])
run("apply_enrichment.py", "--apply")
check("verified role written; needs-review flagged without inventing a role",
      q("SELECT org,verified IS NOT NULL FROM people WHERE pid=?", jane)[0] == ("Globex Corporation", 1)
      and q("SELECT COUNT(*) FROM tags WHERE pid=? AND tag='needs-review'", linh)[0][0] == 1
      and q("SELECT org FROM people WHERE pid=?", linh)[0][0] in (None, ""))
check("processed people leave the queue", "Jane Doe" not in run("enrich_queue.py"))

run("scan_bounces.py", os.path.join(SRC, "mail.mbox"))
check("bounce mined from a delivery-failure notice",
      any(r["address"] == "dead.person@gone.example" for r in rev("bounced_addresses.csv")))
with open(os.path.join(DATA, "review", "domain_status.csv"), "w") as f:     # stands in for check_domains.py (needs live DNS)
    f.write("domain,status\nplace.example,NXDOMAIN\nacme.example,MX_OK\noldjob.example,MX_OK\nnewjob.example,MX_OK\n")
run("deliverability.py", "--apply")
v = {r["address"]: r["verdict"] for r in rev("email-deliverability.csv")}
check("dead domain -> DO NOT SEND", v["first.last@place.example"] == "DO NOT SEND")
check("mined bounce -> DO NOT SEND", v["dead.person@gone.example"] == "DO NOT SEND")
check("old employer address after a recorded departure -> DO NOT SEND", v["jane.doe@acme.example"] == "DO NOT SEND")
check("address at a non-current employer -> EMPLOYER MISMATCH", v["john.smith@oldjob.example"] == "EMPLOYER MISMATCH")
check("address at the verified employer, recent mail -> SAFE", v["john.smith@newjob.example"] == "SAFE")
check("do-not-contact addresses are absent from the send list", "badactor@example.net" not in v)
check("DO NOT SEND rows flagged stale", q("SELECT stale FROM person_emails WHERE email='jane.doe@acme.example'")[0][0] == 1)

run("x_import.py", "parse", "--archive", os.path.join(SRC, "x"))
run("x_import.py", "match")
run("x_import.py", "apply")
check("X account with DM history linked to the right person",
      q("SELECT x_handle,x_mutual,x_dm_out,x_dm_in FROM people WHERE pid=?", jane)[0] == ("@janedoe", 1, 2, 1))
check("X account matching two same-name people is NOT auto-linked",
      q("SELECT COUNT(*) FROM people WHERE name='Pat Lee' AND x_handle IS NOT NULL")[0][0] == 0)

rows = rev("duplicate-review.csv")
for r in rows:
    r["decision"] = "Y" if r["name"] == "Pat Lee" else ""
with open(os.path.join(DATA, "review", "duplicate-review.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
run("dedupe.py", "--decisions", os.path.join(DATA, "review", "duplicate-review.csv"))
check("a human 'Y' in the review sheet merges the pair", q("SELECT COUNT(*) FROM people WHERE name='Pat Lee'")[0][0] == 1)

run("build_1to1.py"); run("build_views.py"); run("no_contact.py")
check("v_relationships = people the user actually dealt with",
      {r[0] for r in q("SELECT name FROM v_relationships")} >= {"Jane Doe", "John Smith", "Omar Farouk"}
      and not {r[0] for r in q("SELECT name FROM v_relationships")} & {"Sam Writer", "Bad Actor", "Senator Big"})
check("phone-only and directory-only people keep an honest engagement label",
      q("SELECT engagement FROM people WHERE name='Omar Farouk'")[0][0] == "Phone contact"
      and q("SELECT engagement FROM people WHERE name='New Member'")[0][0] == "Directory (club-2024)")
check("database integrity", q("PRAGMA quick_check")[0][0] == "ok")

failed = [l for l, ok in checks if not ok]
print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")
if "--keep" in sys.argv:
    print("kept for inspection:", T)
else:
    shutil.rmtree(T, ignore_errors=True)
sys.exit(1 if failed else 0)

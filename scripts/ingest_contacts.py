"""Layer a contact list onto the database: a vCard export (.vcf) from a phone or Google Contacts,
or any roster as CSV (group membership list, conference attendee list, org directory).
Dry-run by default.

Match order for every incoming row:  exact email  ->  unique full name  ->  new record.
A name that matches 2+ records is NEVER auto-applied: it goes to data/review/<label>-ambiguous.csv.

Usage:
  python scripts/ingest_contacts.py contacts.vcf  --label phone  [--phone-contacts] [--apply]
  python scripts/ingest_contacts.py roster.csv    --label alumni-2024 [--tag alumni] [--no-create] [--apply]

  --phone-contacts  mark matches in_phone_contacts=1 (the user chose to save them: a strong signal)
                    and keep the card's ORG/NOTE text as people.phone_note
  --tag TAG         add this tag (source 'directory:<label>') to every matched or created person
  --no-create       only enrich existing records; do not create people from unmatched rows
CSV columns (any subset, header row required): name, email, phone, org, title, note"""
import sys, csv, re, argparse
from common import connect, out_path, clean_name, looks_personal, name_key, Matcher, add_tag, phone_key

ap = argparse.ArgumentParser()
ap.add_argument("path"); ap.add_argument("--label", required=True); ap.add_argument("--tag")
ap.add_argument("--phone-contacts", action="store_true"); ap.add_argument("--no-create", action="store_true")
ap.add_argument("--apply", action="store_true")
a = ap.parse_args()

def read_vcf(path):
    txt = re.sub(r"\r?\n[ \t]", "", open(path, encoding="utf-8", errors="replace").read())   # unfold lines
    unesc = lambda s: s.replace(r"\,", ",").replace(r"\;", ";").replace(r"\n", " ").replace("\\\\", "\\").strip()
    for raw in txt.split("BEGIN:VCARD")[1:]:
        raw = raw.split("END:VCARD")[0]
        fn = re.search(r"(?im)^FN[^:\n]*:(.+)$", raw)
        org = re.search(r"(?im)^ORG[^:\n]*:(.+)$", raw)
        note = re.search(r"(?im)^NOTE[^:\n]*:(.+)$", raw)
        title = re.search(r"(?im)^TITLE[^:\n]*:(.+)$", raw)
        phones = [(unesc(v), ("cell" if re.search(r"cell|mobile|iphone", k, re.I) else
                              "work" if re.search(r"work", k, re.I) else
                              "home" if re.search(r"home", k, re.I) else "other"))
                  for k, v in re.findall(r"(?im)^(?:item\d+\.)?TEL([^:\n]*):(.+)$", raw)]
        yield {"name": unesc(fn.group(1)) if fn else "",
               "emails": [unesc(v).lower() for v in re.findall(r"(?im)^(?:item\d+\.)?EMAIL[^:\n]*:(.+)$", raw)],
               "phones": phones, "org": unesc(org.group(1)).strip(";") if org else "",
               "title": unesc(title.group(1)) if title else "", "note": unesc(note.group(1)) if note else ""}

def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
            yield {"name": r.get("name", ""), "emails": [e.strip().lower() for e in re.split(r"[;, ]+", r.get("email", "")) if "@" in e],
                   "phones": [(p.strip(), "other") for p in re.split(r"[;,]+", r.get("phone", "")) if phone_key(p)],
                   "org": r.get("org", ""), "title": r.get("title", ""), "note": r.get("note", "")}

rows = list(read_vcf(a.path) if a.path.lower().endswith((".vcf", ".vcard")) else read_csv(a.path))
con = connect(); c = con.cursor()
M = Matcher(con)
source = "phone-contacts" if a.phone_contacts else f"directory:{a.label}"
stat = {"email": 0, "name": 0, "new": 0, "ambiguous": 0, "skipped": 0}
ambiguous = []
for r in rows:
    name = clean_name(r["name"])
    pid = how = None
    for e in r["emails"]:
        pid, how = M.find(email=e)
        if pid: break
    if not pid:
        pid, how = M.find(name=name)
    if how == "ambiguous":
        stat["ambiguous"] += 1
        ambiguous.append({"decision_pid": "", "incoming_name": name, "incoming_org": r["org"],
                          "candidate_pids": ";".join(map(str, M.by_name[name_key(name)]))})
        continue
    if not pid:
        if a.no_create or not (looks_personal(name) or r["emails"]):
            stat["skipped"] += 1; continue
        stat["new"] += 1
        if a.apply:
            c.execute("INSERT INTO people(name,primary_email,org,title,record_type,engagement) VALUES(?,?,?,?,'person',?)",
                      (name or r["emails"][0], r["emails"][0] if r["emails"] else None, r["org"], r["title"],
                       f"Directory ({a.label})" if not a.phone_contacts else "Phone contact"))
            pid = c.lastrowid; M.add(pid, name)
    else:
        stat[how] += 1
    if not (a.apply and pid):
        continue
    cur = c.execute("SELECT name,org,title FROM people WHERE pid=?", (pid,)).fetchone()
    if ("@" in (cur["name"] or "") or " " not in (cur["name"] or "").strip()) and looks_personal(name):
        c.execute("UPDATE people SET name=? WHERE pid=?", (name, pid))          # a fragment gets its real name
    for col in ("org", "title"):                                                # fill blanks, never overwrite
        if r[col] and not (cur[col] or "").strip():
            c.execute(f"UPDATE people SET {col}=? WHERE pid=?", (r[col], pid))
    for e in r["emails"]:
        c.execute("INSERT OR IGNORE INTO person_emails(pid,email) VALUES(?,?)", (pid, e))
    have = {phone_key(x[0]) for x in c.execute("SELECT phone FROM person_phones WHERE pid=?", (pid,))}
    for ph, typ in r["phones"]:
        if phone_key(ph) and phone_key(ph) not in have:
            c.execute("INSERT INTO person_phones(pid,phone,phone_type,source) VALUES(?,?,?,?)", (pid, ph, typ, source))
            have.add(phone_key(ph))
    if a.phone_contacts:
        note = " | ".join(x for x in (r["org"], r["note"]) if x)
        c.execute("UPDATE people SET in_phone_contacts=1, phone_note=COALESCE(NULLIF(?,''),phone_note) WHERE pid=?", (note, pid))
    if a.tag:
        add_tag(con, pid, a.tag, "membership", source)
if ambiguous:
    with open(out_path(f"{a.label}-ambiguous.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(ambiguous[0].keys())); w.writeheader(); w.writerows(ambiguous)
if a.apply:
    con.commit()
print(f"{len(rows)} rows | matched by email {stat['email']} | by unique name {stat['name']} | "
      f"new {stat['new']} | ambiguous (to review) {stat['ambiguous']} | skipped {stat['skipped']}"
      + ("" if a.apply else "   (dry run: re-run with --apply)"))

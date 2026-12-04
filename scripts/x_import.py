#!/usr/bin/env python3
"""Layer an X (Twitter) data archive onto the relationship database. Optional.

Request the archive at X: Settings -> Your account -> Download an archive of your data (takes
about a day). The archive identifies most accounts by numeric ID only; names come from the user's
own replies/mentions, or from a capture of the Following page / DM inbox (see README, Phase 12).

Subcommands, in order:
  parse --archive PATH     archive (zip or extracted folder) -> x_accounts. Never touches people.
                           A multi-GB zip is mostly media: extract only data/*.js and pass the folder.
  unresolved [--all]       x-unresolved.csv: account IDs with no handle (DM partners and mutuals first)
  ingest CSV [--source S]  load resolved profiles: account_id,handle,display_name,bio[,follows_me,i_follow]
  match                    propose a person for each account -> x-match-review.csv, x-new-from-dm.csv
  decide CSV               read the user's Y/N from the review CSV's 'decision' column
  apply [--dry-run]        auto + confirmed matches -> people.x_* columns and tags; writes a rollback file
  status                   counts

Matching rules: an exact full-name match is auto-applied only with corroboration that is
INDEPENDENT of the name (handle equals an email local part, or the bio names the person's
organisation), or when the handle spells the name AND there is a relationship signal (they follow
back, the user has DMed them, or the user has written to them 1:1). A handle that merely spells
the name proves nothing: nearly every handle does. One person matched by 2+ accounts goes to
review (it may be official + personal accounts, or two different people with the same name).
Do-not-contact records are never written. A mutual follow alone is a weak tie.
"""
import sys, os, re, json, csv, sqlite3, zipfile, glob, argparse, unicodedata, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DB, OUT

os.makedirs(OUT, exist_ok=True)
DL = os.path.expanduser("~/Downloads")
NOW = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

SCHEMA = """
CREATE TABLE IF NOT EXISTS x_accounts(
 account_id TEXT PRIMARY KEY, handle TEXT, display_name TEXT, bio TEXT, name_source TEXT,
 follows_me INTEGER DEFAULT 0, i_follow INTEGER DEFAULT 0,
 dm_convo INTEGER DEFAULT 0, dm_out INTEGER DEFAULT 0, dm_in INTEGER DEFAULT 0, dm_first TEXT, dm_last TEXT,
 gdm_shared INTEGER DEFAULT 0, mentions_out INTEGER DEFAULT 0, replies_out INTEGER DEFAULT 0, last_mention TEXT,
 pid INTEGER, match_conf TEXT, match_method TEXT, match_note TEXT, status TEXT DEFAULT 'unmatched',
 updated TEXT);
CREATE INDEX IF NOT EXISTS ix_x_handle ON x_accounts(lower(handle));
CREATE INDEX IF NOT EXISTS ix_x_pid ON x_accounts(pid);
CREATE TABLE IF NOT EXISTS x_meta(key TEXT PRIMARY KEY, value TEXT);
"""
MANUAL = ("confirmed", "rejected")

def db():
    con = sqlite3.connect(DB); con.executescript(SCHEMA); return con

# ---------------------------------------------------------------- archive reading
class Archive:
    def __init__(self, path):
        self.path = path
        self.zip = zipfile.ZipFile(path) if path.lower().endswith(".zip") else None
    def names(self):
        if self.zip: return self.zip.namelist()
        out = []
        for root, _, files in os.walk(self.path):
            for f in files:
                out.append(os.path.relpath(os.path.join(root, f), self.path).replace(os.sep, "/"))
        return out
    def read(self, n):
        if self.zip: return self.zip.read(n).decode("utf-8-sig")
        with open(os.path.join(self.path, n), encoding="utf-8-sig") as f: return f.read()
    def iter_files(self, base):
        pat = re.compile(r"(^|/)data/" + re.escape(base) + r"(-part\d+)?\.js$")
        for n in sorted(self.names()):
            if pat.search(n):
                t = self.read(n); i = t.find("=")
                body = t[i + 1:].strip().rstrip(";").strip(); del t
                yield n, (json.loads(body) if body else [])
    def load(self, base):
        pat = re.compile(r"(^|/)data/" + re.escape(base) + r"(-part\d+)?\.js$")
        items, found = [], []
        for n in sorted(self.names()):
            if pat.search(n):
                t = self.read(n); i = t.find("=")
                body = t[i + 1:].strip().rstrip(";").strip()
                if body: items.extend(json.loads(body))
                found.append(n)
        return items, found

def find_archive(arg):
    if arg: return arg
    cands = []
    for pat in ("twitter-*.zip", "*twitter*.zip", "x-archive*.zip", "twitter-*", "*twitter*"):
        for p in glob.glob(os.path.join(DL, pat)):
            if p.lower().endswith(".zip") or os.path.exists(os.path.join(p, "data", "account.js")):
                cands.append(p)
    if not cands: sys.exit("No X archive found in Downloads (looked for twitter-*.zip or an extracted folder). Pass --archive PATH.")
    return max(set(cands), key=os.path.getmtime)

def tw_date(s):
    try: return datetime.datetime.strptime(s, "%a %b %d %H:%M:%S %z %Y").strftime("%Y-%m-%d")
    except Exception: return (s or "")[:10]

# ---------------------------------------------------------------- parse
def cmd_parse(a):
    path = find_archive(a.archive); A = Archive(path)
    acct, f = A.load("account")
    if not acct: sys.exit("account.js not found -- is this an X archive? " + path)
    me = acct[0]["account"]; my_id = str(me["accountId"])
    R = {}
    def row(i):
        i = str(i)
        if i not in R: R[i] = dict(follows_me=0, i_follow=0, dm_convo=0, dm_out=0, dm_in=0, dm_first=None,
                                   dm_last=None, gdm_shared=0, mentions_out=0, replies_out=0, last_mention=None,
                                   handle=None, display_name=None)
        return R[i]
    log = {"archive": path}
    fol, fs = A.load("follower");  log["follower_files"] = len(fs)
    for x in fol: row(x["follower"]["accountId"])["follows_me"] = 1
    fng, fs = A.load("following"); log["following_files"] = len(fs)
    for x in fng: row(x["following"]["accountId"])["i_follow"] = 1
    dms, fs = A.load("direct-messages"); log["dm_files"] = len(fs)
    for c in dms:
        dc = c.get("dmConversation", {}); ids = str(dc.get("conversationId", "")).split("-")
        other = [i for i in ids if i and i != my_id]
        if len(other) != 1: continue
        r = row(other[0]); r["dm_convo"] = 1
        for m in dc.get("messages", []):
            mc = m.get("messageCreate")
            if not mc: continue
            d = (mc.get("createdAt") or "")[:10]
            if str(mc.get("senderId")) == my_id: r["dm_out"] += 1
            else: r["dm_in"] += 1
            if d:
                r["dm_first"] = min(filter(None, [r["dm_first"], d]))
                r["dm_last"] = max(filter(None, [r["dm_last"], d]))
    gdms, fs = A.load("direct-messages-group"); log["group_dm_files"] = len(fs)
    for c in gdms:
        parts = set()
        for m in c.get("dmConversation", {}).get("messages", []):
            for k, v in m.items():
                if not isinstance(v, dict): continue
                for key in ("senderId", "initiatingUserId"):
                    if v.get(key): parts.add(str(v[key]))
                for key in ("userIds", "participantsSnapshot"):
                    for u in v.get(key) or []:
                        parts.add(str(u.get("userId") if isinstance(u, dict) else u))
        for p in parts - {my_id, "None"}: row(p)["gdm_shared"] += 1
    def all_tweets():
        for base in ("tweets", "tweet"):
            for n, items in A.iter_files(base):
                log[n] = len(items)
                yield from items
    for x in all_tweets():
        t = x.get("tweet", x); txt = t.get("full_text") or t.get("text") or ""
        if txt.startswith("RT @"): continue            # retweets are not my interaction
        d = tw_date(t.get("created_at", ""))
        rid = t.get("in_reply_to_user_id_str")
        if rid and str(rid) != my_id:
            r = row(rid); r["replies_out"] += 1
            r["handle"] = r["handle"] or t.get("in_reply_to_screen_name")
            r["last_mention"] = max(filter(None, [r["last_mention"], d]))
        for um in (t.get("entities") or {}).get("user_mentions") or []:
            uid = str(um.get("id_str") or um.get("id") or "")
            if not uid or uid in (my_id, "-1"): continue
            r = row(uid)
            if uid != str(rid): r["mentions_out"] += 1
            r["handle"] = um.get("screen_name") or r["handle"]
            r["display_name"] = um.get("name") or r["display_name"]
            r["last_mention"] = max(filter(None, [r["last_mention"], d]))
    R.pop(my_id, None)
    con = db(); c = con.cursor()
    c.execute("""UPDATE x_accounts SET follows_me=0,i_follow=0,dm_convo=0,dm_out=0,dm_in=0,dm_first=NULL,dm_last=NULL,
                 gdm_shared=0,mentions_out=0,replies_out=0,last_mention=NULL""")   # archive is a full snapshot
    for i, r in R.items():
        c.execute("""INSERT INTO x_accounts(account_id,handle,display_name,name_source,follows_me,i_follow,dm_convo,dm_out,dm_in,
            dm_first,dm_last,gdm_shared,mentions_out,replies_out,last_mention,updated)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(account_id) DO UPDATE SET
              handle=COALESCE(x_accounts.handle,excluded.handle),
              display_name=COALESCE(x_accounts.display_name,excluded.display_name),
              name_source=COALESCE(x_accounts.name_source,excluded.name_source),
              follows_me=excluded.follows_me,i_follow=excluded.i_follow,dm_convo=excluded.dm_convo,dm_out=excluded.dm_out,
              dm_in=excluded.dm_in,dm_first=excluded.dm_first,dm_last=excluded.dm_last,gdm_shared=excluded.gdm_shared,
              mentions_out=excluded.mentions_out,replies_out=excluded.replies_out,last_mention=excluded.last_mention,
              updated=excluded.updated""",
            (i, r["handle"], r["display_name"], "archive-mention" if (r["handle"] or r["display_name"]) else None,
             r["follows_me"], r["i_follow"], r["dm_convo"], r["dm_out"], r["dm_in"], r["dm_first"], r["dm_last"],
             r["gdm_shared"], r["mentions_out"], r["replies_out"], r["last_mention"], NOW))
    for k, v in (("my_account_id", my_id), ("my_handle", me.get("username")), ("archive", path), ("parsed", NOW)):
        c.execute("INSERT OR REPLACE INTO x_meta VALUES(?,?)", (k, v))
    con.commit()
    print(json.dumps(log, indent=1)); print("me: @%s (%s)" % (me.get("username"), my_id)); cmd_status(a, con)

# ---------------------------------------------------------------- resolution
PRIORITY = """ORDER BY (dm_out>0) DESC, dm_out+dm_in DESC, (follows_me AND i_follow) DESC, replies_out+mentions_out DESC, gdm_shared DESC"""

def cmd_unresolved(a):
    con = db(); c = con.cursor()
    where = "handle IS NULL" + ("" if a.all else " AND (dm_convo=1 OR (follows_me=1 AND i_follow=1))")
    rows = c.execute(f"SELECT account_id,follows_me,i_follow,dm_out,dm_in,dm_last,gdm_shared FROM x_accounts WHERE {where} {PRIORITY}").fetchall()
    p = os.path.join(OUT, "x-unresolved.csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["account_id", "url", "follows_me", "i_follow", "dm_out", "dm_in", "dm_last", "gdm_shared", "handle", "display_name", "bio"])
        for r in rows: w.writerow([r[0], "https://x.com/i/user/" + r[0]] + list(r[1:]) + ["", "", ""])
    print(f"{len(rows)} unresolved -> {p}")

def cmd_ingest(a):
    con = db(); c = con.cursor(); n_upd = n_new = n_skip = 0
    with open(a.csv, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            h = (r.get("handle") or "").strip().lstrip("@") or None
            dn = (r.get("display_name") or "").strip() or None
            bio = (r.get("bio") or "").strip() or None
            aid = (r.get("account_id") or "").strip()
            if not (h or dn): n_skip += 1; continue
            if not aid and h:
                hit = c.execute("SELECT account_id FROM x_accounts WHERE lower(handle)=lower(?)", (h,)).fetchone()
                aid = hit[0] if hit else "h:" + h.lower()
            if not aid: n_skip += 1; continue
            exists = c.execute("SELECT 1 FROM x_accounts WHERE account_id=?", (aid,)).fetchone()
            if not exists:
                c.execute("INSERT INTO x_accounts(account_id,updated) VALUES(?,?)", (aid, NOW)); n_new += 1
            else: n_upd += 1
            c.execute("""UPDATE x_accounts SET handle=COALESCE(?,handle),display_name=COALESCE(?,display_name),
                         bio=COALESCE(?,bio),name_source=?,updated=? WHERE account_id=?""", (h, dn, bio, a.source, NOW, aid))
            for k in ("follows_me", "i_follow"):
                if (r.get(k) or "").strip() in ("0", "1"):
                    c.execute(f"UPDATE x_accounts SET {k}=? WHERE account_id=?", (int(r[k]), aid))
    con.commit(); print(f"ingest: {n_upd} updated, {n_new} new, {n_skip} skipped")

# ---------------------------------------------------------------- matching
STRIP_TITLES = r"\b(?:dr|rep|sen|senator|congressman|congresswoman|mr|ms|mrs|prof|hon|gov|mayor|amb|sgt|capt|col|gen|lt|maj|cpl)\b\.?"
DROP = {"jr", "sr", "ii", "iii", "iv", "phd", "md", "esq", "mpa", "mpp", "jd", "she", "her", "hers", "he", "him", "his", "they", "them", "usmc", "ret"}
GENERIC_LOCAL = {"info", "contact", "hello", "admin", "team", "press", "media", "office", "support", "news", "mail", "email"}
ORG_STOP = {"the", "and", "for", "inc", "llc", "foundation", "project", "center", "institute", "group", "action", "fund",
            "network", "council", "america", "american", "national", "united", "coalition", "alliance", "campaign", "office",
            "committee", "association", "independent", "consulting", "strategies", "media", "news", "house", "senate", "state"}

def name_toks(s):
    s = unicodedata.normalize("NFKD", s or ""); s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.split(r"\s[|·•—–-]\s|\||\(|/|,|:", s)[0]
    s = re.sub(STRIP_TITLES, " ", s, flags=re.I)
    s = re.sub(r"[^A-Za-z' .-]", " ", s)
    toks = [t.strip(".'-").lower() for t in s.split()]
    return [t for t in toks if t and t not in DROP and len(t) > 1]

def alnum(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower())

def cmd_match(a):
    con = db(); c = con.cursor()
    blocked = {r[0] for r in c.execute("SELECT pid FROM people WHERE engagement LIKE 'NO-CONTACT%' UNION SELECT pid FROM tags WHERE tag='no-contact'")}
    P = {}; by_last = {}
    for pid, name, org, title, eng in c.execute("SELECT pid,name,org,title,engagement FROM people WHERE record_type='person'"):
        t = name_toks(name)
        if len(t) < 2: continue
        P[pid] = dict(name=name, org=org or "", title=title or "", first=t[0], last=t[-1], locals=set())
        by_last.setdefault(t[-1], []).append(pid)
    by_local = {}
    for pid, em in c.execute("SELECT pid,email FROM person_emails"):
        if pid not in P or not em or "@" not in em: continue
        loc = alnum(em.split("@")[0])
        if len(loc) >= 5 and loc not in GENERIC_LOCAL:
            P[pid]["locals"].add(loc); by_local.setdefault(loc, set()).add(pid)
    o2o = dict(c.execute("SELECT pid,out_1to1 FROM person_1to1"))
    rows = c.execute("SELECT account_id,handle,display_name,bio,status,follows_me,dm_out FROM x_accounts WHERE handle IS NOT NULL OR display_name IS NOT NULL").fetchall()
    tally = {}
    for aid, h, dn, bio, st, fm, dmo in rows:
        if st in MANUAL: continue
        hn = alnum(h); bl = (bio or "").lower(); t = name_toks(dn)
        cands = {}
        if len(t) >= 2:
            for pid in by_last.get(t[-1], []):
                p = P[pid]
                if p["first"] == t[0]: cands[pid] = ["name-exact"]
                elif len(t[0]) >= 3 and len(p["first"]) >= 3 and (p["first"].startswith(t[0]) or t[0].startswith(p["first"])):
                    cands[pid] = ["name-prefix"]
        if hn and len(hn) >= 5:
            for pid in by_local.get(hn, ()): cands.setdefault(pid, []).append("handle=email")
        for pid, ev in cands.items():
            p = P[pid]
            if hn and any(hn == x for x in (p["first"] + p["last"], p["first"][0] + p["last"], p["last"] + p["first"], p["first"] + "_" + p["last"])) and "handle=email" not in ev:
                ev.append("handle~name")
            elif hn and p["last"] in hn and len(p["last"]) >= 4 and "handle=email" not in ev:
                ev.append("handle-has-last")
            otoks = [w for w in re.findall(r"[a-z]{4,}", p["org"].lower()) if w not in ORG_STOP]
            if bl and otoks and any(w in bl for w in otoks): ev.append("bio~org")
        def strong(ev): return any(e in ev for e in ("handle=email", "handle~name", "bio~org"))
        def score(pid):
            ev = cands[pid]
            return (2 if "name-exact" in ev else 1 if "name-prefix" in ev else 0) + sum(e in ev for e in ("handle=email", "handle~name", "bio~org")) * 2 + ("handle-has-last" in ev)
        pid = conf = None; note = ""
        if cands:
            ranked = sorted(cands, key=score, reverse=True); top = ranked[0]; ev = cands[top]
            named = "name-exact" in ev or "name-prefix" in ev
            tie = len(ranked) > 1 and score(ranked[1]) == score(top)
            ns = sum(e in ev for e in ("handle=email", "handle~name", "bio~org"))
            if tie:
                conf = "AMBIG"; note = "candidates: " + "; ".join(f"{q}:{P[q]['name']}" for q in ranked[:4])
            elif "name-exact" in ev and ("handle=email" in ev or "bio~org" in ev): conf = "HIGH"
            elif "name-exact" in ev and ("handle~name" in ev or ("handle-has-last" in ev and len(ranked) == 1)):
                # a handle that spells the name is not independent evidence; need a relationship signal too
                if fm or (dmo or 0) > 0 or (o2o.get(top) or 0) >= 1: conf = "HIGH"
                else: conf = "MEDIUM"; note = "name + handle only; not mutual, never emailed"
            elif "name-prefix" in ev and ns >= 2: conf = "HIGH"
            elif "name-exact" in ev: conf = "MEDIUM"; note = "unique name in base, no corroboration"
            elif "name-prefix" in ev and ns >= 1: conf = "MEDIUM"; note = "first-name variant + corroboration"
            elif "handle=email" in ev: conf = "MEDIUM"; note = "handle equals an email local-part but display name differs"
            else: conf = "LOW"
            pid = top
            if len(ranked) > 1 and not tie: note = (note + "; " if note else "") + f"{len(ranked)} candidates, best by evidence"
            method = "+".join(cands[top])
        else:
            method = None
        status = "unmatched"
        if pid is not None:
            if pid in blocked: status = "blocked"; note = "NO-CONTACT record -- never write"
            elif conf == "HIGH": status = "auto"
            else: status = "review"
        c.execute("UPDATE x_accounts SET pid=?,match_conf=?,match_method=?,match_note=?,status=?,updated=? WHERE account_id=?",
                  (pid, conf, method, note or None, status, NOW, aid))
        tally[(status, conf)] = tally.get((status, conf), 0) + 1
    # one directory person matched by 2+ X accounts: could be official+personal, or two different people -> the user decides
    multi = c.execute("SELECT pid, group_concat('@'||handle, ' / ') FROM x_accounts WHERE status='auto' GROUP BY pid HAVING COUNT(*)>1").fetchall()
    for pid, hs in multi:
        c.execute("UPDATE x_accounts SET status='review', match_conf='MULTI', match_note=? WHERE status='auto' AND pid=?",
                  ("several X accounts match this person: " + hs + " (same person, or different people?)", pid))
    tally[("review", "MULTI")] = c.execute("SELECT COUNT(*) FROM x_accounts WHERE match_conf='MULTI' AND status='review'").fetchone()[0]
    con.commit()
    # review + new-person files
    cols = ["decision", "account_id", "handle", "display_name", "bio", "follows_me", "i_follow", "dm_out", "dm_in", "dm_last",
            "match_conf", "match_method", "pid", "person_name", "person_org", "person_title", "out_1to1", "match_note"]
    q = """SELECT '',x.account_id,x.handle,x.display_name,x.bio,x.follows_me,x.i_follow,x.dm_out,x.dm_in,x.dm_last,
           x.match_conf,x.match_method,x.pid,p.name,p.org,p.title,o.out_1to1,x.match_note
           FROM x_accounts x LEFT JOIN people p ON p.pid=x.pid LEFT JOIN person_1to1 o ON o.pid=x.pid
           WHERE x.status='review' AND (x.match_conf='MULTI' OR x.dm_convo=1 OR (x.follows_me=1 AND x.i_follow=1) OR x.replies_out+x.mentions_out>=3)
           ORDER BY CASE x.match_conf WHEN 'MULTI' THEN 0 WHEN 'MEDIUM' THEN 1 WHEN 'AMBIG' THEN 2 ELSE 3 END, x.pid, x.dm_out DESC, (x.follows_me AND x.i_follow) DESC"""
    rv = c.execute(q).fetchall()
    with open(os.path.join(OUT, "x-match-review.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(cols); w.writerows(rv)
    nw = c.execute("""SELECT account_id,handle,display_name,bio,follows_me,i_follow,dm_out,dm_in,dm_first,dm_last,gdm_shared
                      FROM x_accounts WHERE status='unmatched' AND dm_out>0 AND (handle IS NOT NULL OR display_name IS NOT NULL) ORDER BY dm_out DESC""").fetchall()
    with open(os.path.join(OUT, "x-new-from-dm.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["account_id", "handle", "display_name", "bio", "follows_me", "i_follow", "dm_out", "dm_in", "dm_first", "dm_last", "gdm_shared"]); w.writerows(nw)
    for k in sorted(tally, key=str): print(k, tally[k])
    print(f"review rows (mutual/DM/3+ replies only): {len(rv)} -> x-match-review.csv; unmatched DM partners: {len(nw)} -> x-new-from-dm.csv")

def cmd_decide(a):
    con = db(); c = con.cursor(); n = {"Y": 0, "N": 0}
    with open(a.csv, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            d = (r.get("decision") or "").strip().upper()[:1]
            if d not in n: continue
            pid = (r.get("pid") or "").strip()
            st = "confirmed" if d == "Y" else "rejected"
            c.execute("UPDATE x_accounts SET status=?,pid=COALESCE(NULLIF(?,''),pid),match_note=COALESCE(match_note,'')||' | user-taught '||?,updated=? WHERE account_id=?",
                      (st, pid, NOW[:10], NOW, r["account_id"]))
            n[d] += 1
    con.commit(); print("decisions:", n)

# ---------------------------------------------------------------- apply
XCOLS = [("x_handle", "TEXT"), ("x_mutual", "INTEGER"), ("x_dm_out", "INTEGER"), ("x_dm_in", "INTEGER"), ("x_last_dm", "TEXT")]

def cmd_apply(a):
    con = db(); c = con.cursor()
    have = {r[1] for r in c.execute("PRAGMA table_info(people)")}
    blocked = {r[0] for r in c.execute("SELECT pid FROM people WHERE engagement LIKE 'NO-CONTACT%' UNION SELECT pid FROM tags WHERE tag='no-contact'")}
    rows = c.execute("""SELECT pid,account_id,handle,follows_me,i_follow,dm_out,dm_in,dm_last,status FROM x_accounts
                        WHERE status IN ('auto','confirmed') AND pid IS NOT NULL AND handle IS NOT NULL
                        ORDER BY pid, status='confirmed' DESC, dm_out+dm_in DESC, (follows_me AND i_follow) DESC""").fetchall()
    best, dupes = {}, []
    for r in rows:
        if r[0] in blocked: continue
        if r[0] in best: dupes.append((r[0], r[2])); continue
        best[r[0]] = r
    if a.dry_run:
        print(f"DRY RUN: would write {len(best)} people; {len(dupes)} extra accounts on already-matched pids:", dupes[:10]); return
    rb = {"ts": NOW, "added_columns": [], "people": {}, "tags": []}
    for col, typ in XCOLS:
        if col not in have: c.execute(f"ALTER TABLE people ADD COLUMN {col} {typ}"); rb["added_columns"].append(col)
    for pid, (_, aid, h, fm, fi, do, di, dl, st) in best.items():
        prev = c.execute("SELECT x_handle,x_mutual,x_dm_out,x_dm_in,x_last_dm FROM people WHERE pid=?", (pid,)).fetchone()
        rb["people"][pid] = prev
        c.execute("UPDATE people SET x_handle=?,x_mutual=?,x_dm_out=?,x_dm_in=?,x_last_dm=? WHERE pid=?",
                  ("@" + h, int(bool(fm and fi)), do, di, dl, pid))
        for tag, on in (("x-mutual", fm and fi), ("x-dm", do > 0)):
            if on and not c.execute("SELECT 1 FROM tags WHERE pid=? AND tag=?", (pid, tag)).fetchone():
                c.execute("INSERT INTO tags(pid,tag,tag_type,source) VALUES(?,?,?,?)",
                          (pid, tag, "status", "user-taught" if st == "confirmed" else "x-archive"))
                rb["tags"].append([pid, tag])
    con.commit()
    p = os.path.join(OUT, "x_apply_rollback_%s.json" % datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    json.dump(rb, open(p, "w")); print(f"applied {len(best)} people, {len(rb['tags'])} tags; extra accounts skipped: {len(dupes)}; rollback -> {p}")
    print("NOW RUN: build_views.py, reseal_nocontact.py, verify_nocontact.py")

def cmd_status(a, con=None):
    con = con or db(); c = con.cursor()
    q = lambda s: c.execute(s).fetchone()[0]
    print("accounts:", q("SELECT COUNT(*) FROM x_accounts"),
          "| followers:", q("SELECT SUM(follows_me) FROM x_accounts"), "| following:", q("SELECT SUM(i_follow) FROM x_accounts"),
          "| mutuals:", q("SELECT COUNT(*) FROM x_accounts WHERE follows_me=1 AND i_follow=1"),
          "| DM partners:", q("SELECT COUNT(*) FROM x_accounts WHERE dm_convo=1"),
          "| I DMed:", q("SELECT COUNT(*) FROM x_accounts WHERE dm_out>0"))
    print("resolved (have handle):", q("SELECT COUNT(*) FROM x_accounts WHERE handle IS NOT NULL"),
          "| mutual+resolved:", q("SELECT COUNT(*) FROM x_accounts WHERE follows_me=1 AND i_follow=1 AND handle IS NOT NULL"),
          "| DM+resolved:", q("SELECT COUNT(*) FROM x_accounts WHERE dm_convo=1 AND handle IS NOT NULL"))
    print("status:", c.execute("SELECT status,COUNT(*) FROM x_accounts GROUP BY 1").fetchall())

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("parse"); s.add_argument("--archive")
    s = sp.add_parser("unresolved"); s.add_argument("--all", action="store_true")
    s = sp.add_parser("ingest"); s.add_argument("csv"); s.add_argument("--source", default="browser")
    sp.add_parser("match")
    s = sp.add_parser("decide"); s.add_argument("csv")
    s = sp.add_parser("apply"); s.add_argument("--dry-run", action="store_true")
    sp.add_parser("status")
    a = ap.parse_args()
    {"parse": cmd_parse, "unresolved": cmd_unresolved, "ingest": cmd_ingest, "match": cmd_match,
     "decide": cmd_decide, "apply": cmd_apply, "status": lambda a: cmd_status(a)}[a.cmd](a)

"""Shared helpers. Paths: the database is <repo>/data/network.db (override with DBPATH), review
files go to <repo>/data/review/, settings live in <repo>/config/. Set RDB_DATA / RDB_CONFIG to
relocate the data or config folder (the smoke test does this to run in a temp directory)."""
import os, re, sqlite3, unicodedata

ROOT   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA   = os.environ.get("RDB_DATA")   or os.path.join(ROOT, "data")       # private: never commit this folder
DB     = os.environ.get("DBPATH")     or os.path.join(DATA, "network.db")
OUT    = os.path.join(DATA, "review")                                    # review sheets, logs, rollbacks
CONFIG = os.environ.get("RDB_CONFIG") or os.path.join(ROOT, "config")

def connect():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def out_path(name):
    os.makedirs(OUT, exist_ok=True)
    return os.path.join(OUT, name)

def read_list(filename):
    """Lower-cased, non-empty, non-comment lines of config/<filename> (empty set if missing)."""
    p = os.path.join(CONFIG, filename)
    if not os.path.exists(p):
        return set()
    with open(p, encoding="utf-8") as f:
        return {ln.strip().lower() for ln in f if ln.strip() and not ln.lstrip().startswith("#")}

# ---- addresses ---------------------------------------------------------------------
# Local parts that mean "a shared inbox or a machine", not a person.
ROLE = re.compile(
    r"^(info|editor|editors|events?|team|contact|support|rsvp|no[-_.]?reply|noreply|do[-_.]?not[-_.]?reply|"
    r"hello|hi|admin|press|political|organizing|fundraising|jobs|careers|sales|programs?|membership|member|"
    r"treasurer|comms|communications|field|donate|help|office|general|newsletter|news|media|outreach|"
    r"volunteer|scheduling|scheduler|advance|digital|tools|vote|billing|accounts|development|operations|"
    r"updates|reply|notifications?|mailer|mailer-daemon|postmaster|bounces?|verification|registration|"
    r"staff|mail|alerts?|subscriptions?|service|orders?|receipts?)([+.\-_0-9]|$)", re.I)
RELAY_DOMAINS = ("googlegroups.com", "groups.io", "groups.google.com", "mailchimpapp.com", "substack.com")

def local_part(email):
    return (email or "").split("@")[0].lower()

def domain(email):
    return (email or "").split("@")[-1].lower() if "@" in (email or "") else ""

def is_role(email):
    return bool(ROLE.match(local_part(email))) or domain(email).endswith(RELAY_DOMAINS)

# Mailboxes people keep when they change jobs. Never treat these as an employer domain.
CONSUMER = {
    "gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "hotmail.com", "outlook.com", "live.com",
    "msn.com", "aol.com", "icloud.com", "me.com", "mac.com", "comcast.net", "verizon.net", "att.net",
    "sbcglobal.net", "protonmail.com", "proton.me", "pm.me", "fastmail.com", "hey.com", "gmx.com",
    "mail.com", "yahoo.co.uk", "hotmail.co.uk", "btinternet.com", "web.de", "gmx.de", "qq.com", "163.com"}

# ---- names -------------------------------------------------------------------------
NAME_STOP = {"jr", "sr", "ii", "iii", "iv", "dr", "mr", "ms", "mrs", "prof", "hon", "rev", "phd", "md", "esq"}
ORGWORD = re.compile(
    r"\b(news|times|post|journal|magazine|reports?|daily|weekly|digest|alerts?|brief|briefing|newsletter|"
    r"bulletin|dispatch|wire|media|press|tv|radio|podcast|party|committee|caucus|coalition|alliance|council|"
    r"association|federation|union|foundation|institute|center|centre|project|fund|network|society|club|"
    r"group|team|staff|campaign|for congress|for senate|for president|pac|action|delivery|services?|store|"
    r"shop|company|inc|llc|corp|university|college|school|chapter|updates?|subscriptions?|notifications?|"
    r"noreply|support|billing|scheduling|customer|account|accounts|bank|airlines|hotel|hotels)\b", re.I)

def deaccent(s):
    return "".join(ch for ch in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(ch))

def clean_name(name):
    """Tidy a header display name: strip quotes, drop 'via Something', flip 'Last, First'."""
    n = re.sub(r"\s+", " ", (name or "").replace('"', "")).strip(" '<>")
    n = re.split(r"\s+via\s+", n, flags=re.I)[0].strip()
    n = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]\s*$", "", n).strip()          # trailing "(she/her)", "[EXT]"
    if "," in n:
        pre, post = [x.strip() for x in n.split(",", 1)]
        if pre and post and " " not in pre and len(post.split()) <= 3:
            n = post + " " + pre
    if n.isupper() and 2 <= len(n.split()) <= 3 and not ORGWORD.search(n):
        n = n.title()                                                   # "JANE SMITH" -> "Jane Smith"
    return n

def name_tokens(name):
    s = deaccent(name).lower().replace("'", "").replace("’", "")
    return [t for t in re.sub(r"[^a-z ]", " ", s).split() if len(t) > 1 and t not in NAME_STOP]

def name_key(name):
    """'first last' key for matching (middle names ignored); None unless the name has two usable tokens."""
    t = name_tokens(name)
    return (t[0] + " " + t[-1]) if len(t) >= 2 else None

def looks_personal(name):
    """True when a display name is shaped like a human's name rather than an org, brand or address."""
    n = (name or "").strip()
    if not n or "@" in n or any(ch in n for ch in "|&/0123456789"):
        return False
    if n.lower().startswith(("the ", "a ", "an ")) or (n.isupper() and len(n) > 5):
        return False
    t = n.split()
    if not 2 <= len(t) <= 5 or ORGWORD.search(n):
        return False
    return all(re.match(r"^[^\W\d_][\w'’.\-]*$", x, re.UNICODE) for x in t)

def phone_key(p):
    d = re.sub(r"\D", "", p or "")
    return d[-10:] if len(d) >= 10 else ""

# ---- safety ------------------------------------------------------------------------
def no_contact_pids(con):
    return {r[0] for r in con.execute(
        "SELECT pid FROM people WHERE engagement LIKE 'NO-CONTACT%' "
        "UNION SELECT pid FROM tags WHERE tag='no-contact'")}

def add_tag(con, pid, tag, tag_type, source):
    if not con.execute("SELECT 1 FROM tags WHERE pid=? AND tag=?", (pid, tag)).fetchone():
        con.execute("INSERT INTO tags(pid,tag,tag_type,source) VALUES(?,?,?,?)", (pid, tag, tag_type, source))

def ensure_columns(con, table, cols):
    have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    for col, typ in cols:
        if col not in have:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")

class Matcher:
    """Match order used by every extra source: exact email -> unique name -> none.
    Build once per script (it indexes all names), then call .find() per incoming row."""
    def __init__(self, con):
        self.con = con
        self.by_name = {}
        for r in con.execute("SELECT pid,name FROM people WHERE record_type='person'"):
            k = name_key(r["name"])
            if k:
                self.by_name.setdefault(k, []).append(r["pid"])

    def find(self, email=None, name=None):
        """Returns (pid, how): how is 'email', 'name', 'ambiguous' or None."""
        if email:
            r = self.con.execute("SELECT pid FROM person_emails WHERE email=?", (email.lower(),)).fetchone()
            if r:
                return r[0], "email"
        hits = self.by_name.get(name_key(name) or "", [])
        if len(hits) == 1:
            return hits[0], "name"
        if len(hits) > 1:
            return None, "ambiguous"
        return None, None

    def add(self, pid, name):
        k = name_key(name)
        if k:
            self.by_name.setdefault(k, []).append(pid)

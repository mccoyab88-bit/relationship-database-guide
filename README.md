# Build a relationship database from your own email, contacts and social data

A playbook for Claude, with working scripts. Give it to your own Claude and it will turn years of
exported email, calendars, phone contacts and social-media history into one local, searchable
database of the people you actually know: who they are, where they work now, how you know them,
how warm the tie is, and which of their email addresses still work.

It is distilled from a real build: about 570,000 emails across three inboxes, plus calendars,
phone contacts, membership rosters and an X (Twitter) archive, became a database of about 18,000
people. The method, the rules and most of the traps described here were learned the hard way
during that build.

---

## Part 1. For the person

### What you end up with

A single SQLite file on your own computer that can answer questions like:

- "Who do I know who works in climate policy?" / "Who do I know at this organization?"
- "What is my history with this person?" (real correspondence, with the newsletters filtered out)
- "Who could introduce me to this person?"
- "Give me a list of people I've personally emailed, with an address that still works."
- "Which of my contacts have changed jobs since I last wrote to them?"

### What you need

| | |
|---|---|
| **Claude with file and shell access on your computer** | Claude Cowork or Claude Code. A chat-only Claude cannot run this: the exports are too large to upload and must not leave your machine. |
| **Python 3.9 or newer** | The scripts use only the standard library. One optional step needs `pip install dnspython`. |
| **Your data exports** | Requested from Google, Apple, X and so on (Phase 1 explains how). They take from minutes to a couple of days to arrive. |
| **Disk space** | About three times the size of your mail export. |
| **A web search tool** (optional) | For confirming where people work now. |
| **Browser automation** (optional) | Only for the social-media layer. |

### What it costs you

Your attention more than your time. Claude does the processing, but the database is only as good
as the judgment calls you make along the way: which records are the same person, who must never
be contacted, which topics matter to you. Expect several working sessions spread over days,
mostly because exports take time to arrive and reviews are best done in short sittings.

### Before you start: this is other people's personal information

The finished database holds private email addresses, mobile numbers and your notes about people.

- **It stays on your computer.** Never upload it, sync it to a shared drive, or commit it to a
  repository. The included `.gitignore` excludes `data/` and your `config/` files.
- **Claude must never send contact details to an outside service.** Web searches use a person's
  name and public employer only. This rule is repeated in Claude's instructions below.
- **Use it for your own relationships.** Depending on where you live and whether you act as an
  individual or for an organization, data-protection law may apply to how you store and use this
  information. This guide is not legal advice.

### How to start

1. Download this folder to your computer.
2. Open it with Claude and say:

   > Read README.md and follow it. Start with Phase 0 and stop at every checkpoint to ask me.

---

## Part 2. For Claude

You are building and maintaining a relationship database for the person you are working with
("the user"). Read this whole part before running anything.

### Ground rules

These are not style preferences. Each one exists because breaking it damaged the data or the
user's trust in it.

1. **Local only.** Contact data (addresses, phone numbers, the user's notes) never goes to a web
   search, an API, or any tool outside the user's machine. A web search may contain a person's
   name and public hints such as an employer. Nothing else.
2. **Never guess.** If you cannot confirm an employer, an identity match or a tag, leave it
   blank and flag it for review. A wrong fact that looks confident is worse than a gap.
3. **The user's word outranks everything.** Record anything they tell you with
   `source='user-taught'` and never let a later automated step overwrite it. Trust order:
   `user-taught` > `internal-evidence` (derived from their own mail) > `observed:<channel>` >
   `web` > `directory:<name>` > `rule:<keyword>`.
4. **Subjective judgments are the user's alone.** How important someone is, how warm the
   relationship is, when to get back in touch: never infer or pre-fill these. The `engagement`
   column is a mechanical label derived from dates and counts, and must be described that way.
5. **Do-not-contact is enforced, not remembered.** Ask for the list early, seal it with
   `no_contact.py`, and re-run that script after every merge, dedupe or ingest.
6. **Every write is reversible.** Scripts default to a dry run. Before anything destructive, copy
   the database and check the copy opens. Keep the rollback files the scripts write.
7. **When evidence is ambiguous, ask in bulk.** Write a review sheet (CSV or spreadsheet) with a
   blank decision column, let the user answer Y/N in one sitting, then apply the answers as
   `user-taught`. Do not interrupt them once per record, and do not decide for them.
8. **Unfound is not absent.** "I could not confirm a current role" is a different claim from
   "they no longer work there". Write the first unless a source supports the second.
9. **Count before you claim.** Report numbers you computed from the database in this session, not
   numbers carried over from an earlier note. Say what you did not check.
10. **Leave a trail.** You will not remember this work next session. Keep `data/START-HERE.md`
    current (see "Working method").

### Working method

- **Run the smoke test first:** `python tests/smoke_test.py`. It exercises every script on
  invented data and should report all checks passed. If it fails, fix the environment before
  touching real exports.
- **One phase at a time.** Each phase below ends with checks and usually a checkpoint with the
  user. Do not start the next phase with a failed check.
- **Keep three documents in `data/`** and update them at the end of every session:
  - `START-HERE.md`: what exists, current counts, what is in progress, open review sheets,
    known problems. Write it for a reader with no memory of this session.
  - `taught.md`: a dated log of every correction or identity fact the user has given you, with
    the evidence. This is how taught facts survive a rebuild.
  - `QUERY-GUIDE.md`: the schema, the views, and the queries that answer the user's common
    questions, including the traps listed under "Querying".
- **Scripts are idempotent.** Re-running one must not duplicate or lose anything. If you write a
  new script, hold it to the same standard: dry run by default, `--apply` to write.
- **After any change to people or mail,** run the closing routine:

  ```
  python scripts/build_1to1.py
  python scripts/build_views.py
  python scripts/no_contact.py
  ```

- **Long jobs:** if your shell has a time limit, use the resumable scripts as designed
  (`scan_bounces.py` and `check_domains.py` take a per-run budget) and split anything else.

### What is in this folder

```
README.md                 this guide
scripts/
  schema.sql              tables (applied by init_db.py)
  common.py               shared helpers: paths, role-address pattern, name matching
  init_db.py              create the database
  index_mbox.py           mail export -> messages + participants (headers only)
  build_people.py         one record per address, names, raw counts
  classify_records.py     person / org / bulk
  build_1to1.py           real correspondence vs blast mail; engagement labels
  ingest_contacts.py      phone contacts (vCard) and rosters (CSV)
  ingest_calendar.py      meeting counts from .ics files
  dedupe.py               find and merge duplicates, with a review sheet
  detectors.py            misfiled addresses, mass-mail platforms, shared inboxes, switchboards
  no_contact.py           seal and verify the do-not-contact list
  apply_tags.py           topic and role tags from your taxonomy
  enrich_queue.py         who to verify on the web next
  apply_enrichment.py     write verification results
  scan_bounces.py         addresses that already bounced
  check_domains.py        domains that can no longer receive mail
  deliverability.py       a verdict for every address
  x_import.py             optional X (Twitter) layer
  build_views.py          safe query views
config/                   *.example files; your real ones are git-ignored
tests/smoke_test.py       end-to-end test on invented data
data/                     created at run time: database, review sheets, logs. Never commit.
```

All scripts read `data/network.db` by default. Set `DBPATH` to use another file.

### The pipeline at a glance

| Phase | What happens | The user's part |
|---|---|---|
| 0 | Interview and setup | Their addresses, do-not-contact list, topics |
| 1 | Request and collect exports | Requests the exports |
| 2 | Index mail headers | |
| 3 | Build people and sort out non-people | Spot-check the classification |
| 4 | Separate real correspondence from blasts | |
| 5 | Layer phone contacts, calendars, rosters | Resolve ambiguous names |
| 6 | Deduplicate | Y/N on uncorroborated pairs |
| 7 | Data-quality detectors | Review the flagged records |
| 8 | Tags and views | Agree the taxonomy |
| 9 | Verify current roles on the web | Correct what the web got wrong |
| 10 | Grade every email address | |
| 11 | Stress test | |
| 12 | Social layer (optional) | Y/N on matches |
| 13 | Hand over and maintain | |

---

### Phase 0. Interview and setup

Ask the user, and write the answers into `config/`:

1. **Every email address they have ever sent from** → `config/self_emails.txt`. Old jobs,
   school, aliases. Then search the mail index for more once it exists (Phase 2 check).
2. **Who must never be contacted** → `config/do_not_contact.txt` (addresses or exact names).
3. **Which accounts and sources exist:** each mailbox, calendar, phone, group roster, curated
   spreadsheet of key contacts, social account.
4. **What they want to ask the database.** This decides the taxonomy in Phase 8.
5. **Where the database should live.** A local folder that is not synced to a shared drive.

Then run `python tests/smoke_test.py` and `python scripts/init_db.py`.

**Checkpoint:** read the self-address list back to the user and ask "is any address missing?"
This is the single most expensive thing to get wrong (see Phase 2).

### Phase 1. Request and collect the exports

Exports take time, so request all of them up front. Menus change; if a step below no longer
matches what the user sees, look up the current instructions for that service.

| Source | How to get it | Format |
|---|---|---|
| Gmail / Google Workspace mail | Google Takeout (takeout.google.com): select Mail, all mail | `.mbox` inside zip parts |
| Google Contacts, Google Calendar | Same Takeout request | `.vcf`, `.ics` |
| iPhone contacts | iCloud.com → Contacts → select all → Export vCard | `.vcf` |
| Other mail providers | Any export that yields mbox (Apple Mail and Thunderbird do). Outlook's `.pst` must be converted to mbox first. | `.mbox` |
| Group and membership rosters | Whatever spreadsheet exists; save as CSV with a header row | `.csv` |
| The user's own lists of key contacts | Same | `.csv` |
| X (Twitter) | Settings → Your account → Download an archive of your data | zip of `.js` files |

Only the Google, iPhone, CSV-roster and X paths were exercised in the build this guide comes
from. Treat the others as untested and verify the output of Phase 2 with extra care.

Notes:

- One Takeout request per Google account. A work account's administrator may have disabled it.
- Leave zips where they are and extract only what you need. A mail export is often 5 to 15 GB.
- A separately maintained list of key relationships is the highest-precision source the user
  has. Ingest it as a roster with `--tag` and treat what it says as `user-taught`.

**Check:** list every file received, its size, and which account it belongs to. Record it in
`START-HERE.md`.

### Phase 2. Index the mail

```
python scripts/index_mbox.py "/path/to/All mail.mbox" personal
python scripts/index_mbox.py "/path/to/work.mbox" work
```

The script streams the file, so size does not matter, and stores headers only: date, sender,
recipients with their display names, subject, `List-Id`, labels and thread id. Message bodies
are never stored.

Design points worth knowing:

- **Sender recovery.** Mailing lists rewrite the From line ("Jane via Group"). The script falls
  back to `X-Original-From`, `Reply-To` and `Sender` so the post is attributed to the person.
- **Thread id.** It uses Gmail's `X-GM-THRID` when present. Without real thread ids, any
  analysis of who shares threads with whom is meaningless, so check that threads group
  (`SELECT COUNT(*) FROM (SELECT thread_id FROM messages GROUP BY 1 HAVING COUNT(*) > 1)`).
- **Display names are stored per recipient.** The first build stored only addresses and had to
  re-scan gigabytes later to recover names.

**Checks:**

- The script prints sent and received counts. **Zero sent messages means a self address is
  missing.** So does a suspiciously low number.
- Find self addresses the user forgot: list the top 30 `from_email` values by message count
  where `direction='received'` and show any that look like the user. Add them to
  `config/self_emails.txt` and re-index.

**Trap:** a missing self address does not fail loudly. The user's own sent mail is filed as
received, and later the user appears as their own most active contact. In the reference build
this happened three separate times with three different addresses.

### Phase 3. Build people, then remove what is not a person

```
python scripts/build_people.py
python scripts/classify_records.py            # dry run: read the sample it prints
python scripts/classify_records.py --apply
```

`build_people.py` creates one record per address, picks the best display name (most frequent
human-shaped name; flips "Last, First"; recovers "First Last" from `first.last@`), and computes
raw sent/received counts. It is incremental: on later runs it only adds addresses it has not
seen, so merges and corrections survive.

`classify_records.py` sets `record_type`:

- `self`: the user's own addresses, all on one record
- `bulk`: machines and senders the user never wrote to (no-reply, notifications, list relays)
- `org`: shared inboxes the user has written to, names shaped like organizations, and
  newsletter clusters (one display name on three or more never-written-to records)
- `person`: everything else

Expect the non-person share to be large. In the reference build about one record in five was an
organization or a machine.

**Checkpoint:** show the user 20 records about to leave `person` and 20 high-traffic records
staying. Fix the patterns in `common.py` (`ROLE`, `ORGWORD`) if their world uses different
words, then apply.

**Traps:**

- Records that carry taught or verified facts, or that are saved in the user's phone, are
  protected from reclassification. Keep it that way in anything you add.
- A broad pattern will catch real offices. A rule on `@mail.` once swept up genuine government
  staff addresses. Always read the dry run.

### Phase 4. Separate real correspondence from blast mail

```
python scripts/build_1to1.py
```

This is the most important idea in the whole build. Raw message counts are useless as a measure
of relationship: most mail is newsletters and campaigns, and much of it carries no `List-Id`
header. A message counts as real one-to-one correspondence only when all of these hold:

- no `List-Id` header and no list label
- the sender is not a role or no-reply address
- at most three addresses on the message
- the contact's own address is not a shared inbox

The script stores the qualifying messages in `msg_1to1`, per-person totals in `person_1to1`
(`out_1to1` = sent by the user, `in_1to1` = received), and derives the `engagement` label from
direct contact only.

**The rule that follows:** a person is a real contact only if `out_1to1 >= 1`, meaning the user
has written to them at least once. Inbound-only does not count. A newsletter sent from a
personal-looking address to one recipient passes every test above; in the reference build 73%
of messages that passed were one-way inbound from senders the user had never written to.

**Check:** the script prints the records with the largest gap between raw and real counts. Show
the top few to the user. A politician's fundraising address with thousands of raw messages and
zero real ones is the expected result.

**Trap:** the three-address limit undercounts small group threads. Treat `person_1to1` as a
ranking signal, not as proof that a relationship is absent.

### Phase 5. Layer the other sources

```
python scripts/ingest_contacts.py contacts.vcf --label phone --phone-contacts          # dry run
python scripts/ingest_contacts.py contacts.vcf --label phone --phone-contacts --apply
python scripts/ingest_calendar.py personal.ics work.ics
python scripts/ingest_contacts.py roster.csv --label club-2024 --tag club --apply
```

Every extra source is matched the same way: **exact email, then a unique full name, then a new
record.** A name that matches two or more existing records is never applied automatically; it
is written to `data/review/<label>-ambiguous.csv` for the user.

What each source is worth:

- **Phone contacts** are the strongest warmth signal available, because the user chose to save
  each one. The script sets `in_phone_contacts` and keeps whatever the user typed in the
  card's company or notes field as `phone_note`. Those notes are often the best description of
  how they know the person.
- **Calendars** give `meetings`, a count of shared events.
- **Rosters and directories** add people the user may never have emailed. They get
  `engagement='Directory (<label>)'` so they never pass as warm contacts, and their tag carries
  `source='directory:<label>'` with the roster's date. A roster is a claim about the past.

Phone numbers from email signatures were also harvested in the reference build. It was not
worth it: most were office switchboards. Prefer numbers from the user's phone.

**Checkpoint:** give the user the ambiguous sheets. After they answer, apply their choices and
log them in `taught.md`.

### Phase 6. Deduplicate

```
python scripts/dedupe.py                       # dry run: prints the plan, writes the review sheet
python scripts/dedupe.py --apply               # merges corroborated duplicates only
python scripts/dedupe.py --decisions data/review/duplicate-review.csv    # after the user's Y/N
```

Then run the closing routine.

One person usually has several addresses across jobs. The script groups person records by
first-plus-last name and splits them by evidence:

- **Corroborated → merged automatically.** A shared phone number, the same address local part
  at two domains, the same organizational domain, or one side with no email at all.
- **Uncorroborated → the user decides.** Same name and nothing else.

Why not merge on name alone? Because it is right most of the time and badly wrong the rest. The
reference build did merge on name. Three records later turned out to have fused two different
people who shared a name, each with real history with the user: one was caught by the user,
two only surfaced months later when social accounts were matched. Their addresses, phone
numbers and histories had to be untangled by hand.

The merge keeps the record with the most real correspondence, fills blanks from the others
without overwriting, sums counts, moves every address, phone and tag, and writes a rollback
file. It refuses to touch do-not-contact records and will not merge a shared inbox into a
person.

**Traps:**

- **Order matters.** Deduplicate after names are resolved, and again after every ingest. Naming
  and ingesting both create new duplicates. The reference build found 48 new name collisions
  that had accumulated since its previous dedupe.
- **Never match names by substring.** An early version matched "elle" inside "Michelle" and
  "Kelley" and fused strangers into one junk record. Match whole first and last tokens.
- **Merges can undo the do-not-contact seal** by carrying tags across. Hence the closing routine.
- When the user says two records are different people, split them, move the addresses and phones
  that belong to each, and write down which is which in `taught.md`.

### Phase 7. Data-quality detectors

```
python scripts/detectors.py
python scripts/detectors.py --apply-blast      # only the unambiguous platform records
```

Four classes of error that survive everything above. Each produces a review sheet:

| Sheet | What it finds | Why it matters |
|---|---|---|
| `gatekeeper-review.csv` | An address whose outgoing mail carries a different person's name than the record it sits on | Typically an assistant's address filed under their boss, because the user addressed mail "to the boss" at that address. Check any senior person's record before trusting it. |
| `blast-senders-review.csv` | One address sending under five or more display names | A mass-mail platform. Whichever persona was indexed first became a fake person. |
| `role-address-review.csv` | A shared inbox that is a named person's primary or only address | An outreach list would reach the inbox, not the person. |
| `shared-phones-review.csv` | One number on three or more people | An office switchboard, not a personal line. |

**Checkpoint:** walk the user through the top of the gatekeeper sheet. For each confirmed case,
move the address to its real owner (creating the record if needed), and if the senior person is
left with no address, tag them `no-direct-address`.

### Phase 8. Tags, taxonomy and views

1. From the Phase 0 answers, draft `config/taxonomy.csv` with the user: the fields, employers
   and roles that matter in their world (see `config/taxonomy.example.csv`).
2. `python scripts/apply_tags.py`
3. `python scripts/build_views.py`

Tags record where they came from. Rule tags fire only on clear evidence in the org, title,
domain or list membership. People with a job but no matching rule go to
`data/review/tags-to-confirm.csv`; they are not guessed.

A tag derived from membership of a large mailing list is broad by design: it means "was on that
list", not "is an expert". Views are ordered by real correspondence so the core of the network
comes first.

**Views (use these, not the raw table):**

| View | Contents |
|---|---|
| `v_people` | Every real person, with 1:1 counts and tags. Excludes organizations, machines, the user and do-not-contact records. |
| `v_relationships` | People the user has actually dealt with: wrote to, met, or saved in their phone |
| `v_warm` | Active or recent direct contact |
| `v_has_phone` | People with a phone number |
| `v_tag_<tag>` | One view per topic, role or funder tag |
| `v_no_contact` | The sealed list, for reference only |

### Phase 9. Verify current roles on the web

Mail tells you where people worked when they wrote. This phase finds out where they work now.
It is the slowest phase and the one that makes the database trustworthy.

```
python scripts/enrich_queue.py 1               # batch 1: names and public hints only
```

For each person in the batch:

1. Search the web using the name plus the public hints printed (known employer, title, employer
   domain). **Never include an email address or phone number.**
2. Cap the effort: one or two searches per person. Then move on.
3. Record one row in `data/enrich_results.csv` (`pid,name,org,title,note,status`):
   - `verified`: a source confirms the current organization and title, and you are confident it
     is the same person (the old employer or field matches what the mail shows). Put the source
     and its date in `note`.
   - `needs-review`: you searched and found no confident match, or the role visibly ended.
     Say which in `note`.
4. `python scripts/apply_enrichment.py --apply`, then the closing routine.

`enrich_results.csv` is the resume token: anyone in it drops out of the queue, so
`enrich_queue.py 1` always returns the next unprocessed people and work is never repeated across
sessions. Higher batch numbers (`2`, `3`...) exist so parallel workers can take separate slices
of the same queue.

What was learned doing about 1,600 of these:

- **About 70% can be verified.** The rest are mostly people with common names writing from
  personal addresses. Do not burn searches on them.
- **Search a whole staff page** when several contacts share a stable institution (a union, a
  university, an established nonprofit). One search can confirm many people.
- **Search individually for campaigns and high-turnover employers.** The contact has usually
  moved on, and the current staff page will not mention them.
- **Never write a row for someone you did not actually search.** If the search tool fails or
  runs out of credit mid-batch, hold those people back. A `needs-review` row would hide them
  from the queue forever.
- **`needs-review` does not clear an old org or title.** Mark a role "(former)" only when a
  source shows it ended. Government and campaign staff often have no public profile at all.
- **You will find deaths:** about one per 175 people at this age of contact list. Tag them
  `deceased` so they never appear in an outreach list.
- **Tag family, doctors and personal services `personal-contact`** so they stop consuming
  searches and stay out of professional lists.
- If you use sub-agents for batches, give each only the names and public hints, and tell them
  the two rules above.

**Checkpoint:** after each batch, show the user the notable changes (people who moved). They
will correct some. Their correction wins: update the record, tag it `user-taught`, log it in
`taught.md`. Corrections also reveal things the web cannot see, such as who actually holds a
role now.

Then lower the bar if the user wants more coverage: `--min-sent 1` opens the thinner contacts.

### Phase 10. Grade every email address

The user will eventually want to email a list. Sending to hundreds of dead addresses damages
their sender reputation, so every address gets a verdict first, **without sending or probing
anything**.

```
python scripts/scan_bounces.py "/path/to/All mail.mbox"      # repeat until 100%, for each mailbox
pip install dnspython
python scripts/check_domains.py                              # needs normal internet access
python scripts/deliverability.py                             # dry run
python scripts/deliverability.py --apply
```

Four kinds of evidence, combined into `data/review/email-deliverability.csv`:

1. **Bounces the user already received.** `scan_bounces.py` reads delivery-failure notices in
   the raw mail and extracts the failed recipients.
2. **Domains that cannot receive mail.** DNS lookups only; no mail server is contacted.
3. **Proof of life.** When that exact address last wrote to the user.
4. **Employer revocation.** An address at an organization the person has since left is dead,
   even though the domain is healthy and old inbound mail makes it look alive. The first three
   checks all miss this. The script compares each address's domain with the person's verified
   current employer from Phase 9.

| Verdict | Meaning | Share in the reference build |
|---|---|---|
| DO NOT SEND | Dead domain, hard bounce, or an employer address for a role known to have ended | 4% |
| EMPLOYER MISMATCH | At an organization that is not the verified employer. Probably revoked. | 3% |
| RISKY | Flagged stale, or last wrote more than three years ago | 45% |
| UNPROVEN | Never wrote to the user | 18% |
| LIKELY OK | Wrote one to three years ago | 14% |
| SAFE | Wrote within twelve months | 16% |

Among people whose current role had been verified, only about a quarter had a SAFE address.
That is the normal state of an old contact list, and the reason this phase exists.

**Rules:**

- `--apply` flags only DO NOT SEND rows as stale. EMPLOYER MISMATCH is never flagged
  automatically, because a second job or a board seat looks identical to a departure.
- Consumer mailboxes (gmail.com and the like) and domains containing the person's own name are
  exempt from the employer check. They survive job changes.
- **Do not add SMTP probing.** Large providers accept every recipient at connection time, so the
  answers are wrong, and probing in volume gets the sender blocklisted. If the user needs deeper
  checking, point them to a commercial verification service that probes from its own
  infrastructure.
- The employer matcher errs toward "matches". It handles compound domains, abbreviations and
  acronyms, but spot-check its MEDIUM mismatches before the user relies on them.

When building a send list, take one address per person: the best verdict, preferring SAFE.

### Phase 11. Stress test

Before the user relies on the database, try to break it. Design queries around their real
questions and integrity probes like these, check every surprising result against the raw
messages before believing it, and fix what is real:

| Probe | Healthy result |
|---|---|
| An address attached to more than one record | 0 (the schema enforces it) |
| A do-not-contact name in any `v_*` view | 0 |
| The user's own name or addresses among the top contacts | 0 |
| Top 50 of `v_relationships` by correspondence | All recognizable people, no newsletters |
| The same query for records where `out_1to1 = 0` | Mostly newsletters: confirms the filter matters |
| Phone numbers held by three or more people | 0 after review |
| `last_seen` in the future | 0 |
| People still named by an address fragment | Shrinking; the rest are not in the data |
| A person the user knows well, looked up by name | One record, right employer, plausible counts |
| A few known job-changers | Old address not SAFE; new employer shown |

Two findings from the reference build that looked like bugs and were not: a topic tag with low
"precision" turned out to be a large coalition mailing list, correctly tagged by membership; and
a list of a thousand "probable duplicate people" was almost entirely newsletters. Investigate
before deleting anything.

### Phase 12. The social layer (optional)

Who follows whom is weak evidence. **Direct messages are the strong signal**, comparable to
having emailed someone. A mutual follow alone must never be reported as a relationship.

```
python scripts/x_import.py parse --archive /path/to/extracted-archive
python scripts/x_import.py unresolved
python scripts/x_import.py ingest resolved.csv
python scripts/x_import.py match
python scripts/x_import.py decide data/review/x-match-review.csv     # after the user's Y/N
python scripts/x_import.py apply --dry-run
python scripts/x_import.py apply
```

How it works and what to expect:

- **The archive identifies accounts by number, not name.** It contains followers, following and
  DM history as account IDs. Names are available only for accounts the user has replied to or
  mentioned. The archive zip is mostly media; extract only `data/*.js`.
- **Resolving names.** If you have browser automation and the user agrees, open their own
  Following page in their logged-in browser and record the profile data the page itself loads
  as it scrolls: account ID, handle, display name, bio, and whether the account follows back.
  Scroll at a human pace and keep the tab visible, since hidden tabs stop loading. Save it as
  CSV (`account_id,handle,display_name,bio,follows_me,i_follow`) and ingest it. The DM inbox
  can be captured the same way; blur or avoid reading message previews, you only need names.
  Old conversations with deleted accounts will never resolve. Automated collection may be
  against the service's terms: keep it to the user's own lists, do it once, and let the user
  decide.
- **Matching.** An exact full-name match is applied automatically only with corroboration that
  does not come from the name itself (the handle equals one of the person's email local parts,
  or the bio names their organization), or when the handle matches the name and there is a
  relationship signal (they follow back, the user has DMed them, or has emailed them). A handle
  that spells the name is not evidence: nearly every handle does.
- **One person, several accounts** goes to review. It is either an official and a personal
  account, or two different people with the same name. In the reference build the social
  matching is what exposed two earlier bad merges.
- People the user has DMed who are not in the database are listed in `x-new-from-dm.csv` and
  are not added automatically. Many are pseudonymous.

In the reference build about 8,000 followed accounts produced about 3,000 mutual follows and,
after the user's review, about 1,100 linked contacts, of whom 280 had DM history. Of 381
matches sent for review the user confirmed 356.

The same pattern applies to any other network with an export: parse, resolve, match
conservatively, review, apply. None besides X was tested.

### Phase 13. Hand over and maintain

1. Write `data/QUERY-GUIDE.md` and bring `data/START-HERE.md` up to date.
2. Show the user five queries that answer the questions they named in Phase 0.
3. Agree what happens next: more verification batches, the review sheets still open, a refresh
   schedule.

**Refreshing with new mail:** export again, re-run `index_mbox.py` with the same label (it
replaces that mailbox's rows), then `build_people.py`, `classify_records.py`, `dedupe.py`, the
closing routine, and `detectors.py`. Taught facts, merges and verifications are preserved
because people are never rebuilt from scratch.

**Backups:** copy the database before every destructive step and confirm the copy with
`PRAGMA quick_check`. Keep the current state, the previous state, and one milestone from before
enrichment began; delete the rest, including stray `-wal` and `-shm` files. Backups of a
multi-hundred-megabyte file pile up quickly.

**Logging outcomes:** when the user sends outreach and tells you what happened, record it in
`outreach_events` (`replied`, `clicked`, `donated`, `auto_reply`...). It is the only layer of
observed behaviour in the database, and an auto-reply often reveals a job change.

---

## Querying

Rules for anyone, human or Claude, who queries the database:

- **Use the views.** Raw queries on `people` return organizations, machines, the user
  themselves, and do-not-contact records. If you must use the table, add
  `record_type='person' AND COALESCE(engagement,'') NOT LIKE 'NO-CONTACT%'`.
- **Rank on `out_1to1`, never on `you_emailed` / `they_emailed`.** The raw columns count blasts.
- **Require `out_1to1 >= 1`** (or `v_relationships`) before calling anyone a contact.
- **Check `stale` and the deliverability verdict** before giving out an address.
- **Say what a result is based on.** "Self-described in a group roster" and "verified on their
  employer's site last month" are different strengths of claim.
- **Text search needs word boundaries.** Searching for one organization's name as a substring
  will also match unrelated words that contain it.

Examples:

```sql
-- People I have really corresponded with at an organization
SELECT name, title, out_1to1, last_1to1 FROM v_relationships
WHERE org LIKE '%Example Org%' ORDER BY out_1to1 DESC;

-- Everyone in a topic, strongest ties first (one v_tag_<tag> view exists per tag in your taxonomy)
SELECT name, org, title, out_1to1 FROM v_tag_climate;

-- My real history with one person (replace 123 with their pid)
SELECT m.date, m.direction, m.subject
FROM person_emails pe JOIN participants p ON p.email = pe.email
JOIN msg_1to1 k ON k.message_id = p.message_id JOIN messages m ON m.id = p.message_id
WHERE pe.pid = 123 GROUP BY m.id ORDER BY m.date DESC LIMIT 20;

-- Who could introduce me: my contacts who share non-list threads with the target
WITH t AS (SELECT DISTINCT m.thread_id FROM messages m
           JOIN participants p ON p.message_id = m.id JOIN person_emails pe ON pe.email = p.email
           WHERE pe.pid = 123 AND m.thread_id <> '' AND m.list_id = '')
SELECT v.name, v.org, COUNT(DISTINCT m.thread_id) AS shared_threads
FROM messages m JOIN participants p ON p.message_id = m.id
JOIN person_emails pe ON pe.email = p.email JOIN v_relationships v ON v.pid = pe.pid
WHERE m.thread_id IN (SELECT thread_id FROM t) AND v.pid <> 123
GROUP BY v.pid ORDER BY shared_threads DESC LIMIT 15;

-- Verified people whose role I confirmed, most-contacted first
SELECT name, org, title, verified, out_1to1 FROM v_relationships
WHERE verified IS NOT NULL ORDER BY out_1to1 DESC;
```

---

## Traps, collected

A checklist to re-read when something looks wrong.

**Identity**
- A self address missing from the config turns the user into their own top contact.
- One address can be filed under the wrong person (assistants, shared inboxes).
- One mailbox can speak under many names (mass-mail platforms).
- Same name is not same person. Corroborate or ask.
- Substring name matching fuses strangers.
- Deduplicate after naming and after every ingest.

**Signals**
- Raw message counts measure newsletters, not relationships.
- Inbound-only is not a relationship, however personal the sender's address looks.
- The newest date on an address means nothing until blasts are filtered out. A single list
  mailing made several long-departed staff look current.
- A mutual follow is weak. A direct message is strong.
- A roster is a dated claim. So is every address and every job title.

**Verification**
- Unfound is not absent.
- A failed search is not a searched person.
- An employer address dies with the job; DNS and old mail will not tell you.
- Do not probe mail servers.

**Safety**
- Merges and ingests can unseal do-not-contact records. Re-run `no_contact.py`.
- Raw SQL bypasses every guarantee the views give.
- The database is other people's private data. It stays local.

**Engineering**
- Never reuse a SQLite cursor inside its own loop: a nested `execute` silently ends the outer
  loop. Fetch all rows first.
- Wrapping an indexed column in `lower()` disables the index. Store addresses lower-cased and
  compare them directly. Build lookups in one pass, not one query per person.
- In environments without real DNS, every lookup fails and every domain looks dead.
  `check_domains.py` refuses to run there; keep that guard.
- If a tool times out on a large file copy, the copy may be silently truncated. Verify backups.

---

## Schema summary

Full definitions are in `scripts/schema.sql`.

| Table | One row per | Notes |
|---|---|---|
| `messages` | Email | Headers only. `direction` is sent or received; `mailbox` is the export label. |
| `participants` | Address on an email | `role` is from, to or cc; `name` is the display name used. |
| `people` | Person, organization, machine or the user | `record_type` decides which. `verified` is set in Phase 9. |
| `person_emails` | Address | Unique: one address, one record. `stale=1` means do not use. |
| `person_phones` | Phone number | `source` says where it came from. |
| `tags` | Fact about a record | `source` gives its provenance. |
| `memberships` | List membership | |
| `msg_1to1`, `person_1to1` | Derived | Rebuilt by `build_1to1.py`. |
| `outreach_events` | Observed response | Filled in as the user reports outcomes. |
| `x_accounts` | Social account | Created by `x_import.py`. |

---

## Testing status

Every script was run end to end on synthetic data by `tests/smoke_test.py` (50 checks), with one
exception: `check_domains.py` needs live DNS and was exercised separately. The scripts are a
cleaned-up, generalized rewrite of the ones used in the original build, not the originals, so
treat your first run on real data as a test: read the dry runs, and compare counts against what
the user expects.

# GENERATION.md: the Claude layer (Phases 3b and 3c)

How the Claude-written texts are made, checked, recorded and tested: library cards and library guide
sections (T1), a character's playbook (D16), and its guide and v2 sections (T2). Claude writes at build
time only (D1): every text is saved as content YAML, reviewed, and rendered offline like hand-written
content. Claude never decides a rule or a number (D2): the resolver decides the rules, templates compute
the numbers, check_math checks them. Code: `src/dnd_doc_builder/generation/`. Phase 3c added the importer
(a character's existing PDFs into a candidate character.yaml: `src/dnd_doc_builder/importer/`, below) and
the playbook gate (D21).

## Commands

```bash
dnd-doc-builder claude check                                   # one tiny live call: key, model, ledger line, cost
dnd-doc-builder claude spend [--since DATE] [--by task|command|step]
dnd-doc-builder claude pack <slug | folder | rules_id> [--section SLOT] [--count]   # the pack as JSON, no call
dnd-doc-builder claude thin <slug | rules_id ...>              # entries too thin to ground advice on, no call
dnd-doc-builder claude card <rules_id> [--write] [notes]       # a library card (T1)
dnd-doc-builder claude library-guide <rules_id> [--write] [notes]
dnd-doc-builder claude claims <rules_id>                       # V6 on a library text, report only
dnd-doc-builder claude playbook <slug> [--write] [--force] [--effort E] [notes]
dnd-doc-builder claude guide <slug> [--section SLOT] [--write] [--force] [--effort E] [notes]
                 [--playbook FILE | --no-playbook] [--out DIR] [--swap SLOT=FILE]
                 [--consistency [--no-regen]]
dnd-doc-builder claude cards --missing <slug | folder | answers> [--list] [--write]   # 3c: a draft's missing cards
dnd-doc-builder claude ready <slug>                            # 3c: what the playbook and builds wait for, no call
dnd-doc-builder characters import <slug> --plan PLAN [--areas N ...]   # 3c: PDFs -> candidate + review sheet
dnd-doc-builder characters import <slug> --accept              # 3c: the signed-off candidate -> the folder
dnd-doc-builder claude status                                  # the library: current / locked, prompt drift
dnd-doc-builder claude contract [--record]                     # the request contract (below)
dnd-doc-builder content status <slug> [--notes]                # a character's sections and playbook
```

`[notes]` is `--note TEXT` (repeatable), `--drop-note N`, `--clear-notes` (below). Every calling command
takes `--mode live|record|replay` (default `$DND_GEN_MODE`, else live) and `--cap USD` (lower only).
Without `--write` a writer goes to `.cache/generation/` and changes nothing else.

## Client, key, ledger and caps

- **Key:** `ANTHROPIC_API_KEY` from the environment or the repo's `.env` (gitignored, never committed).
  It is never printed, logged, put in a replay or ledger line, or left in an error (`secrets.scrub`).
- **Requests:** JSON structured output (`output_config.format`, a strict schema) with `effort` per task;
  Sonnet 5.5 refuses a forced tool call and `thinking: disabled`, so thinking is `adaptive` (the `check`
  task: `between_tools`). Refusal fallbacks are off: a refusal or `max_tokens` is a failed attempt.
- **`generation.yaml`** (committed): per task the model, `max_tokens`, effort and retries; `slot_effort`
  (a slot's own effort: `guide.build-paths: high`); the price table with its date and source; the caps.
  Effort: `low` for cards and library guide sections, `medium` for guide and v2 sections, the claim
  check and the consistency check, `high` for the playbook and build-paths.
- **Ledger** `.cache/api-ledger.jsonl`, one line per call: time, phase, step (`DND_GEN_STEP`), run id,
  command, task, target, model, mode, attempt, outcome, request id, the four token counts, thinking
  tokens, cost. No prompt or response text. Cost uses `output_tokens` only (thinking is inside it).
- **Caps (D11):** $25 for the phase (3c: raised from $20 on 2026-11-29), $2 per command run, checked
  against the worst case before each call (input tokens counted by the API, else estimated high, plus
  `max_tokens` at the output price). A refused call is `refused_by_cap`, and the command exits non-zero.
- **The run floor (3c):** before a run's first billable call the client prints the phase budget left
  (stderr). A run whose worst case (its cap) would leave less than `caps.run_floor_usd` ($1) of the
  phase never starts: it is refused before any call, and the owner decides.
- **Network guard:** the test suite blocks sockets and DNS; live tests run only with `-m live`.

## Consent (D13)

The private register `dnd-app-resources/private/consents.yaml` lists which characters and campaigns may
go to the API (`scope: [..., api]`), with the names their campaign text uses. The pack leaves out every
list item or field that names a party member without an `api` consent (whole words, any case,
possessives, keys too). Before every call (replay included) a fail-closed scan refuses the request if a
left-out name is still anywhere in it (`refused_by_consent`). The invented fixtures need no entry.

## The grounding pack and the cache

Layers, shared ones first, so that every task shares one cached prefix (up to 4 cache breakpoints, all
used by a card):

1. **static** (cached): the style guide, the validators in plain words, the template catalogue, and the
   SRD rules of play (81 `rule` entries, verbatim) and 15 conditions. The same for every task.
2. a card's **class** layer (cached): the owner's features up to level 5 and their option lists, the
   class table. One cache per owner.
3. **subject** (cached): for a character, character.yaml (player text included), the resolver output,
   the template values, the weapon attack templates (base layouts), every rules entry of its features,
   options, feats, spells, items and languages, the class table, the features still to come, the
   choices at the next two choice levels with every option, the campaign layer, the **playbook** (not in
   the playbook's own pack), and exemplars (D12: none for Elias or the fixtures). For a card or library
   guide section, the entry and the entries its text names.
4. **task** (cached): the task's own instructions (`static/task-*.md`) and its output contract
   (`static/output.md`, or `output-playbook.md`).
5. **section** (the user message, never cached): the slot, its purpose and word budget, the rules_ids it
   focuses on, its required parts, the other sections' titles, and the reviewer's notes.

The claim check (V6) and the consistency check (V7) send layers 1-3 without the task layer, with their
own instructions in the user message. Measured: the **output schema** is part of the cached prefix, so
each schema (sections, V6, V7, the playbook) pays one cache write per character per 5 minutes and hits
after that; effort doesn't split the cache. Wren's step 12 run: 91.7 % of input tokens from cache.

Packs are deterministic (same inputs, same bytes) and never read a PDF. `claude pack` writes one to
`.cache/packs/`. The character load behind it is memoized per process on every file's path, size and
mtime (`pack._load`).

## Output: the D10 schema and the mapper

`{blocks: [{kind, text, title, items, header, rows}], grounded_in: [rules_id], reviewer_notes}`, every
field required, `additionalProperties: false` throughout: 0 optional and 0 union-typed parameters
(limits 24 and 16). A block leaves the fields its kind doesn't use as `""` / `[]`. The mapper turns the
blocks into content blocks for the target (guide, v2, card, library-guide; a v2 callout takes no title);
section bars, titles and a card's name, rules_id, source, level and uses come from the slot spec and the
rules data, never from Claude. The playbook has its own flat schema (below).

## The checks

Each returns structured messages (validator, location, what, why); a retry sends the errors back.

- **V1, grounding:** every `grounded_in` id exists and is in the pack.
- **V2, names:** every rules name (a lexicon of all layers) must be in the pack; a name the pack lacks is
  a **pack gap** (stops, no retry: the pack must hold it). Invented Title-Case names fail (bold lead-ins
  exempt); damage types, sizes and creature types are known words.
- **V3, numbers:**
  - in a derived-value context a number equal to a current value **of the same kind** fails (a modifier
    after a sign, a slot count before "slots", a feature's use count before "uses" — the named
    feature's when the sentence names one —, HP, AC, DC, attack); counts in words too;
  - every check_math context (DC N, AC N, +N to hit, HP N, Hit Dice ...) is a template or `const(N)`;
  - a current ability score is `{{score.<ability>}}`;
  - `atk` (the spell attack) never in a sentence or cell that names a weapon: the weapon's own template;
  - a sentence about a later level never uses a class-table template (`col.*`, `slots[n]`, `pb`,
    `prepared`): the message gives the class table's value at that level;
  - dice must be in the pack's rules text; any other number in the pack; `const(N)` needs N in the
    rules text, and check_math honours it through the build's `.consts.json` sidecar.
- **V4, form:** kinds and fields, Markdown-lite, no backticks, no italics on rules names, no "the pack"
  or "this app" in player text, templates evaluate, the word budget, the required parts (`slots.yaml`),
  a card's tip not repeating its text.
- **V5, build:** a draft build with the piece in place adds no check_math mention. For a character
  without base layouts, a dry run's `--swap SLOT=FILE` builds a scratch copy with the generated blocks in
  place of that approved file (its section bar kept).
- **V6, claims (D15):** a second call lists every rules claim of a section, playbook or library text
  with a verdict and a quote; a contradicted claim with a quote the pack holds fails and is sent back;
  unsupported claims are warnings. A compound claim is split. Fewer than one claim per 40 words reruns
  line by line; twice counts as not run. A quote from the playbook supports nothing.
- **V7, consistency:** one call reads all of a character's generated sections (and its playbook) and
  lists contradictions, quotes checked. A section sentence that contradicts a **playbook field**
  regenerates that section once, with a note quoting every field it contradicts (`--no-regen`: report
  only); contradictions between two sections are report-only. It runs after a full `claude guide
  --write`, or with `--consistency` (it reads `--out` for a dry run).

**Retry policy:** one retry with the messages ("fix only the flagged problems"); the command prints what
the retry changed. Still failing (or a refusal, or `max_tokens`): the replies go to
`.cache/generation/failed/`, nothing is written, the command exits non-zero.

**The thin-entry report** (`claude thin`, and before every playbook / guide call; never blocks): entries
whose text gives too little to ground advice on (thin text, no action type for a trigger on someone
else's act, no amount, no recovery, scaling without numbers). The whole SRD: 2 of 393 (Use Magic Device,
Dispel Magic: known false positives).

## The playbook (D16)

A character's tactical decisions, written first, in `playbook.yaml` in the character folder
(`characters/playbook.py`; `claude playbook`, task `playbook`, effort high). Fields, each with a one-line
`reason`: `role`, `position`, `healing_order` (or the main resource order), `slot_plan` (one entry per
spell slot level the character has), `concentration_plan`, `combat_mode` (`default`, `switch_when`),
`off_turn` (the reaction), `next_choices` (each choice at the next two choice levels, `picks` from its
options).

- **Checks:** V1-V4 on every decision and reason (locations name the field), a form check (every slot
  level once, every next choice once with exactly `choose` picks from its options, a healing order), V6.
- **An input of the sections:** it is in layer 3 of every guide and v2 pack and in those sections'
  `inputs_sha256`, so editing it marks them stale. Style guide v4: sections follow it and never offer an
  alternative to its decisions.
- **The intent check and the self-check (3c; `generation/intent.py`, `intent.md`):** right after the
  playbook is written, before it can be approved, one cheap call (task `intent-check`) lists every line
  that contradicts the player's `play_intent` (its text and `avoid` items) and every pair of the
  playbook's own lines a player can't both follow (the combat mode's default against `hold_back`
  against the Concentration plan; one feature given two triggers). Quotes are checked. A verified
  finding regenerates the playbook once, with the intent item and the field quoted, or both fields of a
  self-contradiction; what is left goes to the report. A field whose reason quotes the intent is
  reported, not regenerated; a self-contradiction is never explained away.
- **Current:** `claude guide` refuses without a current playbook (present and not stale). A hand-edited
  (locked) or hand-written playbook is the player's decision and counts as current.

## Writing, locks and notes (D7)

- Hand-written files are never replaced. A **locked** text (its `text_sha256` no longer matches: edited
  by hand) is replaced only with `--force` and a yes. Stale and current generated texts are rewritten.
- **Reviewer's notes build up:** `generated.review_notes` is a list of `{date, text}`, oldest first.
  `--note` adds, `--drop-note N` removes the Nth, `--clear-notes` starts again; every regeneration sends
  all of them, so a ruling holds until the reviewer drops it. Notes are outside both hashes.
- **Dry runs:** without `--write`, into `--out` (default `.cache/generation/<slug>/`). A character without
  base layouts (Elias) takes only a dry run, each slot with `--swap SLOT=FILE` naming the approved file it
  stands for; `--playbook FILE` gives the playbook (a dry run's). The character's folder is never written.

## Recording, replays and prompt changes

Every generated text records the request it was accepted from:

```yaml
generated:
  by: claude-sonnet-5-5
  task: card | library-guide | playbook | guide.<slot> | v2.<slot>
  grounded_in: [rules_id, ...]
  inputs_sha256: ...      # what it was written from (3a's definition; the playbook for guide / v2 sections)
  text_sha256: ...        # the text as written (hand edits lock it)
  prompt_version: style-4+<hash>   # the style guide's version and a hash of the other prompt files
  review_notes: [{date, text}]     # the reviewer's notes it was written with, oldest first
  request_sha256: ...     # the accepted call's request: the key of its replay
```

- **Recording.** `--mode record` saves each response under the sha256 of its canonical request (model,
  system, messages, `max_tokens`, `output_config`, `thinking`): in `tests/replays/` when the pack holds
  nothing private (SRD, the invented fixtures), else in `.cache/replays/` (never committed). Replay files
  hold the response, never the request text. A live run saves no replay, so **`--write` into the
  committed library needs `--mode record`** (3c: `cards.refuse_live_library_write`, before any call);
  the private library and the cache take any mode.
- **The replay tests** load each committed text's `request_sha256` and check that the mapper turns that
  reply into exactly the committed text. They don't rebuild the request, so a prompt change fails no text
  test and regenerates nothing: `content status` and `claude status` report **prompt drift** only.
- **The contract test** (`tests/test_generation_contract.py`) is the one place a prompt change shows: it
  builds today's request for a fresh Wren's `guide.intro` and compares its key with
  `tests/fixtures/contract/wren-guide-intro.json`. After a prompt change you mean, re-record it on
  purpose: `claude contract --record` (one live call).

## Phase 3c: importing a character from its PDFs

`characters import <slug> --plan plan.yaml` reads a party member's existing documents into
`.cache/import/<slug>/` (candidate.yaml, provenance.yaml, review.md, gate.yaml) and nothing else (D4).
The plan (private, in `.cache`) names the files, each file's reader, the pages or form fields each area
reads, the owner's notes file, and the secret terms (F14). A file under the private books folder, or with
the Player's Handbook's sha256, is refused outright.

- **The form readers** (no model, $0; `importer/forms.py`): the official 2014 sheet's AcroForm fields,
  read back through the field map the filler writes with (a fill-then-read test keeps them in step), and
  the D&D Beyond layout's widgets (no /AcroForm), page by page. Each value carries its file, page and field.
- **The D17 page gate** (`importer/gate.py`): before any call, every page is split out and judged,
  fail-closed. A page goes as a one-page PDF only when its text layer *is* its content (no withheld name
  in its text or any widget value, no filled widgets, no raster image); otherwise as its text with every
  line naming a withheld name removed, or not at all (a scan, a form page the readers read, a secret
  page, a page no area uses). `gate.yaml` and the review sheet log each page.
- **The gate receipt** (F15): the consent scan reads only a request's text, and a page image can't be
  scanned. So the gate records the sha256 of every one-page PDF it passed, and the client refuses any
  `document` block whose bytes have no receipt (`gate.check_documents` from `Client._guard`, replays
  included).
- **The area calls** (D18; `importer/areas.py`, `schema.py`): one call per area (some areas in parts),
  task `import`, with a flat strict schema. A value is `{where, value, quote, confidence}`, and **`where`
  is one string**: the evidence label copied exactly (`<file> p<page>`, `<file> p<page> / <field>`, or
  `<file> p0` for the notes), which the mapper parses into `{file, page, field}`. A nested source object
  per value made the compiled grammar too large for the API (a 400); one string per value, with parts of
  at most about eight values, compiles. `quote` is checked locally against the page's or field's text
  (`unverified quote` otherwise), never trusted.
- **`--replay` reuses the keys** the last run recorded: gate.yaml lists each area part's request key,
  and a replay loads exactly those replies, so a later prompt change can't make an old import unreadable.
  `--areas N ...` calls only those areas (live or record) and replays the others.
- **The mapper** (`importer/build.py`, `mapper.py`): never a guess. A name resolves to a rules_id or is an
  `unresolved id` row; a choice is answered only from what the documents state, else it stays an `open
  choice`; ability scores are the sheet's final numbers, and how they were set is a pending ruling when
  the edition mix leaves it to the DM (D21). Story and play_intent are `proposed` (D19).
- **The review sheet and corrections** (`importer/review.py`): every field is a row with its source,
  quote check, confidence and flags. The owner writes `corrections.yaml` (values at a path, a choice
  answer, including a partial one: `{pick: [...], open: N}`; `accept` a flagged row as it is; `unsecret` a
  field; a `note`), each listed in the sheet, then signs it off (`signed_off: {by, date}`).
- **`--accept`** (`importer/accept.py`) writes `content-1b/characters/<slug>/` (character.yaml and the
  base layout files) and `accepted.yaml` (the sign-off, the sha256, and `after_sign_off`: changes made
  after it). It refuses unless the file is signed off, every unresolved id, unverified quote, low
  confidence and conflict row has a correction or an accept, the candidate validates, and the folder has
  no character.yaml yet. Open choices and pending rulings may stay: they are D21 draft items.
- **The write guard** (`paths.guard_write`): anything written from a real character's data (replays,
  packs, candidates, failed-attempt logs, builds, generated text) must resolve under this repo's `.cache/`
  or under that character's own folder, or it is refused before writing. Scratch copies use
  `paths.cache_tempdir`; the tests' `tmp_path` is under `.cache/pytest-tmp/`.
- **`claude cards --missing`** lists (`--list`, no call) or writes every card a draft build is missing,
  each through check-library; a card for a private entry goes to the private library.

## The playbook gate (D21)

Missing outside items are recorded, never guessed. Draft builds are always allowed. Before `claude
playbook` or `claude guide` sends anything, `generation/readiness.py` lists what holds them:

| Item | Holds |
|---|---|
| a pending ruling, `blocks: playbook` (the default) | the playbook, the sections and the non-draft builds |
| a pending ruling, `blocks: build` | only the non-draft builds |
| a rules entry in the character's pack that is `verified: memory` | the playbook and the sections |
| `story.status: proposed` or `play_intent.status: proposed` (D19) | the playbook and the sections |

- **The gating refinement:** a ruling that only explains how a stored value came about (how the scores
  were set, a leftover language slot), or that changes a number the playbook doesn't plan on, is
  `blocks: build`. A ruling that changes how the character plays is `blocks: playbook`. A ruling that
  doesn't reach a character's pack at all (a free-hand ruling for a caster whose spells and hands never
  hit the case) is shown with the evidence, and the owner decides.
- **Proposed picks** are recorded as pending rulings, so they gate as rulings.
- `claude ready <slug>` prints the list (no call; exit 1 while anything holds the playbook). A
  non-draft `render` refuses while any ruling is pending (`render.refuse_pending_rulings`).
- **Player notes** (`notes: [{about, text, by, date}]` in character.yaml) are never resolved as rules.
  They go into packs under the consent and secret rules; a note about a coming choice is quoted in the
  playbook pack, and the form check fails a `next_choices` entry that neither follows it nor says in its
  reason why not.
- **Secrets** (`secret: [{path, note, api}]`, F14) are left out of every pack unless the owner sets `api:
  true` on that item. The party chunk (`pack.party_members`) carries only a member's roster line and, once
  approved, its play_intent text, never its items.

## The style guide

`generation/style.md` (version 8): rules distilled from Elias's approved documents, quoting nothing of
his and naming nothing about him (tests check). Versions: 1 voice, layouts, naming, numbers, never-list;
2 counts as templates, -ize spelling, 2024 slot wording, four-row action table, campaign features as the
pack states them, build paths name only the next choices; 3 turn plans hold only your turn, cheapest
resource first, no hedging on what the pack states, "monster" means any DM-controlled creature, never
drop Concentration to protect it, never reserve a slot level another spell needs; 4 follow the playbook,
never restate its decisions as alternatives; 5-7 the 3c benchmark rounds' rules (git history); 8 (3c)
when a sentence says when to do something the playbook decides, it uses the playbook's own trigger
words, not a narrower, wider or reworded trigger (V7 compares them: topic `triggers`). The playbook's
task adds one trigger per decision, said the same way in every field, and banked dice rolled when the
entry restores the use (after each Long Rest), never "at the start of the day".

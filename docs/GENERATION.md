# GENERATION.md: the Claude layer (Phase 3b)

How the Claude-written texts (library cards, library guide sections, guide and v2 sections) are
made, checked, recorded and tested. Step 8 completes this document; this part covers replays.

## Recording, replays and prompt changes

Every generated text records the request it was accepted from:

```yaml
generated:
  by: claude-sonnet-5-5
  task: card | library-guide | guide-section | v2-section
  grounded_in: [rules_id, ...]
  inputs_sha256: ...      # the character data and rules entries it was written from (3a)
  text_sha256: ...        # the text as written (hand edits lock it)
  prompt_version: style-2+<hash>   # the style guide's version and a hash of the other prompt files
  review_note: ...        # the reviewer's note it was written with (--note), if any
  request_sha256: ...     # the accepted call's request: the key of its replay
```

- **Recording.** `--mode record` saves each API response under the sha256 of its canonical request
  (`generation/replay.py`): in `tests/replays/` when the pack holds nothing private (SRD, fixtures,
  the invented Wren), else in `.cache/replays/` (never committed). Replay files hold the response,
  never the request text.
- **The replay test** (`tests/test_generation_cards.py`) takes each committed text's
  `request_sha256`, loads that replay, and checks that the mapper turns it into exactly the
  committed text. It doesn't rebuild the request from today's prompt files.
- **So a prompt change fails no text test and regenerates nothing.** Changing the style guide, a
  static file or `slots.yaml` changes `prompt_version`; `content status` (character sections) and
  `claude status` (the library) then report **prompt drift**, as information. A text is regenerated
  only when asked: `claude card <rules_id> --write`, `claude library-guide <rules_id> --write`
  (step 6: `claude guide <slug> --section NAME --write`).
- **The contract test** (`tests/test_generation_contract.py`) is the one place a prompt change
  shows: it builds today's request for Wren's first guide section (`guide.intro`) and compares its
  key with `tests/fixtures/contract/wren-guide-intro.json`, whose replay is committed. After a
  prompt change you mean, re-record it on purpose: `dnd-doc-builder claude contract --record`
  (one live call); `claude contract` alone compares without a call.
- **Locks.** A text whose `text_sha256` no longer matches was edited by hand: it is locked, and the
  writers refuse to replace it without `--force` (D7).

## The checks

V1 grounding, V2 names, V3 numbers, V4 form (Markdown-lite, templates, length, required parts from
`slots.yaml`, no "the pack" or "this app" in player text), V5 build (base-layout characters), V6
claims (a second call on the same pack, for sections; fewer than one claim per 40 words of rules
content counts as not run). `generation/validators.py` and `generation/claims.py` document each.

## The playbook (D16)

A character's tactical decisions, written before its guide and v2 sections, in `playbook.yaml` in the
character folder (`characters/playbook.py`; `dnd-doc-builder claude playbook <slug> [--write] [--note]`,
task `playbook`, effort high). Fields, each with a one-line `reason`: `role`, `position`,
`healing_order` (or the main resource order), `slot_plan` (one entry per spell slot level the character
has), `concentration_plan`, `combat_mode` (`default`, `switch_when`), `off_turn` (the reaction), and
`next_choices` (each choice at the next two choice levels, with `picks` from its options).

- **Checks:** V1-V4 on every decision and reason (the same template rules as sections; messages name the
  field, such as `position.reason`), a form check (every slot level once, every next choice once with
  exactly `choose` picks from its options, a healing order), and V6. No V5: it's never printed.
- **An input of the sections:** its decisions are in layer 2 of every guide and v2 section's pack (not of
  cards or library texts, and not of its own pack) and in those sections' `inputs_sha256`, so editing it
  marks them stale. The claim check never counts a quote from the playbook as support.
- **Locks:** like a section (D7). A hand-edited (locked) or hand-written playbook is the player's decision
  and counts as current; `claude guide` refuses to run when the playbook is missing or stale (`--playbook
  FILE` for another one, `--no-playbook` for tests only).
- **V7** also reports any section sentence that contradicts the playbook, naming the field.

## The pack's layers and the cache (step 10d)

Shared layers first, so that every task shares one cached prefix (up to 4 breakpoints, all used by a
card): **static** (the style guide, the validators, the template catalogue, the 81 SRD rules of play and
15 conditions: the same for every task) → a card's **class** layer (the owner's features, one cache per
owner) → **subject** (the character, or a card's entry) → **task** (the task's own instructions and output
contract) → **section** (the user message, never cached). The claim check (V6) and the consistency check
(V7) send the static and subject layers without the task layer, with their own instructions in the user
message, so they read the cache the call they check wrote.

## The thin-entry report (step 10d)

`claude thin <slug | rules_id ...>` (no API call), and before every `claude playbook` and `claude guide`
call: the rules entries in the pack whose text is too thin to ground advice on (thin text, no action
type for a trigger on someone else's act, no amount, no recovery, scaling without numbers;
`generation/thin.py`). It never blocks. On the SRD it lists 2 of 393 entries (known false positives:
Use Magic Device, Dispel Magic).

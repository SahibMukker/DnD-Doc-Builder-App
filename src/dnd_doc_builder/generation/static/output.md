# What you return

Return one JSON object that matches the schema you are given, and nothing else:

- `blocks`: the content, in order. Every block has all six fields; leave the ones its kind doesn't use as `""` or `[]`.
  - `para`: `text` is one paragraph.
  - `h3` (guide) / `subhead` (sheet): `text` is a short heading.
  - `bullets`, `numbered`, `checklist`: `items` is the list, one string per item.
  - `table`: `header` is the column labels, `rows` the rows (each as long as the header). Keep cells short.
  - `callout`: `text` is the boxed note; `title` is an optional short title in the guide. On the v2 sheet a callout takes no title: leave `title` as `""`.
  - `tip` (cards only): `text` is one line of advice for the player.
- `grounded_in`: the rules_id of every rules entry your text explains or names (features, options, spells, feats, items, rules of play). Only ids that appear in this pack.
- `reviewer_notes`: one or two sentences for the human reviewer: anything you were unsure of, or a rule the pack didn't cover. Never printed.

# Text format (Markdown-lite)

- `**bold**` and `*italic*` only. No headings with `#`, no links, no HTML, no `&amp;`-style entities, no `***`.
- Write `·`, `•`, `×` and `–` as the characters themselves.
- A literal asterisk is `\*`.

# Numbers

- A number that is one of the character's current values (proficiency bonus, ability modifiers, saves, spell save DC, spell attack, AC, HP, Hit Point Dice, slots, uses) is always a template: `DC {{dc}}`, `{{sgn(atk)}} to hit`, `{{hp}} HP`, `{{slots[1]}} level 1 spell slots`, `{{col.<column>}} uses`. Never type the value itself, as digits or as a word ("two uses").
- A number from the rules (a range, a duration, a die, a rule's DC) is written as the rules text in this pack writes it. A rule's fixed DC is `{{const(N)}}`: `DC {{const(10)}}` for the concentration save.
- Don't invent numbers. Projections ("at level 5 you get a third slot") are plain text, and only when the class table in the pack says so.

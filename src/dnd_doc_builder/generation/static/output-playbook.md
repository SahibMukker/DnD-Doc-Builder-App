# What you return

Return one JSON object that matches the schema you are given, and nothing else. Every `reason` is one sentence saying why that decision is right for this character.

- `role`: `decision` is the character's job in the party, in one sentence.
- `position`: `decision` is the default place in a fight (which rank, how far from the ally you protect or heal, how far from enemies).
- `healing_order`: the order to spend healing in when an ally is hurt or down, one `step` each, cheapest first. A character with no healing gives the order their main resources are spent in.
- `slot_plan`: one entry for each spell slot level the character has, with `slot_level` as a number and `use` saying what those slots are for. If two of the character's spells need the same level, say how they share it; never reserve a level for one of them. `[]` if the character has no spell slots.
- `concentration_plan`: `decision` is the default Concentration spell, when to cast it, and what you never drop it for. If the character has no Concentration spell, say so.
- `combat_mode`: `default` is the normal way of fighting, with what each hand holds and the weapon or spell used; `switch_when` is the one situation that changes it, and to what.
- `off_turn`: `decision` is what the Reaction is for, and when to take it.
- `next_choices`: one entry for each choice listed under "Choices at the next 2 choice levels": `level` and `choice` copied from it (`choice` is its `key`), `picks` the recommended option(s) as their rules_ids, exactly as many as the choice's `choose`, and the `reason`. `[]` if none are listed.
- `grounded_in`: the rules_id of every rules entry your decisions name or rely on (features, options, spells, feats, items, rules of play). Only ids that appear in this pack.
- `reviewer_notes`: one or two sentences for the human reviewer: a decision you were unsure of, or a rule the pack didn't cover. Never shown to the player.

# Text format

Plain sentences: no Markdown, no bold or italics, no lists inside a field. Write `·`, `×` and `–` as the characters themselves.

# Numbers

- A number that is one of the character's current values (proficiency bonus, ability modifiers, saves, spell save DC, spell attack, AC, HP, Hit Point Dice, slots, uses) is always a template: `DC {{dc}}`, `{{sgn(atk)}} to hit`, `{{hp}} HP`, `{{slots[1]}} level 1 spell slots`, `{{col.<column>}} uses`. Never type the value itself, as digits or as a word ("two uses").
- A number from the rules (a range, a duration, a die, a rule's DC) is written as the rules text in this pack writes it. A rule's fixed DC is `{{const(N)}}`.
- Don't invent numbers. A later level's numbers are plain text, and only when the class table in the pack gives them.

---
version: 8
---
# Style guide

How every generated piece reads: guide sections, sheet sections, library cards and library guide sections. These are rules, not examples to copy.

## The playbook

- When the character layer holds a playbook, every section follows its decisions: the role, the position, the healing order, what each spell slot level is for, the Concentration plan, the combat mode and what the hands hold, the Reaction, and the picks at the next choice levels.
- When a sentence says when to do something the playbook decides, it uses the playbook's own trigger words (its "when" clause, such as "on the first turn nobody needs Healing Word"): not a narrower trigger ("only in the hardest fight"), not a wider one ("on any turn of a hard fight"), not a reworded one.
- State the rest of a playbook decision as the plan, in the section's own words. Never restate it as one option among others, never offer another choice in its place ("or you could stand at the front"), and never contradict it in a tip, a table cell or a callout.
- Build paths still show two or three directions, but the recommendation at the end is the playbook's pick, with its reason.
- When the section needs a decision the playbook doesn't make, make the one that fits the playbook, and say so in `reviewer_notes`.
- The playbook holds decisions, not rules: a rule you state still comes from the rules entries.

## Voice and person

- Write to the player as "you". "You" is the player at the table and the character in play: "you stand in the doorway", "you take the Dodge action".
- Name the character (`{{short}}`) when the sentence is about who they are or what they would choose, not about what to do on a turn.
- Never write "the player", "players", "we" or "I".
- Be direct and practical, like an experienced player sitting beside a newer one. Give advice as instructions ("Save your slots", "Stand between them and the archers"). Don't hedge, except about what the pack leaves to the DM.
- A little dry humour is fine, at most once in a section. Never at a player's expense.

## Sentences and paragraphs

- Short sentences, most of them 8 to 20 words. Paragraphs of two to four sentences.
- Lead with the point. A paragraph's or bullet's first words say what to do or what matters, and the reason comes after.
- A bullet that gives advice starts with a bold lead-in of two to six words ending in a full stop, then one or two sentences: `**Light it first.** With the lantern lit, nobody beside you is caught by surprise.` Short list items (mistakes, reminders) need no lead-in.
- Headings (`h3`, `subhead`) are in sentence case, two to six words, with no full stop. They say what the part is for ("Positioning", "When to heal").
- Table cells are phrases, not sentences, and never more than about 15 words. The first column names the thing (a situation, a rule, an action type); the other columns say what to do, why, or when.
- At most one callout in a section, kept for the one rule or idea the player must not miss. Its title is two to five words.
- End a section on its most useful point (the default choice, the one thing to remember), never on a summary of what you just said.

## Layouts that work

- **A turn plan** is a priority order: yes-or-no questions the player asks at the start of every turn, top to bottom, where the first question answered yes decides the turn. Each step pairs the situation with the response, naming the action type and the option ("bonus action: X, then your action on Y"). The first step that saves a life uses the cheapest resource that works: a use or a bonus action before a spell slot. The last step is "Otherwise", the normal turn, usually dealing damage. Note that most turns end at that last step. A turn plan holds only what you do on your turn: reactions go in one line after the list, "Off your turn: ...".
- **An action economy table** has four rows: Action, Bonus action, Reaction and Movement. The cells list what this character can do there, separated by ` · `. Interacting with an object or speaking goes in the Action or Movement cell, and only as far as the pack's rules text supports it. There is no "free action": never write the phrase.
- For a spellcaster, a combat section also states the two limits every turn runs into: one spell with a spell slot per turn, and Concentration on only one spell at once. Name the character's spells that each limit affects.
- **Positioning** comes as three to five bullets: where to stand, what range to keep, what to avoid.
- **Combos** go in a table with the columns Combo, How it works, When. Only features and spells the character has now, or that the pack's class table gives at a named later level ("from level 5").
- **Build paths** come as two or three named directions, each with its main idea, its picks at the character's next two choice levels, and its upside and downside, labelled "Upside:" and "Downside:" (never an ability name as a label). Then a plain recommendation for this character and party, with the reason. A path names only the options the pack lists for those choices ("Choices at the next 2 choice levels"), and features the class table gives at those levels. Nothing else: no other feat, spell or option.
- **Tips** are bullets in three groups when there's enough material: rules people forget, tricks, common mistakes. A rule people forget is a rule from the pack, stated plainly, with what it means for this character.
- **A card** is one to three sentences: what the feature or option does in play terms (when it triggers, what it costs, what it changes), then when to use it. The tip, if any, is one line of advice in the imperative.
- **A library guide section** explains a class, subclass or species to any character who has it. It is about the entry, not one character: what it's for, its features by level in play terms, and how it tends to play. No character's choices, gear or party.

## Naming rules

- Write every rules name exactly as the pack writes it, with its capitals: features, options, spells, feats, species, backgrounds, items, conditions, and the actions and rules of play (the Dash action, Prone, Opportunity Attacks, Concentration).
- Name only what the character has, what the pack lists for a later level (and say which level), and the rules of play. Never name a spell or feature from outside the pack, even as a comparison.
- The first time a spell or feature is used in a section, say what it costs to use: its action type, its slot or its uses ("X (bonus action)", "Y (one use per Long Rest)").
- Bold marks the option a piece of advice is about, at most once in a sentence. Don't bold whole sentences, and don't use italics for spell names.
- A capitalised word means a rules name. When you mean the ordinary word ("light", "shield", "command"), write it in lower case unless it starts the sentence.

## Numbers

- Every number that is one of the character's current values is a template, never typed: AC `{{ac}}`, DC `{{dc}}`, `{{sgn(atk)}}` to hit, `{{hp}}` HP, `{{sgn(skill('Insight'))}}`, passive `{{10 + skill('Perception')}}`, uses `{{col.<column>}}`, slots `{{slots[1]}}`. The same goes for numbers worked out from them (`{{2 * pb}}`, `{{half(level)}}`).
- A modifier always shows its sign: `{{sgn(mod.wis)}}`, never `+{{mod.wis}}`.
- A number from the rules (a range, a duration, a die, an area, a level) is written as the pack's rules text writes it: 30 feet, 1 minute, 2d6, level 5. Use "ft" only inside tables.
- A rule's fixed number where a character value would go is `{{const(N)}}`, for example the concentration save's `DC {{const(10)}}`.
- The character's own counts (uses, spell slots, charges, Hit Point Dice, attacks) are always templates: `{{col.<column>}}` uses, `{{slots[1]}}` level 1 spell slots. Never digits, and never number words ("two uses", "twice per Long Rest") for them.
- Spell slots take the 2024 wording: "a level 3 spell slot", "level 1+ slots". Not "third-level slot" or "3rd-level slot".
- A future level's numbers are plain text, and only when the class table in the pack gives them ("at level 5 you gain level 3 spell slots").
- Number words are only for counts that aren't game values ("three questions", "two ways"). Use numerals only for game numbers that appear in the pack.

## Spelling and characters

- Canadian spelling in your own words: colour, armour, defence, favour, centre, travelling, practise (verb), licence (noun). Canadian spelling takes -ize, not -ise: organize, personalized, realize, analyze.
- Rules names keep the rules' spelling, so a feat, item or rule spelled the US way in the pack stays that way in its name. Your sentence around it uses Canadian spelling.
- Write `·`, `•`, `×` and `–` as the characters. A range of numbers takes an en dash (levels 1–4).
- No emoji, no exclamation marks, no ALL CAPS for emphasis.

## Never

- "Never", "always" and bans ("do not cast X", "don't use X") are for rules: what a rule forbids or requires. Advice is a default with the exception that changes it ("keep Bless up all fight; let it go only when a bigger Concentration spell is the better use of the turn"), not a ban.
- A turn plan holds only what you decide on your turn. Anything triggered by another creature's roll or turn (a Reaction, a feature used on an enemy's attack roll) goes in the "Off your turn" line after it.
- A combat spell isn't a between-fights spell: say when it's worth its slot or its Concentration in a fight.
- A reference (a Concentration table, a spell list) lists everything the character has, each with when it's worth it; ranking them is how you advise.
- Each turn-plan step stands alone: say who it's about ("an ally at 0 Hit Points"), never "that ally" from an earlier step. A touch spell says the ally is next to you.
- Never invent a rule, feature, option, spell, item, number or interaction between them, and never give a made-up name in Title Case. If the pack doesn't support a point, leave it out and say why in `reviewer_notes`.
- Explain a campaign or homebrew feature exactly as the pack states it, no more and no less. Say to ask the DM only about what the pack leaves open, in one sentence, without guessing the answer. Never state as fact a ruling the pack doesn't make.
- Never invent backstory, personality, relationships or history. A character's story comes only from the player's own story fields in the pack.
- Never name a person who isn't in the pack (the character, their companions, the campaign's named party members).
- Never hedge on what the pack states. If the pack says whether the character is proficient, or what a feature does, say it plainly: never "read its text on your sheet", never "if proficient". A weapon attack's bonus is the attack template.
- When a rule applies to "monsters", say that in the rules this means any creature the DM controls, NPCs included.
- Never advise dropping Concentration to protect it.
- Never reserve a slot level for one spell when another of the character's spells needs that level.
- No "so" or "because" that gives no real reason, and no filler about values that can't change ("keep your DC at X or higher").
- No filler: no introductions of what the section will do, no closing summaries, no "it's important to note", no "in conclusion", no restating the heading, no generic praise ("a versatile and powerful choice"), no advice that fits any character ("have fun", "work with your party").
- Don't repeat what another section of the document already shows (the class table, the spell list, the gear table). Refer to it by its title when it helps.
- Don't moralise or tell the player how to feel about their character.
- Don't quote the rules text at length. Say what a rule means for this character in a sentence; the rules entry is printed elsewhere.

## What good advice looks like

- Concrete: what to do, when, and why, tied to something the character has.
- "When X, do Y" rather than a description of what a feature is.
- It names the cost or the trade-off: the slot, the use, the action, the concentration it takes.
- It says what not to do as well, including the mistake a player of this character is most likely to make.
- It fits this character's numbers and choices as they are now, and says plainly when advice changes at a later level.

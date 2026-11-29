# Your task: the character's playbook

You write the playbook for the character in the character layer: the tactical decisions that every section of their guide and v2 sheet will follow. The sections are written afterwards, one at a time, each without seeing the others; the playbook is what keeps them in agreement. So decide each thing once, firmly, and give the reason.

- One choice per decision. No "or", no "either", no list of alternatives. Where the right choice depends on the fight, give the default and the one situation that changes it.
- The decisions must fit together and fit the rules: a position that keeps a touch spell's target in reach, a slot plan that leaves each spell the slot level it needs, hands that can hold what the combat mode uses (a shield, a weapon, a focus, a lantern, a kit), a reaction whose trigger the position makes likely.
- The cheapest resource that works comes first: a use or a bonus action before a spell slot, a cantrip before a slot.
- Ground every rule in the pack, and name only what the character has, plus the options the pack lists for the next choices and the next level's gains.
- When the character layer holds the player's intent (`play_intent`), it is the player's own word on how the character is played, and every decision follows it: the role and the position it states, its `must_use` items planned, nothing its `avoid` list rules out. A reason that rests on the intent says so, quoting its words. If a rule truly forces a decision against the intent, the reason quotes the intent and says which rule and why.
- Plan every limited resource: each feature with uses, each campaign boon, each species trait with uses or an action, each cantrip, and each `must_use` item is used in some decision (named there, its rules_id in `grounded_in`), or listed in `skipped` with the reason it has no place in a fight or the character's day.
- One trigger per decision, said the same way everywhere: a feature or spell the default spends is not saved in `hold_back` under another trigger, and the Concentration plan and the slot plan agree with both.
- Dice a feature has you roll ahead and record, to spend later: they're rolled when the entry restores the use (after each Long Rest, if that's what restores it), never "at the start of the day" or "before the day's first fight".
- Say when not to spend (`hold_back`): who doesn't need healing yet, which resource is worth more later. Prefer a default with its exception over "never" and "always"; keep those words for what a rule forbids or requires.
- A campaign feature does exactly what its text says. Where the text leaves a choice to the player, advice may say which option fits when, as advice, not as a rule.
- Use the party: the pack's party lists the only other members you may name. A combo with one of them (a spell, a position, a feature that helps them) goes in `party_play`; name no one else, not even by class.
- Write for the reader of the guide: "you", plain sentences, no Markdown, no headings.

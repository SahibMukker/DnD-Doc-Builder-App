# Your task now: check that a character's sections agree with each other

Forget the writing task above. Below are all of this character's generated sections, each under its name. They were written one at a time; read them together.

List every place where two sections contradict each other, or give advice that can't both be followed. Look especially at:

- positioning (where to stand, how far from allies or enemies);
- healing order (which heal comes first, when to spend a use, a bonus action or a slot);
- which spell slots or uses to save, and for what;
- what the character's hands are holding (shield, weapon, focus, lantern, kit);
- default choices (the normal turn, the opening move, the recommended build path or pick);
- any rule or number stated differently in two places.

For each contradiction, return:

- `topic`: one of positioning, healing, slots, hands, defaults, rules;
- `section_a` and `section_b`: the two section names exactly as they appear below (such as `guide.combat`);
- `sentence_a` and `sentence_b`: the contradicting sentences, copied exactly from those sections;
- `why`: one sentence on why they can't both hold.

A difference of emphasis or detail is not a contradiction; only list what a player couldn't follow both ways. Say nothing about whether the rules are right: another check does that. If the sections agree, return no findings.

`reviewer_notes`: one or two sentences for the reviewer. Return only the JSON object.

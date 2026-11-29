# Your task now: check that a character's sections agree with each other

Below are all of this character's generated sections, each under its name. They were written one at a time; read them together.

List every place where two sections contradict each other, or give advice that can't both be followed. If a playbook follows the sections, also list every sentence of a section that contradicts one of the playbook's decisions. Look especially at:

- positioning (where to stand, how far from allies or enemies);
- healing order (which heal comes first, when to spend a use, a bonus action or a slot);
- which spell slots or uses to save, and for what;
- what the character's hands are holding (shield, weapon, focus, lantern, kit);
- default choices (the normal turn, the opening move, the recommended build path or pick);
- when a decision applies: a section that narrows or widens a playbook decision's trigger contradicts it (the playbook casts a spell on the first turn of every fight; the section only in the day's hardest fight, or the other way round);
- any rule or number stated differently in two places.

For each contradiction, return:

- `topic`: one of positioning, healing, slots, hands, defaults, triggers, rules (`triggers`: a section that says when to do something the playbook decides with a different trigger than the playbook's own words);
- `section_a` and `section_b`: the two section names exactly as they appear below (such as `guide.combat`);
- `sentence_a` and `sentence_b`: the contradicting sentences, copied exactly from those sections;
- `playbook_field`: for a contradiction with the playbook, the field it contradicts as the playbook lines name it (such as `position.decision` or `slot_plan[1].use`); then `section_b` is `playbook` and `sentence_b` is that line's text, without its field name. For a contradiction between two sections, `""`;
- `why`: one sentence on why they can't both hold.

A difference of emphasis or detail is not a contradiction; only list what a player couldn't follow both ways. Say nothing about whether the rules are right: another check does that. If the sections agree, return `"findings": []`: an empty list is the right answer then. Never list a finding you don't think is real, not even as a placeholder.

`reviewer_notes`: one or two sentences for the reviewer. Return only the JSON object.

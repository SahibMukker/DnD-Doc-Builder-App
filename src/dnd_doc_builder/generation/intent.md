# Your task now: check the playbook against the player's intent

Below are the player's intent for this character (its text, the features they want planned, and what they want avoided) and the playbook just written for it, one line per field.

List every playbook line that contradicts the intent: a role or position the intent rules out, advice the `avoid` list forbids, a plan that works against what the intent says comes first. Look especially at:

- the role and the default position (front line or back, how far from the allies, whether to chase);
- healing: whom to heal and when, and what the intent says not to heal;
- what the intent says to do first in a fight, and what last;
- every `avoid` item: a line that tells the player to do it is a contradiction.

For each contradiction, return:

- `playbook_field`: the field exactly as the playbook lines name it (such as `position.decision` or `healing_order[1].step`);
- `sentence`: that line's text, copied exactly, without its field name;
- `intent_item`: the words of the intent it contradicts, copied exactly from the intent text or from one `avoid` item;
- `why`: one sentence on why a player can't follow both.

A line that adds detail the intent doesn't mention is not a contradiction. A line whose own reason quotes the intent and says why a rule forces the difference is still listed: the reviewer reads it. Say nothing about whether the rules are right: another check does that. If the playbook follows the intent, return no findings.

`reviewer_notes`: one or two sentences for the reviewer. Return only the JSON object.

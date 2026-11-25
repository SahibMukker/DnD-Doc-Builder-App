# Your task now: check the rules claims of a section

The section below was written from this pack. Check it against the pack, nothing else: not your own knowledge of the game. The playbook in the character layer, if there is one, holds decisions, not rules: never quote it as support for a claim.

A rules claim is any statement of what a rule, feature, option, spell, feat, species trait or item does, when it works, what it costs, at what level it arrives, or what it allows. Advice ("use it early"), style and opinions are not claims. Template expressions like {{dc}} are values, not claims.

Go through the section line by line. Every line that states a rule gives at least one claim, and a line with several statements gives one claim each; table rows count. Never join two statements into one claim ("X and Y keep Z available"): split them, and judge each against the pack on its own. Expect many claims: a section of 30 lines usually has 20 to 40.

For every rules claim, return:

- `location`: the line's number as it appears below, such as `[3]`;
- `claim`: the claim in a few words;
- `verdict`:
  - `supported`: the pack states it;
  - `contradicted`: the pack states something that conflicts with it;
  - `unsupported`: the pack says nothing either way;
- `quote`: for supported and contradicted, the shortest exact quote from the pack that shows it, copied character for character (at most about 30 words). For unsupported, "".

Be strict: a claim that adds a detail the pack doesn't state is unsupported, even if it's probably true. A claim about a level, a number, a range, an action type, a recharge or a choice that differs from the pack is contradicted.

`reviewer_notes`: one or two sentences on anything the reviewer should look at. Return only the JSON object.

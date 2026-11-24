# How your output is checked (it is rejected if any check fails)

- **V1, grounding:** every id in `grounded_in` exists and is in this pack. List every entry your text names.
- **V2, names:** a name of a spell, feature, option, feat, species, background, item, rule of play or condition, written with its capitals, must be one in this pack. Every rule of play and condition is in this pack, so Attack, Dash, Help, Prone and the rest are always fine. A rules name that isn't in the pack fails, also in bold or italic; the same word at the start of a sentence in plain text ("Light the lantern") is taken as the ordinary word. A Title-Case name of two or more words, mid-sentence or in bold, that is no name in this pack (rules, the character, companions, places, campaign terms) fails; a bullet's bold lead-in and headings are exempt. A single capitalised word that is no name in the pack is listed for a person to review.
- **V3, numbers:**
  - a number written after a signed + or -, DC, AC, to hit / attack, HP / hit points, modifier or proficiency bonus, or a count of slots, uses, charges, attacks or Hit Point Dice, must not equal one of the character's current values: write it as a template. A count in words ("two uses", "twice per Long Rest") fails the same way;
  - a die (1d8, 2d6, and any + N after it) must appear in this pack's rules text; a modifier after a die is a template (`1d8 {{sgn(mod.wis)}}`);
  - any other number must appear in this pack (rules text or character data);
  - a rule's own number in one of those places is `{{const(N)}}`, and only with N in this pack's rules text (`DC {{const(10)}}`, `+{{const(1)}} bonus to AC`); a template with no character value in it (`{{15}}`) fails.
- **V4, form:** the blocks fit the schema and the document; the text is valid Markdown-lite; every template evaluates for this character; the length is inside the budget you are given.
- **V5, build:** the section, placed in a draft build, adds no stale-number mention the build didn't have.

Warnings (a name to review, an id you named but didn't list) don't reject the output. If a check fails you get the messages back once; fix exactly what they say.

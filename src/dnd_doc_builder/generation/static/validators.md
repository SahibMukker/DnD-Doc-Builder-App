# How your output is checked (it is rejected if any check fails)

- **V1, grounding:** every id in `grounded_in` exists and is in this pack.
- **V2, names:** every name of a spell, feature, option, feat, species, background, item or condition you write must be one in this pack. Basic actions and conditions (Attack, Dash, Disengage, Dodge, Help, Hide, Ready, Search, Prone ...) are fine. Capitalised phrases that are no rules name and no name from the character or campaign are listed for a person to review.
- **V3, numbers:** a value equal to one of the character's derived numbers, written next to DC, AC, to hit / attack, HP / hit points, modifier, proficiency bonus, a signed +N or -N, or a count of slots, uses or charges, must be a template. A die (1d8, 2d6) must appear in this pack's rules text. Any other number must appear in this pack (rules text or character data), or be `{{const(N)}}` with N in the rules text.
- **V4, form:** the blocks fit the schema and the document; the text is valid Markdown-lite; every template evaluates for this character; the length is inside the budget you are given.
- **V5, build:** the section, placed in a draft build, adds no stale-number mention the build didn't have.

If a check fails you get the messages back once; fix exactly what they say.

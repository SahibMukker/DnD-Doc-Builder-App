"""dnd-doc-builder: builds a character's three documents (the filled official 5E sheet, the
readable v2 sheet and the "Playing <name>" guide) from a character folder of YAML data and
content, and keeps them accurate across updates.

Start at render.build_documents (or the `dnd-doc-builder` command, cli.py). The content format
is docs/DATA_FORMAT.md; `dnd-doc-builder validate` checks a folder without building.
"""

__version__ = "0.1.0"

"""Rules data: SRD 5.2.1 as structured, attributed entries (Phase 2), plus private layers.

  models.py   pydantic models of every entry kind (the format: docs/RULES_FORMAT.md)
  loader.py   the source registry, datasets, layers (SRD, private, campaign, character) and lookup
  check.py    `dnd-doc-builder rules ...`, name resolution for validate, check-library
  data/       the built-in data: sources.yaml and one folder per dataset (srd-5.2.1/)
"""

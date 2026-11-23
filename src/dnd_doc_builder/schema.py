"""JSON Schema of the content format (`dnd-doc-builder schema --out docs/content.schema.json`).

Generated from the pydantic models in blocks.py, so it can't drift from what the engine accepts
(a test regenerates it and compares with the committed file). The schema covers the shape only:
Markdown-lite, templates and the markup allowlists are checked by `dnd-doc-builder validate`.

Entry points ($defs):
  v2_section / guide_section   a section file: a list of blocks
  v2_doc / guide_doc           a content folder's _doc.yaml
  library_section              <library>/guide/<name>.yaml (include blocks)
"""
from __future__ import annotations

import json

from pydantic.json_schema import models_json_schema

from . import blocks as B


def _block_list(kinds: dict, defs_of: dict) -> dict:
    bare = sorted(n for n, m in kinds.items() if not any(f.is_required() for f in m.model_fields.values()))
    options = [{"type": "string", "enum": bare, "description": "a block with no fields, as a bare name"}]
    for name, model in sorted(kinds.items()):
        value = [defs_of[model]]
        if model.short is not None:                       # the short form: `- para: "text"`
            value.append(_field_schema(model, model.short, defs_of))
        if not any(f.is_required() for f in model.model_fields.values()):
            value.append({"type": "null"})
        options.append({"type": "object", "properties": {name: {"anyOf": value}}, "required": [name],
                        "additionalProperties": False})
    return {"type": "array", "items": {"anyOf": options}}


_FIELD_CACHE: dict = {}


def _field_schema(model, field_name, defs_of):
    """The JSON schema of one field (the short form's value), taken from the model's schema."""
    key = (model, field_name)
    if key not in _FIELD_CACHE:
        _FIELD_CACHE[key] = model.model_json_schema(ref_template="#/$defs/{model}")["properties"][field_name]
    return _FIELD_CACHE[key]


def content_schema() -> dict:
    v2 = {**B.V2_BLOCKS, **B.V2_DATA_BLOCKS}
    guide = {**B.GUIDE_BLOCKS, **B.GUIDE_DATA_BLOCKS}
    models = sorted(set(v2.values()) | set(guide.values())
                    | {B.V2Doc, B.GuideDoc, B.LibrarySection}, key=lambda m: m.__name__)
    keys, top = models_json_schema([(m, "validation") for m in models], ref_template="#/$defs/{model}")
    defs = dict(top.get("$defs", {}))
    defs_of = {m: keys[(m, "validation")] for m in models}
    defs["v2_section"] = _block_list(v2, defs_of)
    defs["guide_section"] = _block_list(guide, defs_of)
    defs["v2_doc"] = defs_of[B.V2Doc]
    defs["guide_doc"] = defs_of[B.GuideDoc]
    defs["library_section"] = defs_of[B.LibrarySection]
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "dnd-doc-builder content (v2 / guide section files, _doc.yaml, library guide sections)",
        "description": __doc__.split("\n\n")[1].replace("\n", " "),
        "$defs": dict(sorted(defs.items())),
    }


def schema_text() -> str:
    return json.dumps(content_schema(), indent=2, ensure_ascii=False, sort_keys=False) + "\n"


# ---------------------------------------------------------------- rules data
def rules_schema() -> dict:
    """JSON Schema of the rules data (`dnd-doc-builder rules schema --out docs/rules.schema.json`).
    Entry points ($defs): entry_file (one entry or a list of entries), sources_file, dataset_file,
    and one model per entry kind. Markdown-lite, layering and the source rules are checked by
    `dnd-doc-builder rules validate`, not by the schema."""
    from .rules import models as R
    models = sorted(set(R.MODELS.values()) | {R.SourcesFile, R.Dataset, R.PrivateDataset}, key=lambda m: m.__name__)
    _, top = models_json_schema([(m, "validation") for m in models], ref_template="#/$defs/{model}")
    defs = dict(top.get("$defs", {}))
    entry = {"oneOf": [{"$ref": f"#/$defs/{m.__name__}"} for m in R.MODELS.values()]}
    defs["entry"] = entry
    defs["entry_file"] = {"anyOf": [{"$ref": "#/$defs/entry"}, {"type": "array", "items": {"$ref": "#/$defs/entry"}}]}
    defs["sources_file"] = {"$ref": "#/$defs/SourcesFile"}
    defs["dataset_file"] = {"$ref": "#/$defs/Dataset"}
    defs["private_dataset_file"] = {"$ref": "#/$defs/PrivateDataset"}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "dnd-doc-builder rules data (entry files, sources.yaml, _dataset.yaml)",
        "description": "Generated from dnd_doc_builder/rules/models.py. Covers the shape only: Markdown-lite, "
                       "layering (replaces) and the source rules are checked by `dnd-doc-builder rules validate`.",
        "$defs": dict(sorted(defs.items())),
    }


def rules_schema_text() -> str:
    return json.dumps(rules_schema(), indent=2, ensure_ascii=False, sort_keys=False) + "\n"


# ---------------------------------------------------------------- character.yaml
def character_schema() -> dict:
    """JSON Schema of character.yaml (`dnd-doc-builder characters schema --out
    docs/character.schema.json`). It is also the tool schema Claude fills in when it imports a
    character (Phase 3c). The rules checks (build rules_ids, choices, conflicts) are
    `dnd-doc-builder validate` / `characters resolve`, not the schema."""
    from .characters.models import CharacterFile
    s = CharacterFile.model_json_schema(ref_template="#/$defs/{model}", by_alias=True)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "dnd-doc-builder character.yaml",
        "description": "Generated from dnd_doc_builder/characters/models.py. character.yaml records the "
                       "character's choices and inputs; every number is derived. Choice keys: "
                       "<rules_id>[/<feature>]/<choice>[@<level>] or core/<choice> (docs/DATA_FORMAT.md).",
        **{k: v for k, v in s.items() if k != "title"},
    }


def character_schema_text() -> str:
    return json.dumps(character_schema(), indent=2, ensure_ascii=False, sort_keys=False) + "\n"

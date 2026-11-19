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
        ref = defs_of[model]
        value = [ref]
        if model.short is not None:
            value.append(model.model_fields[model.short].annotation and
                         _field_schema(model, model.short, defs_of))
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
    models = sorted(set(B.V2_BLOCKS.values()) | set(B.GUIDE_BLOCKS.values())
                    | {B.V2Doc, B.GuideDoc, B.LibrarySection}, key=lambda m: m.__name__)
    keys, top = models_json_schema([(m, "validation") for m in models], ref_template="#/$defs/{model}")
    defs = dict(top.get("$defs", {}))
    defs_of = {m: keys[(m, "validation")] for m in models}
    defs["v2_section"] = _block_list(B.V2_BLOCKS, defs_of)
    defs["guide_section"] = _block_list(B.GUIDE_BLOCKS, defs_of)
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

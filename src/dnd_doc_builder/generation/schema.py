"""The generation schema (D10): flat, strict, one per request (JSON structured output).

    {"blocks": [{"kind": <KIND>, "text": str, "title": str, "items": [str], "header": [str],
                 "rows": [[str]]}, ...],
     "grounded_in": [rules_id, ...],
     "reviewer_notes": str}

Every field is required and every object has `additionalProperties: false`: 0 optional parameters
(the API's limit is 24), 0 union-typed (16), no numeric or length bounds (the strict-schema
subset refuses them). A block leaves the fields its kind doesn't use as "" or []; the mapper ignores
them and V4 fails a block that fills one. SCHEMA is what the request sends: it's derived from the
pydantic models below (a test checks it against the literal D10 schema).
"""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

KINDS = ("para", "h3", "subhead", "bullets", "numbered", "checklist", "table", "callout", "tip")
Kind = Literal["para", "h3", "subhead", "bullets", "numbered", "checklist", "table", "callout", "tip"]
FIELDS = ("text", "title", "items", "header", "rows")


class GenBlock(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Kind
    text: str
    title: str
    items: list[str]
    header: list[str]
    rows: list[list[str]]

    def filled(self) -> set[str]:
        return {f for f in FIELDS if getattr(self, f)}


class GenOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    blocks: list[GenBlock]
    grounded_in: list[str]
    reviewer_notes: str


def _inline(schema: dict) -> dict:
    """pydantic's JSON Schema with $refs inlined and titles dropped (what the API is sent)."""
    defs = schema.get("$defs", {})

    def walk(v):
        if isinstance(v, dict):
            if "$ref" in v:
                return walk(defs[v["$ref"].split("/")[-1]])
            return {k: walk(x) for k, x in v.items()
                    if k != "$defs" and not (k == "title" and isinstance(x, str))}   # a "title" property stays
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v
    return walk(schema)


SCHEMA = _inline(GenOutput.model_json_schema())


def parse_output(text: str | None) -> tuple[GenOutput | None, str | None]:
    """(the output, None) or (None, why it isn't one)."""
    if not text:
        return None, "the reply has no text"
    try:
        data = json.loads(text)
    except ValueError as e:
        return None, f"the reply isn't JSON ({e})"
    try:
        return GenOutput.model_validate(data), None
    except ValidationError as e:
        errs = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:5])
        return None, f"the reply doesn't match the schema ({errs})"

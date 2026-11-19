"""Loading YAML files that come from users (content blocks, libraries, campaigns, character data).

  - yaml.SafeLoader underneath (no Python tags), and on top of it:
  - anchors (&name), aliases (*name) and merge keys (<<) are refused
  - duplicate keys in a mapping are refused (YAML would silently keep the last one)
  - files over MAX_CONTENT_BYTES (256 KB) are refused before parsing
  - the text must be UTF-8

Errors are ContentError with the file and line.
"""
from pathlib import Path

import yaml

MAX_CONTENT_BYTES = 256 * 1024


class ContentError(ValueError):
    """A content file that can't be loaded or doesn't match the schema; names file and line."""


class _NoAliasLoader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            ev = self.peek_event()
            raise ContentError(f"{self.name}:{ev.start_mark.line + 1}: aliases (*{ev.anchor}) are not allowed")
        ev = self.peek_event()
        if getattr(ev, "anchor", None) is not None:
            raise ContentError(f"{self.name}:{ev.start_mark.line + 1}: anchors (&{ev.anchor}) are not allowed")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                raise ContentError(f"{self.name}:{key_node.start_mark.line + 1}: merge keys (<<) are not allowed")
            key = self.construct_object(key_node, deep=True)
            try:
                dup = key in seen
            except TypeError:
                raise ContentError(f"{self.name}:{key_node.start_mark.line + 1}: a mapping key must be text or a number") from None
            if dup:
                raise ContentError(f"{self.name}:{key_node.start_mark.line + 1}: duplicate key {key!r}")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


class Loaded:
    """A loaded file: .data, and .item_lines (1-based line of each top-level list item)."""

    def __init__(self, path, data, item_lines):
        self.path, self.data, self.item_lines = path, data, item_lines


def read_text(path, limit=MAX_CONTENT_BYTES):
    path = Path(path)
    size = path.stat().st_size
    if size > limit:
        raise ContentError(f"{path}: {size:,} bytes, over the {limit:,}-byte ({limit // 1024} KB) limit for content files")
    raw = path.read_bytes()
    if len(raw) > limit:
        raise ContentError(f"{path}: over the {limit:,}-byte ({limit // 1024} KB) limit for content files")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ContentError(f"{path}: not UTF-8 text (byte {e.start})") from None


def load(path):
    """Load one YAML file safely (see the module docstring). Returns Loaded."""
    path = Path(path)
    text = read_text(path)
    loader = _NoAliasLoader(text)
    loader.name = str(path)
    try:
        node = loader.get_single_node()
        data = loader.construct_document(node) if node is not None else None
    except yaml.YAMLError as e:
        raise ContentError(f"{path}: not valid YAML: {e}") from None
    finally:
        loader.dispose()
    lines = [item.start_mark.line + 1 for item in node.value] if isinstance(node, yaml.SequenceNode) else []
    return Loaded(path, data, lines)


def load_data(path):
    """Just the data ({} for an empty file)."""
    data = load(path).data
    return {} if data is None else data

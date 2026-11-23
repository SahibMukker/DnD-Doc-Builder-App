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
    """A loaded file: .data, .item_lines (1-based line of each top-level list item) and .node
    (the composed YAML node, for line_of)."""

    def __init__(self, path, data, item_lines, node=None):
        self.path, self.data, self.item_lines, self.node = path, data, item_lines, node

    def line_of(self, keys):
        """1-based line of the value at keys (mapping keys / list indexes), or of the deepest
        part of it that exists; None for an empty file."""
        node, line = self.node, None
        if node is None:
            return None
        line = node.start_mark.line + 1
        for k in keys:
            if isinstance(node, yaml.MappingNode):
                for kn, vn in node.value:
                    if kn.value == str(k):
                        node = vn
                        line = kn.start_mark.line + 1
                        break
                else:
                    return line
            elif isinstance(node, yaml.SequenceNode) and isinstance(k, int) and 0 <= k < len(node.value):
                node = node.value[k]
                line = node.start_mark.line + 1
            else:
                return line
        return line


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
    return Loaded(path, data, lines, node)


def load_data(path):
    """Just the data ({} for an empty file)."""
    data = load(path).data
    return {} if data is None else data


# ---------------------------------------------------------------- canonical writer
#
# One way to write any content file, so that files the app writes (and diffs of them) are stable:
#   - a leading block of `#` comment lines is kept (the file's header); other comments are not
#   - mappings in block style, keys in their original order, except a `choices` mapping (a
#     character's choice keys: character.yaml, answers files), whose keys are sorted, so the
#     same choices always write the same text however they were added
#   - flow style (one line) for: a list inside a list (a table row, a pair), the lists under
#     FLOW_KEYS, and a list of numbers; a mapping inside a flow list ({text: ..., style: ...})
#   - quoting: a string is written plain when YAML reads it back as the same string, otherwise in
#     single quotes ('+4', 'No', '18', 'a: b'); a string with a line break is a literal block (|-)
#   - no line wrapping, UTF-8, LF line endings, one trailing newline
FLOW_KEYS = frozenset({"widths", "header", "cols", "cells", "highlight_rows", "order", "features", "otherwise"})
SORTED_KEYS = frozenset({"choices"})


class _Flow(list):
    pass


class _FlowMap(dict):
    pass


class _CanonicalDumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True

    def choose_scalar_style(self):
        style = super().choose_scalar_style()
        return "'" if style == '"' and self.analysis.allow_single_quoted else style


def _repr_str(d, s):
    return d.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None)


_CanonicalDumper.add_representer(str, _repr_str)
_CanonicalDumper.add_representer(_Flow, lambda d, v: d.represent_sequence("tag:yaml.org,2002:seq", v, flow_style=True))
_CanonicalDumper.add_representer(_FlowMap, lambda d, v: d.represent_mapping("tag:yaml.org,2002:map", v.items(), flow_style=True))
_CanonicalDumper.add_representer(dict, lambda d, v: d.represent_mapping("tag:yaml.org,2002:map", v.items(), flow_style=False))
_CanonicalDumper.add_representer(list, lambda d, v: d.represent_sequence("tag:yaml.org,2002:seq", v, flow_style=False))


def _scalar(v):
    return not isinstance(v, (dict, list))


def _shape(v, key=None, in_list=False, in_flow=False):
    if isinstance(v, dict):
        flat = all(_scalar(x) for x in v.values())
        if in_flow:
            if not flat:
                raise ContentError("a mapping inside a table row must hold plain values only")
            return _FlowMap(v)
        items = sorted(v.items()) if key in SORTED_KEYS else v.items()
        return {k: _shape(x, key=k) for k, x in items}
    if isinstance(v, list):
        nums = bool(v) and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
        flow = in_flow or in_list or key in FLOW_KEYS or nums
        if flow and all(_scalar(x) or (isinstance(x, dict) and all(_scalar(y) for y in x.values())) for x in v):
            return _Flow(_shape(x, in_flow=True) for x in v)
        return [_shape(x, in_list=True) for x in v]
    if isinstance(v, str) and "\n" in v and in_flow:
        raise ContentError(f"a multi-line text can't go in a table row: {v[:40]!r}")
    return v


def dump(data, header: str = "") -> str:
    """The canonical text of a content file (see above). `header`: comment lines to keep."""
    body = yaml.dump(_shape(data), Dumper=_CanonicalDumper, sort_keys=False, allow_unicode=True,
                     width=10 ** 9, default_flow_style=False, indent=2)
    if header and not header.endswith("\n"):
        header += "\n"
    return header + body


def header_of(text: str) -> str:
    """The leading `#` comment lines of a file's text (with blank lines among them)."""
    out = []
    for line in text.replace("\r\n", "\n").splitlines(keepends=True):
        if line.startswith("#") or (out and not line.strip()):
            out.append(line)
        else:
            break
    while out and not out[-1].strip():
        out.pop()
    return "".join(out)


def write(path, data, header: str = ""):
    """Write a content file in canonical form, and check that it loads back to the same data."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = dump(data, header)
    path.write_bytes(text.encode("utf-8"))
    if load(path).data != data:
        raise ContentError(f"{path}: the canonical writer changed the data (a bug in content_yaml.dump)")
    return path


def canonical_text(path) -> tuple[str, str]:
    """(the file's text, what the canonical writer makes of it): equal for a canonical file."""
    text = read_text(path)
    return text, dump(load(path).data, header_of(text))


def format_tree(folder, check=False):
    """Every *.yaml file under folder in canonical form. Returns the files that weren't; with
    check=True nothing is written."""
    changed = []
    for path in sorted(Path(folder).rglob("*.yaml")):
        text, canon = canonical_text(path)
        if text != canon:
            changed.append(path)
            if not check:
                loaded = load(path)
                write(path, loaded.data, header_of(text))
    return changed

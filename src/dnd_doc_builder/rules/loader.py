"""Loading rules data: the source registry, datasets and layers.

Layers, in order (later wins, as the library does):
  1. built-in   rules/data/<dataset>/ (SRD 5.2.1; shippable sources only)
  2. private    folders passed with --private (book content, homebrew; never committed)
  3. campaign   <campaign folder>/rules/
  4. character  <character folder>/rules/
A layer folder holds YAML files, anywhere below it; a file is one entry (a mapping) or a list of
entries. `_dataset.yaml` (built-in datasets) is the dataset's metadata, not an entry.

Rules:
  - every file goes through content_yaml.load (safe loader, no anchors / duplicates, 256 KB cap)
  - every entry matches its kind's model (models.py); `source` is a key in sources.yaml
  - text (`text`, `higher_level`, option / feature text, table cells) is strict Markdown-lite,
    with no {{ }} templates
  - `id` is unique within its kind and layer; a later layer may use an earlier layer's id only with
    `replaces: <source>:<id>` naming that entry (then it takes its place)
  - built-in data: only shippable sources, no `verified`; entries of a dataset cite its source and
    pages inside the PDF; private (non-shippable) entries must say how they were `verified`
Every problem is collected (not just the first) and names the file and line.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from .. import markdown_lite
from ..content_yaml import ContentError, load
from ..paths import PACKAGE_DIR
from .models import KINDS, MODELS, AnyEntry, Dataset, Entry, PrivateDataset, SourcesFile

DATA_DIR = PACKAGE_DIR / "rules" / "data"
SOURCES_FILE = DATA_DIR / "sources.yaml"
DATASET_FILE = "_dataset.yaml"

_ENTRY = TypeAdapter(AnyEntry)
TEXT_KEYS = {"text", "higher_level", "regain"}


class RulesError(ValueError):
    """Rules data that doesn't load; .problems lists every problem found."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


@dataclass
class Layer:
    name: str                     # "srd-5.2.1", "private", "campaign", "character"
    path: Path
    builtin: bool = False
    dataset: Dataset | None = None


@dataclass
class Located:
    entry: Entry
    layer: Layer
    file: Path
    line: int | None

    @property
    def where(self):
        return f"{self.file}:{self.line}" if self.line else str(self.file)


@dataclass
class Rules:
    """The merged rules data. entries: {(kind, id): Located}; replaced: the entries a later layer replaced."""
    sources: dict
    layers: list[Layer]
    entries: dict = field(default_factory=dict)
    replaced: list = field(default_factory=list)
    problems: list = field(default_factory=list)

    def get(self, kind, id_):
        hit = self.entries.get((kind, id_))
        return hit.entry if hit else None

    def all(self, kind=None):
        return [x.entry for k, x in sorted(self.entries.items()) if kind is None or k[0] == kind]

    def by_name(self, kind, name):
        """The entry of this kind whose name matches (case and curly quotes ignored), else None."""
        want = norm_name(name)
        for (k, _), x in sorted(self.entries.items()):
            if k == kind and norm_name(x.entry.name) == want:
                return x.entry
        return None

    def located(self, kind, id_):
        return self.entries.get((kind, id_))

    def search(self, text):
        """Entries whose name, id or text contains `text` (case-insensitive): name hits first."""
        t = text.lower()
        named, texted = [], []
        for x in (self.entries[k] for k in sorted(self.entries)):
            e = x.entry
            if t in e.name.lower() or t in e.id:
                named.append(e)
            elif any(t in s.lower() for s in strings(e.model_dump(by_alias=True))):
                texted.append(e)
        return named + texted

    def edition(self, entry):
        return entry.edition or self.sources[entry.source].edition


def norm_name(name: str) -> str:
    return " ".join(name.replace("’", "'").replace("‘", "'").lower().split())


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


# ---------------------------------------------------------------- sources and datasets
def load_sources(path=SOURCES_FILE) -> dict:
    loaded = load(path)
    try:
        sf = SourcesFile.model_validate(loaded.data)
    except ValidationError as e:
        raise RulesError(_pydantic_problems(e, loaded, str(path))) from None
    return {s.key: s for s in sf.sources}


def load_dataset(folder) -> Dataset:
    path = Path(folder) / DATASET_FILE
    loaded = load(path)
    try:
        return Dataset.model_validate(loaded.data)
    except ValidationError as e:
        raise RulesError(_pydantic_problems(e, loaded, str(path))) from None


def builtin_layers() -> list[Layer]:
    return [Layer(p.name, p, builtin=True, dataset=load_dataset(p))
            for p in sorted(DATA_DIR.iterdir()) if (p / DATASET_FILE).exists()]


# ---------------------------------------------------------------- entries
def _loc_str(loc):
    return ".".join(str(x) for x in loc)


def _pydantic_problems(e: ValidationError, loaded, where, base=()):
    out = []
    for err in e.errors():
        # drop the discriminator tag pydantic puts first in the location (e.g. 'spell'), and the
        # union member names it adds inside unions (e.g. 'str', 'TableBlock')
        loc = [x for i, x in enumerate(err["loc"]) if not (i == 0 and isinstance(x, str) and x in KINDS)]
        loc = [x for x in loc if not (isinstance(x, str) and (x[:1].isupper() or x in ("str", "int", "list[str]")))]
        line = loaded.line_of(list(base) + loc)
        out.append(f"{where}:{line}: {_loc_str(loc) or '(entry)'}: {err['msg']}")
    return out


def _check_text(value, keys, problems, where_of):
    """Markdown-lite (strict, no templates) for every text string inside an entry."""
    def walk(v, path, in_text):
        if isinstance(v, str):
            if in_text:
                try:
                    if "{{" in v or "}}" in v:
                        raise markdown_lite.MarkdownError("rules text can't contain {{ }} templates")
                    markdown_lite.tokens(v)
                except markdown_lite.MarkdownError as e:
                    problems.append(f"{where_of(path)}: {_loc_str(path)}: {e}")
        elif isinstance(v, dict):
            for k, x in v.items():
                walk(x, path + (k,), in_text or k in TEXT_KEYS)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, path + (i,), in_text)
    walk(value, keys, False)


def _file_entries(path: Path):
    """(loaded file, [(index or None, raw entry)]) for one YAML file."""
    loaded = load(path)
    data = loaded.data
    if data is None:
        return loaded, []
    if isinstance(data, dict):
        return loaded, [(None, data)]
    if isinstance(data, list):
        return loaded, list(enumerate(data))
    raise ContentError(f"{path}: a rules file is one entry (a mapping) or a list of entries")


_BUILTIN_CACHE: dict = {}


def layer_files(folder: Path) -> list[Path]:
    """The entry files of a layer: every .yaml below it except metadata files, whose names start
    with "_" (_dataset.yaml; a private layer's _confirmed.yaml)."""
    return sorted(p for p in Path(folder).rglob("*.yaml") if not p.name.startswith("_"))


def load_layer(layer: Layer, sources: dict, problems: list) -> list[Located]:
    """Every entry of one layer (problems appended to `problems`). A built-in layer (package
    data) is parsed once per process: the cache key is every file's path, size and mtime (and the
    source registry), so a changed file is read again."""
    if layer.builtin:
        files = layer_files(layer.path)
        key = (str(layer.path), tuple((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in files),
               tuple(sorted((k, v.model_dump_json()) for k, v in sources.items())))
        hit = _BUILTIN_CACHE.get(key)
        if hit is None:
            found: list = []
            hit = (_load_layer(layer, sources, found), found)
            _BUILTIN_CACHE.clear()
            _BUILTIN_CACHE[key] = hit
        located, found = hit
        problems.extend(found)
        return [Located(x.entry, layer, x.file, x.line) for x in located]
    return _load_layer(layer, sources, problems)


def _load_layer(layer: Layer, sources: dict, problems: list) -> list[Located]:
    out = []
    files = layer_files(layer.path)
    for path in files:
        try:
            loaded, raws = _file_entries(path)
        except ContentError as e:
            problems.append(str(e))
            continue
        for idx, raw in raws:
            base = () if idx is None else (idx,)
            line = loaded.line_of(list(base))
            where = f"{path}:{line}"
            if not isinstance(raw, dict):
                problems.append(f"{where}: an entry is a mapping")
                continue
            if raw.get("kind") not in MODELS:
                problems.append(f"{where}: kind must be one of {', '.join(KINDS)} (got {raw.get('kind')!r})")
                continue
            try:
                entry = _ENTRY.validate_python(raw)
            except ValidationError as e:
                problems.extend(_pydantic_problems(e, loaded, str(path), base))
                continue
            _check_text(raw, (), problems, lambda p, b=base: f"{path}:{loaded.line_of(list(b) + list(p))}")
            _check_entry(entry, layer, sources, where, problems)
            out.append(Located(entry, layer, path, line))
    return out


def _check_entry(e: Entry, layer: Layer, sources: dict, where: str, problems: list):
    src = sources.get(e.source)
    if src is None:
        problems.append(f"{where}: {e.kind} {e.id}: source {e.source!r} isn't in sources.yaml")
        return
    if src.paged:
        if not e.page_list:
            problems.append(f"{where}: {e.kind} {e.id}: give page or pages (the PDF page index, 1-based)")
        if e.ref is not None:
            problems.append(f"{where}: {e.kind} {e.id}: `ref` is for unpaged sources; {e.source} has pages")
    elif e.page_list:
        problems.append(f"{where}: {e.kind} {e.id}: source {e.source} has no page numbers (paged: false); "
                        f"say where it's written down with `ref`")
    if e.kind == "background" and (e.edition or src.edition) == "2024" and (len(e.abilities) != 3 or not e.feat):
        problems.append(f"{where}: background {e.id}: a 2024 background has three abilities and a feat")
    if layer.builtin:
        if not src.shippable:
            problems.append(f"{where}: {e.kind} {e.id}: source {e.source} isn't shippable; it belongs in a private layer")
        if e.verified is not None:
            problems.append(f"{where}: {e.kind} {e.id}: `verified` is for private entries only")
        ds = layer.dataset
        if ds is not None:
            if e.source != ds.source:
                problems.append(f"{where}: {e.kind} {e.id}: source {e.source} in dataset {layer.name} (which is {ds.source})")
            bad = [p for p in e.page_list if p > ds.pdf_pages]
            if bad:
                problems.append(f"{where}: {e.kind} {e.id}: page {bad[0]} is past the PDF's {ds.pdf_pages} pages")
    elif not src.shippable and e.verified is None:
        problems.append(f"{where}: {e.kind} {e.id}: a private entry says how it was verified "
                        f"(verified: memory | book | document)")
    if e.verified == "document" and (src.paged or not e.ref):
        problems.append(f"{where}: {e.kind} {e.id}: verified: document is for an unpaged source checked against the "
                        f"written document its `ref` names (a book's pages: verified: book)")


def private_datasets(layer: Layer, sources: dict, problems: list) -> dict:
    """{source: PrivateDataset} from every _dataset.yaml below a private / campaign layer."""
    out = {}
    for path in sorted(Path(layer.path).rglob(DATASET_FILE)):
        try:
            loaded = load(path)
            ds = PrivateDataset.model_validate(loaded.data)
        except ContentError as e:
            problems.append(str(e))
            continue
        except ValidationError as e:
            problems.extend(_pydantic_problems(e, loaded, str(path)))
            continue
        src = sources.get(ds.source)
        if src is None or src.shippable:
            problems.append(f"{path}: source {ds.source!r} must be a private (non-shippable) source in sources.yaml")
        elif ds.source in out:
            problems.append(f"{path}: a second _dataset.yaml for {ds.source} in layer {layer.name}")
        else:
            out[ds.source] = (ds, path)
    return out


def check_page_basis(layer: Layer, located: list, sources: dict, problems: list):
    """Page numbers of private paged sources (RULES_FORMAT.md, "Page basis"): a `verified: book`
    entry cites the PDF page index of the copy its source's _dataset.yaml names (page_basis:
    pdf_index), inside that PDF, or the printed pages of a book a person checked it against
    (page_basis: printed with checked_by / checked_on); otherwise a source on printed pages has only
    `verified: memory` entries."""
    datasets = private_datasets(layer, sources, problems)
    for x in located:
        e = x.entry
        src = sources.get(e.source)
        if src is None or src.shippable or not src.paged:
            continue
        ds, dpath = datasets.get(e.source, (None, None))
        if e.verified == "book" and ds is None:
            problems.append(f"{x.where}: {e.kind} {e.id}: verified: book needs {e.source}/_dataset.yaml with "
                            f"page_basis: pdf_index (its pages are the PDF copy's), or printed with checked_by")
        if ds is not None and ds.page_basis == "printed" and e.verified != "memory" and ds.checked_by is None:
            problems.append(f"{x.where}: {e.kind} {e.id}: {e.source} is on printed pages (page_basis: printed, "
                            f"{dpath}) and nobody has checked the book (checked_by): only verified: memory "
                            f"entries can cite them")
        if ds is not None and ds.page_basis == "pdf_index" and ds.pdf_pages:
            bad = [p for p in e.page_list if p > ds.pdf_pages]
            if bad:
                problems.append(f"{x.where}: {e.kind} {e.id}: page {bad[0]} is past the PDF's {ds.pdf_pages} pages")


def merge(layers_entries, rules: Rules):
    """Add each layer's entries in order, applying the same-id and `replaces:` rules."""
    for layer, located in layers_entries:
        seen = {}
        for x in located:
            e = x.entry
            if e.key in seen:
                rules.problems.append(f"{x.where}: duplicate {e.kind} id {e.id!r} in layer {layer.name} "
                                      f"(also {seen[e.key].where})")
                continue
            seen[e.key] = x
            if e.replaces:
                src, rid = e.replaces.split(":", 1)
                target = rules.entries.get((e.kind, rid))
                if target is None or target.entry.source != src:
                    rules.problems.append(f"{x.where}: {e.kind} {e.id}: replaces {e.replaces}, but no earlier layer "
                                          f"has that {e.kind}")
                    continue
                del rules.entries[(e.kind, rid)]
                rules.replaced.append(target)
            elif e.key in rules.entries:
                prev = rules.entries[e.key]
                rules.problems.append(f"{x.where}: {e.kind} {e.id!r} is already in layer {prev.layer.name} "
                                      f"({prev.where}); a later layer needs `replaces: {prev.entry.source}:{e.id}`")
                continue
            rules.entries[e.key] = x


def load_rules(private=(), campaign=None, character=None, builtin=True, sources_file=SOURCES_FILE,
               strict=True) -> Rules:
    """The merged rules. private: folders; campaign / character: their folders (their rules/
    subfolder is the layer, when it exists). strict: raise RulesError on any problem."""
    sources = load_sources(sources_file)
    layers = builtin_layers() if builtin else []
    layers += [Layer("private", Path(p)) for p in private]
    for name, folder in (("campaign", campaign), ("character", character)):
        if folder is not None and (Path(folder) / "rules").is_dir():
            layers.append(Layer(name, Path(folder) / "rules"))
    rules = Rules(sources, layers)
    for layer in layers:
        ds = layer.dataset
        if ds is not None and (ds.source not in sources or not sources[ds.source].shippable):
            rules.problems.append(f"{layer.path / DATASET_FILE}: dataset source {ds.source!r} must be a shippable source in sources.yaml")
    loaded = []
    for layer in layers:
        if not layer.path.is_dir():
            rules.problems.append(f"{layer.path}: no such folder (layer {layer.name})")
            continue
        loaded.append((layer, load_layer(layer, sources, rules.problems)))
    for layer, located in loaded:
        if not layer.builtin:
            check_page_basis(layer, located, sources, rules.problems)
    merge(loaded, rules)
    if strict and rules.problems:
        raise RulesError(rules.problems)
    return rules

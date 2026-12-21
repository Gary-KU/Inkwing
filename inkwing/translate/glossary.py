"""Immutable local glossaries. Packs are UTF-8 data, never code or network references."""

import csv
import io
import json
import os
from dataclasses import dataclass, replace
from hashlib import sha256
from itertools import chain
from pathlib import Path
from tempfile import NamedTemporaryFile

from inkwing.paths import ROOT

_BUILTINS = {
    "names": "品牌与地名", "business": "商务英语", "software": "软件开发",
    "electronics": "电子工程", "embedded": "嵌入式开发", "ai": "人工智能", "research": "学术科研",
}
_PACK_BYTES = 8 * 1024 * 1024
_STATE_BYTES = 40 * 1024 * 1024
_MAX_TERMS = 10_000
_MAX_TOTAL_TERMS = 30_000
_MAX_IMPORTED = 32
_DELIMITERS = {".csv": ",", ".tsv": "\t"}
_FOLD = str.maketrans(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ\u2010\u2011\u00a0",
    "abcdefghijklmnopqrstuvwxyz-- ",
)


def key_for(source: str) -> str:
    """Use the same literal identity in the editor and matcher without shifting OCR offsets."""
    return source.translate(_FOLD)


@dataclass(frozen=True, slots=True)
class Term:
    source: str
    target: str | None = None
    domain: str = ""


@dataclass(frozen=True, slots=True)
class Pack:
    key: str
    name: str
    terms: tuple[Term, ...]
    builtin: bool = True


@dataclass(frozen=True, slots=True)
class State:
    packs: tuple[Pack, ...]
    enabled: frozenset[str]
    personal: tuple[Term, ...]

    def active(self) -> tuple[Term, ...]:
        """Resolve conflicts in order: packs, global overrides, scoped overrides."""
        base = (t for p in self.packs if p.key in self.enabled for t in p.terms)
        common = (t for t in self.personal if not t.domain)
        scoped = (t for t in self.personal if t.domain in self.enabled)
        effective = {}
        for term in chain(base, common, scoped):
            key = key_for(term.source)
            effective.pop(key, None)
            effective[key] = term
        return tuple(effective.values())


def _text(value: str, limit: int) -> str:
    if not isinstance(value, str) or not value.isprintable():
        raise ValueError("Expected a single line of plain text")
    result = " ".join(value.split())
    if not 1 <= len(result) <= limit:
        raise ValueError("Invalid text length")
    return result


def validate_term(term: Term) -> Term:
    """Normalize literal spacing. Only an explicit null target means keep original."""
    if not isinstance(term, Term) or not isinstance(term.domain, str):
        raise ValueError("Invalid glossary entry")
    domain = _text(term.domain, 64) if term.domain else ""
    target = None if term.target is None else _text(term.target, 160)
    return Term(_text(term.source, 100), target, domain)


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate field")
    return result


def _path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    if not base.is_absolute():
        raise OSError("Missing user data directory")
    return base / "Inkwing" / "glossary.json"


def _local(path: Path, suffixes: tuple[str, ...] = (".json",)) -> None:
    if (
        not isinstance(path, Path) or path.suffix.lower() not in suffixes
        or path.drive.startswith("\\\\") or ":" in path.name or path.is_reserved()
    ):
        raise ValueError("Expected a supported local glossary file")


def _read_utf8(path: Path, limit: int) -> str:
    if not path.is_file():
        raise OSError("Missing glossary file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Glossary too large")
    return data.decode("utf-8-sig")


def _read(path: Path, limit: int = _PACK_BYTES) -> dict:
    _local(path)
    try:
        obj = json.loads(_read_utf8(path, limit), object_pairs_hook=_unique)
    except RecursionError:
        raise ValueError("Excessive JSON nesting") from None
    if not isinstance(obj, dict) or type(obj.get("version")) is not int or obj["version"] != 1:
        raise ValueError("Unknown glossary format")
    return obj


def _read_delimited(path: Path) -> dict:
    """Convert UTF-8 rows to the same validated v1 payload used by JSON packs."""
    rows = csv.reader(io.StringIO(_read_utf8(path, _PACK_BYTES), newline=""),
                      delimiter=_DELIMITERS[path.suffix.lower()], strict=True)
    terms = []
    try:
        first = next((row for row in rows if row), [])
        names = [name.strip().casefold() for name in first]
        if "source" in names and "target" in names:
            if names.count("source") != 1 or names.count("target") != 1:
                raise ValueError("Duplicate glossary columns")
            width, source_col, target_col = len(first), names.index("source"), names.index("target")
        else:
            width, source_col, target_col = 2, 0, 1
            rows = chain((first,), rows)
        for row in rows:
            if not row:
                continue
            if len(row) != width or len(terms) >= _MAX_TERMS:
                raise ValueError("Invalid glossary rows")
            source, target = row[source_col], row[target_col]
            terms.append({"source": source, "target": target if target.strip(" ") else None})
    except csv.Error as exc:
        raise ValueError("Invalid glossary table") from exc
    return {"version": 1, "name": path.stem[:48], "terms": terms}


def _write(path: Path, obj: dict, limit: int) -> None:
    """Replace only after the complete validated data is closed, including on Windows."""
    data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(data) > limit:
        raise ValueError("Glossary too large")
    stream = NamedTemporaryFile(dir=path.parent, prefix=".inkwing-", delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _terms(rows: list, *, personal: bool = False) -> tuple[Term, ...]:
    if not isinstance(rows, list) or len(rows) > _MAX_TERMS or (not rows and not personal):
        raise ValueError("Invalid term count")
    keys = {"source", "target", "domain"} if personal else {"source", "target"}
    terms = {}
    for row in rows:
        if not isinstance(row, dict) or row.keys() != keys:
            raise ValueError("Invalid glossary entry")
        term = validate_term(Term(**row))
        key = (term.domain, key_for(term.source))
        if key in terms:
            raise ValueError("Duplicate glossary entry")
        terms[key] = term
    return tuple(terms.values())


def _digest(terms: tuple[Term, ...]) -> str:
    content = sorted((key_for(t.source), t.target or "") for t in terms)
    return "user-" + sha256(json.dumps(content).encode()).hexdigest()[:24]


def _pack(obj: dict, builtin: str = "") -> Pack:
    if not isinstance(obj, dict) or obj.keys() != {"version", "name", "terms"}:
        raise ValueError("Invalid pack fields")
    if type(obj["version"]) is not int or obj["version"] != 1:
        raise ValueError("Unknown pack format")
    terms = _terms(obj["terms"])
    key = builtin or _digest(terms)
    entries = tuple(replace(t, domain=key) for t in terms)
    return Pack(key, _text(obj["name"], 48), entries, bool(builtin))


def _payload(name: str, terms: tuple[Term, ...]) -> dict:
    return {"version": 1, "name": name, "terms": [
        {"source": t.source, "target": t.target} for t in terms
    ]}


def _check(state: State) -> State:
    if (
        not isinstance(state, State)
        or not isinstance(state.packs, tuple)
        or not isinstance(state.personal, tuple)
        or not isinstance(state.enabled, (set, frozenset))
        or not all(isinstance(t, Term) for t in state.personal)
        or not all(isinstance(p, Pack) and isinstance(p.key, str) for p in state.packs)
    ):
        raise ValueError("Invalid glossary state")
    keys = {pack.key for pack in state.packs}
    if len(keys) != len(state.packs) or not state.enabled <= keys:
        raise ValueError("Unknown or duplicate pack")
    if any(not isinstance(t.domain, str) or (t.domain and t.domain not in keys) for t in state.personal):
        raise ValueError("Unknown personal glossary domain")
    imported = [p for p in state.packs if not p.builtin]
    if any(
        not isinstance(p.terms, tuple) or not all(isinstance(t, Term) for t in p.terms)
        for p in state.packs
    ):
        raise ValueError("Invalid terms")
    if len(imported) > _MAX_IMPORTED or sum(len(p.terms) for p in imported) + len(state.personal) > _MAX_TOTAL_TERMS:
        raise ValueError("Too many glossary entries")
    return state


def _snapshot(path: Path, packs: tuple[Pack, ...]) -> State:
    """Parse without fallback so a failed read cannot authorize replacing a user file."""
    obj = _read(path, _STATE_BYTES)
    if obj.keys() != {"version", "enabled", "imported", "personal"}:
        raise ValueError("Invalid settings")
    enabled, imported = obj["enabled"], obj["imported"]
    if not isinstance(enabled, list) or not all(isinstance(k, str) for k in enabled):
        raise ValueError("Invalid pack selection")
    if not isinstance(imported, list) or len(imported) > _MAX_IMPORTED:
        raise ValueError("Invalid pack list")
    extras = tuple(_pack(item) for item in imported)
    return _check(State(packs + extras, frozenset(enabled), _terms(obj["personal"], personal=True)))


def load() -> State:
    """Keep domain choices and personal terms even when a shipped resource is missing."""
    shipped = []
    for key, name in _BUILTINS.items():
        try:
            shipped.append(_pack(_read(ROOT / "packaging" / "glossaries" / f"{key}.json"), key))
        except (ValueError, OSError):
            shipped.append(Pack(key, name, ()))
    packs = tuple(shipped)
    try:
        return _snapshot(_path(), packs)
    except (ValueError, OSError):
        return State(packs, frozenset(("names", "business")), ())


def save(state: State) -> None:
    """Persist only explicit preferences, imported packs and personal terms."""
    _check(state)
    imported = []
    for p in state.packs:
        if p.builtin:
            if p.key not in _BUILTINS:
                raise ValueError("Unknown built-in pack")
        else:
            obj = _payload(p.name, p.terms)
            if _pack(obj) != p:
                raise ValueError("Invalid imported pack")
            imported.append(obj)
    personal = [{"source": t.source, "target": t.target, "domain": t.domain} for t in state.personal]
    _terms(personal, personal=True)
    path = _path()
    _local(path)
    if path.exists():
        _snapshot(path, tuple(p for p in state.packs if p.builtin))
    path.parent.mkdir(parents=True, exist_ok=True)
    _write(path, {
        "version": 1, "enabled": sorted(state.enabled), "imported": imported, "personal": personal
    }, _STATE_BYTES)


def import_pack(state: State, path: Path) -> State:
    """Preview a pack with a content-derived identity. Saving requires a separate action."""
    _check(state)
    _local(path, (".json", *_DELIMITERS))
    pack = _pack(_read(path) if path.suffix.lower() == ".json" else _read_delimited(path))
    if any(_digest(p.terms) == pack.key for p in state.packs):
        raise ValueError("Duplicate pack")
    return _check(replace(state, packs=state.packs + (pack,), enabled=state.enabled | {pack.key}))


def export_terms(state: State, path: Path, domain: str = "") -> None:
    """Write a standalone pack, omitting private settings and original scope IDs."""
    _check(state)
    _local(path)
    if path.resolve() == _path().resolve():
        raise ValueError("Cannot overwrite glossary settings")
    if domain:
        pack = next((p for p in state.packs if p.key == domain), None)
        if not pack:
            raise ValueError("Unknown pack")
        obj = _payload(pack.name, pack.terms)
    else:
        entries = {}
        for term in state.personal:
            key = key_for(term.source)
            if key in entries and entries[key].target != term.target:
                raise ValueError("Conflicting translations across domains")
            entries[key] = term
        obj = _payload("Inkwing", tuple(entries.values()))
    _pack(obj)
    _write(path, obj, _PACK_BYTES)

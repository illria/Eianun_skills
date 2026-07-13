"""Minimal YAML subset loader (no PyYAML dependency).

Supports: nested mappings, lists, scalars, inline comments, quoted strings.
Good enough for our config/*.yaml files.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any


def _parse_scalar(raw: str) -> Any:
    s = raw.strip()
    if not s:
        return ""
    if s.startswith("#"):
        return ""
    # strip inline comment when not quoted
    if s[0] not in "'\"" and " #" in s:
        s = s.split(" #", 1)[0].rstrip()
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        return s[1:-1]
    low = s.lower()
    if low in {"true", "yes", "on"}:
        return True
    if low in {"false", "no", "off"}:
        return False
    if low in {"null", "~", "none"}:
        return None
    # number
    try:
        if re.fullmatch(r"-?\d+", s):
            return int(s)
        if re.fullmatch(r"-?\d+\.\d+", s):
            return float(s)
    except ValueError:
        pass
    # inline list [a, b]
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(p.strip()) for p in _split_csv(inner)]
    return s


def _split_csv(s: str) -> list[str]:
    parts: list[str] = []
    buf = ""
    in_q = None
    for ch in s:
        if in_q:
            buf += ch
            if ch == in_q:
                in_q = None
            continue
        if ch in "'\"":
            in_q = ch
            buf += ch
            continue
        if ch == ",":
            parts.append(buf.strip())
            buf = ""
            continue
        buf += ch
    if buf.strip():
        parts.append(buf.strip())
    return parts


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def load_yaml(path: Path | str) -> Any:
    text = Path(path).read_text(encoding="utf-8")
    return loads_yaml(text)


def loads_yaml(text: str) -> Any:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        # full-line comment
        if raw.lstrip().startswith("#"):
            continue
        # strip trailing comment carefully
        stripped = raw.rstrip()
        lines.append((_indent(stripped), stripped.lstrip()))

    def parse_block(idx: int, base_indent: int) -> tuple[Any, int]:
        if idx >= len(lines):
            return None, idx
        # detect list vs mapping by first item at this level
        items_list: list[Any] = []
        items_map: dict[str, Any] = {}
        mode = None  # "list" | "map"

        while idx < len(lines):
            ind, content = lines[idx]
            if ind < base_indent:
                break
            if ind > base_indent:
                # orphan deeper line — attach failure; skip defensive
                idx += 1
                continue

            if content.startswith("- "):
                if mode is None:
                    mode = "list"
                if mode != "list":
                    break
                rest = content[2:].strip()
                idx += 1
                if rest == "" or rest.endswith(":"):
                    # nested under list item
                    key = rest[:-1].strip() if rest.endswith(":") else None
                    child_indent = lines[idx][0] if idx < len(lines) else base_indent + 2
                    child, idx = parse_block(idx, child_indent)
                    if key:
                        items_list.append({key: child})
                    else:
                        items_list.append(child)
                elif ":" in rest and not rest.startswith("["):
                    # inline map start on list item: "- key: val"
                    k, _, v = rest.partition(":")
                    k = k.strip()
                    v = v.strip()
                    node: dict[str, Any] = {}
                    if v:
                        node[k] = _parse_scalar(v)
                    # following deeper keys belong to this map
                    if idx < len(lines) and lines[idx][0] > ind:
                        child, idx = parse_block(idx, lines[idx][0])
                        if isinstance(child, dict):
                            node.update(child)
                        elif k not in node:
                            node[k] = child
                    else:
                        if not v:
                            node[k] = None
                    items_list.append(node)
                else:
                    items_list.append(_parse_scalar(rest))
            else:
                if mode is None:
                    mode = "map"
                if mode != "map":
                    break
                if ":" not in content:
                    idx += 1
                    continue
                key, _, val = content.partition(":")
                key = key.strip()
                val = val.strip()
                idx += 1
                if val:
                    items_map[key] = _parse_scalar(val)
                else:
                    # nested
                    if idx < len(lines) and lines[idx][0] > ind:
                        child, idx = parse_block(idx, lines[idx][0])
                        items_map[key] = child
                    else:
                        items_map[key] = None

        if mode == "list":
            return items_list, idx
        return items_map, idx

    result, _ = parse_block(0, lines[0][0] if lines else 0)
    return result if result is not None else {}


def dump_yaml(data: Any, path: Path | str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump(data, 0) + "\n", encoding="utf-8")


def _dump(data: Any, indent: int) -> str:
    sp = "  " * indent
    if isinstance(data, dict):
        if not data:
            return "{}"
        lines = []
        for k, v in data.items():
            if isinstance(v, (dict, list)):
                lines.append(f"{sp}{k}:")
                lines.append(_dump(v, indent + 1))
            else:
                lines.append(f"{sp}{k}: {_fmt(v)}")
        return "\n".join(lines)
    if isinstance(data, list):
        if not data:
            return f"{sp}[]"
        lines = []
        for item in data:
            if isinstance(item, (dict, list)):
                lines.append(f"{sp}-")
                # special: dict list items inline first key style
                dumped = _dump(item, indent + 1)
                lines.append(dumped)
            else:
                lines.append(f"{sp}- {_fmt(item)}")
        return "\n".join(lines)
    return f"{sp}{_fmt(data)}"


def _fmt(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    s = str(v)
    if any(c in s for c in ":#[]{},\n\"'"):
        return json_quote(s)
    return s


def json_quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

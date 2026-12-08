"""A small, dependency-free parser for ``.env`` files.

Supported syntax (the common subset of what python-dotenv accepts):

* blank lines and lines starting with ``#`` are ignored;
* an optional ``export`` prefix is allowed (``export KEY=value``);
* unquoted values are stripped, and `` #`` (whitespace + ``#``) starts a comment;
* single-quoted values are literal (only ``\\'`` and ``\\\\`` are escapes);
* double-quoted values understand ``\\n``, ``\\r``, ``\\t``, ``\\"``, ``\\'``, ``\\\\``
  and ``\\$``; any other backslash is kept as is;
* quoted values may span several lines;
* ``KEY=`` gives an empty string, and a bare ``KEY`` (no ``=``) gives ``None``.

There is no variable interpolation: ``${OTHER}`` is kept literally.

Lines that cannot be parsed are skipped with a warning that names the file and
the line number only; the line's content is never logged, since it may hold a secret.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Dict, List, Optional, Tuple, Union

log = logging.getLogger("envlayers")

_KEY = re.compile(r"[^\s=#'\"]+")
_EXPORT = re.compile(r"export\s+")
_COMMENT = re.compile(r"\s#")
_DOUBLE_ESCAPES = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "\\": "\\",
    '"': '"',
    "'": "'",
    "$": "$",
}


def parse_env_text(text: str, *, source: str = "<string>") -> Dict[str, Optional[str]]:
    """Parse the contents of a ``.env`` file.

    Returns a dict in file order. A key that appears more than once keeps its
    last value. ``source`` is only used in warning messages.
    """
    values: Dict[str, Optional[str]] = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        lineno = i + 1
        line = lines[i].lstrip()
        i += 1
        if not line.strip() or line.startswith("#"):
            continue
        export = _EXPORT.match(line)
        if export:
            line = line[export.end():]
        key, sep, rest = line.partition("=")
        key = key.strip()
        if not _KEY.fullmatch(key):
            _skip(source, lineno)
            continue
        if not sep:
            values[key] = None
            continue

        stripped = rest.lstrip()
        if stripped[:1] in ("'", '"'):
            quote = stripped[0]
            body = stripped[1:]
            # resume the scan where it stopped: rescanning from the start made an
            # unclosed quote quadratic in the size of the rest of the file
            end, pos = _closing_quote(body, quote)
            while end < 0 and i < len(lines):
                body += "\n" + lines[i]
                i += 1
                end, pos = _closing_quote(body, quote, pos)
            tail = body[end + 1:].strip() if end >= 0 else ""
            if end < 0 or (tail and not tail.startswith("#")):
                _skip(source, lineno)
                continue
            values[key] = _unescape(body[:end], quote)
        else:
            comment = _COMMENT.search(rest)
            if comment:
                rest = rest[: comment.start()]
            values[key] = rest.strip()
    return values


def parse_env_file(path: Union[str, "os.PathLike[str]"]) -> Dict[str, Optional[str]]:
    """Read and parse a ``.env`` file (UTF-8, with or without BOM)."""
    with open(path, encoding="utf-8-sig") as handle:
        return parse_env_text(handle.read(), source=os.fspath(path))


def _closing_quote(body: str, quote: str, start: int = 0) -> Tuple[int, int]:
    """Index of the closing quote (or -1), and where to resume if more text is appended."""
    j = start
    while j < len(body):
        char = body[j]
        if char == "\\":
            j += 2
            continue
        if char == quote:
            return j, j
        j += 1
    return -1, j


def _unescape(raw: str, quote: str) -> str:
    out: List[str] = []
    j = 0
    while j < len(raw):
        char = raw[j]
        if char == "\\" and j + 1 < len(raw):
            nxt = raw[j + 1]
            if quote == '"' and nxt in _DOUBLE_ESCAPES:
                out.append(_DOUBLE_ESCAPES[nxt])
                j += 2
                continue
            if quote == "'" and nxt in ("'", "\\"):
                out.append(nxt)
                j += 2
                continue
        out.append(char)
        j += 1
    return "".join(out)


def _skip(source: str, lineno: int) -> None:
    log.warning("envlayers: skipping unparsable line %d in %s", lineno, source)

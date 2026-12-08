"""Layered loading: process environment > local ``.env`` > nearest shared env file."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import (
    Callable,
    Dict,
    Iterable,
    List,
    Mapping,
    MutableMapping,
    Optional,
    Tuple,
    Union,
)

from ._parser import parse_env_file

log = logging.getLogger("envlayers")

StrPath = Union[str, "os.PathLike[str]"]
Parser = Callable[[str], Mapping[str, Optional[str]]]
PathKeys = Union[Iterable[str], Mapping[str, Optional[str]]]

DEFAULT_LOCAL_NAME = ".env"
DEFAULT_SHARED_NAME = "shared.env"
DEFAULT_POINTER_VAR = "SHARED_ENV_FILE"
DEFAULT_MAX_DEPTH = 3


@dataclass(frozen=True)
class LoadResult:
    """What :func:`load` did. Holds paths and key names only, never values."""

    files: Tuple[Path, ...]
    """Env files that were read, from highest to lowest priority."""

    shared_file: Optional[Path]
    """The shared env file that was selected, or ``None``."""

    sources: Mapping[str, Path] = field(default_factory=dict)
    """Keys set by this call, mapped to the file that provided them."""


def find_shared_file(
    base_dir: StrPath,
    shared_name: str = DEFAULT_SHARED_NAME,
    *,
    pointer_var: Optional[str] = DEFAULT_POINTER_VAR,
    max_depth: int = DEFAULT_MAX_DEPTH,
    environ: Optional[Mapping[str, str]] = None,
) -> Optional[Path]:
    """Return the shared env file that :func:`load` would use, or ``None``.

    If ``pointer_var`` is set in ``environ`` (the process environment by
    default), that file is used as is (a relative path is taken from
    ``base_dir``) and nothing is searched. If it points to a missing file, a
    warning is logged and ``None`` is returned.

    Otherwise ``shared_name`` is looked for in ``base_dir`` and in up to
    ``max_depth`` parent folders; the nearest one wins. The search stops at
    the filesystem root.
    """
    if not isinstance(max_depth, int) or max_depth < 0:
        raise ValueError("max_depth must be a non-negative integer")
    env = os.environ if environ is None else environ
    base = os.path.abspath(os.fspath(base_dir))

    if pointer_var:
        explicit = env.get(pointer_var)
        if explicit:
            path = os.path.abspath(os.path.join(base, explicit))
            if os.path.isfile(path):
                return Path(path)
            log.warning("envlayers: %s points to a file that does not exist: %s", pointer_var, path)
            return None

    folder = base
    for _ in range(max_depth + 1):
        candidate = os.path.join(folder, shared_name)
        if os.path.isfile(candidate):
            return Path(candidate)
        parent = os.path.dirname(folder)
        if parent == folder:  # filesystem root
            break
        folder = parent
    return None


def load(
    base_dir: StrPath,
    *,
    shared_name: str = DEFAULT_SHARED_NAME,
    pointer_var: Optional[str] = DEFAULT_POINTER_VAR,
    max_depth: int = DEFAULT_MAX_DEPTH,
    local_name: str = DEFAULT_LOCAL_NAME,
    path_keys: PathKeys = (),
    environ: Optional[MutableMapping[str, str]] = None,
    parser: Optional[Parser] = None,
) -> LoadResult:
    """Fill ``environ`` (``os.environ`` by default) with the keys it is missing.

    Precedence, highest first; nothing that is already set is overwritten:

    1. variables already in ``environ`` (the real process environment);
    2. ``<base_dir>/<local_name>`` (``.env`` by default);
    3. the shared file chosen by :func:`find_shared_file`.

    A key written as ``KEY=`` (empty) counts as defined, so a lower layer does
    not fill it. A bare ``KEY`` line (no ``=``) is ignored.

    ``path_keys`` names keys whose value is a filesystem path. A relative
    value is made absolute from the folder of the file that defined the key
    (from ``base_dir`` when it came from the process environment). Pass a
    mapping ``{key: fallback_file_name}`` to also look for a default file, in
    ``base_dir`` and then next to the shared file, when the key is unset or
    empty.

    ``parser`` replaces the built-in parser; it receives a file path and
    returns ``{key: value_or_None}`` (``dotenv.dotenv_values`` fits).

    Only file paths are logged, never values.
    """
    env = os.environ if environ is None else environ
    base = os.path.abspath(os.fspath(base_dir))
    read = parser or parse_env_file
    shared = find_shared_file(
        base, shared_name, pointer_var=pointer_var, max_depth=max_depth, environ=env
    )

    files: List[str] = []
    sources: Dict[str, Path] = {}
    origin_dirs: Dict[str, str] = {}
    for candidate in (os.path.join(base, local_name), str(shared) if shared else None):
        if not candidate or not os.path.isfile(candidate):
            continue
        if any(os.path.samefile(candidate, used) for used in files):
            continue
        files.append(candidate)
        for key, value in read(candidate).items():
            if value is None or key in env:
                continue
            env[key] = value
            sources[key] = Path(candidate)
            origin_dirs[key] = os.path.dirname(candidate)

    _resolve_paths(env, base, shared, _normalize_path_keys(path_keys), origin_dirs)

    if files:
        log.info("envlayers: loaded %s", " > ".join(files))
    else:
        log.info("envlayers: no env file found for %s", base)
    return LoadResult(tuple(Path(f) for f in files), shared, MappingProxyType(sources))


def _normalize_path_keys(path_keys: PathKeys) -> Dict[str, Optional[str]]:
    if isinstance(path_keys, str):  # a single key, not an iterable of characters
        return {path_keys: None}
    if isinstance(path_keys, Mapping):
        return dict(path_keys)
    return {key: None for key in path_keys}


def _resolve_paths(
    env: MutableMapping[str, str],
    base: str,
    shared: Optional[Path],
    path_keys: Mapping[str, Optional[str]],
    origin_dirs: Mapping[str, str],
) -> None:
    for key, fallback in path_keys.items():
        value = env.get(key)
        if value:
            env[key] = os.path.abspath(os.path.join(origin_dirs.get(key, base), value))
            continue
        if not fallback:
            continue
        folders = [base] + ([os.path.dirname(str(shared))] if shared else [])
        for folder in folders:
            candidate = os.path.join(folder, fallback)
            if os.path.isfile(candidate):
                env[key] = candidate
                break

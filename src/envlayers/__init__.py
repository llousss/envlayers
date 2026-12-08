"""Layered environment loading: process env > local .env > nearest shared env file."""
import logging

from ._core import (
    DEFAULT_LOCAL_NAME,
    DEFAULT_MAX_DEPTH,
    DEFAULT_POINTER_VAR,
    DEFAULT_SHARED_NAME,
    LoadResult,
    find_shared_file,
    load,
)
from ._parser import parse_env_file, parse_env_text

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_LOCAL_NAME",
    "DEFAULT_MAX_DEPTH",
    "DEFAULT_POINTER_VAR",
    "DEFAULT_SHARED_NAME",
    "LoadResult",
    "__version__",
    "find_shared_file",
    "load",
    "parse_env_file",
    "parse_env_text",
]

logging.getLogger("envlayers").addHandler(logging.NullHandler())

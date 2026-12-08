# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - unreleased

### Added

- `load()`: layered loading (process environment > local `.env` > nearest shared env file).
- Shared file search in `base_dir` and up to `max_depth` parent folders, or an explicit
  file through `pointer_var` (default `SHARED_ENV_FILE`).
- `path_keys`: relative paths resolved from the folder of the file that defined the key,
  with optional fallback file names.
- `find_shared_file()`, `parse_env_file()`, `parse_env_text()` and `LoadResult`.
- Built-in dependency-free `.env` parser; pluggable `parser` (e.g. `dotenv.dotenv_values`).
- Logging of file paths only, never values. Type hints and `py.typed`.

### Security

- On POSIX, a shared env file not owned by the current user or root, or writable by group
  or others, is refused with a warning (`check_permissions=True` by default), so a file
  planted in a shared parent folder cannot inject variables.
- A value with a NUL character is skipped with a warning (key and file only) instead of
  crashing on `os.environ`.
- An unclosed quote no longer makes parsing quadratic in the size of the file.

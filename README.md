# envlayers

Layered `.env` loading for apps that share configuration:
**process environment > the app's own `.env` > the nearest shared env file**.
Zero dependencies, typed, and it logs which files were used, never their values.

## The problem

You run several small apps on the same machine (or ship several builds of one
app side by side). Most settings are the same for all of them: database host,
API keys, a credentials file. Some are per app. Copying the same `.env` into
every folder means every change has to be made N times, and the copies drift.

`envlayers` lets each app keep a small local `.env` and inherit the rest from one
shared file placed in a parent folder:

```
/srv/apps/shared.env          <- common settings (one copy, outside git)
/srv/apps/credentials.json
/srv/apps/billing/.env        <- only what is specific to "billing"
/srv/apps/billing/app.py
/srv/apps/reports/v2.3/.env   <- each version folder can override too
```

## Install

```
pip install envlayers
```

Requires Python 3.9+. No runtime dependencies.

## Usage

```python
from pathlib import Path
import envlayers

result = envlayers.load(
    Path(__file__).resolve().parent,          # the app's folder
    shared_name="shared.env",                 # default
    path_keys={"GOOGLE_APPLICATION_CREDENTIALS": "credentials.json"},
)
print(result.files)        # files read, highest priority first (paths only)

import os
db_host = os.environ["DB_HOST"]
```

Call it once, at startup, before anything reads `os.environ`.

## Precedence rules

Nothing that is already set is ever overwritten. The first layer that defines a
key wins.

| Priority | Source | Notes |
|---|---|---|
| 1 | Variables already in the process environment | Shell, service manager, CI, container. |
| 2 | `<base_dir>/.env` (`local_name`) | The app's own file. |
| 3 | Shared file (`shared_name`, default `shared.env`) | The nearest one in `base_dir` and up to `max_depth` (default 3) parent folders. Stops at the filesystem root. |
| 3 (alternative) | File named by `SHARED_ENV_FILE` (`pointer_var`) | If this variable is set in the process environment, that file is used and no search is done. Relative paths start at `base_dir`. If the file does not exist, a warning is logged and no shared file is used. `pointer_var=None` disables it. |

Details that matter in practice:

| Situation | Result |
|---|---|
| `KEY=` (empty) in the local `.env` | Counts as defined: the shared file does **not** fill it. Useful to switch something off for one app. |
| `KEY` alone (no `=`) | Ignored, as in python-dotenv. A lower layer may fill it. |
| Key listed in `path_keys` with a relative value | Made absolute from the folder of the **file that defined it** (from `base_dir` if it came from the process environment). `keys/sa.json` in `/srv/apps/shared.env` becomes `/srv/apps/keys/sa.json` for every app. |
| `path_keys={"KEY": "file.json"}` and `KEY` unset or empty | Uses `file.json` from `base_dir`, or else from the shared file's folder, if it exists. |
| Same file reached twice (e.g. the pointer names the local `.env`) | Read once. |

### Logging

`envlayers` logs to the `envlayers` logger: the paths of the files it read
(INFO), a pointer to a missing file (WARNING) and unparsable lines by file and
line number (WARNING). It never logs a value or the content of a line.
`LoadResult` holds paths and key names only.

### File syntax

The built-in parser covers the usual `.env` syntax: comments, `export KEY=...`,
single quotes (literal), double quotes (with `\n`, `\t`, `\"`, `\\` escapes),
multi-line quoted values, and ` #` inline comments on unquoted values. It does
**not** expand `${VAR}`. If you need python-dotenv's exact behaviour,
plug it in:

```python
from dotenv import dotenv_values
envlayers.load(base_dir, parser=dotenv_values)
```

Why a built-in parser instead of depending on python-dotenv: the package stays
dependency-free (it is often vendored into frozen executables), and the result
does not change depending on which optional package happens to be installed.

## Security

The shared file is searched in parent folders, so whoever can write to those folders can
add variables to your process — not only your own settings, but also ones other libraries
read, like `HTTPS_PROXY` or `REQUESTS_CA_BUNDLE`. Keys already defined in the process or in
the local `.env` are never overwritten.

- On Linux and macOS, `load()` refuses a shared file that is not owned by you or root, or
  that is writable by group or others, and logs a warning (`check_permissions=False` turns
  this off).
- On Windows, ACLs are not checked. Keep the shared file in a folder only administrators
  and the service account can write (for example under `C:\ProgramData` or a protected
  services folder), and don't run apps from shared folders such as `Downloads` or a
  network share.
- When the location is fixed, prefer pointing to it explicitly (`SHARED_ENV_FILE`) or use
  `max_depth=0` to disable the upward search.
- `LoadResult.sources` tells which file provided each key, without the values.

## API

- `load(base_dir, *, shared_name="shared.env", pointer_var="SHARED_ENV_FILE", max_depth=3, local_name=".env", path_keys=(), environ=None, parser=None) -> LoadResult`
  fills `environ` (default `os.environ`). Pass a dict to load without touching
  the real environment.
- `find_shared_file(base_dir, shared_name="shared.env", *, pointer_var=..., max_depth=3, environ=None) -> Path | None`
- `parse_env_file(path)` / `parse_env_text(text)` -> `dict[str, str | None]`
- `LoadResult(files, shared_file, sources)`

## How it compares

**python-dotenv** is the standard `.env` loader and has more features
(interpolation, a CLI, stream input, IPython support). `load_dotenv(find_dotenv())`
finds *one* file walking upward. You can get a similar two-layer setup by calling
`load_dotenv` twice with `override=False`, local file first. What `envlayers`
adds on top of that is the policy as a single call: a bounded upward search for
a differently named shared file, a pointer variable, relative paths resolved per
defining file, and a report of which files were used. If one `.env` per app is
enough for you, python-dotenv is the better choice.

**pydantic-settings** gives you typed, validated settings objects, secrets
directories and multiple `env_file`s (later files win). It reads env files into
the model, not into `os.environ`, so libraries that read the environment
themselves (cloud SDKs, database drivers) do not see those values, and it does
not search parent folders. It requires pydantic. The two combine well: call
`envlayers.load()` first, then let pydantic-settings validate `os.environ`.

**envlayers** is deliberately small: it does not validate, cast or interpolate.

## Resumo em português

`envlayers` carrega configuração em camadas: **variável do processo > `.env` da
pasta do sistema > arquivo comum (`shared.env`) mais próximo**, procurado na pasta
do sistema e em até 3 pastas acima (ou o arquivo apontado por `SHARED_ENV_FILE`).
`CHAVE=` vazio no `.env` local conta como definido. Chaves em `path_keys` com
caminho relativo valem a partir da pasta do arquivo que as definiu. Os logs mostram
só os caminhos dos arquivos usados, nunca os valores. Sem dependências; Python 3.9+.

## License

MIT. See [LICENSE](LICENSE).

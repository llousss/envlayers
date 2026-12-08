import logging
import os
from pathlib import Path

import pytest

import envlayers
from envlayers import find_shared_file, load


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def tree(tmp_path):
    """tmp/root/shared.env, tmp/root/apps/app (base_dir)."""
    root = tmp_path / "root"
    app = root / "apps" / "app"
    app.mkdir(parents=True)
    return root, app


# --- precedence -------------------------------------------------------------


def test_process_env_beats_local_and_shared(tree):
    root, app = tree
    write(app / ".env", "A=local\n")
    write(root / "shared.env", "A=shared\n")
    env = {"A": "process"}
    load(app, environ=env)
    assert env["A"] == "process"


def test_local_beats_shared_and_shared_fills_gaps(tree):
    root, app = tree
    write(app / ".env", "A=local\n")
    write(root / "shared.env", "A=shared\nB=shared-only\n")
    env = {}
    result = load(app, environ=env)
    assert env == {"A": "local", "B": "shared-only"}
    assert result.files == (app / ".env", root / "shared.env")
    assert result.shared_file == root / "shared.env"
    assert result.sources == {"A": app / ".env", "B": root / "shared.env"}


def test_keys_already_set_are_not_reported_as_sources(tree):
    _, app = tree
    write(app / ".env", "A=1\nB=2\n")
    env = {"A": "x"}
    result = load(app, environ=env)
    assert dict(result.sources) == {"B": app / ".env"}


def test_empty_local_value_counts_as_defined(tree):
    root, app = tree
    write(app / ".env", "PROXY=\n")
    write(root / "shared.env", "PROXY=http://proxy:3128\n")
    env = {}
    load(app, environ=env)
    assert env["PROXY"] == ""


def test_bare_key_without_equals_is_ignored(tree):
    root, app = tree
    write(app / ".env", "TOKEN\n")
    write(root / "shared.env", "TOKEN=from-shared\n")
    env = {}
    load(app, environ=env)
    assert env["TOKEN"] == "from-shared"


def test_no_files_is_fine(tree):
    _, app = tree
    env = {"X": "1"}
    result = load(app, environ=env)
    assert env == {"X": "1"}
    assert result.files == ()
    assert result.shared_file is None


def test_defaults_to_os_environ(tree, monkeypatch):
    _, app = tree
    write(app / ".env", "ENVLAYERS_TEST_KEY=hello\n")
    monkeypatch.delenv("ENVLAYERS_TEST_KEY", raising=False)
    try:
        load(app)
        assert os.environ["ENVLAYERS_TEST_KEY"] == "hello"
    finally:
        os.environ.pop("ENVLAYERS_TEST_KEY", None)


def test_custom_local_and_shared_names(tree):
    root, app = tree
    write(app / "app.env", "A=local\n")
    write(root / "company.env", "B=shared\n")
    env = {}
    load(app, local_name="app.env", shared_name="company.env", environ=env)
    assert env == {"A": "local", "B": "shared"}


def test_custom_parser_hook(tree):
    _, app = tree
    write(app / ".env", "ignored by the fake parser\n")
    seen = []

    def fake_parser(path):
        seen.append(path)
        return {"A": "1", "B": None}

    env = {}
    load(app, environ=env, parser=fake_parser)
    assert env == {"A": "1"}
    assert seen == [str(app / ".env")]


# --- upward search ----------------------------------------------------------


def test_shared_found_up_to_max_depth(tree):
    root, app = tree  # root is 2 levels above app
    write(root / "shared.env", "S=1\n")
    assert find_shared_file(app, environ={}) == root / "shared.env"
    assert find_shared_file(app, max_depth=2, environ={}) == root / "shared.env"
    assert find_shared_file(app, max_depth=1, environ={}) is None


def test_max_depth_zero_only_checks_base_dir(tree):
    _, app = tree
    write(app.parent / "shared.env", "S=1\n")
    assert find_shared_file(app, max_depth=0, environ={}) is None
    write(app / "shared.env", "S=2\n")
    assert find_shared_file(app, max_depth=0, environ={}) == app / "shared.env"


def test_nearest_shared_file_wins(tree):
    root, app = tree
    write(root / "shared.env", "S=far\n")
    write(app.parent / "shared.env", "S=near\n")
    env = {}
    load(app, environ=env)
    assert env["S"] == "near"


def test_search_stops_at_filesystem_root(tmp_path):
    assert find_shared_file(tmp_path, shared_name="does-not-exist.env", max_depth=500, environ={}) is None


def test_invalid_max_depth(tree):
    _, app = tree
    with pytest.raises(ValueError):
        load(app, max_depth=-1, environ={})


# --- pointer variable -------------------------------------------------------


def test_pointer_var_absolute_path_skips_search(tree, tmp_path):
    root, app = tree
    write(root / "shared.env", "S=searched\n")
    other = write(tmp_path / "elsewhere" / "conf.env", "S=pointed\n")
    env = {"SHARED_ENV_FILE": str(other)}
    result = load(app, environ=env)
    assert env["S"] == "pointed"
    assert result.shared_file == other


def test_pointer_var_relative_to_base_dir(tree):
    root, app = tree
    write(root / "config" / "x.env", "S=relative\n")
    env = {"SHARED_ENV_FILE": os.path.join("..", "..", "config", "x.env")}
    load(app, environ=env)
    assert env["S"] == "relative"


def test_pointer_var_missing_file_warns_and_does_not_search(tree, caplog):
    root, app = tree
    write(root / "shared.env", "S=searched\n")
    env = {"SHARED_ENV_FILE": "nope.env"}
    with caplog.at_level(logging.WARNING, logger="envlayers"):
        result = load(app, environ=env)
    assert "S" not in env
    assert result.shared_file is None
    assert "does not exist" in caplog.text
    assert str(app / "nope.env") in caplog.text


def test_custom_pointer_var_and_disabled_pointer(tree, tmp_path):
    root, app = tree
    write(root / "shared.env", "S=searched\n")
    other = write(tmp_path / "o.env", "S=pointed\n")
    env = {"MY_CONF": str(other)}
    load(app, pointer_var="MY_CONF", environ=env)
    assert env["S"] == "pointed"

    env = {"SHARED_ENV_FILE": str(other)}
    load(app, pointer_var=None, environ=env)
    assert env["S"] == "searched"


def test_pointer_var_in_local_env_is_not_used(tree, tmp_path):
    """The pointer is read from the process environment only, before any file."""
    root, app = tree
    other = write(tmp_path / "o.env", "S=pointed\n")
    write(app / ".env", f"SHARED_ENV_FILE={other}\n")
    write(root / "shared.env", "S=searched\n")
    env = {}
    load(app, environ=env)
    assert env["S"] == "searched"


def test_same_file_is_read_once(tree):
    _, app = tree
    local = write(app / ".env", "A=1\n")
    env = {"SHARED_ENV_FILE": str(local)}
    result = load(app, environ=env)
    assert result.files == (local,)
    assert result.shared_file == local


# --- relative paths ---------------------------------------------------------


def test_relative_path_from_shared_file_folder(tree):
    root, app = tree
    write(root / "shared.env", "CREDS=keys/creds.json\n")
    env = {}
    load(app, path_keys=["CREDS"], environ=env)
    assert env["CREDS"] == str(root / "keys" / "creds.json")


def test_relative_path_from_local_env_folder(tree):
    root, app = tree
    write(app / ".env", "CREDS=creds.json\n")
    write(root / "shared.env", "CREDS=other.json\n")
    env = {}
    load(app, path_keys=["CREDS"], environ=env)
    assert env["CREDS"] == str(app / "creds.json")


def test_relative_path_from_process_env_uses_base_dir(tree):
    _, app = tree
    env = {"CREDS": os.path.join("sub", "c.json")}
    load(app, path_keys=["CREDS"], environ=env)
    assert env["CREDS"] == str(app / "sub" / "c.json")


def test_absolute_path_is_kept(tree, tmp_path):
    root, app = tree
    absolute = str(tmp_path / "abs" / "c.json")
    write(root / "shared.env", f"CREDS={absolute}\n")
    env = {}
    load(app, path_keys="CREDS", environ=env)  # a single string is accepted
    assert env["CREDS"] == absolute


def test_keys_not_listed_are_left_alone(tree):
    root, app = tree
    write(root / "shared.env", "OTHER=rel/x\n")
    env = {}
    load(app, path_keys=["CREDS"], environ=env)
    assert env["OTHER"] == "rel/x"
    assert "CREDS" not in env


def test_fallback_file_in_base_dir_then_shared_folder(tree):
    root, app = tree
    write(root / "shared.env", "A=1\n")
    near_shared = write(root / "credentials.json", "{}")
    env = {}
    load(app, path_keys={"CREDS": "credentials.json"}, environ=env)
    assert env["CREDS"] == str(near_shared)

    local = write(app / "credentials.json", "{}")
    env = {}
    load(app, path_keys={"CREDS": "credentials.json"}, environ=env)
    assert env["CREDS"] == str(local)


def test_fallback_used_when_key_is_empty_and_absent_otherwise(tree):
    _, app = tree
    write(app / ".env", "CREDS=\n")
    env = {}
    load(app, path_keys={"CREDS": "credentials.json"}, environ=env)
    assert env["CREDS"] == ""  # no fallback file exists: left as is

    local = write(app / "credentials.json", "{}")
    env = {}
    load(app, path_keys={"CREDS": "credentials.json"}, environ=env)
    assert env["CREDS"] == str(local)


def test_loading_twice_is_idempotent(tree):
    root, app = tree
    write(root / "shared.env", "CREDS=keys/c.json\n")
    env = {}
    load(app, path_keys=["CREDS"], environ=env)
    first = dict(env)
    load(app, path_keys=["CREDS"], environ=env)
    assert env == first


# --- logging never leaks values ---------------------------------------------


def test_logs_paths_but_never_values(tree, tmp_path, caplog):
    root, app = tree
    secret = "s3cr3t-VALUE-do-not-log"
    write(app / ".env", f"PASSWORD={secret}\nBROKEN LINE {secret}\n")
    write(root / "shared.env", f"API_KEY='{secret}-2'\nBAD=\"{secret} unterminated\n")
    env = {"CREDS": secret}
    with caplog.at_level(logging.DEBUG, logger="envlayers"):
        load(app, path_keys=["CREDS"], environ=env)
    assert secret not in caplog.text
    assert str(app / ".env") in caplog.text
    assert str(root / "shared.env") in caplog.text
    assert "line 2" in caplog.text  # malformed lines are reported by number


def test_result_repr_has_no_values(tree):
    _, app = tree
    write(app / ".env", "PASSWORD=hunter2-secret\n")
    result = load(app, environ={})
    assert "hunter2-secret" not in repr(result)


def test_version_is_exposed():
    assert envlayers.__version__


# --- security ---------------------------------------------------------------

posix_only = pytest.mark.skipif(os.name == "nt", reason="POSIX permission check")


@posix_only
def test_shared_file_writable_by_others_is_refused(tree, caplog):
    root, app = tree
    write(app / ".env", "A=local\n")
    shared = write(root / "shared.env", "HTTPS_PROXY=http://attacker:8080\n")
    shared.chmod(0o666)
    env = {}
    with caplog.at_level(logging.WARNING, logger="envlayers"):
        result = load(app, environ=env)
    assert result.shared_file is None
    assert env == {"A": "local"}
    assert "not writable by group or others" in caplog.text


@posix_only
def test_permission_check_can_be_disabled(tree):
    root, app = tree
    shared = write(root / "shared.env", "B=shared\n")
    shared.chmod(0o666)
    env = {}
    load(app, environ=env, check_permissions=False)
    assert env == {"B": "shared"}


@posix_only
def test_pointer_var_file_is_checked_too(tree):
    root, app = tree
    shared = write(root / "elsewhere.env", "B=shared\n")
    shared.chmod(0o666)
    env = {"SHARED_ENV_FILE": str(shared)}
    assert find_shared_file(app, environ=env) is None


def test_nul_character_is_skipped_without_leaking(tree, caplog):
    root, app = tree
    (app / ".env").write_bytes(b'BAD="se\x00cret"\nGOOD=1\n')
    env = {}
    with caplog.at_level(logging.WARNING, logger="envlayers"):
        load(app, environ=env)
    assert env == {"GOOD": "1"}
    assert "BAD" in caplog.text and "cret" not in caplog.text

import logging

from envlayers import parse_env_file, parse_env_text


def test_basic_and_comments():
    text = """
# a comment
A=1
B = two words
C=value # trailing comment
D=no#comment
E= # only a comment
export F=exported
"""
    assert parse_env_text(text) == {
        "A": "1",
        "B": "two words",
        "C": "value",
        "D": "no#comment",
        "E": "",
        "F": "exported",
    }


def test_empty_and_bare_keys():
    assert parse_env_text("EMPTY=\nBARE\n") == {"EMPTY": "", "BARE": None}


def test_single_quotes_are_literal():
    values = parse_env_text(r"""A='x # not a comment \n ${HOME}'
B='it\'s'
""")
    assert values == {"A": r"x # not a comment \n ${HOME}", "B": "it's"}


def test_double_quote_escapes():
    values = parse_env_text(r'A="line1\nline2\t\"q\" \\ \$ \x"' + "\n")
    assert values["A"] == 'line1\nline2\t"q" \\ $ \\x'


def test_quoted_value_with_trailing_comment():
    assert parse_env_text('A="v" # note\n') == {"A": "v"}


def test_multiline_quoted_value():
    text = 'KEY="-----BEGIN-----\nabc\n-----END-----"\nNEXT=1\n'
    assert parse_env_text(text) == {"KEY": "-----BEGIN-----\nabc\n-----END-----", "NEXT": "1"}


def test_last_duplicate_wins():
    assert parse_env_text("A=1\nA=2\n") == {"A": "2"}


def test_no_interpolation():
    assert parse_env_text("A=${B}\n") == {"A": "${B}"}


def test_malformed_lines_are_skipped_by_number(caplog):
    text = 'GOOD=1\nnot a valid line\nQ="unterminated\nLAST=2\n'
    with caplog.at_level(logging.WARNING, logger="envlayers"):
        values = parse_env_text(text, source="f.env")
    assert values == {"GOOD": "1"}  # unterminated quote swallows the rest
    assert "line 2 in f.env" in caplog.text
    assert "line 3 in f.env" in caplog.text
    assert "not a valid" not in caplog.text


def test_garbage_after_closing_quote_is_rejected(caplog):
    with caplog.at_level(logging.WARNING, logger="envlayers"):
        assert parse_env_text('A="x" y\n') == {}


def test_file_with_bom_and_crlf(tmp_path):
    path = tmp_path / "x.env"
    path.write_bytes("﻿A=1\r\nB='2'\r\n".encode("utf-8"))
    assert parse_env_file(path) == {"A": "1", "B": "2"}


def test_utf8_values(tmp_path):
    path = tmp_path / "x.env"
    path.write_text('NAME="São Paulo"\n', encoding="utf-8")
    assert parse_env_file(path) == {"NAME": "São Paulo"}


def test_unclosed_quote_is_linear(caplog):
    # used to rescan the whole body for every appended line (quadratic)
    import time

    text = 'A="' + "\n".join(["x" * 10] * 20000) + "\nB=1\n"
    start = time.perf_counter()
    with caplog.at_level(logging.WARNING, logger="envlayers"):
        values = parse_env_text(text)
    assert time.perf_counter() - start < 2
    assert "A" not in values
    assert "unparsable line 1" in caplog.text


def test_escaped_newline_inside_multiline_value():
    # a backslash right before the line break escapes it (same result as before the fix)
    assert parse_env_text('A="one\\\ntwo"\n') == {"A": "one\\\ntwo"}

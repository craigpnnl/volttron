"""Fresh spec-based unit tests (SUPPORTING layer): `itersettings` and
the CLI > env > file > defaults precedence contract, asserted directly
against field VALUES per data-invariants Rule 1, independent of the
golden-file/oracle mechanism in `test_isolated_corpus.py`.

These exist so a reviewer can see the precedence contract and the
config-file tokenizer's exact behavior asserted in one place, spelled
out as ordinary assertions, without having to reverse-engineer them
from a golden JSON blob. If the isolated-corpus golden files ever get
out of sync with intent, these are the tests that keep the actual
contract legible.
"""

from __future__ import annotations

import io
import os
import tempfile

import pytest

import harness


@pytest.fixture(scope="module")
def config_module():
    return harness.load_config_module()


# ---------------------------------------------------------------------------
# itersettings
# ---------------------------------------------------------------------------


class _FakeConfFile(io.StringIO):
    name = "<fake>"


def test_itersettings_splits_key_and_value_on_equals(config_module):
    action = config_module.ConfigFileAction(
        option_strings=["-c", "--config"], dest="config"
    )
    parser = config_module.ArgumentParser()
    conf = _FakeConfFile("--foo = bar\n")
    results = list(action.itersettings(parser, conf))
    assert len(results) == 1
    section, key, value, lineno = results[0]
    assert section is None
    assert key == "--foo"
    assert value == ["bar"]
    assert lineno == 0


def test_itersettings_splits_key_and_value_on_colon(config_module):
    action = config_module.ConfigFileAction(
        option_strings=["-c", "--config"], dest="config"
    )
    parser = config_module.ArgumentParser()
    conf = _FakeConfFile("--foo: bar\n")
    results = list(action.itersettings(parser, conf))
    section, key, value, lineno = results[0]
    assert key == "--foo"
    assert value == ["bar"]


def test_itersettings_splits_key_and_value_on_whitespace(config_module):
    action = config_module.ConfigFileAction(
        option_strings=["-c", "--config"], dest="config"
    )
    parser = config_module.ArgumentParser()
    conf = _FakeConfFile("--foo bar\n")
    results = list(action.itersettings(parser, conf))
    section, key, value, lineno = results[0]
    assert key == "--foo"
    assert value == ["bar"]


def test_itersettings_key_with_no_value_yields_none_value(config_module):
    action = config_module.ConfigFileAction(
        option_strings=["-c", "--config"], dest="config"
    )
    parser = config_module.ArgumentParser()
    conf = _FakeConfFile("--flag\n")
    results = list(action.itersettings(parser, conf))
    section, key, value, lineno = results[0]
    assert key == "--flag"
    assert value is None


def test_itersettings_skips_comments_and_blank_lines(config_module):
    action = config_module.ConfigFileAction(
        option_strings=["-c", "--config"], dest="config"
    )
    parser = config_module.ArgumentParser()
    conf = _FakeConfFile(
        "\n".join(
            [
                "# a comment",
                "; also a comment",
                "",
                "   ",
                "--real-key value",
            ]
        )
        + "\n"
    )
    results = list(action.itersettings(parser, conf))
    assert len(results) == 1
    assert results[0][1] == "--real-key"


def test_itersettings_tracks_section_markers(config_module):
    action = config_module.ConfigFileAction(
        option_strings=["-c", "--config"], dest="config"
    )
    parser = config_module.ArgumentParser()
    conf = _FakeConfFile(
        "\n".join(
            [
                "--global-key gval",
                "[mysection]",
                "--scoped-key sval",
            ]
        )
        + "\n"
    )
    results = list(action.itersettings(parser, conf))
    sections_seen = [r[0] for r in results]
    keys_seen = [r[1] for r in results]
    assert sections_seen == [None, "mysection"]
    assert keys_seen == ["--global-key", "--scoped-key"]


def test_itersettings_shell_splits_value_with_quoting(config_module):
    action = config_module.ConfigFileAction(
        option_strings=["-c", "--config"], dest="config"
    )
    parser = config_module.ArgumentParser()
    conf = _FakeConfFile('--greeting "hello world" extra\n')
    results = list(action.itersettings(parser, conf))
    section, key, value, lineno = results[0]
    assert value == ["hello world", "extra"]


def test_itersettings_reports_lineno_per_entry(config_module):
    action = config_module.ConfigFileAction(
        option_strings=["-c", "--config"], dest="config"
    )
    parser = config_module.ArgumentParser()
    conf = _FakeConfFile("# comment\n--foo bar\n--baz qux\n")
    results = list(action.itersettings(parser, conf))
    linenos = [r[3] for r in results]
    # Line 0 is the comment (skipped), line 1 is --foo, line 2 is --baz.
    assert linenos == [1, 2]


# ---------------------------------------------------------------------------
# Precedence: CLI > env > file > defaults, same key at all 4 levels
# ---------------------------------------------------------------------------


def _build_precedence_parser(config_module, config_path=None):
    parser = config_module.ArgumentParser()
    parser.add_argument("-c", "--config", action="parse_config")
    parser.add_argument(
        "--key", env_var="UNIT_TEST_PRECEDENCE_KEY", default="from_default"
    )
    return parser


@pytest.fixture()
def precedence_config_file():
    tmp = tempfile.mkdtemp(prefix="config_oracle_unit_")
    path = os.path.join(tmp, "precedence.conf")
    with open(path, "w") as fh:
        fh.write("--key from_file\n")
    return path


@pytest.fixture(autouse=True)
def _clean_precedence_env():
    saved = os.environ.pop("UNIT_TEST_PRECEDENCE_KEY", None)
    yield
    if saved is not None:
        os.environ["UNIT_TEST_PRECEDENCE_KEY"] = saved
    else:
        os.environ.pop("UNIT_TEST_PRECEDENCE_KEY", None)


def test_precedence_defaults_only(config_module):
    parser = _build_precedence_parser(config_module)
    ns = parser.parse_args([])
    assert ns.key == "from_default"


def test_precedence_file_beats_default(config_module, precedence_config_file):
    parser = _build_precedence_parser(config_module)
    ns = parser.parse_args(["--config", precedence_config_file])
    assert ns.key == "from_file"


def test_precedence_env_beats_file(config_module, precedence_config_file):
    os.environ["UNIT_TEST_PRECEDENCE_KEY"] = "from_env"
    parser = _build_precedence_parser(config_module)
    ns = parser.parse_args(["--config", precedence_config_file])
    assert ns.key == "from_env"


def test_precedence_cli_beats_all(config_module, precedence_config_file):
    os.environ["UNIT_TEST_PRECEDENCE_KEY"] = "from_env"
    parser = _build_precedence_parser(config_module)
    ns = parser.parse_args(
        ["--config", precedence_config_file, "--key", "from_cli"]
    )
    assert ns.key == "from_cli"

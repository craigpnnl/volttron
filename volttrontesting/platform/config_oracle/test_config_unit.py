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

import argparse
import io
import os
import tempfile

import pytest

import harness


@pytest.fixture(scope="module")
def config_module():
    return harness.load_config_module()


@pytest.fixture()
def fresh_config_module():
    # Some tests below mutate the argparse action registry
    # (`parser.register(...)`) on a per-parser basis, which is safe, but
    # they also need a config module whose `SubParsersAction` /
    # `ArgumentParser` classes are exercised in isolation from any state
    # the module-scoped `config_module` fixture's own test cases may
    # have left behind. A fresh import per test keeps that isolation
    # explicit rather than relying on argparse parser instances alone.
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


# ---------------------------------------------------------------------------
# SubParsersAction: re-validation that stock `argparse._SubParsersAction`
# still regresses on this interpreter, in the exact production-shaped
# configuration config.py builds (shared `parents=[global_args]` +
# `argument_default=argparse.SUPPRESS` on the top-level parser +
# `global_args.set_defaults(...)` + a global option value supplied on the
# command line BEFORE the subcommand). See the `SubParsersAction`
# docstring in `volttron/platform/config.py` for the Phase 3 (VO-030)
# decision this test backs: KEEP the custom subclass because stock still
# regresses here, on every interpreter from 3.10 through 3.13.
# ---------------------------------------------------------------------------


def _build_subparsers_parser(config_module, use_stock_subparsers_action):
    """Build a parser shaped exactly like the production
    `volttron/platform/main.py` wiring: a shared `global_args` parent
    (its own `set_defaults(...)` plus one option), a top-level parser
    with `argument_default=argparse.SUPPRESS` that takes `global_args`
    as a parent, and one subparser (also taking `global_args` as a
    parent) so the same global option is reachable both before and
    after the subcommand name.
    """
    global_args = config_module.ArgumentParser(add_help=False)
    global_args.add_argument("--vip-address")
    global_args.set_defaults(vip_address="ipc://@case-vip-address")

    parser = config_module.ArgumentParser(
        argument_default=argparse.SUPPRESS, parents=[global_args]
    )
    if use_stock_subparsers_action:
        # Force the stock stdlib action in place of config.py's
        # registered custom `SubParsersAction`, to prove what config.py
        # would regress to if the subclass were dropped.
        parser.register("action", "parsers", argparse._SubParsersAction)
    subparsers = parser.add_subparsers(
        dest="subcommand", parser_class=config_module.ArgumentParser
    )
    install = subparsers.add_parser("install", parents=[global_args])
    install.add_argument("path")
    return parser


def test_subparsers_action_kept_because_stock_regresses(fresh_config_module):
    """Stock `argparse._SubParsersAction` clobbers a CLI-supplied global
    option value with the parent's `set_defaults(...)` value once the
    subparser's own namespace is merged back in. This is the bpo-9351 /
    bpo-24251-class regression config.py's `SubParsersAction` subclass
    exists to revert; this test proves it is still live on this
    interpreter, which is why the subclass is kept rather than dropped.
    """
    argv = ["--vip-address", "tcp://custom-before", "install", "/tmp/x"]

    stock_parser = _build_subparsers_parser(
        fresh_config_module, use_stock_subparsers_action=True
    )
    stock_ns = stock_parser.parse_args(argv)
    assert stock_ns.vip_address == "ipc://@case-vip-address", (
        "expected the stock action to regress (clobber the CLI value "
        "with the parent's set_defaults value); if this now asserts "
        "the CLI value survived, stock argparse has fixed the "
        "regression on this interpreter and the SubParsersAction "
        "subclass in config.py can be reconsidered for removal"
    )


def test_subparsers_action_custom_preserves_cli_value(fresh_config_module):
    """config.py's own registered `SubParsersAction` (the module's
    default, no override needed here) must NOT regress: the
    CLI-supplied global option value must survive the subparser merge.
    """
    argv = ["--vip-address", "tcp://custom-before", "install", "/tmp/x"]

    custom_parser = _build_subparsers_parser(
        fresh_config_module, use_stock_subparsers_action=False
    )
    custom_ns = custom_parser.parse_args(argv)
    assert custom_ns.vip_address == "tcp://custom-before"
    assert custom_ns.subcommand == "install"
    assert custom_ns.path == "/tmp/x"


# ---------------------------------------------------------------------------
# add_argument monkeypatch: `config=`/`env_var=`/`inverse=` must also work
# when the argument is added via `add_argument_group(...)` or
# `add_mutually_exclusive_group(...)`, not just directly on the parser.
# This is the concrete, exercised case (`volttron/platform/main.py`'s
# `--autostart`/`inverse='--no-autostart'`, added on an argument group)
# that is the reason the Phase 3 (VO-030) decision KEPT the global
# monkeypatch on `argparse._ActionsContainer.add_argument` instead of
# moving to an `add_argument` override scoped to the `ArgumentParser`
# subclass only (a subclass-only override would not cover group objects,
# since neither `_ArgumentGroup` nor `_MutuallyExclusiveGroup` is an
# instance of, or routes through, the `ArgumentParser` subclass).
# ---------------------------------------------------------------------------


def test_add_argument_group_supports_inverse_kwarg(config_module):
    # `inverse=` is consumed by `get_switch` when a boolean (`nargs=0`)
    # option is given a value via a config file or an env var (e.g.
    # `--autostart false` in a config file) rather than as a bare CLI
    # flag: `get_switch` swaps in the paired inverse option string when
    # the value parses as false. This mirrors the real
    # `volttron/platform/main.py` wiring: `--autostart`
    # (`inverse='--no-autostart'`) plus a separately registered
    # `--no-autostart` (`dest='autostart'`), both added on the same
    # `add_argument_group(...)` group object.
    parser = config_module.ArgumentParser()
    parser.add_argument("-c", "--config", action="parse_config")
    group = parser.add_argument_group("agent options")
    group.add_argument(
        "--autostart", action="store_true", inverse="--no-autostart"
    )
    group.add_argument(
        "--no-autostart", action="store_false", dest="autostart"
    )

    tmp = tempfile.mkdtemp(prefix="config_oracle_unit_group_inverse_")
    path = os.path.join(tmp, "inverse.conf")
    with open(path, "w") as fh:
        fh.write("--autostart false\n")

    ns = parser.parse_args(["--config", path])
    assert ns.autostart is False

    ns = parser.parse_args(["--autostart"])
    assert ns.autostart is True


def test_add_argument_group_supports_config_kwarg(config_module):
    parser = config_module.ArgumentParser()
    parser.add_argument("-c", "--config", action="parse_config")
    group = parser.add_argument_group("misc options")
    group.add_argument("--greeting", config=True)

    tmp = tempfile.mkdtemp(prefix="config_oracle_unit_group_")
    path = os.path.join(tmp, "group.conf")
    with open(path, "w") as fh:
        fh.write("--greeting from_config_file\n")

    ns = parser.parse_args(["--config", path])
    assert ns.greeting == "from_config_file"


def test_add_argument_group_supports_env_var_kwarg(config_module):
    saved = os.environ.pop("UNIT_TEST_GROUP_ENV_KEY", None)
    try:
        os.environ["UNIT_TEST_GROUP_ENV_KEY"] = "from_env"
        parser = config_module.ArgumentParser()
        group = parser.add_argument_group("misc options")
        group.add_argument(
            "--from-env", env_var="UNIT_TEST_GROUP_ENV_KEY", default="unset"
        )
        ns = parser.parse_args([])
        assert ns.from_env == "from_env"
    finally:
        if saved is not None:
            os.environ["UNIT_TEST_GROUP_ENV_KEY"] = saved
        else:
            os.environ.pop("UNIT_TEST_GROUP_ENV_KEY", None)


def test_add_mutually_exclusive_group_supports_config_kwarg(config_module):
    # A `_MutuallyExclusiveGroup` is also an `_ActionsContainer`
    # subclass, so it needs the same `config=`/`env_var=`/`inverse=`
    # attribute coverage the monkeypatch provides for
    # `add_argument_group(...)`; this exercises the config= path
    # through a mutually-exclusive group specifically.
    parser = config_module.ArgumentParser()
    parser.add_argument("-c", "--config", action="parse_config")
    mux = parser.add_mutually_exclusive_group()
    mux.add_argument("--greeting", config=True)

    tmp = tempfile.mkdtemp(prefix="config_oracle_unit_mux_")
    path = os.path.join(tmp, "mux.conf")
    with open(path, "w") as fh:
        fh.write("--greeting from_config_file\n")

    ns = parser.parse_args(["--config", path])
    assert ns.greeting == "from_config_file"



# ---------------------------------------------------------------------------
# _patch_argparse idempotency: re-invoking the module-level monkeypatch
# must not nest wrappers on the process-global
# `argparse._ActionsContainer.add_argument`.
# ---------------------------------------------------------------------------


def test_patch_argparse_is_idempotent(config_module):
    # `_patch_argparse()` runs once at `config.py` import time and wraps
    # the process-global `_argparse._ActionsContainer.add_argument`.
    # Without a guard, re-invoking it (any re-import of `config.py`,
    # or a second `harness.load_config_module()` call in the same
    # process) would wrap the ALREADY-wrapped function again, nesting
    # wrappers unboundedly for the life of the process. This pins the
    # guard: a second call must leave the bound function's IDENTITY
    # unchanged, not merely "still callable".
    add_argument_before = (
        config_module._argparse._ActionsContainer.add_argument
    )
    assert getattr(add_argument_before, "_volttron_patched", False) is True

    config_module._patch_argparse()

    add_argument_after = (
        config_module._argparse._ActionsContainer.add_argument
    )
    assert add_argument_after is add_argument_before

    # The guard must not have broken the wrapper: config=/env_var=/
    # inverse= still need to work after a double-patch.
    parser = config_module.ArgumentParser()
    parser.add_argument("-c", "--config", action="parse_config")
    group = parser.add_argument_group("misc options")
    group.add_argument("--greeting", config=True)

    tmp = tempfile.mkdtemp(prefix="config_oracle_unit_idempotent_")
    path = os.path.join(tmp, "idempotent.conf")
    with open(path, "w") as fh:
        fh.write("--greeting from_config_file\n")

    ns = parser.parse_args(["--config", path])
    assert ns.greeting == "from_config_file"

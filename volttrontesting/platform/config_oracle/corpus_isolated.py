"""Characterization corpus: cases that need only `config.py` in isolation.

Every `Case` here is built and run against the module returned by
`harness.load_config_module()`, which never touches the real
`volttron.platform` package tree (see that function's docstring). This
covers behavior classes:

- old-format config-file reads (comments, section markers, shell
  quoting, backslash escapes, key/value separators, recursive
  config-in-config, config-file loop detection)
- `ListAction` comma/space splitting and the `+`/`-`/`!` set
  operations, both from the CLI and from a config file
- `AddConstAction` accumulation (the `-v`/`-q`-style verbosity switch)
- environment-variable merge (`env_var`, including the `nargs=0`
  switch + `inverse` boolean form)
- the full CLI > env > file > defaults precedence matrix, asserted at
  the SAME key across all four levels
- `--help` / `--version` text
- two deliberate Phase 3 (VO-030) bug fixes, each with its golden
  updated to match the new, correct behavior (every other golden in
  this corpus stays frozen against the pre-Phase-3 baseline):
  - VO-031 (`list_empty_value_crash`): an empty `ListAction` value
    (e.g. `--list ""`) used to reach `list(None)` and raise an
    unhandled `TypeError`; it now produces a clean `parser.error(...)`
    (exit code 2).
  - VO-032 (`list_config_file_minus_prefix_errors`): a config-file
    value beginning with `-` used to be emitted as two tokens and
    misread as a new flag ("expected one argument"); it now emits a
    single `--key=value` token and parses successfully, matching the
    CLI's own working `--list=-b,c` form.

Each `Case.build` callable takes the loaded `config` module and
returns either a bare `ArgumentParser` (using `Case.argv`/`Case.env`
as-is) or a `(parser, argv, env)` tuple when the argv/env depend on
something only known at build time, most commonly a config-file path
chosen by `tempfile.mkdtemp()` inside `build` (see
`harness.Case`/`harness.run_case` for the exact contract). Config
files are written fresh on every call so the corpus is safe to rerun
(e.g. by the regeneration script, or a future-version equivalence run
in Phase 5).
"""

from __future__ import annotations

import os
import tempfile

from harness import Case

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _write_config(tmpdir, name, contents):
    path = os.path.join(tmpdir, name)
    with open(path, "w") as fh:
        fh.write(contents)
    return path


def _tmpdir():
    # One fresh directory per case build, never reused, so file-loop /
    # config-in-config cases can't leak state between reruns.
    return tempfile.mkdtemp(prefix="config_oracle_")


def _fixed_tmpdir(case_name):
    """A stable (non-random) directory path, keyed by `case_name`.

    Cases whose `parser.error(...)` message EMBEDS the config-file path
    (config.py:182-184, :186-188: "{path} (line {lineno}): ...") need a
    deterministic path across runs, otherwise the captured error string
    changes every time from `tempfile.mkdtemp()`'s random suffix and the
    golden comparison spuriously fails. Using a fixed, case-scoped
    directory under the system tempdir keeps the case_id -> golden
    mapping stable without weakening what's actually asserted (the
    error message's STRUCTURE and the {key}/{lineno} it reports are
    still exactly what's captured; only the containing directory name
    stops being randomized).
    """
    path = os.path.join(tempfile.gettempdir(), "config_oracle_fixed_" + case_name)
    os.makedirs(path, exist_ok=True)
    return path


# ---------------------------------------------------------------------------
# Old-format config-file reads
# ---------------------------------------------------------------------------


def _build_basic_config_file(config):
    tmp = _tmpdir()
    path = _write_config(
        tmp,
        "basic.conf",
        "\n".join(
            [
                "# a leading comment",
                "; a semicolon comment too",
                "",
                "--foo bar",
                "baz = 1",
                "quux: qux",
            ]
        )
        + "\n",
    )
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-c", "--config", action="parse_config")
    parser.add_argument("--foo")
    parser.add_argument("--baz")
    parser.add_argument("--quux")
    return parser, ["--config", path], None


def _build_shell_quoting_config_file(config):
    tmp = _tmpdir()
    path = _write_config(
        tmp,
        "quoted.conf",
        '--greeting "hello world"\n' r"--escaped say\ hi" "\n",
    )
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-c", "--config", action="parse_config")
    parser.add_argument("--greeting")
    parser.add_argument("--escaped")
    return parser, ["--config", path], None


def _build_sections_config_file(config):
    tmp = _tmpdir()
    path = _write_config(
        tmp,
        "sections.conf",
        "\n".join(
            [
                "--global-opt topval",
                "[alpha]",
                "--scoped alpha-val",
                "[beta]",
                "--scoped beta-val",
            ]
        )
        + "\n",
    )
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument(
        "-c", "--config", action="parse_config", sections=["alpha"]
    )
    parser.add_argument("--global-opt")
    parser.add_argument("--scoped")
    return parser, ["--config", path], None


def _build_recursive_config_file(config):
    tmp = _tmpdir()
    inner_path = _write_config(tmp, "inner.conf", "--inner-opt inner-val\n")
    outer_path = _write_config(
        tmp,
        "outer.conf",
        "--outer-opt outer-val\n--config {}\n".format(inner_path),
    )
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-c", "--config", action="parse_config")
    parser.add_argument("--outer-opt")
    parser.add_argument("--inner-opt")
    return parser, ["--config", outer_path], None


def _build_config_loop(config):
    tmp = _tmpdir()
    a_path = os.path.join(tmp, "a.conf")
    b_path = os.path.join(tmp, "b.conf")
    with open(a_path, "w") as fh:
        fh.write("--fooa aval\n--config {}\n".format(b_path))
    with open(b_path, "w") as fh:
        fh.write("--foob bval\n--config {}\n".format(a_path))
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-c", "--config", action="parse_config")
    parser.add_argument("--fooa")
    parser.add_argument("--foob")
    return parser, ["--config", a_path], None


def _build_unknown_option_ignored(config):
    tmp = _tmpdir()
    path = _write_config(
        tmp, "unknown_ignored.conf", "--nosuch value\n--foo bar\n"
    )
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument(
        "-c", "--config", action="parse_config", ignore_unknown=True
    )
    parser.add_argument("--foo")
    return parser, ["--config", path], None


def _build_unknown_option_errors(config):
    # Fixed (non-random) tmpdir: the resulting `parser.error(...)`
    # message embeds this path verbatim (config.py:182-184), so the
    # captured golden must be reproducible across reruns. See
    # `_fixed_tmpdir`'s docstring.
    tmp = _fixed_tmpdir("unknown_option_errors")
    path = _write_config(tmp, "unknown_errors.conf", "--nosuch value\n")
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-c", "--config", action="parse_config")
    parser.add_argument("--foo")
    return parser, ["--config", path], None


def _build_config_disallowed_option(config):
    # Fixed (non-random) tmpdir: same reasoning as
    # `_build_unknown_option_errors` above (config.py:186-188).
    tmp = _fixed_tmpdir("config_disallowed_option")
    path = _write_config(tmp, "disallowed.conf", "--secret sneaky\n")
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-c", "--config", action="parse_config")
    parser.add_argument("--secret", config=False)
    return parser, ["--config", path], None


def _build_inline_placement(config):
    # `inline=True`: config options are inserted where the --config
    # flag appeared in the CLI argument stream and processed AFTER
    # environment variables, instead of being prepended ahead of
    # everything (the default). This case only proves `inline=True`
    # still parses successfully end to end (exercises the `inline`
    # return branch at config.py:214). The ordering DIFFERENCE between
    # inline and prepend mode, against a conflicting second source, is
    # now pinned separately by `_build_inline_vs_prepend_ordering`
    # below (`config_file_prepend_ordering_cli_wins` /
    # `config_file_inline_ordering_file_wins`).
    tmp = _tmpdir()
    path = _write_config(tmp, "inline.conf", "--foo fromfile\n")
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-c", "--config", action="parse_config", inline=True)
    parser.add_argument("--foo")
    return parser, ["--config", path], None


def _build_inline_vs_prepend_ordering(inline):
    # Guido's MEDIUM finding (Phase 1 review): the case above proves
    # `inline=True` parses, but never proves the ordering DIFFERENCE
    # between `inline` and the default (prepend) mode -- the exact
    # behavior Phase 3 rewrites (config.py:214: `_preprocess_args`
    # returns `config_args + env_args + cli_args`; `inline=True` routes
    # the config file's expansion into `cli_args` at the `--config`
    # flag's OWN position instead of into the prepended `config_args`
    # bucket).
    #
    # Both cases below use the SAME argv (`--key fromcli --config
    # <path>`) and the SAME config file (`--key fromfile`) -- a CLI
    # source and a config-file source CONFLICTING on the same dest,
    # `--key`. Argparse's plain `store` action keeps only the LAST
    # occurrence of a repeated option in the assembled arg stream, so
    # which source "wins" pins exactly which bucket the config
    # expansion landed in:
    #
    # - default (prepend, inline=False): config_args=[--key fromfile],
    #   cli_args=[--key fromcli]. Combined stream is
    #   "--key fromfile --key fromcli" -> the CLI value comes LAST ->
    #   namespace.key == "fromcli".
    # - inline=True: config_args=[], cli_args=[--key fromcli, (file
    #   expansion inserted here) --key fromfile]. Combined stream is
    #   "--key fromcli --key fromfile" -> the FILE value now comes
    #   LAST (because inline splices it in right after --config,
    #   which is textually after the initial "--key fromcli") ->
    #   namespace.key == "fromfile".
    #
    # A rewrite that silently inverts inline-vs-prepend ordering flips
    # which of these two wins, which is exactly what this pair of
    # goldens is here to catch.
    def _build(config):
        tmp = _tmpdir()
        path = _write_config(tmp, "ordering.conf", "--key fromfile\n")
        parser = config.ArgumentParser(prog="case-prog")
        parser.add_argument(
            "-c", "--config", action="parse_config", inline=inline
        )
        parser.add_argument("--key")
        return parser, ["--key", "fromcli", "--config", path], None

    return _build


CONFIG_FILE_CASES = [
    Case("config_file_basic_read", _build_basic_config_file),
    Case("config_file_shell_quoting", _build_shell_quoting_config_file),
    Case("config_file_sections_filter", _build_sections_config_file),
    Case("config_file_recursive_include", _build_recursive_config_file),
    Case("config_file_mutual_loop", _build_config_loop),
    Case(
        "config_file_unknown_option_ignored", _build_unknown_option_ignored
    ),
    Case(
        "config_file_unknown_option_errors", _build_unknown_option_errors
    ),
    Case(
        "config_file_disallowed_option_errors",
        _build_config_disallowed_option,
    ),
    Case("config_file_inline_placement", _build_inline_placement),
    Case(
        "config_file_prepend_ordering_cli_wins",
        _build_inline_vs_prepend_ordering(inline=False),
    ),
    Case(
        "config_file_inline_ordering_file_wins",
        _build_inline_vs_prepend_ordering(inline=True),
    ),
]


# ---------------------------------------------------------------------------
# ListAction: comma/space split, escapes, set operations
# ---------------------------------------------------------------------------


def _build_list_basic(config):
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument(
        "--list", action="store_list", default=["a", "b", "c"]
    )
    return parser


LIST_ACTION_CLI_CASES = [
    Case("list_comma_split", _build_list_basic, argv=["--list", "x,y,z"]),
    Case("list_space_split", _build_list_basic, argv=["--list", "x y z"]),
    Case(
        "list_backslash_escape",
        _build_list_basic,
        argv=["--list", r"x\,y,z"],
    ),
    Case("list_union_plus", _build_list_basic, argv=["--list=+d,e"]),
    Case("list_difference_minus", _build_list_basic, argv=["--list=-b,c"]),
    Case("list_difference_bang", _build_list_basic, argv=["--list=!b,c"]),
    Case("list_no_flag_uses_default", _build_list_basic, argv=[]),
]


def _build_list_config_file_bang(config):
    tmp = _tmpdir()
    path = _write_config(tmp, "list_bang.conf", "--list=!b,c\n")
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-c", "--config", action="parse_config")
    parser.add_argument(
        "--list", action="store_list", default=["a", "b", "c"]
    )
    return parser, ["--config", path], None


def _build_list_config_file_plus(config):
    tmp = _tmpdir()
    path = _write_config(tmp, "list_plus.conf", "--list=+d,e\n")
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-c", "--config", action="parse_config")
    parser.add_argument(
        "--list", action="store_list", default=["a", "b", "c"]
    )
    return parser, ["--config", path], None


def _build_list_config_file_minus_fails(config):
    # VO-032 (Phase 3, VO-030): a leading `-` value sourced from a
    # config file used to be indistinguishable, to argparse's
    # option-consuming logic, from "the next token looks like a flag"
    # -- the same ambiguity that bites the CLI's SPACE-separated form
    # (`--list -b,c`, as opposed to the working `--list=-b,c`
    # equals-joined form). Config files always emitted the option and
    # its value as TWO separate tokens (see the old
    # `ConfigFileAction.__call__`, `else: arg_strings.append(opt);
    # arg_strings.extend(args)` branch), so there was no config-file
    # syntax that reached the working `=`-joined path; a leading `-`
    # value from a config file always hit this error, even though the
    # `!` and `+` forms worked fine from a config file (see the two
    # cases above) because they don't start with a character argparse
    # treats as an option prefix. `ConfigFileAction.__call__` now
    # emits a single `--key=value` token instead (the same form that
    # already worked from the CLI), so this case's outcome flips from
    # an error to a successful difference-set namespace; the golden
    # is updated accordingly (see the commit message for the before/
    # after values). The function/case name is left unchanged even
    # though it no longer "fails", to keep the golden-file diff
    # scoped to values, not an identifier rename.
    tmp = _tmpdir()
    path = _write_config(tmp, "list_minus.conf", "--list=-b,c\n")
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-c", "--config", action="parse_config")
    parser.add_argument(
        "--list", action="store_list", default=["a", "b", "c"]
    )
    return parser, ["--config", path], None


LIST_ACTION_CONFIG_FILE_CASES = [
    Case("list_config_file_bang_difference", _build_list_config_file_bang),
    Case("list_config_file_plus_union", _build_list_config_file_plus),
    Case(
        "list_config_file_minus_prefix_errors",
        _build_list_config_file_minus_fails,
    ),
]


def _build_list_for_crash(config):
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument(
        "--list", action="store_list", default=["a", "b", "c"]
    )
    return parser


LIST_ACTION_CRASH_CASE = Case(
    # VO-031 (Phase 3, VO-030): an empty `--list` value used to reach
    # `list(None)` in `ListAction.__call__` and raise an unhandled
    # `TypeError`, which this case froze via `expect_crash=True` (see
    # `harness.Case.expect_crash`'s docstring). `ListAction.__call__`
    # now refuses the operation with `parser.error(...)` instead
    # (exit code 2, per data-invariants Rule 2: refuse rather than
    # silently default), which `run_case` already catches via its
    # unconditional `except SystemExit` branch. `expect_crash` is
    # therefore now `False`: nothing raises an uncaught exception any
    # more. The case_id keeps the word "crash" to keep the golden-file
    # diff scoped to values, not an identifier rename; the case now
    # documents the FIXED behavior, not the crash.
    "list_empty_value_crash",
    _build_list_for_crash,
    argv=["--list", ""],
    expect_crash=False,
)


# ---------------------------------------------------------------------------
# AddConstAction: verbosity-style accumulator
# ---------------------------------------------------------------------------


def _build_verboseness(config):
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("-v", action="add_const", const=-10, dest="verboseness")
    parser.add_argument("-q", action="add_const", const=10, dest="verboseness")
    return parser


ADD_CONST_CASES = [
    Case("add_const_no_flags", _build_verboseness, argv=[]),
    Case("add_const_single_v", _build_verboseness, argv=["-v"]),
    Case(
        "add_const_multiple_mixed",
        _build_verboseness,
        argv=["-v", "-v", "-q"],
    ),
]


# ---------------------------------------------------------------------------
# env_var merge: nargs=0 switches + inverse, and value-bearing options
# ---------------------------------------------------------------------------


def _build_env_switch(config):
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument(
        "--enable",
        action="store_true",
        env_var="CASE_ENABLE",
        inverse="--disable",
    )
    parser.add_argument(
        "--disable", action="store_false", dest="enable", config=False
    )
    return parser


ENV_VAR_SWITCH_CASES = [
    Case("env_switch_unset_default_false", _build_env_switch, argv=[]),
    Case(
        "env_switch_true_value",
        _build_env_switch,
        argv=[],
        env={"CASE_ENABLE": "yes"},
    ),
    Case(
        "env_switch_false_value_inverts",
        _build_env_switch,
        argv=[],
        env={"CASE_ENABLE": "no"},
    ),
    Case(
        "env_switch_cli_overrides_env",
        _build_env_switch,
        argv=["--disable"],
        env={"CASE_ENABLE": "yes"},
    ),
]


def _build_env_value(config):
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_argument("--greeting", env_var="CASE_GREETING", default="hi")
    return parser


ENV_VAR_VALUE_CASES = [
    Case("env_value_unset_uses_default", _build_env_value, argv=[]),
    Case(
        "env_value_from_environment",
        _build_env_value,
        argv=[],
        env={"CASE_GREETING": "from-env"},
    ),
    Case(
        "env_value_cli_overrides_env",
        _build_env_value,
        argv=["--greeting", "from-cli"],
        env={"CASE_GREETING": "from-env"},
    ),
]


# ---------------------------------------------------------------------------
# Full precedence matrix: CLI > env > file > defaults, same key, all 4 levels
# ---------------------------------------------------------------------------


def _build_precedence(which):
    def _build(config):
        tmp = _tmpdir()
        path = _write_config(tmp, "precedence.conf", "--key from_file\n")
        parser = config.ArgumentParser(prog="case-prog")
        parser.add_argument("-c", "--config", action="parse_config")
        parser.add_argument(
            "--key", env_var="CASE_PRECEDENCE_KEY", default="from_default"
        )
        env = {}
        argv = []
        if which in ("file", "env", "cli"):
            argv = ["--config", path]
        if which in ("env", "cli"):
            env = {"CASE_PRECEDENCE_KEY": "from_env"}
        if which == "cli":
            argv = argv + ["--key", "from_cli"]
        return parser, argv, env

    return _build


PRECEDENCE_CASES = [
    Case("precedence_defaults_only", _build_precedence("defaults")),
    Case("precedence_file_beats_default", _build_precedence("file")),
    Case("precedence_env_beats_file", _build_precedence("env")),
    Case("precedence_cli_beats_all", _build_precedence("cli")),
]


# ---------------------------------------------------------------------------
# --help / --version text
# ---------------------------------------------------------------------------


def _build_help(config):
    # `ArgumentParser` already auto-registers `-h`/`--help` (stock
    # argparse behavior, unchanged by this subclass); `add_help_argument`
    # exists for parsers built with `add_help=False` (e.g. the real
    # `main.py`/`control_parser.py` usage, which builds several helper
    # parsers with `add_help=False` and adds help explicitly on only
    # one). Exercise that explicit path here. `formatter_class` is set
    # to `env_var_formatter()`'s result to exercise the "(env var: ...)"
    # help-string augmentation the real `main.py` opts into.
    parser = config.ArgumentParser(
        prog="case-prog",
        add_help=False,
        formatter_class=config.env_var_formatter(),
    )
    parser.add_help_argument()
    parser.add_argument("--foo", help="a foo option", env_var="CASE_FOO")
    return parser


def _build_version(config):
    parser = config.ArgumentParser(prog="case-prog")
    parser.add_version_argument(version="case-prog 1.2.3")
    return parser


HELP_VERSION_CASES = [
    Case(
        "help_text_shows_env_var",
        _build_help,
        argv=["--help"],
        expect_help=True,
    ),
    Case(
        "version_text", _build_version, argv=["--version"], expect_version=True
    ),
]


# ---------------------------------------------------------------------------
# Aggregate
# ---------------------------------------------------------------------------

ALL_CASES = (
    CONFIG_FILE_CASES
    + LIST_ACTION_CLI_CASES
    + LIST_ACTION_CONFIG_FILE_CASES
    + [LIST_ACTION_CRASH_CASE]
    + ADD_CONST_CASES
    + ENV_VAR_SWITCH_CASES
    + ENV_VAR_VALUE_CASES
    + PRECEDENCE_CASES
    + HELP_VERSION_CASES
)

"""Pure-pytest harness for the VOLTTRON `config.py` characterization oracle.

This module imports `volttron/platform/config.py` directly (no
`PlatformWrapper.startup_platform`, no platform boot) and provides:

- `load_config_module()`: import the target module the same way on every
  supported interpreter (3.10-3.13, see Phase 5), isolating it from its
  real parent package's heavy `__init__.py` chain (psutil/watchdog/etc.)
  by stubbing `volttron`, `volttron.platform`, and
  `volttron.platform.instance_setup` before exec'ing the file directly.
  Only `config.py`'s own top-level import
  (`from volttron.platform.instance_setup import main`) is satisfied by
  the stub; nothing else in `config.py` needs the real package tree.
- `run_case(case)`: build a fresh parser per the case's `build` callback,
  parse `case.argv` with the case's env vars set, and capture a
  `CaseResult`.
- `serialize_result(result)`: turn a `CaseResult` into a JSON-safe dict
  matching the golden-file schema (see `goldens/README.md`).

Kept deliberately dependency-light: this file, and everything under
`config_oracle/`, must import and run with nothing beyond `pytest` in the
venv (see the Phase 1 report for what was verified).
"""

from __future__ import annotations

import contextlib
import dataclasses
import importlib.util
import io
import os
import sys
import types
from pathlib import Path
from typing import Any, Callable, Optional

# Path to the target module, relative to the repo root. Computed once so
# every case in the corpus reads the exact same file regardless of cwd.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_CONFIG_PY_PATH = _REPO_ROOT / "volttron" / "platform" / "config.py"

_STUB_MODULE_NAMES = (
    "volttron",
    "volttron.platform",
    "volttron.platform.instance_setup",
)


def load_config_module():
    """Import `volttron/platform/config.py` in isolation.

    Stubs the three ancestor modules `config.py` needs at import time
    (`volttron`, `volttron.platform`, `volttron.platform.instance_setup`)
    so importing it never pulls in the full platform (`psutil`,
    `watchdog`, gevent monkeypatching, etc). The stub for
    `instance_setup` supplies a no-op `main` matching the one symbol
    `config.py` actually imports (`from volttron.platform.instance_setup
    import main`, used only by `config.py`'s own `_main()` entry point,
    which nothing in this harness calls).

    Returns a fresh module object on every call (does not cache in
    `sys.modules` under the real dotted name) so tests in the same
    process can't accidentally share mutated parser state across cases.
    """
    saved = {name: sys.modules.get(name) for name in _STUB_MODULE_NAMES}
    try:
        pkg_volttron = types.ModuleType("volttron")
        pkg_volttron.__path__ = []
        pkg_platform = types.ModuleType("volttron.platform")
        pkg_platform.__path__ = []
        stub_instance_setup = types.ModuleType(
            "volttron.platform.instance_setup"
        )
        stub_instance_setup.main = lambda *a, **k: None

        sys.modules["volttron"] = pkg_volttron
        sys.modules["volttron.platform"] = pkg_platform
        sys.modules["volttron.platform.instance_setup"] = stub_instance_setup

        spec = importlib.util.spec_from_file_location(
            "volttron.platform.config", str(_CONFIG_PY_PATH)
        )
        module = importlib.util.module_from_spec(spec)
        # exec_module needs the module registered under its own name so
        # dataclasses / class bodies that reference the module by name
        # resolve correctly during exec.
        sys.modules["volttron.platform.config"] = module
        spec.loader.exec_module(module)
        return module
    finally:
        for name, mod in saved.items():
            if mod is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = mod
        sys.modules.pop("volttron.platform.config", None)


@dataclasses.dataclass
class Case:
    """One characterization-corpus input.

    Attributes:
        case_id: stable, filesystem-safe identifier; also the golden
            filename stem.
        build: callable `(config_module) -> parser_or_tuple`. Builds a
            fresh parser (and, for config-file cases, writes any
            fixture files the case needs, e.g. via `tempfile`, inside
            the callable). Returns EITHER:
              - a bare `argparse.ArgumentParser`, in which case
                `case.argv` / `case.env` are used as-is, or
              - a `(parser, argv, env)` tuple, used for cases whose
                argv/env depend on something only known at build time
                (most commonly: a config-file path chosen by
                `tempfile.mkdtemp()` inside `build`). `argv`/`env` here
                REPLACE `case.argv`/`case.env` entirely for that case;
                pass `None` for either to fall back to the `Case`'s own
                field.
        argv: the command-line argument list to parse (NOT including
            argv[0]). Ignored if `build` returns a 3-tuple with a
            non-None `argv`.
        env: environment variables to set for the duration of the
            parse (merged over a clean environ, os.environ itself is
            restored after each case). Ignored if `build` returns a
            3-tuple with a non-None `env`.
        expect_help: if True, run `parser.format_help()` and capture
            its text instead of / in addition to parsing argv.
        expect_version: if True, expect the parse to raise
            `SystemExit` for a `--version` invocation and capture the
            printed version string.
        expect_crash: if True, `run_case` also catches a bare
            `Exception` (not just `SystemExit`) raised out of
            `parser.parse_args(...)` and records its type/message
            instead of letting it propagate as a test error. This
            exists ONLY to freeze a latent, input-triggerable crash in
            the CURRENT parser (see `corpus_isolated.py`,
            `list_empty_value_crash`) as documented "current behavior"
            per the Phase 1 characterization mandate. Cases that do
            NOT set this flag still fail loudly on any unexpected
            exception, which is what we want for every other case.
    """

    case_id: str
    build: Callable[[Any], Any]
    argv: list = dataclasses.field(default_factory=list)
    env: dict = dataclasses.field(default_factory=dict)
    expect_help: bool = False
    expect_version: bool = False
    expect_crash: bool = False


@dataclasses.dataclass
class CaseResult:
    case_id: str
    namespace: Optional[dict]
    error_message: Optional[str]
    exit_code: Optional[int]
    stdout: str
    stderr: str
    exception_type: Optional[str] = None
    exception_message: Optional[str] = None


def run_case(case: Case, config_module) -> CaseResult:
    """Run one `Case` against `config_module` and capture the outcome.

    Isolation per case:
    - `os.environ` is snapshotted and restored after the case (case.env
      is applied as an overlay, not a wholesale replacement, so
      ambient variables like `PATH` remain available to anything the
      parser touches).
    - stdout/stderr are captured via `contextlib.redirect_*` so
      `parser.error()` (which writes usage + message to stderr and
      calls `sys.exit(2)`) and `--help`/`--version` (which print to
      stdout and call `sys.exit(0)`) are both captured rather than
      polluting the test run's own output.
    """
    saved_environ = dict(os.environ)
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    namespace_dict = None
    error_message = None
    exit_code = None
    exception_type = None
    exception_message = None
    try:
        built = case.build(config_module)
        if isinstance(built, tuple):
            parser, argv_override, env_override = built
            argv = case.argv if argv_override is None else argv_override
            env = case.env if env_override is None else env_override
        else:
            parser = built
            argv = case.argv
            env = case.env
        os.environ.update(env)
        with contextlib.redirect_stdout(
            stdout_buf
        ), contextlib.redirect_stderr(stderr_buf):
            try:
                namespace = parser.parse_args(argv)
                namespace_dict = _sorted_vars(namespace, parser)
            except SystemExit as exc:
                exit_code = exc.code
            except Exception as exc:
                if not case.expect_crash:
                    raise
                exception_type = type(exc).__name__
                exception_message = str(exc)
    finally:
        os.environ.clear()
        os.environ.update(saved_environ)

    stderr_text = stderr_buf.getvalue()
    if exit_code is not None and stderr_text:
        error_message = stderr_text.strip()

    return CaseResult(
        case_id=case.case_id,
        namespace=namespace_dict,
        error_message=error_message,
        exit_code=exit_code,
        stdout=stdout_buf.getvalue(),
        stderr=stderr_text,
        exception_type=exception_type,
        exception_message=exception_message,
    )


def _list_action_dests(parser):
    """Dest names of every `ListAction` reachable from `parser`.

    `ListAction.__call__` (config.py:94-106) stores its result as
    `list(some_set)`, and Python set iteration order is not
    deterministic across process runs (`PYTHONHASHSEED` randomizes
    string hashing by default), even though the VALUES the set holds
    are fully deterministic. Walking `parser._actions` (recursing into
    any `_SubParsersAction` choices) tells us exactly which dest names
    came from a `ListAction`, so `_sorted_vars` can sort only those
    specific fields deterministically rather than guessing from the
    value's shape (which would also catch, and wrongly reorder,
    genuinely order-sensitive fields like an `nargs='*'` positional).
    """
    dests = set()
    seen_parsers = set()

    def walk(p):
        if id(p) in seen_parsers:
            return
        seen_parsers.add(id(p))
        for action in getattr(p, "_actions", []):
            if type(action).__name__ == "ListAction":
                dests.add(action.dest)
            name_parser_map = getattr(action, "_name_parser_map", None)
            if name_parser_map:
                for sub in name_parser_map.values():
                    walk(sub)

    walk(parser)
    return dests


def _sorted_vars(namespace, parser=None) -> dict:
    """`vars(namespace)`, sorted by key, with values made JSON-safe.

    Values from a `ListAction` dest are additionally sorted (see
    `_list_action_dests`) so the golden file is deterministic across
    runs: set iteration order is not guaranteed across
    process/PYTHONHASHSEED boundaries, but the VALUES a set holds are
    still exactly what this asserts on.
    """
    raw = vars(namespace)
    list_action_dests = _list_action_dests(parser) if parser is not None else set()
    out = {}
    for key in sorted(raw):
        value = _to_jsonable(raw[key])
        if key in list_action_dests and isinstance(value, list):
            value = sorted(value, key=repr)
        out[key] = value
    return out


def _to_jsonable(value):
    if isinstance(value, set):
        return sorted(value, key=repr)
    if isinstance(value, list):
        return [_to_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_jsonable(v) for k, v in sorted(value.items())}
    if callable(value) and hasattr(value, "__name__"):
        # `set_defaults(func=<handler>)` on the real control_parser
        # subparsers (auth/config store/install) stores a live function
        # reference in the namespace. What matters for the
        # characterization oracle is WHICH handler got wired up (a
        # dispatch-table fact this parser owns), not the function
        # object's identity, so record its qualified name.
        return "<callable:{}>".format(
            getattr(value, "__qualname__", value.__name__)
        )
    if hasattr(value, "read") and hasattr(value, "name"):
        # `argparse.FileType` (used by the real "config store" `infile`
        # positional) opens the file and stores the handle in the
        # namespace. Record the path, not the open file object, and
        # close it here since nothing else will.
        name = value.name
        try:
            value.close()
        except Exception:
            pass
        return name
    return value


def serialize_result(result: CaseResult) -> dict:
    """`CaseResult` -> JSON-safe dict matching the golden schema."""
    return {
        "case_id": result.case_id,
        "namespace": result.namespace,
        "error_message": result.error_message,
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "exception_type": result.exception_type,
        "exception_message": result.exception_message,
    }

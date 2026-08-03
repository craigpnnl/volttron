"""Characterization corpus: the REAL `auth` / `config store` / `install`
must-keep subparsers, built from the actual production wiring in
`real_subparsers.build_vctl_parser()`.

This is the 100%-must-match surface called out by the Phase 1 contract
and the VO-030 plan (`plan.md`: "Any behavior change to the `auth`,
`agent`, or `config store` control subparsers... behave 100%
identically (HARD constraint)"). "agent" in that phrase refers to the
top-level agent-lifecycle commands (`install`, `tag`, `remove`, `list`,
`status`, `start`, `stop`, etc.) rather than a literal subcommand
named `agent` -- no `add_parser("agent", ...)` call exists anywhere in
`control_parser.py` or its imports. This corpus exercises `install` as
the representative agent-lifecycle case (the most argument-rich of that
group); the remaining agent-lifecycle subcommands are a natural
Phase 1 follow-on if the operator wants fuller coverage, since they
share the same `filterable`/`global_args` parent wiring already
exercised here.

Requires the full VOLTTRON runtime dependency set (imports
`volttron.platform.control.control_auth`/`control_config`/
`install_agents` transitively via `real_subparsers`), so this module is
NOT collected by the isolated/dependency-light test run; see the Phase 1
report for the exact package list and which venv this needs.
"""

from __future__ import annotations

import os
import tempfile

from real_subparsers import build_vctl_parser
from harness import Case


def _build(argv_tail):
    def _b(_config_module_unused=None):
        return build_vctl_parser()

    return _b


INSTALL_CASES = [
    Case(
        "vctl_install_basic",
        _build(None),
        argv=["install", "/tmp/agent.wheel"],
    ),
    Case(
        "vctl_install_full_options",
        _build(None),
        argv=[
            "install",
            "/tmp/agent.wheel",
            "--tag",
            "mytag",
            "--vip-identity",
            "myagent.identity",
            "--priority",
            "5",
            "--start",
            "--enable",
            "--force",
            "--csv",
            "-st",
            "20",
        ],
    ),
    Case(
        # Guido's LOW-MEDIUM finding (Phase 1 review): the 9 real-
        # subparser cases were all happy-path. `install_path` is a
        # required positional (install_agents.py:461); omitting it
        # must produce the exact same `parser.error(...)` message and
        # exit code before AND after Phase 3, since the operator's
        # HARD constraint (100%-identical auth/agent/config-store
        # behavior) covers error surfaces too, not just successful
        # parses.
        "vctl_install_missing_required_positional",
        _build(None),
        argv=["install"],
    ),
]

AUTH_CASES = [
    Case(
        "vctl_auth_add_basic",
        _build(None),
        argv=[
            "auth",
            "add",
            "--domain",
            "d1",
            "--address",
            "1.2.3.4",
            "--identity",
            "agent1",
            "--capabilities",
            "cap1,cap2",
        ],
    ),
    Case(
        "vctl_auth_list",
        _build(None),
        argv=["auth", "list"],
    ),
    Case(
        "vctl_auth_remove",
        _build(None),
        argv=["auth", "remove", "3"],
    ),
    Case(
        "vctl_auth_keypair",
        _build(None),
        argv=["auth", "keypair"],
    ),
    Case(
        # Guido's LOW-MEDIUM finding: unknown subcommand under `auth`
        # must produce the exact same argparse "invalid choice" error
        # (control_auth.py:768-843's `auth_subparsers`), including the
        # full choice list, before AND after Phase 3.
        "vctl_auth_unknown_subcommand",
        _build(None),
        argv=["auth", "bogus-subcommand"],
    ),
]


def _build_config_store_case():
    def _b(_config_module_unused=None):
        # Fixed (non-random) directory: the "config store" positional
        # `infile` argument (control_config.py) is an `argparse.FileType`,
        # so the namespace records the resolved PATH verbatim
        # (`harness._to_jsonable`'s FileType branch). A random
        # `tempfile.mkdtemp()` suffix here would make the captured
        # golden path change on every regeneration run even though
        # nothing about the parser's behavior changed.
        tmp = os.path.join(
            tempfile.gettempdir(), "config_oracle_fixed_vctl_config_store"
        )
        os.makedirs(tmp, exist_ok=True)
        infile = os.path.join(tmp, "infile.json")
        with open(infile, "w") as fh:
            fh.write("{}")
        parser = build_vctl_parser()
        return parser, [
            "config",
            "store",
            "myagent",
            "myname",
            infile,
            "--json",
        ], None

    return _b


CONFIG_STORE_CASES = [
    Case("vctl_config_store", _build_config_store_case()),
    Case(
        "vctl_config_list",
        _build(None),
        argv=["config", "list", "myagent"],
    ),
    Case(
        "vctl_config_delete_all",
        _build(None),
        argv=["config", "delete", "myagent", "--all"],
    ),
    Case(
        # Guido's LOW-MEDIUM finding: an unrecognized flag to
        # `config store` (control_config.py:156-208's
        # `config_store_store`) must produce the exact same
        # "unrecognized arguments" error and exit code before AND
        # after Phase 3.
        "vctl_config_store_bad_argument_errors",
        _build(None),
        argv=[
            "config",
            "store",
            "myagent",
            "myname",
            "--bogus-flag",
        ],
    ),
]

ALL_CASES = INSTALL_CASES + AUTH_CASES + CONFIG_STORE_CASES

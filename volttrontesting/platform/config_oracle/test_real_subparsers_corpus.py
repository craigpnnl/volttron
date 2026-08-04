"""Equivalence runner: real `auth`/`config store`/`install` subparser
corpus vs. frozen 3.10 goldens.

This is the 100%-must-match surface (VO-030 plan.md: "Any behavior
change to the `auth`, `agent`, or `config store` control subparsers...
behave 100% identically (HARD constraint)"). It imports the ACTUAL
production parser-building functions
(`add_auth_parser`/`add_config_store_parser`/`add_install_agent_parser`,
via `real_subparsers.build_vctl_parser()`), so, unlike
`test_isolated_corpus.py`, this module needs the full VOLTTRON runtime
dependency set installed (gevent, psutil, watchdog, etc; see the
Phase 1 report for the exact package list). It is NOT importable with
only `pytest` in the venv, by design: the isolated corpus covers the
dependency-light "core parser" surface, and this file covers the
production wiring on top of it.

Run standalone (skip the heavy root conftest):
    pytest --confcutdir=volttrontesting/platform/config_oracle \\
        volttrontesting/platform/config_oracle/test_real_subparsers_corpus.py
"""

from __future__ import annotations

import json
import os

import pytest

import harness
from corpus_real_subparsers import ALL_CASES

_GOLDENS_DIR = os.path.join(
    os.path.dirname(__file__), "goldens", "real_subparsers"
)


def _golden_path(case_id):
    return os.path.join(_GOLDENS_DIR, "{}.json".format(case_id))


@pytest.mark.parametrize(
    "case", ALL_CASES, ids=[case.case_id for case in ALL_CASES]
)
def test_case_matches_golden(case):
    result = harness.run_case(case, None)
    actual = harness.serialize_result(result)

    golden_path = _golden_path(case.case_id)
    assert os.path.exists(golden_path), (
        "Missing golden fixture {}. Run regenerate_goldens.py to "
        "create it.".format(golden_path)
    )
    with open(golden_path) as fh:
        expected = json.load(fh)

    assert actual["namespace"] == expected["namespace"], case.case_id
    assert actual["exit_code"] == expected["exit_code"], case.case_id
    assert actual["error_message"] == expected["error_message"], case.case_id


def test_corpus_covers_all_three_must_keep_subparsers():
    # Non-vacuous sanity check: the corpus actually exercises install
    # (agent-lifecycle representative), auth, and config store, not
    # just one of the three.
    commands = set()
    for case in ALL_CASES:
        for token in ("install", "auth", "config"):
            if token in case.argv:
                commands.add(token)
                break
    assert commands == {"install", "auth", "config"}

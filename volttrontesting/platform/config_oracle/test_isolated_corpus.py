"""Equivalence runner: isolated corpus vs. frozen 3.10 goldens.

Pure pytest, no `PlatformWrapper.startup_platform`. Imports
`volttron/platform/config.py` directly via `harness.load_config_module()`
(see that function's docstring for the isolation technique) and needs
nothing beyond `pytest` in the venv (verified against `.venv-min`, which
has ONLY pytest installed; see the Phase 1 report).

This is the SAME runner Phase 5 will point at 3.11/3.12/3.13
interpreters against these SAME goldens (frozen on 3.10) to prove
equivalence; nothing here is 3.10-specific beyond the fixture data
itself.

Run standalone (skip the heavy root conftest):
    pytest --confcutdir=volttrontesting/platform/config_oracle \\
        volttrontesting/platform/config_oracle/test_isolated_corpus.py
"""

from __future__ import annotations

import json
import os

import pytest

import harness
from corpus_isolated import ALL_CASES

_GOLDENS_DIR = os.path.join(os.path.dirname(__file__), "goldens", "isolated")


def _golden_path(case_id):
    return os.path.join(_GOLDENS_DIR, "{}.json".format(case_id))


@pytest.fixture(scope="module")
def config_module():
    return harness.load_config_module()


@pytest.mark.parametrize(
    "case", ALL_CASES, ids=[case.case_id for case in ALL_CASES]
)
def test_case_matches_golden(case, config_module):
    result = harness.run_case(case, config_module)
    actual = harness.serialize_result(result)

    golden_path = _golden_path(case.case_id)
    assert os.path.exists(golden_path), (
        "Missing golden fixture {}. Run "
        "regenerate_goldens.py to create it (only do this after "
        "confirming the captured behavior is what you intend to "
        "freeze).".format(golden_path)
    )
    with open(golden_path) as fh:
        expected = json.load(fh)

    # Assert on the actual field values recorded in the golden, per
    # data-invariants Rule 1, not just "the golden file exists" or
    # "parsing didn't crash".
    assert actual["namespace"] == expected["namespace"], case.case_id
    assert actual["exit_code"] == expected["exit_code"], case.case_id
    assert actual["error_message"] == expected["error_message"], case.case_id
    assert actual["exception_type"] == expected["exception_type"], case.case_id
    assert (
        actual["exception_message"] == expected["exception_message"]
    ), case.case_id
    if case.expect_help or case.expect_version:
        assert actual["stdout"] == expected["stdout"], case.case_id


def test_corpus_is_nonempty():
    # Guards against an accidental empty parametrize silently "passing"
    # zero cases (a vacuous-pass failure mode called out by the tdd
    # rule's non-vacuous bar).
    assert len(ALL_CASES) >= 30

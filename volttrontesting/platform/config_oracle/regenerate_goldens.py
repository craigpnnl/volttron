#!/usr/bin/env python3
"""Regenerate the Phase 1 characterization-oracle golden fixtures.

Re-runs the FULL corpus (isolated + real-subparser) against the
CURRENT `volttron/platform/config.py` and overwrites the golden JSON
files under `goldens/`. Use this:

- The first time the corpus is captured (Phase 1).
- After a deliberate, reviewed change to a case in `corpus_isolated.py`
  or `corpus_real_subparsers.py` (new case, or an intentional edit to
  an existing case's inputs).

Do NOT run this after changing `config.py` itself in a later phase
(Phase 3): the goldens are the ORACLE that the rewritten parser is
proven against; regenerating them after touching `config.py` would
silently launder a behavior change into the "expected" baseline
instead of catching it. Phase 3/5 compare the rewritten parser's
output AGAINST these frozen goldens; they do not regenerate them.

Usage:
    # isolated corpus only (needs nothing but this repo + stdlib):
    .venv-min/bin/python volttrontesting/platform/config_oracle/regenerate_goldens.py --isolated-only

    # full corpus, including the real auth/config-store/install
    # subparsers (needs the full VOLTTRON runtime deps installed):
    .venv-oracle/bin/python volttrontesting/platform/config_oracle/regenerate_goldens.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
# Repo root, four levels up: .../<repo>/volttrontesting/platform/config_oracle
# -> .../<repo>. Needed only by the real-subparsers path below (`import
# volttron.platform...`), which is a real installed-looking package
# rooted at the repo top, not a relative import.
_REPO_ROOT = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))
sys.path.insert(0, _HERE)
sys.path.insert(0, _REPO_ROOT)

import harness  # noqa: E402
from corpus_isolated import ALL_CASES as ISOLATED_CASES  # noqa: E402

_ISOLATED_GOLDENS_DIR = os.path.join(_HERE, "goldens", "isolated")
_REAL_SUBPARSER_GOLDENS_DIR = os.path.join(
    _HERE, "goldens", "real_subparsers"
)


def _write_golden(directory, case_id, payload):
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "{}.json".format(case_id))
    with open(path, "w") as fh:
        json.dump(payload, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return path


def regenerate_isolated():
    config_module = harness.load_config_module()
    written = []
    for case in ISOLATED_CASES:
        result = harness.run_case(case, config_module)
        payload = harness.serialize_result(result)
        path = _write_golden(_ISOLATED_GOLDENS_DIR, case.case_id, payload)
        written.append(path)
    return written


def regenerate_real_subparsers():
    # Imported lazily: this branch needs the full VOLTTRON runtime
    # dependency set (gevent/psutil/watchdog/etc via
    # `real_subparsers.py` -> `volttron.platform.control.*`), which the
    # `--isolated-only` path must not require.
    from corpus_real_subparsers import ALL_CASES as REAL_CASES

    written = []
    for case in REAL_CASES:
        result = harness.run_case(case, None)
        payload = harness.serialize_result(result)
        path = _write_golden(
            _REAL_SUBPARSER_GOLDENS_DIR, case.case_id, payload
        )
        written.append(path)
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--isolated-only",
        action="store_true",
        help="only regenerate the dependency-light isolated corpus "
        "goldens; skip the real auth/config-store/install subparser "
        "goldens (those need the full VOLTTRON runtime deps).",
    )
    args = parser.parse_args()

    written = regenerate_isolated()
    print("Wrote {} isolated goldens under {}".format(
        len(written), _ISOLATED_GOLDENS_DIR
    ))

    if not args.isolated_only:
        written = regenerate_real_subparsers()
        print("Wrote {} real-subparser goldens under {}".format(
            len(written), _REAL_SUBPARSER_GOLDENS_DIR
        ))


if __name__ == "__main__":
    main()

Golden fixtures for the VO-030 config.py characterization oracle.

Layout:

- `isolated/*.json` - one file per case in `corpus_isolated.py`, run
  against `harness.load_config_module()` (no `volttron.platform`
  package tree involved). Dependency-light: needs only pytest.
- `real_subparsers/*.json` - one file per case in
  `corpus_real_subparsers.py`, run against the real `vctl`
  `auth`/`config store`/`install` subparser tree
  (`real_subparsers.build_vctl_parser()`). Needs the full VOLTTRON
  runtime dependency set (gevent, psutil, watchdog, pyzmq, etc).

Each golden JSON file matches `harness.serialize_result()`'s schema:

```json
{
  "case_id": "...",
  "namespace": { ... } | null,
  "error_message": "..." | null,
  "exit_code": 0 | null,
  "stdout": "...",
  "stderr": "...",
  "exception_type": "..." | null,
  "exception_message": "..." | null
}
```

Frozen against Python 3.10.19. These are the current-behavior baseline
Phase 3/5 must reproduce bit-for-bit (isolated corpus values) before
`config.py` is touched, and must reproduce again on 3.11/3.12/3.13
(Phase 5) against these SAME files.

Regenerate with:

```
.venv-oracle/bin/python regenerate_goldens.py            # both corpora
.venv-min/bin/python regenerate_goldens.py --isolated-only
```

Do not hand-edit a golden file. If a golden needs to change, that means
either the corpus case changed (regenerate) or `config.py`'s behavior
changed (which is out of scope for Phase 1: this whole mechanism exists
to catch that).

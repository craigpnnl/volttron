"""Thin platform-boot E2E smoke (RETAINED layer, minimal per the Phase 1
contract): exactly ONE boot-level test.

This is the only test in the corpus that goes through
`volttron.platform.main.main()` itself, proving the full option-parsing
path (`config.ArgumentParser` wired up with every real `main.py` option,
plus the config-file auto-load and env expansion of `VOLTTRON_HOME`)
produces the correct `opts` namespace all the way to the point where
`start_volttron_process(opts)` would normally take over. Everything past
that call is monkeypatched out: this is a smoke test of argument parsing
under `main()`'s exact wiring, not a real platform boot (no VIP router,
no AIP, no message bus process spawned).

Needs the full VOLTTRON runtime dependency set (imports
`volttron.platform.main`, which pulls in gevent/psutil/watchdog/etc via
its own module-level imports), same as `test_real_subparsers_corpus.py`.
Run standalone (skip the heavy root conftest):
    pytest --confcutdir=volttrontesting/platform/config_oracle \\
        volttrontesting/platform/config_oracle/test_boot_smoke.py
"""

from __future__ import annotations

import os
import tempfile


def test_main_parses_options_and_reaches_start_volttron_process(monkeypatch):
    from volttron.platform import main as m

    volttron_home = tempfile.mkdtemp(prefix="config_oracle_boot_smoke_")
    monkeypatch.setenv("VOLTTRON_HOME", volttron_home)
    monkeypatch.setenv("SKIP_VOLTTRON_CONFIG", "1")

    captured = {}

    def fake_start_volttron_process(opts):
        captured["opts"] = opts

    monkeypatch.setattr(
        m, "start_volttron_process", fake_start_volttron_process
    )

    m.main(
        [
            "volttron",
            "--vip-address",
            "tcp://127.0.0.1:22916",
            "--autostart",
            "--message-bus",
            "zmq",
        ]
    )

    assert "opts" in captured, (
        "start_volttron_process was never called: main() must have exited "
        "or raised before reaching it."
    )
    opts = captured["opts"]
    assert opts.vip_address == ["tcp://127.0.0.1:22916"]
    assert opts.autostart is True
    assert opts.message_bus == "zmq"
    # VOLTTRON_HOME is normalized and re-exported by main() itself.
    assert os.environ["VOLTTRON_HOME"] == os.path.normpath(volttron_home)

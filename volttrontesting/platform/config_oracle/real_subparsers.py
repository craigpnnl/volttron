"""Build the REAL `auth` / `config store` / `install` subparser trees.

This module imports the actual production functions that build these
three must-keep subparsers (`add_auth_parser`, `add_config_store_parser`,
`add_install_agent_parser`) and assembles them onto a parser the same
way `volttron.platform.control.control_parser.main()` does, MINUS the
side-effecting boot steps (`AIPplatform(opts).setup()`, the
`ControlConnection` liveness check, `opts.func(opts)`, log
configuration, and the root-user guard). We only need `parser.parse_args()`
to exercise the real argument-parsing surface; the surrounding
orchestration in `main()` is out of scope for a config-parsing
characterization oracle (it belongs to a platform-boot smoke, which is
covered separately and minimally per the Phase 1 contract).

Because this pulls in `volttron.platform.control.control_parser` (which
does `from volttron.utils import monkey_patch; monkey_patch()` at
import time, plus gevent/psutil/watchdog/etc.), this module can only be
imported in a venv with the full VOLTTRON runtime dependency set
installed (see the Phase 1 report for exactly which packages that is).
It is NOT part of the dependency-light isolated corpus
(`corpus_isolated.py`), which is why it lives in its own module: a test
file that never imports `real_subparsers` never needs the heavy venv.
"""

from __future__ import annotations

import argparse

from volttron.platform import config
from volttron.platform.control.control_auth import add_auth_parser
from volttron.platform.control.control_config import add_config_store_parser
from volttron.platform.control.install_agents import add_install_agent_parser


def build_vctl_parser():
    """Construct the real vctl parser tree (auth/config/install/...).

    Mirrors `control_parser.main()`'s parser assembly (control_parser.py,
    the `global_args`/`filterable`/`parser`/`add_parser` block starting
    around line 488) closely enough to exercise the identical
    `add_argument` calls for the three must-keep subcommands, without
    calling any of `main()`'s side-effecting boot code.
    """
    global_args = config.ArgumentParser(
        description="global options", add_help=False
    )
    global_args.add_argument(
        "-c",
        "--config",
        metavar="FILE",
        action="parse_config",
        ignore_unknown=True,
        sections=[None, "global", "volttron-ctl"],
        help="read configuration from FILE",
    )
    global_args.add_argument(
        "--debug",
        action="store_true",
        help="show tracebacks for errors rather than a brief message",
    )
    global_args.add_argument(
        "-t",
        "--timeout",
        type=float,
        metavar="SECS",
        help="timeout in seconds for remote calls (default: %(default)g)",
    )
    global_args.add_argument(
        "--msgdebug", help="route all messages to an agent while debugging"
    )
    global_args.add_argument(
        "--vip-address",
        metavar="ZMQADDR",
        help="ZeroMQ URL to bind for VIP connections",
    )
    global_args.set_defaults(vip_address="ipc://@case-vip-address", timeout=60)

    filterable = config.ArgumentParser(add_help=False)
    filterable.add_argument(
        "--name", dest="by_name", action="store_true",
        help="filter/search by agent name",
    )
    filterable.add_argument(
        "--tag", dest="by_tag", action="store_true",
        help="filter/search by tag name",
    )
    filterable.add_argument(
        "--all-tagged", dest="by_all_tagged", action="store_true",
        help="filter/search by all tagged agents",
    )
    filterable.add_argument(
        "--uuid", dest="by_uuid", action="store_true",
        help="filter/search by UUID (default)",
    )
    filterable.set_defaults(
        by_name=False, by_tag=False, by_all_tagged=False, by_uuid=False
    )

    parser = config.ArgumentParser(
        prog="vctl",
        add_help=False,
        description="Manage and control VOLTTRON agents.",
        usage="%(prog)s command [OPTIONS] ...",
        argument_default=argparse.SUPPRESS,
        parents=[global_args],
    )
    parser.add_argument(
        "-l", "--log", metavar="FILE", default=None,
        help="send log output to FILE instead of stderr",
    )
    parser.add_argument(
        "-L", "--log-config", metavar="FILE",
        help="read logging configuration from FILE",
    )
    parser.add_argument(
        "-q", "--quiet", action="add_const", const=10, dest="verboseness",
        help="decrease logger verboseness; may be used multiple times",
    )
    parser.add_argument(
        "-v", "--verbose", action="add_const", const=-10, dest="verboseness",
        help="increase logger verboseness; may be used multiple times",
    )
    parser.add_argument(
        "--verboseness", type=int, metavar="LEVEL", default=30,
        help="set logger verboseness",
    )
    parser.add_argument("--show-config", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true", default=False, help="format output to json")
    parser.add_help_argument()
    parser.set_defaults(log_config=None, volttron_home="/case/volttron_home")

    top_level_subparsers = parser.add_subparsers(
        title="commands", metavar="", dest="command"
    )

    def add_parser(*args, **kwargs):
        parents = kwargs.get("parents", [])
        parents.append(global_args)
        kwargs["parents"] = parents
        subparser = kwargs.pop("subparser", top_level_subparsers)
        return subparser.add_parser(*args, **kwargs)

    add_install_agent_parser(add_parser, has_restricted=False)
    add_auth_parser(add_parser, filterable)
    add_config_store_parser(add_parser)

    return parser

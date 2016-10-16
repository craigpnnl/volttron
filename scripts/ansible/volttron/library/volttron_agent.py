#!/usr/bin/python

import json
import os
import requests
from collections import namedtuple

VolttronContext = namedtuple('VolttronContext', ['ctrl', 'pkg', 'volttron'])


def is_agent_present(context, params):
    from volttron.platform import get_address
    from volttron.platform.keystore import KeyStore
    from volttron.platform.vip.connection import Connection

    ks_file = os.path.join()
    conn = Connection(address=get_address(), peer='control',
                      identity='ansible')
    pass


def check_install_agent(params):
    is_error, has_changed, context = build_context(params)

    if is_error:
        return is_error, has_changed, context

    from tempfile import NamedTemporaryFile
    config_file = NamedTemporaryFile()

    with open(config_file.name, 'w+b') as fout:
        json.dump(params.get('config'), fout)

    return False, False, dict(weare='golden')


def validate_params(params):
    """
    Validates the params of the module that are passed.  The following must
    be valid

    - The config object must be a json serializable dictionary.
    - The volttron_home parameter must exist.
    - The volttron_root must exist.
    - The volttron_root must contain a volttron/platform subdirectory.

    :param params:
    :return:
    """
    problems = []
    try:
        cfg_json = json.dumps(params.get('config'))
    except:
        problems.append("Invalid config (must be parsable json)")

    if not os.path.exists(params.get('volttron_home')):
        problems.append("volttron_home must exist!")

    vroot = os.path.expanduser(params.get('volttron_root'))

    if not os.path.exists(vroot):
        problems.append("volttron_root must exist (%s)!" % vroot)
    else:
        platform_path = os.path.join(vroot, 'volttron', 'platform')
        if not os.path.exists(platform_path):
            problems.append(
                "volttron_root doesn't contain correct structure {}"
                .format(platform_path))

    return bool(problems), problems


def build_context(params):
    """
    Builds a `pyclass:VolttronContext` object from the passed module parameters.

    The function validates the passed parameters.  The os.environ is modified
    with the addition of VOLTTRON_HOME that is passed as one of the parameters.

    :param params:
    :return:
    """
    vhome = os.path.expanduser(params.get('volttron_home'))
    vroot = os.path.expanduser(params.get('volttron_root'))
    bindir = os.path.join(vroot, 'env', 'bin')
    ctrl = os.path.join(bindir, 'volttron-ctl')
    pkg = os.path.join(bindir, 'volttron-pkg')
    volttron = os.path.join(bindir, 'volttron')

    context = VolttronContext(ctrl, pkg, volttron)

    is_error = False

    # All of the arguments must exist for the context to be valid.
    for x in context.__dict__.values():
        if not os.path.exists(x):
            is_error = False

    is_changed = False

    # Only modify the path and environment if we are valid.
    if not is_error:
        has_path = vroot in os.environ['PATH'].split(':')
        if not has_path:
            os.environ['PATH'] = vroot + ':'+os.environ['PATH']
            is_changed = True

        orig_vhome = os.environ.get('VOLTTRON_HOME', None)

        if orig_vhome is None:
            os.environ['VOLTTRON_HOME'] = params.get('volttron_home')
            is_changed = True
        else:
            if orig_vhome != params.get('volttron_home'):
                os.environ['VOLTTRON_HOME'] = params.get('volttron_home')
                is_changed = True

    return is_error, is_changed, context


def main():
    fields = {
        "volttron_home": {"required": False, "default": "~/.volttron",
                          "type": "str"},
        "volttron_root": {"required": True, "type": "str"},
        "identity": {"required": True, "type": "str"},
        "source": {"required": True, "type": "str"},
        "tag": {"required": False, "default": ""},
        "config": {"required": True, "type": "dict"},
        "upgrade": {"required": False, "default": False, "type": "bool"}
        # "volttron_agent"
        # "github_auth_key": {"required": True, "type": "str"},
        # "name": {"required": True, "type": "str"},
        # "description": {"required": False, "type": "str"},
        # "private": {"default": False, "type": "bool"},
        # "has_issues": {"default": True, "type": "bool"},
        # "has_wiki": {"default": True, "type": "bool"},
        # "has_downloads": {"default": True, "type": "bool"},
        # "state": {
        #     "default": "present",
        #     "choices": ['present', 'absent'],
        #     "type": 'str'
        # },
    }

    # choice_map = {
    #     "present": github_repo_present,
    #     "absent": github_repo_absent,
    #     'echo': github_echo
    # }

    module = AnsibleModule(argument_spec=fields)

    is_error, problems = validate_params(module.params)

    if is_error:
        module.fail_json(msg="Error Invalid Parameters", meta=problems)

    is_error, has_changed, results = check_install_agent(module.params)

    if not is_error:
        module.exit_json(changed=has_changed, meta=results)
    else:
        module.fail_json(msg="Error checking/installing agent", meta=results)

from ansible.module_utils.basic import *

if __name__ == '__main__':
    main()
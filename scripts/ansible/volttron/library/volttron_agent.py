#!/usr/bin/python

import json
import os
import requests
from collections import namedtuple

VolttronContext = namedtuple('VolttronContext', ['ctrl', 'pkg', 'volttron'])


def is_agent_present(context, params):
    pass


def build_context(params):
    """
    Builds a `pyclass:VolttronContext` object from the passed module parameters.

    The function validates the passed parameters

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

    is_valid = True

    # All of the arguments must exist for the context to be valid.
    for x in context.__dict__.values():
        if not os.path.exists(x):
            is_valid = False

    return is_valid, context


def main():
    fields = {
        "volttron_home": {"required": False, "type": "str"},
        "volttron_root": {"required": True, "type": "str"},
        "identity": {"required": True, "type": "str"},
        "source": {"required": True, "type": "str"},
        "tag": {"required": False},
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

    is_valid, context = build_context(module.params)

    if not is_valid:
        module.fail_json(msg="Error invalid context", meta=context.__dict__)

    module.exit_json(changed=False, meta=context.__dict__)
    #is_error, has_changed, result = is_agent_present(context, module.params)

    # is_error, has_changed, result = choice_map['echo'](module.params)

    # is_error, has_changed, result = choice_map.get(
    #     module.params['state'])(module.params)

    # if not is_error:
    #     module.exit_json(changed=has_changed, meta=result)
    # else:
    #     module.fail_json(msg="Error deleting repo", meta=result)

from ansible.module_utils.basic import *

if __name__ == '__main__':
    main()
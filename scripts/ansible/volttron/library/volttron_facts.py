#!/usr/bin/env python

import os, json

INSTANCE_FILE = "~/.volttron_instances"
def retrieve_instance_file():
    instance_file = os.path.expanduser(
        os.path.expandvars(INSTANCE_FILE)
    )

    if not os.path.exists(instance_file):
        return False, {}

    try:
        with open(instance_file) as fi:
            data = json.load(fi)
    except Exception as ex:
        return True, ex.message
    else:
        return False, data


def main():

    module = AnsibleModule(argument_spec={}, supports_check_mode = True)

    is_error, problem_or_data = retrieve_instance_file()

    if is_error:
        module.fail_json(msg=str(problem_or_data))

    module.exit_json(changed=False, anible_facts=problem_or_data)

from ansible.module_utils.basic import *

if __name__ == '__main__':
    main()
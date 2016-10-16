#!/usr/bin/env python

import json
import os
import sys
import requests
import gevent

from collections import namedtuple

VolttronContext = namedtuple('VolttronContext',
                             ['ctrl', 'pkg', 'volttron', 'wheelhouse',
                              'keystores', 'source', 'tag', 'config',
                              'identity', 'upgrade', 'connection',
                              'started', 'enabled'])


def is_agent_present(context):

    conn = context.connection
    assert conn

    agent_list = conn.call('list_agents')
    is_installed = False
    uuid = None
    for agent_uuid in agent_list:
        if context.identity == conn.call('agent_vip_identity',
                                         agent_uuid['uuid']):
            uuid = agent_uuid['uuid']
            is_installed = True
            break

    return is_installed, uuid


def check_install_agent(params):
    is_error, has_changed, context = build_context(params)

    assert context.connection
    if is_error:
        context.connection.kill()
        return is_error, has_changed, context

    is_present, original_uuid = is_agent_present(context)

    # Only exit if the agent is installed and we don't want to upgrade.
    if is_present and not context.upgrade:
        context.connection.kill()
        return False, False, {'result': 'Agent already present!'}

    from volttron.platform.packaging import create_package, add_files_to_package
    pkg = create_package(context.source, context.wheelhouse, context.identity)

    if context.config:
        from tempfile import NamedTemporaryFile
        config_file = NamedTemporaryFile()

        with open(config_file.name, 'w+b') as fout:
            json.dump(params.get('config'), fout)

        is_error = not os.path.exists(pkg)
        add_files_to_package(pkg, {'config_file': config_file.name})


    results = {}
    has_changed = False
    if not is_error:
        conn = context.connection
        if is_present:
            agent_uuid = conn.call('upgrade_agent', original_uuid, pkg,
                                   context.tag)
        else:
            agent_uuid = conn.call('install_agent_local', filename=pkg,
                                   vip_identity=context.identity)
        results['agent_uuid'] = agent_uuid
        results['package'] = pkg

        if context.started:
            conn.call('start_agent', agent_uuid)
            gevent.sleep(1)
            status = conn.call('agent_status', agent_uuid)
            results['status'] = status
            if status[1] is not None:
                is_error = True

        if context.enabled:
            # Ultimately aip wants a string to write to the file so we
            # pass a string through the rpc call.
            conn.call('enable_agent', agent_uuid, str(context.enabled))
            results['enabled'] = context.enabled

        has_changed = True

    return is_error, has_changed, dict(context=results)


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

    source = _get_abs_source(vroot, params.get('source'))

    if not os.path.exists(source):
        problems.append('Invalid source directory {}'
                        .format(source))

    if not os.path.exists(os.path.join(source, 'setup.py')):
        problems.append('setup.py file required in {}'
                        .format(source))

    enabled = params.get('enabled')
    if enabled != -1:
        if enabled > 100 or enabled < 0:
            problems.append('Invalid enabled priority')

    return bool(problems), problems


def _get_abs_source(volttron_root, source):
    if not os.path.isabs(source):
        source = os.path.join(volttron_root, source)
    return source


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
    wheelhouse = os.path.join(vhome, 'packaged')
    keystores = os.path.join(vhome, 'keystores')
    source = _get_abs_source(vroot, params.get('source'))

    context = VolttronContext(ctrl, pkg, volttron, wheelhouse=wheelhouse,
                              keystores=keystores, source=source,
                              identity=params.get('identity'),
                              config=params.get('config'),
                              tag=params.get('tag'),
                              upgrade=params.get('upgrade'),
                              started=params.get('started'),
                              enabled=params.get('enabled'),
                              connection=None)

    is_error = False

    for x in context.__dict__:
        if x in ('ctrl', 'pkg', 'volttron', 'keystores', 'source'):
            if not os.path.exists(context.__dict__.get(x)):
                is_error = True
                break

    is_changed = False

    # Only modify the path and environment if we are valid.
    if not is_error:
        has_path = vroot in sys.path
        if not has_path:
            sys.path.insert(1, vroot)
            is_changed = True

        orig_vhome = os.environ.get('VOLTTRON_HOME', None)

        if orig_vhome is None:
            os.environ['VOLTTRON_HOME'] = params.get('volttron_home')
            is_changed = True
        else:
            if orig_vhome != params.get('volttron_home'):
                os.environ['VOLTTRON_HOME'] = params.get('volttron_home')
                is_changed = True

        from volttron.platform import get_address, get_home
        from volttron.platform.keystore import KeyStore
        from volttron.platform.vip.agent import Agent
        from volttron.platform.vip.agent.utils import build_connection
        from volttron.platform.auth import AuthFile, AuthEntry
        import gevent

        assert os.environ['VOLTTRON_HOME']

        store_path = os.path.join(get_home(), 'keystores', 'ansible')
        if not os.path.exists(store_path):
            os.makedirs(store_path)

        store_path = os.path.join(store_path, 'keystore.json')

        pks = KeyStore()
        assert pks.public

        ks = KeyStore(store_path)
        entry = AuthEntry(credentials=ks.public, user_id='ansible',
                          comments="Added for use with ansible.")
        authfile = AuthFile()
        authfile.add(entry)

        conn = build_connection(identity='ansible', address=get_address(),
                                peer='control', publickey=ks.public,
                                secretkey=ks.secret,
                                serverkey=pks.public)
        context = context._replace(connection=conn)

    return is_error, is_changed, context


def main():
    fields = {
        "volttron_home": {"required": False, "default": "~/.volttron",
                          "type": "str"},
        "volttron_root": {"required": True, "type": "str"},
        "identity": {"required": True, "type": "str"},
        "source": {"required": True, "type": "str"},
        "tag": {"required": False, "default": ""},
        "config": {"required": False, "default": {}, "type": "dict"},
        "upgrade": {"required": False, "default": False, "type": "bool"},
        "started": {"required": False, "default": False, "type": "bool"},
        "enabled": {"required": False, "default": -1, "type": "int"}
    }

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
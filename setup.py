# -*- coding: utf-8 -*-
from setuptools import setup

packages = \
['volttron',
 'volttron.lint',
 'volttron.platform',
 'volttron.platform.agent',
 'volttron.platform.agent.base_market_agent',
 'volttron.platform.agent.base_market_agent.tests',
 'volttron.platform.dbutils',
 'volttron.platform.lib',
 'volttron.platform.lib.inotify',
 'volttron.platform.messaging',
 'volttron.platform.vip',
 'volttron.platform.vip.agent',
 'volttron.platform.vip.agent.subsystems',
 'volttron.utils']

package_data = \
{'': ['*']}

install_requires = \
['cffi==1.13.2',
 'cryptography<2.2.2',
 'enum34==1.1.6',
 'funcsigs==1.0.2',
 'gevent==1.1.2',
 'greenlet==0.4.10',
 'grequests==0.3.0',
 'monotonic==1.2',
 'ply==3.9',
 'psutil==4.3.1',
 'python-dateutil==2.5.3',
 'pytz==2016.6.1',
 'pyyaml==3.12',
 'pyzmq==15.4.0',
 'requests[security]==2.11.1',
 'simplejson==3.8.2',
 'six==1.10.0',
 'tzlocal==1.2.2',
 'wheel==0.30',
 'ws4py==0.3.5',
 'zope.interface==4.3.2']

setup_kwargs = {
    'name': 'volttron',
    'version': '6.5',
    'description': 'VOLTTRON is an open source platform for distributed sensing and control. The\nplatform provides services for collecting and storing data from buildings and\ndevices and provides an environment for developing applications which interact\nwith that data.',
    'long_description': None,
    'author': 'Craig Allwardt',
    'author_email': 'craig.allwardt@pnnl.gov',
    'maintainer': None,
    'maintainer_email': None,
    'url': 'https://github.com/VOLTTRON/volttron',
    'packages': packages,
    'package_data': package_data,
    'install_requires': install_requires,
    'python_requires': '>2.7',
}


setup(**setup_kwargs)

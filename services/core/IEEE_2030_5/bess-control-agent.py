# -*- coding: utf-8 -*- {{{
# vim: set fenc=utf-8 ft=python sw=4 ts=4 sts=4 et:
#
# Copyright 2020, Battelle Memorial Institute.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# This material was prepared as an account of work sponsored by an agency of
# the United States Government. Neither the United States Government nor the
# United States Department of Energy, nor Battelle, nor any of their
# employees, nor any jurisdiction or organization that has cooperated in the
# development of these materials, makes any warranty, express or
# implied, or assumes any legal liability or responsibility for the accuracy,
# completeness, or usefulness or any information, apparatus, product,
# software, or process disclosed, or represents that its use would not infringe
# privately owned rights. Reference herein to any specific commercial product,
# process, or service by trade name, trademark, manufacturer, or otherwise
# does not necessarily constitute or imply its endorsement, recommendation, or
# favoring by the United States Government or any agency thereof, or
# Battelle Memorial Institute. The views and opinions of authors expressed
# herein do not necessarily state or reflect those of the
# United States Government or any agency thereof.
#
# PACIFIC NORTHWEST NATIONAL LABORATORY operated by
# BATTELLE for the UNITED STATES DEPARTMENT OF ENERGY
# under Contract DE-AC05-76RL01830
# }}}


import logging
import sys

from gevent import sleep

from volttron.platform.agent import utils
from volttron.platform.messaging import headers as headers_mod
from volttron.platform.messaging import topics
from volttron.platform.messaging.health import STATUS_GOOD
from volttron.platform.vip.agent import RPC, Agent, Core, Unreachable, compat

utils.setup_logging()
_log = logging.getLogger(__name__)
__version__ = 1.0
CH = "charge"
DIS = "dis"
OFF = "off"
T = 600
ATTEMPTS = 100


class BessControl(Agent):
    """Listens to everything and publishes a heartbeat according to the
    heartbeat period specified in the settings module.
    """

    def __init__(self, config_path, **kwargs):
        super().__init__(**kwargs)
        self.config = utils.load_config(config_path)
        self.tests = self.config.get("tests", ["test1", "test2", "test3"])
        self.base_rpc_path = topics.RPC_DEVICE_PATH(campus="",
                                                    building="",
                                                    unit="",
                                                    path="PNNL/SEB/BESS",
                                                    point=None)
        self.mode_topic = self.base_rpc_path(point="BESS_SETOP_REQ")
        self.ramp_topic = self.base_rpc_path(point="INV_RAMP_RATE")
        self.power_req_topic = self.base_rpc_path(point="INV_REAL_PWR_REQ")
        self.power_data_topic = self.base_rpc_path(point="INV_REAL_PWR")
        self.soc_topic = self.base_rpc_path(point="BAT_SOC")
        self.max_charge = self.config.get("max_charge_rate", 100000)
        self.max_discharge = self.config.get("max_charge_rate", self.max_charge)
        self.init_soc = self.config.get("initial_soc", 50.0)
        self.threshold = self.config.get("threshold", 0.2)
        self.mode = OFF

    @Core.receiver('onstart')
    def launch(self, sender, **kwargs):
        _log.debug("LAUNCH BESS CONTROLLER")

    def find_target(self, target):
        if self.mode == CH:
            while target - self.soc() > self.threshold:
                _log.debug("TARGET: %s", target)
                sleep(30)
        else:
            while self.soc() - target > self.threshold:
                _log.debug("TARGET: %s", target)
                sleep(30)
        return

    @RPC.export
    def charge(self, value):
        for x in range(ATTEMPTS):
            try:
                self.mode = CH
                _log.debug("CHARGE: %s", value)
                result = self.vip.rpc.call('platform.actuator', 'set_point', "bess", self.mode_topic, 3).get(timeout=4)
                result = self.vip.rpc.call('platform.actuator', 'set_point', "bess", self.power_req_topic, -value).get(timeout=4)
                break
            except:
                _log.debug("SET charge failed -- retry %s", x)
                sleep(2)
                continue

    @RPC.export
    def discharge(self, value):
        for x in range(ATTEMPTS):
            try:
                self.mode = DIS
                _log.debug("DISCHARGE: %s", value)
                result = self.vip.rpc.call('platform.actuator', 'set_point', "bess", self.mode_topic, 3).get(timeout=4)
                result = self.vip.rpc.call('platform.actuator', 'set_point', "bess", self.power_req_topic, value).get(timeout=4)
                break
            except:
                _log.debug("SET discharge failed -- retry %s", x)
                sleep(2)
                continue

    @RPC.export
    def ramp(self, value):
        for x in range(ATTEMPTS):
            try:
                _log.debug("RAMP: %s", value)
                result = self.vip.rpc.call('platform.actuator', 'set_point', "bess", self.ramp_topic, value).get(timeout=4)
                break
            except:
                _log.debug("SET ramp failed -- retry %s", x)
                sleep(2)
                continue

    @RPC.export
    def off(self):
        for x in range(ATTEMPTS):
            try:
                self.mode = OFF
                _log.debug("OFF")
                result = self.vip.rpc.call('platform.actuator', 'set_point', "bess", self.mode_topic, 0).get(timeout=4)
                result = self.vip.rpc.call('platform.actuator', 'set_point', "bess", self.power_req_topic, 0).get(timeout=4)
                break
            except:
                _log.debug("SET OFF failed -- retry %s", x)
                sleep(2)
                continue

    @RPC.export
    def soc(self):
        for x in range(ATTEMPTS):
            try:
                soc = self.vip.rpc.call('platform.actuator', 'get_point', self.soc_topic).get(timeout=4)
                break
            except:
                _log.debug("GET SOC failed -- retry %s", x)
                sleep(5)
                continue
        _log.debug("SOC: %s", soc)
        return soc

    @RPC.export
    def power(self):
        for x in range(ATTEMPTS):
            try:
                power = self.vip.rpc.call('platform.actuator', 'get_point', self.power_data_topic).get(timeout=4)
                break
            except:
                _log.debug("GET Power failed -- retry %s", x)
                sleep(5)
                continue
        _log.debug("POWER: %s", power)
        return power


def main(argv=sys.argv):
    '''Main method called by the eggsecutable.'''
    try:
        utils.vip_main(BessControl, version=__version__)
    except Exception as e:
        _log.exception('unhandled exception')


if __name__ == '__main__':
    # Entry point for script
    sys.exit(main())

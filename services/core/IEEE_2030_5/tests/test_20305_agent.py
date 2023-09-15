from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Dict, List

import gevent
import pytest
import yaml

from volttron.platform import get_services_core
from volttron.platform.agent.known_identities import CONFIGURATION_STORE, PLATFORM_DRIVER
from volttron.platform.agent.utils import execute_command
from volttron.platform.scheduling import periodic
from volttron.platform.vip.agent import Agent
from volttron.platform.vip.agent.core import Core
from volttron.platform.vip.agent.subsystems.rpc import RPC
from volttrontesting.utils.platformwrapper import PlatformWrapper

INVERTER_IDENTITY = "inverter"
INVERTER_SECRET_KEY = "TCN6b9RsmfSRuayD-VrOdqEM30qZjGvqIOdH3uZolv4"
INVERTER_PUBLIC_KEY = "B2C_0eWYkpvZb2BGwGSxu7QsoOpDxUtDenIHypaTuGQ"


@pytest.fixture(scope="module")
def agent_config(volttron_instance: PlatformWrapper) -> Dict[str, Any]:
    yamldata = f"""
# required parameters
cacertfile: ~/tls/certs/ca.pem
keyfile: ~/tls/private/dev1.pem
certfile: ~/tls/certs/dev1.pem
server_hostname: WE40572

# SSL defaults to 443
server_ssl_port: 8443

# the pin number is used to verify the server is the correct server
pin: 111115

# # VOLTTRON specific parameters
volttron_address: tcp://{volttron_instance.vip_address}
volttron_serverkey: {volttron_instance.serverkey}
agent_publickey: {INVERTER_PUBLIC_KEY}
agent_secretkey: {INVERTER_SECRET_KEY}

# Log the request and responses from the server.
log_req_resp: true

########################################################################
# A list of reading types available for use within the point mapping.
# Note this must be added before the agent is started or the agent will
# not run properly.
types: config://types.csv

# http port defaults to none
#server_http_port: 8080

# publishes on the following subscriptions will
# be available to create and POST readings to the
# 2030.5 server.  In order not to clash we name the subscriptions
# and reference them in the mirror_usage_points section.
subscriptions:
  - name: Inverter
    # all topic to subscribe to
    topic: devices/inverter/all
    
    ########################################################################
    # point mapping from the device to the 2030.5 server.
    mapping: config://inverter.csv

# The serial number of the device_info is used to generate
# mrids for the mirror usage points if none is specified in the
# mapping file.
#
# See IEEE Std 2030.5-2018 Figure Figure B.34—DER info types and mapping
device_info:
  mfDate: 2023-01-01T00:00:00Z
  mfInfo: A Fake Inverter
  # The manufacturer's IANA Enterprise Number from 
  # https://www.iana.org/assignments/enterprise-numbers/ Northern Reliability
  # does not have one so we are using 9876543210
  #
  # This number is important because it is used when mrids are generated for
  # mirror usage points and readings.  (Note that you can specify mrids in 
  # the point mapping)
  mfID: 9876543210
  mfModel: BESS-220
  mfSerNum: SC200-2111002
  swVer: 1.0
  
  # PowerSourceType can be one of the following
  # 0 - none
  # 1 - mains
  # 2 - battery
  # 3 - local generation
  # 4 - emergency
  # 5 - unknown
  primaryPower: 2
  # seconds
  pollRate: 900

  # To create the bitmap for functionsImplemented use IEEE Std 2030.5-2018
  # Figure B.15—DeviceInformation functionsImplemented bitmap
  # 
  # Enter the 21-bit binary number for the functionsImplemented
  functionsImplemented: "101101111010001000001"


# The following entries are for DERCapability, DERSettings, and DERAvailability.
# 
# See IEEE Std 2030.5-2018 Figure Figure B.34—DER info types and mapping
# to IEEE Std 1547-2018
#
# For DERCapabilities, consult your DER vendor for the correct values for max and
# mins to use.  These are usually hard coded by the vendor for protecting the equipment
# and/or customers.
#
# For each default value in the DERCapability, if overwritable there will be
# a corresponding DERSetting that is the "runtime" value.
der_capability:
  # See DERControlType from IEEE Std 2030.5-2018 Figure 34-DER info types
  modesSupported: "1111111100000000"
  rtgMaxChargeRateW:
    multiplier: 10
    value: 100
  rtgMaxDischargeRateW:
    multiplier: 10
    value: 100
    
    
der_settings:
  # Only enable charge and discharge modes
  modesEnabled: "1100000000000000"
"""
    yield yaml.safe_load(yamldata)


@dataclass
class AllPoints:
    points: Dict = field(default_factory=dict)
    meta: Dict = field(default_factory=dict)

    def add(self, name: str, value: Any, meta: Dict = {}):
        self.points[name] = value
        self.meta[name] = meta

    def forbus(self) -> List:
        return [self.points, self.meta]

    # @staticmethod
    # def frombus(message: List) -> AllPoints:
    #     assert len(message) == 2, "Message must have a length of 2"

    #     points = AllPoints()

    #     for k, v in message[0].items():
    #         points.add(name=k, value=v, meta=message[1].get(k))

    #     return points


class FakePlatformDriver(Agent):

    def __init__(self, path: str, point_config: AllPoints, **kwargs):
        """Initialze the fake platform driver.

        :param path: 
            The path of the VOLTTRON "all" message such that devices/<path>/all will be where
            the publish happens.        
        :type path: str
        :param point_config: 
            A key/value dictionary with key the point name and value the numeric value associated
            with the point.
        :type point_config: AllPoints
        """
        super().__init__(**kwargs)
        self.path = path
        self.publish_topic = f"devices/{self.path}/all"
        self.point_config = point_config
        self.running_greenlets: List = []
        # for k, v in point_config.points.items():
        #     setattr(self, k, v)

    def randomize_points(self):
        for k, v in self.point_config.points.items():
            self.point_config.points[k] = random.random() * 10

    def start_publishes(self):
        self.running_greenlets.append(self.core.schedule(periodic(5), self.randomize_points))
        self.running_greenlets.append(self.core.schedule(periodic(5), self.publish_all_points))
        
    def stop_publishes(self):
        for p in self.running_greenlets:
            p.kill()
            
        

    @Core.receiver("onstart")
    def onstart(self, sender, **kwargs):
        self.start_shedules()
        
        

    def publish_all_points(self):
        self.vip.pubsub.publish(peer="pubsub",
                                topic=self.publish_topic,
                                message=self.point_config.forbus())

    @RPC.export
    def get_point(self, path, point_name, **kwargs):
        # path is always the same so pointname is all we look at
        return self.point_config.get(point_name)

    @RPC.export
    def set_point(self, path, point_name, value, **kwargs):
        self.point_config[point_name] = value

    @RPC.export
    def scrape_all(self, path):
        return self.point_config

    @RPC.export
    def get_multiple_points(self, path, point_names, **kwargs):
        return  {k: v for k,v in self.point_config.items() if k in point_names}


@pytest.fixture(scope="module")
def setup_configstore_for_agent_under_test(volttron_instance: PlatformWrapper):
    # Setup the types available for the agent based upon the 2030.5 standard
    types_config_name = "types.csv"
    types_config_value = f"""Index,Description,accumulationBehaviour,commodity,dataQualifier,flowDirection,kind,powerOfTenMultiplier,uom,phase
0,Active power in watts,12,1,,19,37,,63,
1,Reactive power in vars,12,1,,19,37,,63,
2,"Voltage(s) in volts (one parameter
for single phase systems and three
parameters for three phase systems)",12,1,,1,,,29,A
3,Frequency in hertz,12,1,,1,,,33,"""

    # Types config
    volttron_instance.dynamic_agent.vip.rpc.call(
        CONFIGURATION_STORE,
        "manage_store",
        INVERTER_IDENTITY,
        types_config_name,
        types_config_value,
        config_type="csv",
    ).get(timeout=10)

    inverter_config_map_name = "inverter.csv"
    inverter_config_map_value = f"""Point Name,Description,Multiple,Transform,MRID,Type Index,DER Control,Notes
INV_REAL_PWR,Inverter Real Power,,scale(10),,0,,2030.5 is in Watts
INV_REAC_PWR,Inverter Reactive Power,,scale(100),,,,2030.5 is in vars"""

    # Point map config
    volttron_instance.dynamic_agent.vip.rpc.call(
        CONFIGURATION_STORE,
        "manage_store",
        INVERTER_IDENTITY,
        inverter_config_map_name,
        inverter_config_map_value,
        config_type="csv",
    ).get(timeout=10)


@pytest.fixture(scope="module")
def run_fake_platform_driver(volttron_instance: PlatformWrapper):
    """Fixture used to run the fake platform driver agent."""

    point_config = AllPoints()
    point_config.add("INV_REAL_PWR", 0.0)
    point_config.add("INV_REAC_PWR", 0.0)

    assert volttron_instance.is_running()
    # cmds = [
    #     "volttron-ctl", "auth", "add", "--user_id", "platform.driver", "--credentials",
    #     INVERTER_PUBLIC_KEY
    # ]
    # result = execute_command(cmds, env=volttron_instance.env)
    # print(result)
    #    assert result.returncode == 0, "Adding platform driver credentials should work"

    pdriver = volttron_instance.build_agent(agent_class=FakePlatformDriver,
                                            point_config=point_config,
                                            path=INVERTER_IDENTITY,    # all message becomes devices/<INVERTER>/all
                                            enable_store=True)
    #     identity=PLATFORM_DRIVER,
    # #agent_class=FakePlatformDriver,
    #     publickey=INVERTER_PUBLIC_KEY,
    #     secretkey=INVERTER_SECRET_KEY,
    #serverkey=volttron_instance.serverkey)
    #pdriver.point_config = point_config

    yield pdriver

    pdriver.core.stop()


def test_inverter_agent(volttron_instance: PlatformWrapper,
                        run_fake_platform_driver: FakePlatformDriver,
                        setup_configstore_for_agent_under_test, agent_config: Dict):

    vi = volttron_instance

    assert vi.is_running()
    result = vi.dynamic_agent.vip.rpc.call(CONFIGURATION_STORE, "manage_get", INVERTER_IDENTITY, "types.csv",
                                           "--raw").get(timeout=10)    
    assert vi.dynamic_agent.vip.rpc.call(CONFIGURATION_STORE, "manage_get", INVERTER_IDENTITY, "types.csv",
                                         "--raw").get(timeout=10) is not None
    assert vi.dynamic_agent.vip.rpc.call(CONFIGURATION_STORE, "manage_get", INVERTER_IDENTITY,
                                         "inverter.csv").get(timeout=10) is not None

    vi.install_agent(get_services_core('IEEE_2030_5'))
    #vi.install_agent(agent_dir="services/core/IEEE_2030_5", config_file=agent_config)

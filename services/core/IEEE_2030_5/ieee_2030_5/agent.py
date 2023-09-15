# Copyright 2023 Battelle Memorial Institute
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may not
# use this file except in compliance with the License. You may obtain a copy
# of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.
from __future__ import annotations

import logging
import socket
import sys
import time
from dataclasses import dataclass, field, fields
from datetime import datetime
from pathlib import Path
from pprint import pformat
from typing import Any, Dict, List, Optional

import ieee_2030_5.models as m
import ieee_2030_5.models.constants as c
from ieee_2030_5 import AllPoints
from ieee_2030_5.client import IEEE_2030_5_Client
from ieee_2030_5.utils import binary_to_binary_hex, decimal_to_binary_hex, is_binary, is_hex

import volttron.platform.agent.utils as utils
from volttron.platform import VolttronException

try:    # for modular
    from volttron import utils
    from volttron.client.messaging.health import STATUS_GOOD
    from volttron.client.vip.agent import RPC, Agent, Core, PubSub
    from volttron.client.vip.agent.subsystems.query import Query
    from volttron.utils.commands import vip_main
except ImportError:
    from volttron.platform.agent import utils
    from volttron.platform.agent.utils import vip_main
    from volttron.platform.vip.agent import RPC, Agent, Core, PubSub
    from volttron.platform.vip.agent.subsystems.query import Query

# from . import __version__
__version__ = "0.1.0"

# Setup logging so that it runs within the platform
utils.setup_logging()

logging.getLogger('ieee_2030_5.client.req_resp').setLevel(logging.INFO)

# The logger for this agent is _log and can be used throughout this file.
_log = logging.getLogger(__name__)


@dataclass
class VolttronCredentials:
    address: str
    identity: str
    publickey: str
    secretkey: str
    serverkey: str

    @staticmethod
    def from_config(config: Dict[str, Any]) -> VolttronCredentials:
        return VolttronCredentials(address=config.pop("volttron_address", None),
                                   identity=config.get("identity", "inverter"),
                                   publickey=config.pop("agent_publickey", None),
                                   secretkey=config.pop("agent_secretkey", None),
                                   serverkey=config.pop("volttron_serverkey", None))


@dataclass
class Subscription:
    topic: str
    name: str
    control_rules: Dict[str, Any] = field(default_factory=dict)
    mapping: Dict[str, PointMapping] = field(default_factory=dict)
    

    @staticmethod
    def from_config(config: List[Dict[str, str]]) -> List[Subscription]:
        subscriptions: List[Subscription] = []
        for sub in config:
            subscription = Subscription(topic=sub['topic'], name=sub['name'], control_rules=sub['control_rules'])
            if subscription.name in subscriptions:
                raise ValueError(f"Duplicate subscription name {subscription.name}")
            if subscription.topic in subscriptions:
                raise ValueError(f"Duplicate subscription topic {subscription.topic}")
            if not sub.get('mapping'):
                raise ValueError(f"Invalid mapping detected.")
            
            # mapping will be a single row in the csv file for th emapping.
            # assuming the mapping is a config store entered csv file.
            for mapping in sub['mapping']:
                if isinstance(mapping, str):
                    raise ValueError(f'mapping: {mapping} was not replaced with csv entry.')
                
                pt_name = mapping.get('Point Name')
                if pt_name:
                    subscription.mapping[pt_name] = PointMapping.from_config(mapping)

            subscriptions.append(subscription)

        return subscriptions


@dataclass
class PointMapping:
    point_name: str
    description: str
    writeable: bool = False
    # This will be set in the from_config method if it is present.
    # it should be present for all monitoring type points.
    parameter_type: Optional[m.ReadingType] = None
    multiplier: Optional[float] = None
    mrid: Optional[str] = None
    der_control: Optional[str] = None

    @staticmethod
    def from_config(config: Dict[str, Any]) -> PointMapping:
        multiplier = None
        
        if config.get('Multiplier') is not None:
            try:
                multiplier = float(config['Multiplier'])
            except (ValueError, TypeError):
                multiplier = None
                
        writeable = False
        if config.get('Writeable') is not None:
            writeable = str(config['Writeable']).lower() in ['true', 'yes', '1']
        
        # param_type holds a linkage to the static methods exposed
        # on the PointReadingType class.  This is used to convert a
        # known type of data to a IEEE 2030.5 compliant data type.
        param_type = config.get('Parameter Type', '')
        
        try:
            # Executing this method will give the reading type of the point
            rt = getattr(c.PointReadingType, param_type)()
        except AttributeError:
            rt = None
               

        return PointMapping(point_name=config['Point Name'],
                            description=config['Description'],
                            multiplier=multiplier,
                            mrid=config.get('MRID'),
                            parameter_type=rt,
                            der_control=config.get('DER Control'),
                            writeable=writeable)


class IEEE_2030_5_Agent(Agent):
    """
    IEEE_2030_5_Agent
    """

    def __init__(self, config_path: str, **kwargs):
        """Initialize the 2030.5 Agent."""
        
        # Minimal required fields in order to communicate with a 2030.5 server.
        required_fields = ['server_hostname', 'server_ssl_port', 'cacertfile', 'certfile', 'keyfile', 'pin']
                
        # Load the configuraiton
        config = utils.load_config(config_path)

        if not config:
            raise VolttronException("Invalid default configuration file. Please re-install your agent with a configuration file.")
        
        errors = []
        for field in required_fields:
            if field not in config:
                errors.append(field)
        
        if errors:
            raise VolttronException(f"Missing {', '.join(errors)} from configuration file.")
        
        # The credentials are loaded and used to connect the
        # volttron client to the server.  This has to be done
        # before the base constructor is called, becuase the
        # connection to the server is made in the base constructor.
        # creds = VolttronCredentials.from_config(config)
        # kwargs.update(creds.__dict__)
        if '__pydantic_initialised__' in kwargs:
            kwargs.pop('__pydantic_initialised__')

        super().__init__(**kwargs)

        # The server_hostname is the  https address of the 2030.5 server connection.
        self._server_hostname = config.pop('server_hostname')
        self._server_ssl_port = config.get("server_ssl_port", 443)
        
        # Test the user's entered address to make sure we can connect to the
        # server before doing anything else.
        try:
            socket.gethostbyname(self._server_hostname)
        except socket.gaierror:
            raise VolttronException(f"No address found for hostname {self._server_hostname}.")

        # The 2030.5 protocol requies a certificate to be used for a
        # secure connection.  The cafile, keyfile, and certfile are
        # required parameters in the configuration file.
        self._cacertfile: Path = Path(config.pop('cacertfile')).expanduser().absolute()
        self._keyfile: Path = Path(config.pop('keyfile')).expanduser().absolute()
        self._certfile: Path = Path(config.pop('certfile')).expanduser().absolute()

        for path in [self._cacertfile, self._keyfile, self._certfile]:
            if not path.exists():
                raise VolttronException(f"File {path} does not exist")

        # A pin is required to verify that the server is the correct one.
        # During registration check the server will respond with the pin and
        # the 2030.5 client will verify that the pin matches.
        if not config.get('pin'):
            raise VolttronException('pin must be set in default configuration')
        
        self._pin = config.pop('pin')
        
        # Read only information provided by the configuration
        if not config.get('device_info'):
            raise VolttronException('device_info settings should be set in default configuration')
        
        device_info = config.pop('device_info')
        
        # TODO: Not sure this date should be set by the agent.
        device_info['mfDate'] = int(time.mktime(device_info['mfDate'].timetuple()))

        self._device_info: m.DeviceInformation = m.DeviceInformation(**device_info)

        # if the mfID is not set then we throw an error because we utilize this
        # to dynamically generate mrids for mirror usage points and readings.
        if not self._device_info.mfID:
            raise VolttronException("mfID must be set in device_info")
        
        if not config.get('der_capability'):
            raise VolttronException('der_capability must be specified in default configuration')

        # Require modesSupported in device capabilities.
        self._der_capability = m.DERCapability(**config.pop('der_capability'))
        
        if not is_binary(self._der_capability.modesSupported) and \
            len(self._der_capability.modesSupported) != 16:
            raise VolttronException("der_capability.modesSupported must be 16-bit binary string")

        self._der_capability.modesSupported = binary_to_binary_hex(
            self._der_capability.modesSupported)

        # Require modesEnabled in device settings.
        self._der_settings = m.DERSettings(**config.get('der_settings'))
        if not is_binary(self._der_settings.modesEnabled) and \
            len(self._der_settings.modesEnabled) != 16:
            raise VolttronException("der_settings.modesEnabled must be 16-bit binary string")

        self._subscriptions: List[Subscription] = []
        self._mirror_usage_points: Dict[str, m.MirrorUsagePoint] = {}

        self._default_config = config

        self._server_usage_points: m.UsagePointList = m.UsagePointList()

        self._client: IEEE_2030_5_Client = None
        self._mup_pollRate: int = 60

        # Set a default configuration to ensure that self.configure is called immediately to setup
        # the agent.
        self.vip.config.set_default("config", self._default_config)
        # Hook self.configure up to changes to the configuration file "config".
        self.vip.config.subscribe(self.configure, actions=["NEW", "UPDATE"], pattern="config")

    def configure(self, config_name: str, action: str, contents: Dict[str, Any]):
        """The `configure` method is called whenever a change to the `config` store entry is made.
        
        The `config` store for this agent is modified whenever the initial configuration is changed or
        when the referenced `types` or `subscriptions` configuration files are changed.
        
        The contents will be similar to the following:
        
        .. code-block::json
        
            {
                "server_ssl_port": 8443,
                "log_req_resp": true,
                "subscriptions": [
                    {
                        "name": "BESS",
                        "topic": "devices/PNNL/SEB/BESS/all",
                        "mapping": [
                            {
                                "Point Name": "INV_REAL_PWR",
                                "Description": "Inverter Real Power",
                                "Multiple": "",
                                "Transform": "scale(10)",
                                "MRID": "",
                                "Type Index": "ActivePower",
                                "DER Control": "",
                                "Notes": "2030.5 is in Watts"
                            },
                            {
                                "Point Name": "INV_REAC_PWR",
                                "Description": "Inverter Reactive Power",
                                "Multiple": "",
                                "Transform": "scale(100)",
                                "MRID": "",
                                "Type Index": "",
                                "DER Control": "",
                                "Notes": "2030.5 is in vars"
                            }
                        ]
                    }
                ],
                "der_settings": {
                    "modesEnabled": "11000000000000000"
                }
            }
        
        
        @param config_name: 
            The name of the configuration file that was changed. In this case it will be config always.
        @param action: 
            The action that caused the configuration to change. This will be either NEW or UPDATE.
        @param contents: 
            The contents of the configuration file that was changed.
        """
        _log.debug(f"Updating configuration store {self.core.identity}.{config_name}")
        config = self._default_config.copy()
        config.update(contents)
        
        try:
            # The client configuration for connecting to the server is checked in the constructor so we don't
            # check it again here, we just connect to the server and start the 2030.5 timers.
            if self._client is None:
                self._client = IEEE_2030_5_Client(cafile=self._cacertfile,
                                                  server_hostname=self._server_hostname,
                                                  keyfile=self._keyfile,
                                                  certfile=self._certfile,
                                                  server_ssl_port=self._server_ssl_port,
                                                  pin=self._pin)
                self._client.start()


            # Populate the subscriptions that the agent will use to create MirrorUsagePoints and
            # MirrorMeterReadings.
            subscriptions = Subscription.from_config(config['subscriptions'])
            if len(subscriptions) <= 0:
                _log.warning("Subscriptions to volttron bus not found please add subscriptions to the default config.")
                return

            # Each subscription has a list points associated with the subscription.  We need
            # to loop over these points and create MirrorUsagePoints and associated MirrorMeterReadings
            # form the points.
            mirror_usage_points: Dict[str, m.MirrorUsagePoint] = {}

            for index, subscription in enumerate(subscriptions):
                # Create a mirror usage point for each subscription
                mirror_usage_point = m.MirrorUsagePoint()
                mirror_usage_points[subscription.name] = mirror_usage_point
                mirror_usage_point.MirrorMeterReading = []

                for ptindex, point in enumerate(subscription.mapping.values()):
                    # Only create a mirrorusage point if the required data is available
                    if not point.description or not point.description.strip():
                        continue
                    
                    # TODO: What about control points here?
                    # If the reading type is not configured then we can't create a MirrorUsagePoint
                    if not point.parameter_type:
                        continue

                    # MRID will be generated if not provided in the configuration file.  It
                    # is configured based upon the manufacturer's id and the index of the point.
                    if not mirror_usage_point.mRID:
                        mirror_usage_point.mRID = str(
                            self._device_info.mfID) + decimal_to_binary_hex(index)
                        mirror_usage_point.deviceLFDI = self._client.enddevice.lFDI

                    
                    # Create a new MirrorMeterReading for each point in the subscription
                    # and add it to the mup_readings dictionary.
                    #
                    # Note we are extending the mirror usage point's mRID with a second ptindex so the mRID of
                    # the MirrorMeterReading.mRID is unique.
                    mmr = m.MirrorMeterReading(mRID=mirror_usage_point.mRID +
                                               decimal_to_binary_hex(ptindex),
                                               description=point.description,
                                               ReadingType=self._types_config[point.type_index]
                                               if point.type_index else None,
                                               MirrorReadingSet=[])
                    rs = m.MirrorReadingSet(mRID=mmr.mRID,
                                            timePeriod=m.DateTimeInterval(
                                                start=int(round(datetime.utcnow().timestamp())),
                                                duration=self._mup_pollRate))

                    ####### VERY IMPORTANT #######
                    # This is the only location where the point is mapped onto the
                    # reading set.
                    rs.point = point

                    mmr.MirrorReadingSet.append(rs)
                    mirror_usage_point.MirrorMeterReading.append(mmr)

                mirror_usage_point.href = self._client.create_mirror_usage_point(
                    mirror_usage_point)

        except ValueError as e:
            _log.error("PROCESSING CONFIGURATION: {}".format(e))
            return
        else:
            self._mirror_usage_points = mirror_usage_points

        # Unsubscribe from all events from the client and we will resubscribe after the
        # subscriptions are reestablished.
        self._client.DERControlStarted.disconnect(self._control_event_started)
        self._client.DERDefaultStarted.disconnect(self._signal_der_default)

        server_usage_points = self._client.mirror_usage_point_list()
        self._mup_pollRate = server_usage_points.pollRate if server_usage_points.pollRate else self._mup_pollRate

        for sub in self._subscriptions:
            self.vip.pubsub.unsubscribe(peer="pubsub",
                                        prefix=sub.topic,
                                        callback=self._data_published)

        self._subscriptions.clear()
        self._subscriptions.extend(subscriptions)

        for sub in self._subscriptions:
            self.vip.pubsub.subscribe(peer="pubsub",
                                      prefix=sub.topic,
                                      callback=self._data_published)

        # Subscribe to DERControl Events for processing and transfering to the
        # platform.driver.
        self._client.DERDefaultStarted.connect(self._signal_der_default)
        self._client.DERControlEnded.connect(self._control_event_ended)

    @RPC.export
    def update_der_settings(self, href: str, new_settings: m.DERSettings) -> int:
        resp = self._client.put_der_settings(href, new_settings)
        return resp

    @RPC.export
    def update_der_availability(self, href: str, new_availability: m.DERAvailability) -> int:
        resp = self._client.put_der_availability(href, new_availability)
        return resp

    @RPC.export
    def update_der_status(self, href: str, new_availability: m.DERAvailability) -> int:
        resp = self._client.put_der_status(href, new_availability)
        return resp

    @RPC.export
    def get_der_references(self) -> List[str]:
        return self._client.get_der_hrefs()

    def _control_event_started(self, sender, **kwargs):
        #self.vip.rpc.call('platform.driver', 'new_control_event', **kwargs)
        _log.debug(f"Control event started {kwargs}")

    def _control_event_ended(self, sender, **kwargs):
        _log.debug(f"Control event ended {kwargs}")

    def dcap_updated(self, sender):
        _log.debug(f"Dcap was updated by {sender}")

    def _signal_der_default(self, sender):
        _log.debug(f"Signal der default {sender}")

    def _process_readings(self, subscription: Subscription, points: AllPoints):
        """
        Process the readings received from the subscription.
        """

        usage_point = self._mirror_usage_points[subscription.name]
        for index, mmr in enumerate(usage_point.MirrorMeterReading):
            for rs in mmr.MirrorReadingSet:
                rs.Reading.append(m.Reading(value=points.points[rs.point.point_name]))

                if rs.timePeriod.start + self._mup_pollRate < self._client.server_time:
                    new_reading_href = self._client.post_mirror_reading(usage_point.href, mmr)
                    _log.info(
                        f"New readings({len(rs.Reading)}) posted available at: {new_reading_href}")
                    rs.Reading.clear()
                    rs.timePeriod.start = self._client.server_time
                    rs.timePeriod.duration = self._mup_pollRate

    def _data_published(self, peer, sender, bus, topic, headers, message):
        """
        Callback triggered by the subscription setup using the topic from the agent's config file
        """
        _log.debug(f"DATA Received from {sender}")
        points = AllPoints.frombus(message)

        for sub in self._subscriptions:
            if sub.topic == topic:
                self._process_readings(sub, points)
                break


def main():
    """ Main method called during startup of agent.
    """
    try:
        vip_main(IEEE_2030_5_Agent, version=__version__)
    except Exception as e:
        _log.exception('unhandled exception')


if __name__ == '__main__':
    # Entry point for script
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass

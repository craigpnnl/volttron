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
from dataclasses import field, dataclass, fields
#from pydantic.dataclasses import dataclass

import logging
import sys
from datetime import datetime
from pathlib import Path
from pprint import pformat
import time
from typing import Any, Dict, List, Optional

import ieee_2030_5.models as m
from ieee_2030_5 import AllPoints
from ieee_2030_5.client import IEEE_2030_5_Client
from ieee_2030_5.utils import is_binary, binary_to_binary_hex, decimal_to_binary_hex, is_hex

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
        return VolttronCredentials(address=config.pop("volttron_address"),
                                   identity=config.get("identity", "inverter"),
                                   publickey=config.pop("agent_publickey"),
                                   secretkey=config.pop("agent_secretkey"),
                                   serverkey=config.pop("volttron_serverkey"))


@dataclass
class Subscription:
    topic: str
    name: str
    mapping: Dict[str, PointMapping] = field(default_factory=dict)

    @staticmethod
    def from_config(config: List[Dict[str, str]]) -> List[Subscription]:
        subscriptions: List[Subscription] = []
        for sub in config:
            subscription = Subscription(topic=sub['topic'], name=sub['name'])
            if subscription.name in subscriptions:
                raise ValueError(f"Duplicate subscription name {subscription.name}")
            if subscription.topic in subscriptions:
                raise ValueError(f"Duplicate subscription topic {subscription.topic}")

            for mapping in sub.get('mapping', []):
                subscription.mapping[mapping['Point Name']] = PointMapping.from_config(mapping)

            subscriptions.append(subscription)

        return subscriptions


@dataclass
class PointMapping:
    point_name: str
    description: str
    multiple: Optional[float] = None
    mrid: Optional[str] = None
    type_index: Optional[str] = None
    der_control: Optional[str] = None

    @staticmethod
    def from_config(config: Dict[str, str]) -> PointMapping:
        try:
            multiple = int(config.get('Multiple'))
        except (ValueError, TypeError):
            multiple = None

        return PointMapping(point_name=config['Point Name'],
                            description=config['Description'],
                            multiple=multiple,
                            mrid=config.get('MRID'),
                            type_index=config.get('Type Index'),
                            der_control=config.get('DER Control'))


class IEEE_2030_5_Agent(Agent):
    """
    IEEE_2030_5_Agent
    """

    def __init__(self, config_path: str, **kwargs):
        config = utils.load_config(config_path)

        # The credentials are loaded and used to connect the
        # volttron client to the server.  This has to be done
        # before the base constructor is called, becuase the
        # connection to the server is made in the base constructor.
        creds = VolttronCredentials.from_config(config)
        kwargs.update(creds.__dict__)
        if '__pydantic_initialised__' in kwargs:
            kwargs.pop('__pydantic_initialised__')

        super().__init__(**kwargs)

        self._credentials = creds

        self._server_hostname = config.pop('server_hostname')
        self._server_ssl_port = config.get("server_ssl_port", 443)

        # The 2030.5 protocol requies a certificate to be used for a
        # secure connection.  The cafile, keyfile, and certfile are
        # required parameters in the configuration file.
        self._cacertfile: Path = Path(config.pop('cacertfile')).expanduser().absolute()
        self._keyfile: Path = Path(config.pop('keyfile')).expanduser().absolute()
        self._certfile: Path = Path(config.pop('certfile')).expanduser().absolute()

        for path in [self._cacertfile, self._keyfile, self._certfile]:
            if not path.exists():
                raise ValueError(f"File {path} does not exist")

        # A pin is required to verify that the server is the correct one.
        # During registration check the server will respond with the pin and
        # the 2030.5 client will verify that the pin matches.
        self._pin = config.pop('pin')

        # Read only information provided by the configuration
        device_info = config.pop('device_info')
        device_info['mfDate'] = int(time.mktime(device_info['mfDate'].timetuple()))

        self._device_info: m.DeviceInformation = m.DeviceInformation(**device_info)

        # if the mfID is not set then we throw an error because we utilize this
        # to dynamically generate mrids for mirror usage points and readings.
        if not self._device_info.mfID:
            raise ValueError("mfID must be set in device_info")

        # Require modesSupported in device capabilities.
        self._der_capability = m.DERCapability(**config.pop('der_capability'))
        if not is_binary(self._der_capability.modesSupported) and \
            len(self._der_capability.modesSupported) != 16:
            raise ValueError("der_capability.modesSupported must be 16-bit binary string")

        self._der_capability.modesSupported = binary_to_binary_hex(
            self._der_capability.modesSupported)

        # Require modesEnabled in device settings.
        self._der_settings = m.DERSettings(**config.get('der_settings'))
        if not is_binary(self._der_settings.modesEnabled) and \
            len(self._der_settings.modesEnabled) != 16:
            raise ValueError("der_settings.modesEnabled must be 16-bit binary string")

        self._subscriptions: List[Subscription] = []
        self._mirror_usage_points: Dict[str, m.MirrorUsagePoint] = {}

        self._default_config = config

        self._server_usage_points: m.UsagePointList = m.UsagePointList()

        self._client: IEEE_2030_5_Client = None
        self._mup_pollRate: int = 60

        self._types_config: Dict[str, Any] = {}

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
                "types": [
                    {
                        "Index": "0",
                        "accumulationBehaviour": "12",
                        "commodity": "1",
                        "dataQualifier": "0",
                        "flowDirection": "19",
                        "kind": "37",
                        "powerOfTenMultiplier": "0",
                        "uom": "63"
                    }
                ],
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
                                "Type Index": "0",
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

            # Populate the types that the Readings will use for references.
            new_types = {}

            available_types = config.get('types', [])
            if available_types is None:
                _log.error(
                    "No types were configured.  No MirrorUsagePoints or MirrorMeterReadings will be created."
                )
                return

            for row in available_types:
                index = row.pop('Index')
                description = row.pop('Description')
                reading_type_fields = {f.name: f for f in fields(m.ReadingType)}
                for row_key, row_value in row.items():
                    the_field = reading_type_fields[row_key]
                    print(dir(the_field))
                    if row_value:
                        if str(the_field.type) == 'Optional[int]' or the_field.type is int:
                            row[row_key] = int(row_value)
                        elif str(the_field.type) == 'Optional[float]' or the_field.type is float:
                            row[row_key] = float(row_value)
                        print(reading_type_fields[row_key])

                    #if m.ReadingType
                    #m.ReadingType.validate(row_key, row_value)
                new_types[index] = m.ReadingType(**row)

            if not new_types:
                _log.warning(
                    "No types were configured.  No MirrorUsagePoints or MirrorMeterReadings will be created."
                )
                _log.warning(
                    "Please check the config store 'types' reference and ensure that the types section is configured correctly."
                )
                return

            self._types_config = new_types

            # Populate the subscriptions that the agent will use to create MirrorUsagePoints and
            # MirrorMeterReadings.
            subscriptions = Subscription.from_config(config['subscriptions'])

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

                    # MRID will be generated if not provided in the configuration file.  It
                    # is configured based upon the manufacturer's id and the index of the point.
                    if not mirror_usage_point.mRID:
                        mirror_usage_point.mRID = str(
                            self._device_info.mfID) + decimal_to_binary_hex(index)
                        mirror_usage_point.deviceLFDI = self._client.enddevice.lFDI

                    # If the type_index is not specified then that is ok, but if it is
                    # then it must have been defined in the `types` configuration.
                    if point.type_index and point.type_index not in self._types_config:
                        raise ValueError(
                            f"Type Index {point.type_index} not found in types configuration")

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
            _log.error("ERROR PROCESSING CONFIGURATION: {}".format(e))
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

from volttron.platform.keystore import KnownHostsStore
from volttron.platform.vip.agent.utils import build_agent
from volttron.platform.vip.agent import Agent
import gevent
import typing
import urllib.parse
import logging

logging.basicConfig(level=logging.DEBUG)
_log = logging.getLogger(__name__)

def connect_remote_platform(
        address: str,
        serverkey: typing.Optional[str]=None,
        agent_class=None
):
    """
    Agent attempts to connect to a remote platform to exchange data.

    address must start with http, https, tcp, ampq, or ampqs or a
    ValueError will be
    raised

    If this function is successful it will return an instance of the
    `agent_class`
    parameter if not then this function will return None.

    If the address parameter begins with http or https
    TODO: use the known host functionality here
    the agent will attempt to use Discovery to find the values
    associated with it.

    Discovery should return either an rmq-address or a vip-address or
    both.  In
    that situation the connection will be made using zmq.  In the event
    that
    fails then rmq will be tried.  If both fail then None is returned
    from this
    function.

    """
    from volttron.platform.vip.agent.utils import build_agent
    from volttron.platform.vip.agent import Agent
    if agent_class is None:
        agent_class = Agent

    parsed_address = urllib.parse.urlparse(address)
    _log.debug("Begining core.connect_remote_platform: {}".format(address))

    value = None
    if parsed_address.scheme == "tcp":
        # ZMQ connection
        destination_serverkey = None
        if self.enable_auth:
            hosts = KnownHostsStore()
            temp_serverkey = hosts.serverkey(address)
            if not temp_serverkey:
                _log.info(
                    "Destination serverkey not found in known hosts file, "
                    "using config"
                )
                destination_serverkey = serverkey
            elif not serverkey:
                destination_serverkey = temp_serverkey
            else:
                if temp_serverkey != serverkey:
                    raise ValueError(
                        "server_key passed and known hosts serverkey do not "
                        ""
                        "match!"
                    )
                destination_serverkey = serverkey

        _log.debug(
            "Connecting using: %s", get_fq_identity(self.identity)
        )

        value = build_agent(
            agent_class=agent_class,
            identity=get_fq_identity(self.identity),
            serverkey=destination_serverkey,
            publickey=self.publickey,
            secretkey=self.secretkey,
            message_bus="zmq",
            address=address,
        )
    elif parsed_address.scheme in ("https", "http"):
        from volttron.platform.web import DiscoveryInfo
        from volttron.platform.web import DiscoveryError

        try:
            # TODO: Use known host instead of looking up for discovery
            #  info if possible.

            # We need to discover which type of bus is at the other end.
            info = DiscoveryInfo.request_discovery_info(address)
            remote_identity = "{}.{}.{}".format(
                info.instance_name,
                get_platform_instance_name(),
                self.identity,
            )
            # if the current message bus is zmq then we need
            # to connect a zmq on the remote, whether that be the
            # rmq router or proxy.  Also note that we are using the
            # fully qualified
            # version of the identity because there will be conflicts if
            # volttron central has more than one platform.agent connecting
            if not info.vip_address:
                err = (
                    "Discovery from {} did not return vip_address".format(address)
                )
                raise ValueError(err)
            if self.enable_auth and not info.serverkey:
                err = (
                    "Discovery from {} did not return serverkey".format(address)
                )
                raise ValueError(err)
            _log.debug(
                "Connecting using: %s",
                get_fq_identity(self.identity),
            )

            # use fully qualified identity
            value = build_agent(
                identity=get_fq_identity(self.identity),
                address=info.vip_address,
                serverkey=info.serverkey,
                secretkey=self.secretkey,
                publickey=self.publickey,
                agent_class=agent_class,
            )

        except DiscoveryError:
            _log.error(
                "Couldn't connect to %s or incorrect response returned "
                "response was %s",
                address,
                value,
            )

    else:
        raise ValueError(
            "Invalid configuration found the address: {} has an invalid "
            "scheme".format(address)
        )

    return value


# agent = build_agent(address='tcp://10.70.151.247:22916',
#             identity="cloud_puller",
#             serverkey="3cW4_uELYPXj1PtRKUTBBF4JXXhYnytieFdUIbVR93g",
#             publickey="B2C_0eWYkpvZb2BGwGSxu7QsoOpDxUtDenIHypaTuGQ",
#             secretkey="TCN6b9RsmfSRuayD-VrOdqEM30qZjGvqIOdH3uZolv4")

# agent = Agent(identity="cloud_puller", address="tcp://10.70.151.247:22916", serverkey="3cW4_uELYPXj1PtRKUTBBF4JXXhYnytieFdUIbVR93g",
#               publickey="B2C_0eWYkpvZb2BGwGSxu7QsoOpDxUtDenIHypaTuGQ",
#               secretkey="TCN6b9RsmfSRuayD-VrOdqEM30qZjGvqIOdH3uZolv4")
agent = build_agent(identity="cloud_puller")
# event = gevent.event.Event()
# gevent.spawn(agent.core.run, event)

# with gevent.Timeout(5):
#     event.wait()

assert agent is not None
print(agent.vip.ping('hello').get())

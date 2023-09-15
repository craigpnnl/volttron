import gevent

from volttrontesting.utils.platformwrapper import PlatformWrapper


def test_create_stupid_agent(volttron_instance: PlatformWrapper):
    gevent.sleep(5)
    agent = volttron_instance.build_agent(identity="blah")

    assert agent.core.identity == "blah"
    pong = agent.vip.ping('', "Hello Router").get(timeout=10)
    assert pong
from pathlib import Path
import gevent
from volttron.platform.vip.agent import Core, Agent, PubSub
from volttron.platform.vip.agent.utils import build_agent

from watchdog_gevent import Observer
from watchdog.events import FileSystemEventHandler
import json

import logging
import sys

cwd = Path(__file__).parent.absolute()

logging.basicConfig(level=logging.DEBUG,
                    format="%(asctime)s   %(levelname)-8s %(message)s",
                    datefmt="%m-%d-%y %H:%M:%S",
                    filename=f"{cwd / 'inverter_model_watcher.log'}",
                    stream=sys.stdout)
_log = logging.getLogger(__name__)
MODEL_PATH = cwd / "inverter_model.json"
RESULT_PATH = cwd / "inverter_pub_result.json"
BASE_BESS_TOPIC = "PNNL/SEB/BESS"


class MyAgent(Agent):

    @Core.receiver('onstart')
    def onstart(self, sender, **kwargs):
        prefix = "/".join(['devices', BASE_BESS_TOPIC, 'all'])
        self.vip.pubsub.subscribe(peer="pubsub", prefix=prefix,
                                  callback=self.on_data).get(timeout=10)

    def on_data(self, peer, sender, bus, topic, headers, message):
        with (open(RESULT_PATH, 'w')) as f:
            f.write(json.dumps(message, indent=4))
        _log.debug(f"Received data from {topic}: {message}")


# agent = build_agent(agent_class=MyAgent,
#                     address="tcp://127.0.0.1:22916",
#                     serverkey="3cW4_uELYPXj1PtRKUTBBF4JXXhYnytieFdUIbVR93g",
#                     publickey="B2C_0eWYkpvZb2BGwGSxu7QsoOpDxUtDenIHypaTuGQ",
#                     secretkey="TCN6b9RsmfSRuayD-VrOdqEM30qZjGvqIOdH3uZolv4",
#                     identity="agent_control")

# while True:
#     gevent.sleep(1)


class MyCreatedEvent(FileSystemEventHandler):

    def __init__(self) -> None:
        super().__init__()

        self._model = {'status': 'off', 'energized': False}
        self._mode_topic = "/".join([BASE_BESS_TOPIC, 'BESS_SETOP_REQ'])
        self._power_request_topic = "/".join([BASE_BESS_TOPIC, 'INV_REAL_PWR_REQ'])
        self._agent = build_agent(agent_class=MyAgent,
                                  address="tcp://127.0.0.1:22916",
                                  serverkey="3cW4_uELYPXj1PtRKUTBBF4JXXhYnytieFdUIbVR93g",
                                  publickey="B2C_0eWYkpvZb2BGwGSxu7QsoOpDxUtDenIHypaTuGQ",
                                  secretkey="TCN6b9RsmfSRuayD-VrOdqEM30qZjGvqIOdH3uZolv4",
                                  identity="agent_control")

    def on_closed(self, event):
        loaded = json.loads(open(MODEL_PATH).read())

        _log.debug("Close file detected")
        if loaded['status'] == 'off':
            _log.info("Turning off")
            mode = 0
            self._agent.vip.rpc.call('platform.actuator', 'set_point', 'bess', self._mode_topic,
                                     3).get(timeout=10)
            self._agent.vip.rpc.call('platform.actuator', 'set_point', 'bess',
                                     self._power_request_topic, 0).get(timeout=10)


def start_watcher():
    _log.info("Starting watcher for command file")
    if not MODEL_PATH.exists():
        MODEL_PATH.touch()
    observer = Observer()
    observer.schedule(MyCreatedEvent(), path=MODEL_PATH)
    observer.start()

    try:
        while observer.is_alive():
            gevent.sleep(0.2)
            #observer.join(0.2)
    finally:
        observer.stop()
        observer.join()


if __name__ == '__main__':
    print("Calling start watcher")
    start_watcher()

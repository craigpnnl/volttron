import argparse
import json
import logging
import sys

import gevent

from volttron.platform.vip.agent.utils import build_agent

logging.basicConfig(level=logging.ERROR)


def write_to_stdout(peer, sender, bus, topic, headers, message):
    sys.stdout.write(f"{json.dumps(message)}\n")

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    
    parser.add_argument('topic', help="The topic the listener should write to std out")
    parser.add_argument('--identity', help="The identity of the listener", default='my.listener')
    
    opts = parser.parse_args()
    agent = build_agent(identity=opts.identity)
    agent.vip.pubsub.subscribe(peer='pubsub', prefix=opts.topic, callback=write_to_stdout).get(timeout=5)
    
    while True:
        try:
            gevent.sleep(0.5)
        except KeyboardInterrupt:
            break
    
    agent.core.stop()


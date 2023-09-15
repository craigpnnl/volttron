import argparse

from volttron.platform.vip.agent.utils import build_agent

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    
    parser.add_argument('power', type=int)
    parser.add_argument('--real-power', action='store_true')
    parser.add_argument('--reactive-power', action='store_true')
    
    opts = parser.parse_args()
    
    changer = build_agent(identity='changer')

    changer.vip.rpc.call('platform.driver', 'set_point', 'BESS_SETOP_REQ', 3).get(timeout=5)
    if opts.real_power:
        changer.vip.rpc.call('platform.driver', 'set_point', 'INV_REAL_PWR_REQ', opts.power).get(timeout=5)
    if opts.reactive_power:
        changer.vip.rpc.call('platform.driver', 'set_point', 'INV_REACTIVE_PWR_REQ', opts.power).get(timeout=5)

    changer.core.stop()


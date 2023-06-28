from volttron.platform.vip.agent import Agent, Core


class LocalAgent(Agent):
    def __init__(self, **kwargs):
        super(LocalAgent, self).__init__(**kwargs)
        self._vc_connection = None
        
    
    @Core.receiver('onstart')
    def start(self, sender, **kwargs):\
        self._vc_connection = self.core.connect_remote_platform(
                    address="tcp://10.70.151.247:22916",
                    serverkey="3cW4_uELYPXj1PtRKUTBBF4JXXhYnytieFdUIbVR93g"                    
                )
        

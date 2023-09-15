class FakeHTTPConnection:
    def __init__(self, response_data):
        pass
    
    def request(self, *args):
        pass
    
    def getresponse(self):
        return FakeHTTPResponse()
    
class FakeHTTPResponse:
    def __init__(self, status: int, data):
        self.status = status
        self.data = data
        
def test_
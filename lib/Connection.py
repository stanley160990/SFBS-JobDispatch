import redis

class Connection(object):
    def __init__(self, args1, args2, args3, args4=''):
        self.host = args1
        self.port = args2
        self.password = args3
        self.database = args4
    
    def redis_connect(self):
        r = redis.Redis(host=self.host, port=self.port, password=self.password,decode_responses=True)

        return r
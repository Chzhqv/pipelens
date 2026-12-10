"""Stand-in for the requests package: every order is "shipped", no network."""


class HTTPError(Exception):
    pass


class Response:
    status_code = 200

    def __init__(self, url):
        self.url = url

    def raise_for_status(self):
        return None

    def json(self):
        return {"order": self.url.rstrip("/").rsplit("/", 1)[-1], "status": "shipped"}


def get(url, **kwargs):
    return Response(url)

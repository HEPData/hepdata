import json
import socket
from urllib.request import urlopen

from flask import Flask, jsonify

from tests.e2e.live_server import ThreadedLiveServer


def create_app():
    app = Flask(__name__)

    @app.route("/health")
    def health():
        return jsonify(status="ok")

    return app


def test_threaded_live_server_serves_http_and_selects_a_port():
    server = ThreadedLiveServer(create_app(), "127.0.0.1", 0, 5)

    try:
        server.start()

        assert server.port != 0
        assert server.url() == "http://127.0.0.1:{}".format(server.port)
        with urlopen(server.url("/health"), timeout=2) as response:
            assert response.status == 200
            assert json.loads(response.read()) == {"status": "ok"}
    finally:
        server.stop()

    assert not server._thread.is_alive()


def test_threaded_live_server_can_restart_after_releasing_its_port():
    server = ThreadedLiveServer(create_app(), "127.0.0.1", 0, 5)

    try:
        server.start()
        port = server.port
        server.start()
        assert server.port == port

        server.stop()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))

        server.start()
        assert server.port == port
        with urlopen(server.url("/health"), timeout=2) as response:
            assert response.status == 200
    finally:
        server.stop()
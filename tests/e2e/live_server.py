import socket
import threading
import time

from werkzeug.serving import make_server


class ThreadedLiveServer:
    """Run a Flask application in a threaded Werkzeug server."""

    def __init__(self, app, host, port, wait, clean_stop=False):
        self.app = app
        self.host = host
        self.port = port
        self.wait = wait
        self.clean_stop = clean_stop
        self._server = None
        self._thread = None

    def start(self):
        """Start the server in a background thread."""
        if self._thread and self._thread.is_alive():
            return

        self._server = make_server(
            self.host, self.port, self.app, threaded=True
        )
        self.port = self._server.server_port
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="hepdata-live-server",
            daemon=True,
        )
        self._thread.start()

        deadline = time.monotonic() + self.wait
        while True:
            if not self._thread.is_alive():
                self.stop()
                raise RuntimeError("The live server stopped during startup.")
            try:
                with socket.create_connection((self.host, self.port), timeout=0.1):
                    return
            except OSError:
                if time.monotonic() >= deadline:
                    self.stop()
                    raise RuntimeError(
                        "Failed to start the server after {!s} seconds.".format(
                            self.wait
                        )
                    )
                time.sleep(0.01)

    def url(self, url=""):
        """Return a URL using the configured host and bound port."""
        return "http://{host!s}:{port!s}{url!s}".format(
            host=self.host, port=self.port, url=url
        )

    def stop(self):
        """Stop the server and wait for its serving thread to exit."""
        server = self._server
        if server is None:
            return

        try:
            if self._thread and self._thread.is_alive():
                server.shutdown()
                self._thread.join(timeout=max(self.wait, 1))
        finally:
            server.server_close()
            self._server = None

        if self._thread and self._thread.is_alive():
            raise RuntimeError("The live server thread did not stop.")

    def __repr__(self):
        return "<ThreadedLiveServer listening at %s>" % self.url()
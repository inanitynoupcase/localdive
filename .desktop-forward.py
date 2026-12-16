"""Forward 127.0.0.1:<port> to the remote test model server and add its key.

Standard library only, so it runs on any test machine. localdive then sees a normal local Ollama.
Environment: E2E_URL (https://host), E2E_KEY. Usage: python forward.py [port]
"""

import http.client
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
from urllib.parse import urlsplit

TARGET = urlsplit(os.environ["E2E_URL"])
KEY = os.environ["E2E_KEY"]
LOG = os.environ.get("E2E_FORWARD_LOG")
SKIP = {"host", "connection", "transfer-encoding", "content-length", "keep-alive", "authorization"}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _forward(self) -> None:
        started = time.monotonic()
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        headers = {k: v for k, v in self.headers.items() if k.lower() not in SKIP}
        headers["X-E2E-Key"] = KEY
        status = 502
        for attempt in range(3):
            make = http.client.HTTPSConnection if TARGET.scheme == "https" else http.client.HTTPConnection
            connection = make(TARGET.netloc, timeout=600)
            try:
                connection.request(self.command, self.path, body=body or None, headers=headers)
                response = connection.getresponse()
                data = response.read()
                status = response.status
                if status in {502, 503, 504} and attempt < 2:
                    time.sleep(1 + attempt)
                    continue
                self.send_response(status)
                for key, value in response.getheaders():
                    if key.lower() not in {"connection", "transfer-encoding", "content-length", "keep-alive"}:
                        self.send_header(key, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                break
            except (OSError, http.client.HTTPException) as exc:
                if attempt == 2:
                    message = f"forwarder: {type(exc).__name__}".encode()
                    self.send_response(502)
                    self.send_header("Content-Length", str(len(message)))
                    self.end_headers()
                    self.wfile.write(message)
            finally:
                connection.close()
        if LOG:
            with open(LOG, "a", encoding="utf-8") as stream:
                stream.write(f"{self.command} {self.path} {status} {time.monotonic() - started:.2f}s\n")

    do_GET = do_POST = do_HEAD = do_DELETE = _forward

    def log_message(self, *args: object) -> None:
        return


class Server(ThreadingHTTPServer):
    def server_bind(self) -> None:
        # The standard server looks up its own host name here, and macOS then asks for access to the local network.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 11434
    Server(("127.0.0.1", port), Handler).serve_forever()

"""Private TCP relay for Chrome's loopback-only CDP listener.

Run in the Chrome container's network namespace, binding ONLY the private
Docker bridge IP, never a published host port.
"""
import argparse
import select
import socket
import socketserver


class RelayHandler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            with socket.create_connection(("127.0.0.1", 9222), timeout=10) as upstream:
                upstream.settimeout(None)
                peers = {self.request: upstream, upstream: self.request}
                while True:
                    ready, _, _ = select.select(list(peers), [], [], 3600)
                    if not ready:
                        return
                    for source in ready:
                        block = source.recv(65536)
                        if not block:
                            return
                        peers[source].sendall(block)
        except (ConnectionError, OSError):
            return


class RelayServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("private_ip")
    args = parser.parse_args()
    with RelayServer((args.private_ip, 9223), RelayHandler) as relay:
        relay.serve_forever()

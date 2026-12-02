"""HTTPS transport with DNS validation and IP-pinned TLS (no second DNS lookup)."""

import http.client
import socket
import ssl
import httpx
from .urls import public_addresses


class PinnedTransport(httpx.BaseTransport):
    def __init__(self, before_write=None):
        self.before_write = before_write or (lambda: True)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        ip = public_addresses(host)[0]

        class PinnedConnection(http.client.HTTPSConnection):
            def connect(self):
                raw = socket.create_connection((ip, 443), timeout=15)
                try:
                    self.sock = ssl.create_default_context().wrap_socket(
                        raw, server_hostname=host
                    )
                except BaseException:
                    raw.close()
                    raise

        conn = PinnedConnection(host, timeout=15)
        try:
            conn.connect()
            if request.method not in ("GET", "HEAD") and not self.before_write():
                raise ValueError("执行窗口结束或账号锁失效，未发送写请求")
            conn.request(
                request.method,
                request.url.raw_path.decode(),
                request.read(),
                dict(request.headers),
            )
            response = conn.getresponse()
            # Bound response memory; forum pages should be substantially smaller.
            content = response.read(8 * 1024 * 1024 + 1)
            if len(content) > 8 * 1024 * 1024:
                raise ValueError("站点响应过大")
            return httpx.Response(
                response.status,
                headers=response.getheaders(),
                content=content,
                request=request,
            )
        finally:
            conn.close()

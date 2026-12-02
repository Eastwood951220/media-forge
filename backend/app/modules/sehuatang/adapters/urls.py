import ipaddress
import socket
from urllib.parse import urlsplit
from ..schemas import AccountCreate, board_id


def validate_target(url: str, base_url: str) -> str:
    AccountCreate.valid_base(base_url)
    u, b = urlsplit(url), urlsplit(base_url)
    if (
        u.scheme != "https"
        or u.hostname != b.hostname
        or u.port not in (None, 443)
        or u.username
        or u.password
        or "\\" in url
    ):
        raise ValueError("拒绝不安全的站点地址")
    return url


def normalize_board(value: str, base_url: str) -> str:
    if not value.strip().isdecimal():
        validate_target(value, base_url)
    return board_id(value)


def public_addresses(host: str) -> list[str]:
    addresses = list(
        dict.fromkeys(
            row[4][0] for row in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        )
    )
    if not addresses or any(not ipaddress.ip_address(x).is_global for x in addresses):
        raise ValueError("拒绝非公网目标地址")
    return addresses

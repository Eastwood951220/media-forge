"""MetaTube HTTP protocol, independent of local scraping and file storage."""
from __future__ import annotations

import re
from urllib.parse import quote
from types import TracebackType

import httpx

TIMEOUT = httpx.Timeout(30.0)
PROVIDERS_TIMEOUT = httpx.Timeout(8.0)
PROVIDER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _data(response: httpx.Response) -> object:
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or "data" not in payload:
        raise ValueError("MetaTube 返回格式无效")
    return payload["data"]


class MetaTubeClient:
    def __init__(
        self, base_url: str, token: str = "", *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.transport = transport
        self._client: httpx.Client | None = None

    def __enter__(self) -> MetaTubeClient:
        self._client = httpx.Client(timeout=TIMEOUT, transport=self.transport)
        self._client.__enter__()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None,
        exc_value: BaseException | None, traceback: TracebackType | None,
    ) -> None:
        if self._client is not None:
            self._client.__exit__(exc_type, exc_value, traceback)
            self._client = None

    def _get(
        self, path: str, *, params: dict[str, str] | None = None,
        timeout: httpx.Timeout = TIMEOUT,
    ) -> object:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        if self._client is not None:
            return _data(self._client.get(f"{self.base_url}{path}", params=params, headers=headers, timeout=timeout))
        with httpx.Client(timeout=TIMEOUT, transport=self.transport) as client:
            return _data(client.get(f"{self.base_url}{path}", params=params, headers=headers, timeout=timeout))

    def list_movie_providers(self) -> list[str]:
        if not self.base_url:
            return []
        data = self._get("/v1/providers", timeout=PROVIDERS_TIMEOUT)
        if not isinstance(data, dict) or not isinstance(data.get("movie_providers"), dict):
            raise ValueError("MetaTube 影片来源列表格式无效")
        return sorted(
            (name for name in data["movie_providers"] if PROVIDER_PATTERN.fullmatch(name)),
            key=str.casefold,
        )

    def search_movies(self, code: str, provider: str) -> list:
        data = self._get("/v1/movies/search", params={
            "q": code, "provider": provider, "fallback": "false",
        })
        if not isinstance(data, list):
            raise ValueError("MetaTube 搜索结果格式无效")
        return data

    def get_movie(self, provider: str, movie_id: str) -> object:
        return self._get(
            f"/v1/movies/{quote(provider, safe='')}/{quote(movie_id, safe='')}",
            params={"lazy": "true"},
        )

    def image_url(self, kind: str, provider: str, movie_id: str) -> str:
        return (
            f"{self.base_url}/v1/images/{kind}/"
            f"{quote(provider, safe='')}/{quote(movie_id, safe='')}"
        )

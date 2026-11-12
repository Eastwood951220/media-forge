"""External service contracts usable without importing the backend."""

import json

import httpx
import pytest


def test_strm_accepts_explicit_service_settings_and_redacts_errors():
    from shared.integrations.strm.client import run_strm_generation

    def respond(request):
        assert request.method == "POST"
        assert request.url.path == "/api/sync/path/start"
        assert request.url.params["api_key"] == "secret"
        assert json.loads(request.content) == {"id": 7}
        return httpx.Response(503, text="secret unavailable")

    result = run_strm_generation(
        "https://strm.example/", "secret", 7, transport=httpx.MockTransport(respond),
    )
    assert not result.success
    assert result.status_code == 503
    assert "secret" not in result.message


def test_metatube_exposes_raw_search_detail_and_image_urls():
    from shared.integrations.metatube.client import MetaTubeClient

    def respond(request):
        if request.url.path == "/v1/providers":
            return httpx.Response(200, json={"data": {
                "movie_providers": {"MGS": "url", "FANZA": "url", "bad/name": "url"},
            }})
        assert request.headers["Authorization"] == "Bearer secret"
        if request.url.path.endswith("/search"):
            assert dict(request.url.params) == {"q": "ADN-784", "provider": "FANZA", "fallback": "false"}
            return httpx.Response(200, json={"data": [{"id": "a/b", "number": "ADN-785"}]})
        assert request.url.raw_path.startswith(b"/v1/movies/FANZA/a%2Fb?")
        assert request.url.params["lazy"] == "true"
        return httpx.Response(200, json={"data": {"number": "ADN-785"}})

    client = MetaTubeClient("https://metatube.example/", "secret", transport=httpx.MockTransport(respond))
    assert client.list_movie_providers() == ["FANZA", "MGS"]
    # Exact number matching belongs to backend, not the transport client.
    assert client.search_movies("ADN-784", "FANZA")[0]["number"] == "ADN-785"
    assert client.get_movie("FANZA", "a/b")["number"] == "ADN-785"
    assert client.image_url("primary", "FANZA", "a/b") == "https://metatube.example/v1/images/primary/FANZA/a%2Fb"


@pytest.mark.parametrize("payload", [{}, {"data": "invalid"}])
def test_metatube_rejects_invalid_search_responses(payload):
    from shared.integrations.metatube.client import MetaTubeClient

    client = MetaTubeClient("https://metatube.example", transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=payload),
    ))
    with pytest.raises(ValueError):
        client.search_movies("ADN-784", "FANZA")


def test_jellyfin_queries_are_not_bound_to_a_root_user_or_movies():
    from shared.integrations.jellyfin.client import JellyfinClient

    def respond(request):
        assert request.headers["Authorization"] == 'MediaBrowser Token="secret"'
        assert request.url.params["userId"] == "someone"
        assert request.url.params["includeItemTypes"] == "Episode"
        assert request.url.params["fields"] == "Path"
        assert request.url.params["startIndex"] == "20"
        assert request.url.params["limit"] == "10"
        return httpx.Response(200, json={"Items": [], "TotalRecordCount": 0})

    client = JellyfinClient("https://jellyfin.example", "secret", transport=httpx.MockTransport(respond))
    assert client.get_items("someone", 20, 10, item_types="Episode", fields="Path")["Items"] == []


def test_metatube_session_preserves_cookies_and_transport_until_lookup_finishes():
    from shared.integrations.metatube.client import MetaTubeClient

    class SessionTransport(httpx.BaseTransport):
        closed = False

        def handle_request(self, request):
            assert not self.closed, "transport closed before detail lookup"
            if request.url.path.endswith("/search"):
                return httpx.Response(200, json={"data": [{"id": "abc"}]}, headers={
                    "Set-Cookie": "session=lookup; Path=/",
                })
            assert request.headers["Cookie"] == "session=lookup"
            return httpx.Response(200, json={"data": {"id": "abc"}})

        def close(self):
            self.closed = True

    transport = SessionTransport()
    with MetaTubeClient("https://metatube.example", transport=transport) as client:
        assert client.search_movies("ADN-784", "FANZA")[0]["id"] == "abc"
        assert client.get_movie("FANZA", "abc")["id"] == "abc"
        assert not transport.closed
    assert transport.closed

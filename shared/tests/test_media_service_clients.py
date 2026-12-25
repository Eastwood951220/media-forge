"""External service contracts usable without importing the backend."""

import json

import httpx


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

import httpx
import pytest

from backend.app.modules.jellyfin.client import JellyfinClient, JellyfinError


def test_client_reads_libraries_and_root_with_supported_authorization() -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.headers.get("Authorization") != 'MediaBrowser Token="secret-key"':
            return httpx.Response(401)
        if request.url.path == "/Library/VirtualFolders":
            return httpx.Response(200, json=[{"Name": "日本", "ItemId": "lib-1", "Locations": ["/media"]}])
        if request.url.path == "/Users":
            return httpx.Response(200, json=[{"Id": "user-1", "Name": "root"}])
        return httpx.Response(404)

    client = JellyfinClient("http://jellyfin:8096/", "secret-key", transport=httpx.MockTransport(handler))
    assert client.get_virtual_folders()[0]["ItemId"] == "lib-1"
    assert client.get_root_user_id() == "user-1"
    assert all(req.headers["Authorization"] == 'MediaBrowser Token="secret-key"' for req in requests)
    assert all("secret-key" not in str(req.url) for req in requests)


def test_client_reports_missing_root_and_http_failure_without_key() -> None:
    client = JellyfinClient(
        "http://jellyfin:8096", "secret-key",
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=[{"Id": "other", "Name": "admin"}])),
    )
    with pytest.raises(JellyfinError, match="root"):
        client.get_root_user_id()

    denied = JellyfinClient(
        "http://jellyfin:8096", "secret-key",
        transport=httpx.MockTransport(lambda _request: httpx.Response(401, text="secret-key denied")),
    )
    with pytest.raises(JellyfinError) as error:
        denied.get_virtual_folders()
    assert "secret-key" not in str(error.value)


def test_backend_client_preserves_movie_watch_sync_query() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/Items"
        assert dict(request.url.params) == {
            "userId": "root-id", "startIndex": "200", "limit": "200",
            "recursive": "true", "includeItemTypes": "Movie",
            "fields": "Path", "enableUserData": "true",
        }
        return httpx.Response(200, json={"Items": [], "TotalRecordCount": 200})

    client = JellyfinClient("http://jellyfin:8096", "secret-key", transport=httpx.MockTransport(handler))
    assert client.get_items("root-id", 200, 200)["Items"] == []


@pytest.mark.parametrize("item_status", [200, 404, 503])
def test_delete_item_check_distinguishes_missing_and_unavailable(item_status):
    def handler(request):
        if request.url.path == "/System/Info":
            return httpx.Response(200, json={"Id": "server"})
        if request.url.path == "/Users":
            return httpx.Response(200, json=[{"Id": "root-id", "Name": "root"}])
        assert request.url.path == "/Items/item"
        assert request.url.params["userId"] == "root-id"
        return httpx.Response(item_status, json={"Id": "item"})

    client = JellyfinClient("http://jellyfin:8096", "secret-key", transport=httpx.MockTransport(handler))
    assert client.get_server_id() == "server"
    if item_status == 503:
        with pytest.raises(JellyfinError):
            client.item_exists("item")
    else:
        assert client.item_exists("item") is (item_status == 200)

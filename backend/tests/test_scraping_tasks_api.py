import pytest


@pytest.mark.parametrize("method, path", [
    ("POST", "/tasks"), ("GET", "/tasks"), ("GET", "/tasks/123"),
    ("POST", "/tasks/123/cancel"), ("POST", "/tasks/123/retry"),
    ("GET", "/tasks/items/123"),
])
def test_retired_task_api_is_unavailable(client, auth_headers, method, path):
    assert client.request(method, "/api/scraping" + path, headers=auth_headers).status_code == 404

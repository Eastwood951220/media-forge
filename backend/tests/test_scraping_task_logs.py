def test_item_logs_are_not_exposed(client, auth_headers):
    response = client.get("/api/scraping/tasks/items/123/logs", headers=auth_headers)
    assert response.status_code == 404

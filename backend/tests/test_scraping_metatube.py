def test_no_provider_lookup_or_token_reveal(client, auth_headers):
    assert client.get("/api/scraping/metatube/providers", headers=auth_headers).status_code == 404
    assert client.post("/api/scraping/config/secrets/metatube_token", headers=auth_headers).status_code == 422

from http import HTTPStatus

from shared.database.models.content import Movie


def test_javbus_cover_uses_site_referer_for_authenticated_movie(
    client, db_session, auth_headers, monkeypatch,
) -> None:
    movie = Movie(
        code="AAA-001",
        source_url="https://www.javbus.com/AAA-001",
        cover="https://www.javbus.com/pics/cover/test_b.jpg",
    )
    db_session.add(movie)
    db_session.commit()
    requested = {}

    def fake_fetch(url, *, referer, transport):
        requested.update(url=url, referer=referer)
        return b"\xff\xd8\xff\xd9"

    monkeypatch.setattr("backend.app.modules.content.movies.router._fetch_artwork", fake_fetch, raising=False)
    url = f"/api/content/movies/{movie.id}/javbus-cover"
    assert client.get(url).status_code == HTTPStatus.UNAUTHORIZED
    response = client.get(url, headers=auth_headers)

    assert response.status_code == HTTPStatus.OK
    assert response.headers["content-type"].startswith("image/jpeg")
    assert response.content == b"\xff\xd8\xff\xd9"
    assert requested == {
        "url": "https://www.javbus.com/pics/cover/test_b.jpg",
        "referer": "https://www.javbus.com/",
    }


def test_javbus_cover_rejects_untrusted_cover_urls(
    client, db_session, auth_headers, monkeypatch,
) -> None:
    movie = Movie(code="AAA-002", source_url="https://www.javbus.com/AAA-002", cover="http://127.0.0.1/private")
    db_session.add(movie)
    db_session.commit()
    monkeypatch.setattr("backend.app.modules.content.movies.router._fetch_artwork", lambda *args, **kwargs: None, raising=False)

    response = client.get(f"/api/content/movies/{movie.id}/javbus-cover", headers=auth_headers)

    assert response.status_code == HTTPStatus.NOT_FOUND

    movie.cover = "https://www.javbus.com:bad/pics/cover/test_b.jpg"
    db_session.commit()
    assert client.get(f"/api/content/movies/{movie.id}/javbus-cover", headers=auth_headers).status_code == HTTPStatus.NOT_FOUND

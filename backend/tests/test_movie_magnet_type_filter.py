from http import HTTPStatus

from shared.database.models.content import Movie, MovieMagnet


def test_movie_list_filters_magnets_by_sub_cracked_and_both(client, db_session, auth_headers) -> None:
    magnets = {
        "SUB": [(True, [])],
        "CRACKED": [(False, ["破解"])],
        "BOTH": [(True, []), (False, ["破解"])],
        "BOTH_SAME": [(True, ["破解"])],
        "NEITHER": [(False, [])],
        "NONE": [],
        "EMPTY_LINK": [(True, ["破解"])],
        "WHITESPACE_LINK": [(True, ["破解"])],
    }
    for code, qualities in magnets.items():
        movie = Movie(code=code, source_url=f"https://example.test/{code}")
        db_session.add(movie)
        db_session.flush()
        for index, (has_sub, tags) in enumerate(qualities):
            magnet_url = f"magnet:?xt=urn:btih:{code}{index}"
            if code == "EMPTY_LINK":
                magnet_url = ""
            elif code == "WHITESPACE_LINK":
                magnet_url = "   "
            db_session.add(MovieMagnet(
                movie_id=movie.id,
                dedupe_key=f"{code}-{index}",
                magnet_url=magnet_url,
                has_chinese_sub=has_sub,
                tags=tags,
            ))
    db_session.commit()

    expected = {
        "chinese_sub": {"SUB", "BOTH", "BOTH_SAME"},
        "cracked": {"CRACKED", "BOTH", "BOTH_SAME"},
        "both": {"BOTH", "BOTH_SAME"},
    }
    for magnet_type, codes in expected.items():
        response = client.get(f"/api/content/movies?magnet_type={magnet_type}", headers=auth_headers)
        assert response.status_code == HTTPStatus.OK
        assert response.json()["total"] == len(codes)
        assert {row["code"] for row in response.json()["rows"]} == codes

    page = client.get("/api/content/movies?magnet_type=chinese_sub&page=2&limit=1", headers=auth_headers)
    assert page.json()["total"] == 3
    assert len(page.json()["rows"]) == 1


def test_movie_list_rejects_unknown_magnet_type(client, auth_headers) -> None:
    response = client.get("/api/content/movies?magnet_type=unknown", headers=auth_headers)
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

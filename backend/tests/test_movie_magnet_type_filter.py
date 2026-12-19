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


def test_ltx_filter_accepts_legacy_names_and_magnet_tags_not_movie_tags(client, db_session, auth_headers):
    variants = [
        ("NAME", "[ltx] Example", [], "link"),
        ("TAG", "Example", ["LTX破解"], "link"),
        ("CATEGORY_ONLY", "Example", [], "link"),
        ("NO_URL", "[LTX] Example", [], " "),
    ]
    for code, name, tags, url in variants:
        movie = Movie(code=code, source_url=f"https://example.test/{code}", tags=["LTX破解"])
        db_session.add(movie)
        db_session.flush()
        db_session.add(MovieMagnet(movie_id=movie.id, dedupe_key=code, name=name, tags=tags, magnet_url=url))
    db_session.commit()
    response = client.get("/api/content/movies?magnet_type=ltx", headers=auth_headers)
    assert response.status_code == HTTPStatus.OK
    assert {row["code"] for row in response.json()["rows"]} == {"NAME", "TAG"}


def test_ltx_filter_postgresql_statement_matches_magnet_metadata():
    from sqlalchemy.dialects import postgresql
    from backend.app.modules.content.movies.filters import MovieListFilters
    from backend.app.modules.content.movies.sql_builder import build_movie_list_statement

    statement = build_movie_list_statement(
        MovieListFilters(magnet_type="ltx"), sort_by="code", sort_order=1, dialect_name="postgresql"
    )
    compiled = statement.compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert "movie_magnets.name ILIKE" in sql
    assert "array_to_string(movie_magnets.tags" in sql
    assert "btrim(movie_magnets.magnet_url)" in sql
    assert "%ltx%" in compiled.params.values()


def test_old_magnets_with_subtitle_suffixes_are_filterable(client, db_session, auth_headers):
    movie_ids = {}
    for suffix in ("UC", "C", "U", "CD1"):
        movie = Movie(code=suffix, source_url=f"https://example.test/{suffix}")
        db_session.add(movie)
        db_session.flush()
        movie_ids[suffix] = movie.id
        db_session.add(MovieMagnet(
            movie_id=movie.id, dedupe_key=suffix, name=f"SDDE-777-{suffix}.LTX.torrent",
            tags=["高清"], magnet_url="magnet:?xt=urn:btih:example", has_chinese_sub=False,
        ))
    db_session.commit()
    response = client.get("/api/content/movies?magnet_type=chinese_sub", headers=auth_headers)
    assert response.status_code == HTTPStatus.OK
    assert {row["code"] for row in response.json()["rows"]} == {"UC", "C"}
    for suffix, movie_id in movie_ids.items():
        detail = client.get(f"/api/content/movies/{movie_id}", headers=auth_headers)
        assert detail.status_code == HTTPStatus.OK
        assert detail.json()["data"]["magnets"][0]["has_chinese_sub"] is (suffix in {"UC", "C"})


def test_subtitle_suffix_filter_postgresql_statement_matches_legacy_names():
    from sqlalchemy.dialects import postgresql
    from backend.app.modules.content.movies.filters import MovieListFilters
    from backend.app.modules.content.movies.sql_builder import build_movie_list_statement
    from shared.common.magnet_variants import CHINESE_SUFFIX_PATTERN

    statement = build_movie_list_statement(
        MovieListFilters(magnet_type="chinese_sub"), sort_by="code", sort_order=1, dialect_name="postgresql"
    )
    compiled = statement.compile(dialect=postgresql.dialect())
    assert "movie_magnets.name ~*" in str(compiled)
    assert CHINESE_SUFFIX_PATTERN in compiled.params.values()

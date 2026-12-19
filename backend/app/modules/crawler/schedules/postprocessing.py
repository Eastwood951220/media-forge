"""Rules for this schedule execution's saved movies, independent of library pagination."""
from backend.app.modules.crawler.schedules.schemas import PostprocessConfig
from backend.app.modules.content.movies.fallback import movie_matches
from backend.app.modules.content.movies.filters import MovieListFilters
from backend.app.modules.content.movies.storage_status import normalized_movie_storage_status


def filter_movies(movies, rules: PostprocessConfig):
    kind = rules.magnet_type
    if rules.require_chinese_sub and kind != "ltx":
        kind = "both" if kind in {"cracked", "both"} else "chinese_sub"
    filters = MovieListFilters(rating_min=rules.min_rating, magnet_type=kind, actors_count_max=rules.max_actors)
    return [movie for movie in movies
            if (not rules.only_unstored or normalized_movie_storage_status(movie) == "not_stored")
            and movie_matches(movie, filters)
            and (not rules.require_chinese_sub or kind != "ltx"
                 or movie_matches(movie, MovieListFilters(magnet_type="chinese_sub")))]


def workflow_snapshot(schedule):
    return {"enabled": schedule.auto_storage_enabled, "rules": dict(schedule.postprocess_config or {}),
            "storage_mode": schedule.storage_mode, "selected_storage_location": schedule.selected_storage_location}

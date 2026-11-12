"""Media Forge user selection and movie-query policy for Jellyfin."""
from __future__ import annotations

from shared.integrations.jellyfin.client import JellyfinClient as _JellyfinClient, JellyfinError


class JellyfinClient(_JellyfinClient):
    def get_root_user_id(self) -> str:
        for user in self.get_users():
            if isinstance(user, dict) and user.get("Name") == "root" and user.get("Id"):
                return str(user["Id"])
        raise JellyfinError("Jellyfin 中未找到 root 用户")

    def get_items(self, user_id: str, start: int, limit: int) -> dict:
        return super().get_items(user_id, start, limit, item_types="Movie", fields="Path")

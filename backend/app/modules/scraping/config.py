from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from pydantic import ValidationError

from backend.app.modules.scraping.schemas import (
    DEFAULT_MEDIA_ROOT,
    DEFAULT_METADATA_SOURCES,
    ScrapingConfig,
    ScrapingConfigResponse,
    ScrapingConfigUpdate,
)
from backend.app.modules.scraping.metatube import is_metatube_source
from shared.runtime_config import RuntimeConfigPaths


def mask_token(token: str) -> str:
    if not token:
        return ""
    if len(token) < 8:
        return "****"
    return f"{'*' * 12}{token[-4:]}"


def is_masked_token(token: str) -> bool:
    if not token:
        return False
    prefix = token[:-4] if len(token) > 4 else token
    return len(prefix) >= 4 and set(prefix) == {"*"}


def _serialize_value(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    if "\n" in text or "\r" in text:
        raise ValueError("刮削配置值不能包含换行")
    if not text or any(char.isspace() for char in text) or "#" in text:
        return json.dumps(text, ensure_ascii=False)
    return text


def _normalize_base_url(value: str) -> str:
    normalized = value.strip().rstrip("/")
    if normalized and not normalized.startswith(("http://", "https://")):
        raise ValueError("外部服务地址必须以 http:// 或 https:// 开头")
    return normalized


def _coerce_directory_id(value: str | None) -> int | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        parsed = int(text)
    except ValueError:
        return None
    return parsed if parsed >= 1 else None


def _coerce_delay(value: str | None) -> int:
    text = (value or "").strip()
    try:
        parsed = int(text)
    except ValueError:
        return 30
    return parsed if 10 <= parsed <= 3600 else 30


def _normalize_media_root(value: str | None) -> str:
    text = str(value or "").strip().rstrip("/")
    if not text.startswith("/") or text == "" or text == "/":
        raise ValueError("媒体库根路径必须是 / 开头的绝对路径")
    return text


def _normalize_scrape_root(value: str | None) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    path = Path(text)
    if not path.is_absolute():
        raise ValueError("刮削目录必须是绝对路径")
    if path.parent == path:
        raise ValueError("刮削目录不能是文件系统根目录")
    if not path.is_dir():
        raise ValueError("刮削目录不存在或不是文件夹")
    return str(path)


def normalize_metadata_sources(items: object) -> list[str]:
    if not isinstance(items, list):
        return list(DEFAULT_METADATA_SOURCES)
    legacy = {"javbus": "metatube:JavBus", "fanza": "metatube:FANZA"}
    sources = []
    for item in items:
        source = legacy.get(str(item), str(item))
        if is_metatube_source(source) and source not in sources:
            sources.append(source)
    return sources or list(DEFAULT_METADATA_SOURCES)


def _parse_metadata_sources(raw: object) -> list[str]:
    try:
        parsed = json.loads(str(raw or ""))
    except (TypeError, ValueError):
        return list(DEFAULT_METADATA_SOURCES)
    return normalize_metadata_sources(parsed)


def _safe_media_root(raw: object) -> str:
    text = str(raw or "").strip().rstrip("/")
    if not text.startswith("/") or text == "/":
        return DEFAULT_MEDIA_ROOT
    return text


def _parse_bool(raw: object) -> bool:
    return str(raw or "").lower() in {"1", "true", "yes", "on"}


def _parse_weekdays(raw: object) -> list[int]:
    try:
        parsed = json.loads(str(raw or "[]"))
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _validate_jellyfin_schedule(config: dict[str, Any]) -> None:
    kind = config["jellyfin_watch_sync_schedule_type"]
    time_of_day = config["jellyfin_watch_sync_time_of_day"]
    weekdays = config["jellyfin_watch_sync_weekdays"]
    if kind not in {"daily", "weekly"}:
        raise ValueError("Jellyfin 同步周期只能是每日或每周")
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time_of_day):
        raise ValueError("Jellyfin 同步时间必须是 HH:mm")
    if not isinstance(weekdays, list) or any(not isinstance(day, int) or day < 0 or day > 6 for day in weekdays):
        raise ValueError("Jellyfin 同步星期无效")
    if config["jellyfin_watch_sync_enabled"] and kind == "weekly" and not weekdays:
        raise ValueError("每周同步至少选择一天")


class ScrapingConfigService:
    """Read and write scraping settings in a dotenv style file."""

    def __init__(self, config_file: Path | None = None) -> None:
        from shared.settings_store import SettingsStore
        self.store = SettingsStore() if config_file is None else None
        if config_file is None:
            config_file = RuntimeConfigPaths.from_env().config_dir / "scraping.conf"
        self.config_file = config_file

    def get_public_config(self) -> dict[str, Any]:
        return self._public_config(self.get_raw_config())

    def get_raw_config(self) -> dict[str, Any]:
        defaults = ScrapingConfig().model_dump()
        if self.store is not None:
            return ScrapingConfig(**{**defaults, **self.store.read("scraping")}).model_dump()
        if not self.config_file.exists():
            return defaults

        parsed = dotenv_values(self.config_file, interpolate=False)
        values = dict(defaults)
        values["base_url"] = str(parsed.get("base_url") or "").strip()
        values["api_key"] = str(parsed.get("api_key") or "")
        values["directory_id"] = _coerce_directory_id(parsed.get("directory_id"))
        values["trigger_delay_seconds"] = _coerce_delay(parsed.get("trigger_delay_seconds"))
        values["scrape_root"] = str(parsed.get("scrape_root") or "").strip()
        values["media_root"] = _safe_media_root(parsed.get("media_root"))
        values["metadata_sources"] = _parse_metadata_sources(parsed.get("metadata_sources"))
        values["metatube_url"] = str(parsed.get("metatube_url") or "").strip()
        values["metatube_token"] = str(parsed.get("metatube_token") or "")
        values["jellyfin_base_url"] = str(parsed.get("jellyfin_base_url") or "").strip()
        values["jellyfin_api_key"] = str(parsed.get("jellyfin_api_key") or "")
        values["jellyfin_delete_media_root"] = str(parsed.get("jellyfin_delete_media_root") or "").strip()
        values["jellyfin_delete_webhook_enabled"] = _parse_bool(parsed.get("jellyfin_delete_webhook_enabled"))
        values["jellyfin_delete_webhook_secret"] = str(parsed.get("jellyfin_delete_webhook_secret") or "")
        values["jellyfin_auto_refresh_enabled"] = _parse_bool(parsed.get("jellyfin_auto_refresh_enabled"))
        values["jellyfin_watch_sync_enabled"] = _parse_bool(parsed.get("jellyfin_watch_sync_enabled"))
        values["jellyfin_watch_sync_schedule_type"] = str(parsed.get("jellyfin_watch_sync_schedule_type") or "daily")
        values["jellyfin_watch_sync_time_of_day"] = str(parsed.get("jellyfin_watch_sync_time_of_day") or "03:00")
        values["jellyfin_watch_sync_weekdays"] = _parse_weekdays(parsed.get("jellyfin_watch_sync_weekdays"))
        try:
            return ScrapingConfig(**values).model_dump()
        except ValidationError:
            values["media_root"] = DEFAULT_MEDIA_ROOT
            values["metadata_sources"] = list(DEFAULT_METADATA_SOURCES)
            return ScrapingConfig(**values).model_dump()

    def update_config(
        self,
        body: ScrapingConfigUpdate | Mapping[str, Any],
    ) -> dict[str, Any]:
        current = self.get_raw_config()
        if hasattr(body, "model_dump"):
            incoming = body.model_dump(exclude_unset=True)
        else:
            incoming = dict(body)

        if incoming.get("trigger_delay_seconds") is None:
            incoming.pop("trigger_delay_seconds", None)
        if "base_url" in incoming:
            incoming["base_url"] = _normalize_base_url(str(incoming.get("base_url") or ""))
        if "metatube_url" in incoming:
            incoming["metatube_url"] = _normalize_base_url(str(incoming.get("metatube_url") or ""))
        if "jellyfin_base_url" in incoming:
            incoming["jellyfin_base_url"] = _normalize_base_url(str(incoming.get("jellyfin_base_url") or ""))
        if "scrape_root" in incoming:
            incoming["scrape_root"] = _normalize_scrape_root(incoming.get("scrape_root"))
        if "media_root" in incoming:
            incoming["media_root"] = _normalize_media_root(incoming.get("media_root"))
        if "metadata_sources" in incoming:
            sources = [str(item) for item in (incoming.get("metadata_sources") or [])]
            unknown = [item for item in sources if not is_metatube_source(item)]
            if unknown:
                raise ValueError(f"不支持的元数据源: {', '.join(unknown)}")
            if not sources:
                raise ValueError("元数据源不能为空")
            if len(sources) != len(set(sources)):
                raise ValueError("元数据源不能重复")
            incoming["metadata_sources"] = sources
        if "api_key" in incoming:
            key = str(incoming.get("api_key") or "")
            incoming["api_key"] = current.get("api_key", "") if not key or is_masked_token(key) else key
        if "metatube_token" in incoming:
            token = str(incoming.get("metatube_token") or "")
            incoming["metatube_token"] = current.get("metatube_token", "") if not token or is_masked_token(token) else token
        if "jellyfin_api_key" in incoming:
            token = str(incoming.get("jellyfin_api_key") or "")
            incoming["jellyfin_api_key"] = current.get("jellyfin_api_key", "") if not token or is_masked_token(token) else token

        if "jellyfin_delete_media_root" in incoming:
            root = str(incoming.get("jellyfin_delete_media_root") or "").strip()
            if root:
                from pathlib import PurePosixPath
                path = PurePosixPath(root)
                if path.anchor != "/" or path == PurePosixPath("/") or ".." in path.parts or "\\" in root or "\x00" in root:
                    raise ValueError("Jellyfin 媒体根目录须为安全的绝对目录")
                root = str(path)
            incoming["jellyfin_delete_media_root"] = root
        if "jellyfin_delete_webhook_secret" in incoming:
            token = str(incoming.get("jellyfin_delete_webhook_secret") or "").strip()
            incoming["jellyfin_delete_webhook_secret"] = current.get("jellyfin_delete_webhook_secret", "") if not token or is_masked_token(token) else token
            if incoming["jellyfin_delete_webhook_secret"] and not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", incoming["jellyfin_delete_webhook_secret"]):
                raise ValueError("Webhook 密钥须为 32–128 位字母、数字、下划线或连字符")

        merged = dict(current)
        merged.update(incoming)
        if "metadata_sources" in incoming and not merged.get("metatube_url"):
            raise ValueError("启用 MetaTube 来源前请配置 MetaTube Server 地址")
        validated = ScrapingConfig(**merged).model_dump()
        _validate_jellyfin_schedule(validated)
        if validated["jellyfin_delete_webhook_enabled"] and not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", validated["jellyfin_delete_webhook_secret"]):
            raise ValueError("启用删除联动前必须配置有效的 Webhook 密钥")
        self._write_config(validated if self.store is None else {key: validated[key] for key in incoming if key in validated})
        return self._public_config(validated)

    def _public_config(self, config: dict[str, Any]) -> dict[str, Any]:
        raw_key = str(config.get("api_key") or "")
        public = dict(config)
        public["api_key"] = mask_token(raw_key)
        public["api_key_configured"] = bool(raw_key)
        raw_metatube_token = str(config.get("metatube_token") or "")
        public["metatube_token"] = mask_token(raw_metatube_token)
        public["metatube_token_configured"] = bool(raw_metatube_token)
        raw_jellyfin_key = str(config.get("jellyfin_api_key") or "")
        public["jellyfin_api_key"] = mask_token(raw_jellyfin_key)
        public["jellyfin_api_key_configured"] = bool(raw_jellyfin_key)
        webhook_secret = str(config.get("jellyfin_delete_webhook_secret") or "")
        public["jellyfin_delete_webhook_secret"] = mask_token(webhook_secret)
        public["jellyfin_delete_webhook_secret_configured"] = bool(webhook_secret)
        return ScrapingConfigResponse(**public).model_dump()

    def _write_config(self, data: dict[str, Any]) -> None:
        if self.store is not None:
            self.store.write("scraping", data)
            return
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
        body = "".join(
            f"{key}={_serialize_value(value) if not isinstance(value, list) else json.dumps(value, ensure_ascii=False)}\n"
            for key, value in data.items()
        )
        temp_path = self.config_file.with_suffix(self.config_file.suffix + ".tmp")
        temp_path.write_text(body, encoding="utf-8")
        temp_path.replace(self.config_file)


def validate_run_config(config: Mapping[str, Any]) -> str | None:
    """Return a human-readable reason when the config is not runnable."""
    base_url = str(config.get("base_url") or "").strip()
    if not base_url:
        return "未配置外部服务地址"
    if not base_url.startswith(("http://", "https://")):
        return "外部服务地址无效"
    if not str(config.get("api_key") or "").strip():
        return "未配置 API Key"
    if config.get("directory_id") in (None, ""):
        return "未配置目录 ID"
    return None


def validate_scrape_root(config: Mapping[str, Any]) -> str | None:
    """Return a human-readable reason when directory scanning is not runnable."""
    scrape_root = str(config.get("scrape_root") or "").strip()
    if not scrape_root:
        return "未配置刮削目录"
    path = Path(scrape_root)
    if not path.is_absolute():
        return "刮削目录必须是绝对路径"
    if path.parent == path:
        return "刮削目录不能是文件系统根目录"
    if not path.is_dir():
        return "刮削目录不存在或不是文件夹"
    return None

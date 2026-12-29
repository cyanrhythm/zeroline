"""配置加载：对应 zinni 的 src/Configuration.zig 与 defaults/cecilia.zon。

配置文件为 JSON（默认根目录 config.json），字段与 zinni 的 zon 配置一一对应：
version（tag / hotfix / audio_overlay）、training_override、hadal.zones。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = "config.json"


class ConfigError(Exception):
    """配置文件缺失、JSON 非法或字段不合法。"""


@dataclass(frozen=True)
class DesignDataHotfix:
    base_url: str
    data_revision: str
    md5_files: str


@dataclass(frozen=True)
class GameResHotfix:
    audio_revision: str
    base_url: str
    branch: str
    md5_files: str
    res_revision: str


@dataclass(frozen=True)
class SilenceDataHotfix:
    base_url: str
    md5_files: str
    silence_revision: str


@dataclass(frozen=True)
class AudioOverlay:
    upstream_url_prefix_original: str
    upstream_url_overlay: str
    directory_overlayed: str
    base_revision_original: str
    base_revision_overlayed: str
    last_revision_original: str
    last_revision_overlayed: str
    audio_version_size: int
    audio_version_md5: str


@dataclass(frozen=True)
class VersionConfig:
    tag: str
    design_data: DesignDataHotfix
    game_res: GameResHotfix
    silence_data: SilenceDataHotfix
    audio_overlay: AudioOverlay | None = None


@dataclass(frozen=True)
class TrainingOverride:
    kind: str  # "none" | "combat_pause"
    revision: str | None = None
    stage_index: int | None = None


@dataclass(frozen=True)
class HadalZone:
    entrance: str
    id: int


@dataclass(frozen=True)
class Config:
    version: VersionConfig
    training_override: TrainingOverride
    hadal_zones: tuple[HadalZone, ...]
    region_name: str = "cecilia"
    region_title: str = "Cecilia"
    source_path: Path | None = None

    @classmethod
    def load(
        cls,
        path: str | os.PathLike[str] | None = None,
        *,
        required: bool = True,
    ) -> "Config":
        config_path = Path(path) if path is not None else Path(DEFAULT_CONFIG_PATH)
        try:
            text = config_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            if required:
                raise ConfigError(f"config file not found: {config_path}") from None
            raise ConfigError(f"config file not found: {config_path} (required)") from None
        except OSError as exc:
            raise ConfigError(f"failed to read config {config_path}: {exc}") from exc

        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"invalid JSON in {config_path}: {exc}") from exc

        try:
            return cls._from_mapping(raw, config_path)
        except (KeyError, TypeError, ValueError) as exc:
            raise ConfigError(f"invalid config {config_path}: {exc}") from exc

    @classmethod
    def _from_mapping(cls, raw: Any, source_path: Path) -> "Config":
        if not isinstance(raw, dict):
            raise TypeError("top-level value must be an object")

        version_raw = raw["version"]
        hotfix = version_raw["hotfix"]
        design_data = hotfix["design_data"]
        game_res = hotfix["game_res"]
        silence_data = hotfix["silence_data"]

        audio_overlay_raw = version_raw.get("audio_overlay")
        audio_overlay = (
            None
            if audio_overlay_raw is None
            else AudioOverlay(
                upstream_url_prefix_original=str(audio_overlay_raw["upstream_url_prefix_original"]),
                upstream_url_overlay=str(audio_overlay_raw["upstream_url_overlay"]),
                directory_overlayed=str(audio_overlay_raw["directory_overlayed"]),
                base_revision_original=str(audio_overlay_raw["base_revision_original"]),
                base_revision_overlayed=str(audio_overlay_raw["base_revision_overlayed"]),
                last_revision_original=str(audio_overlay_raw["last_revision_original"]),
                last_revision_overlayed=str(audio_overlay_raw["last_revision_overlayed"]),
                audio_version_size=int(audio_overlay_raw["audio_version_size"]),
                audio_version_md5=str(audio_overlay_raw["audio_version_md5"]),
            )
        )

        version = VersionConfig(
            tag=str(version_raw["tag"]),
            design_data=DesignDataHotfix(
                base_url=str(design_data["base_url"]),
                data_revision=str(design_data["data_revision"]),
                md5_files=str(design_data["md5_files"]),
            ),
            game_res=GameResHotfix(
                audio_revision=str(game_res["audio_revision"]),
                base_url=str(game_res["base_url"]),
                branch=str(game_res["branch"]),
                md5_files=str(game_res["md5_files"]),
                res_revision=str(game_res["res_revision"]),
            ),
            silence_data=SilenceDataHotfix(
                base_url=str(silence_data["base_url"]),
                md5_files=str(silence_data["md5_files"]),
                silence_revision=str(silence_data["silence_revision"]),
            ),
            audio_overlay=audio_overlay,
        )

        training_override = cls._parse_training_override(raw.get("training_override"))

        zones_raw = raw.get("hadal", {}).get("zones", [])
        hadal_zones = tuple(
            HadalZone(entrance=str(zone["entrance"]), id=int(zone["id"]))
            for zone in zones_raw
        )

        return cls(
            version=version,
            training_override=training_override,
            hadal_zones=hadal_zones,
            region_name=str(raw.get("region_name", "cecilia")),
            region_title=str(raw.get("region_title", "Cecilia")),
            source_path=source_path,
        )

    @staticmethod
    def _parse_training_override(raw: Any) -> TrainingOverride:
        if raw is None or raw == {"none": {}} or raw == {"none": None}:
            return TrainingOverride(kind="none")
        if not isinstance(raw, dict):
            raise TypeError("training_override must be an object")
        if "none" in raw:
            return TrainingOverride(kind="none")
        if "combat_pause" in raw:
            combat_pause = raw["combat_pause"]
            return TrainingOverride(
                kind="combat_pause",
                revision=str(combat_pause["revision"]),
                stage_index=int(combat_pause["stage_index"]),
            )
        raise ValueError("training_override must be `none` or `combat_pause`")

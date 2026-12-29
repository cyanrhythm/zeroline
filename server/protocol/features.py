"""协议能力开关（对应 zinni src/protobuf/features.zig）。

根据 schema 中是否存在对应消息/字段动态计算，避免在 handler 中硬编码版本判断。
"""
from __future__ import annotations

from typing import Any, Callable

from server.protocol import ptypes

_CACHE: dict[str, bool] = {}


def _has_message(name: str) -> bool:
    return ptypes.has_message(name)


def _has_field(message: str, field: str) -> bool:
    if not ptypes.has_message(message):
        return False
    raw = ptypes.get_message_schema(message)
    return any(f["name"] == field for f in raw["fields"])


def _compute() -> dict[str, bool]:
    big_scene_avatars = _has_message("BigSceneAvatarInfo")
    return {
        "hall_npcs": (
            _has_message("NpcInfo")
            and _has_message("InteractInfo")
            and _has_field("NpcInfo", "npc_id")
            and _has_field("NpcInfo", "is_active")
        ),
        "hall_time": (
            _has_field("HallSceneData", "day_of_week")
            and _has_field("HallSceneData", "scene_time_in_minutes")
        ),
        "hall_refresh": (
            _has_message("HallRefreshScNotify")
            and _has_field("HallRefreshScNotify", "force_refresh")
        ),
        "avatar_sync": _has_field("PlayerSyncScNotify", "avatar"),
        "big_scene_avatars": big_scene_avatars,
        "big_scene_sync": big_scene_avatars
        and _has_field("PlayerSyncScNotify", "big_scene"),
        "big_scene_floor": _has_message("EnterFloorScNotify"),
        "big_scene_group_members": (
            _has_message("GroupMemberCreateScNotify")
            and _has_message("GroupOrderReadyScNotify")
            and _has_message("SceneEntityAppearScNotify")
        ),
        "photo_camera_data": _has_message("PhotoCameraData"),
        "photo_camera_sync": (
            _has_message("MiscSync") and _has_message("PhotoCameraSync")
        ),
        "camera_stickers": _has_message("CameraStickersInfo"),
        "photo_frame": _has_message("PhotoFrameInfo"),
        "avatar_special_gesture": _has_message("AvatarSpecialGestureInfo"),
        "photo_filters": _has_message("PhotoFiltersInfo"),
    }


def compute_features() -> dict[str, bool]:
    if not _CACHE:
        _CACHE.update(_compute())
    return dict(_CACHE)


def reset_cache() -> None:
    _CACHE.clear()


def __getattr__(name: str) -> Any:
    if name.startswith("_"):
        raise AttributeError(name)
    features = compute_features()
    if name in features:
        return features[name]
    raise AttributeError(f"module has no feature {name!r}")


__all__ = ["compute_features", "reset_cache"]

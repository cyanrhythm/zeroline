"""Player 运行时模型（对应 zinni src/Player.zig）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from server.game import assets, battle, pack, templates
from server.game.storage import (
    AvatarStorage,
    EquipProperty,
    EquipmentStorage,
    Storage,
    WeaponStorage,
    avatar_id_from_int,
)
from server.game.temporaries import (
    ENTITY_TYPE_GADGET,
    ENTITY_TYPE_MONSTER,
    Temporaries,
    ViewObjects,
)
from server.protocol import features, ptypes

MAIN_AVATAR_MALE = 2011
MAIN_AVATAR_FEMALE = 2021


@dataclass
class Sync:
    needs_player_sync_notify: bool = False
    avatar_list: list[ptypes.Message] = field(default_factory=list)
    control_guise_avatar_changed: bool = False
    reload_hall_scene: bool = False
    time_modified: bool = False
    reload_big_scene_floor: bool = False
    big_scene_logic_started: bool = False
    big_scene_team_replaced: dict[str, Any] | None = None
    camera_master_mode_toggled: bool = False
    quick_team_sync: bool = False


@dataclass
class PlayerAvatar:
    id: int
    level: int
    rank: int
    unlocked_talent_num: int
    mindscape_tab: list[bool]
    favorite: bool
    weapon_show: str  # locked / unlocked_show / unlocked_hidden
    weapon_uid_maybe: int | None
    dressed_equipment: dict[int, int]
    awake_index_maybe: int | None
    awake_enabled: bool
    skin_id_maybe: int | None
    form_id_maybe: int | None
    skill_levels: list[int]


@dataclass
class PlayerWeapon:
    id: int
    refine: int


@dataclass
class PlayerWeaponKV:
    uid: int
    weapon: PlayerWeapon


@dataclass
class PlayerEquipment:
    id: int
    main_property: EquipProperty
    sub_properties: list[EquipProperty | None]


@dataclass
class PlayerEquipmentKV:
    uid: int
    equipment: PlayerEquipment


@dataclass
class BigSceneTeam:
    lineup_avatar_list: list[int | None] = field(
        default_factory=lambda: [None, None, None]
    )

    def add_avatar_id(self, avatar_id: int) -> bool:
        for i, existing in enumerate(self.lineup_avatar_list):
            if existing is None:
                self.lineup_avatar_list[i] = avatar_id
                return True
            if existing == avatar_id:
                return False
        return False

    def contains_avatar_id(self, avatar_id: int) -> bool:
        return avatar_id in self.lineup_avatar_list


@dataclass
class PlayerTime:
    day: int
    period: int

    DIRECTIONS = ("morning", "afternoon", "evening", "night")

    def period_minutes(self) -> int:
        return (self.period + 1) * 360

    def fast_forward_to_period(self, new_period: int) -> bool:
        if self.period == new_period:
            return False
        if new_period < self.period:
            self.day = (self.day + 1) % 7
        self.period = new_period
        return True


def _level_bounds(rank: int) -> tuple[int, int]:
    max_level = rank * 10
    min_level = 1 if rank == 1 else (rank - 1) * 10
    return min_level, max_level


def _validate_mindscape_switches(switches: list[bool]) -> bool:
    if len(switches) != 6:
        return False
    return not any(a and b for a, b in zip(switches[:3], switches[3:]))


def _validate_rank_level(rank: int, level: int) -> bool:
    if not 1 <= rank <= 6:
        return False
    lo, hi = _level_bounds(rank)
    return lo <= level <= hi


def is_main_avatar(avatar_id: int) -> bool:
    return avatar_id in (MAIN_AVATAR_MALE, MAIN_AVATAR_FEMALE)


class Player:
    def __init__(self, storage: Storage, temp: Temporaries | None = None) -> None:
        self.storage = storage
        self.temp = Temporaries() if temp is None else temp
        self.needs_save = False
        self.sync = Sync()

    # ------------------------------------------------------------------ views
    def avatar_at_index(self, index: int) -> PlayerAvatar:
        sa = self.storage.avatars[index]
        dressed: dict[int, int] = {}
        for slot, uid in enumerate(sa.dressed_equipment):
            if uid is not None:
                dressed[slot + 1] = uid
        if sa.show_weapon_status == "locked":
            show = "locked"
        elif sa.show_weapon_status == "unlocked_disabled":
            show = "unlocked_show"
        else:
            show = "unlocked_hidden"
        return PlayerAvatar(
            id=sa.id,
            level=sa.level,
            rank=sa.rank,
            unlocked_talent_num=sa.mindscape_unlocked,
            mindscape_tab=list(sa.mindscape_switches),
            favorite=sa.favorite,
            weapon_show=show,
            weapon_uid_maybe=sa.weapon_uid,
            dressed_equipment=dressed,
            awake_index_maybe=None if sa.awake == 0 else sa.awake,
            awake_enabled=sa.awake_enabled,
            skin_id_maybe=None if sa.dressed_skin_id == 0 else sa.dressed_skin_id,
            form_id_maybe=sa.id + sa.form_index if sa.form_index != 0 else None,
            skill_levels=list(sa.skill_levels),
        )

    def avatars(self) -> list[PlayerAvatar]:
        return [self.avatar_at_index(i) for i in range(len(self.storage.avatars))]

    def weapon_at_index(self, index: int) -> PlayerWeaponKV:
        sw = self.storage.weapons[index]
        return PlayerWeaponKV(
            uid=sw.uid, weapon=PlayerWeapon(id=sw.id, refine=sw.refine)
        )

    def weapons(self) -> list[PlayerWeaponKV]:
        return [self.weapon_at_index(i) for i in range(len(self.storage.weapons))]

    def equipment_at_index(self, index: int) -> PlayerEquipmentKV:
        se = self.storage.equipment[index]
        return PlayerEquipmentKV(
            uid=se.uid,
            equipment=PlayerEquipment(
                id=se.id,
                main_property=se.main_property,
                sub_properties=list(se.sub_properties),
            ),
        )

    def equipment(self) -> list[PlayerEquipmentKV]:
        return [
            self.equipment_at_index(i) for i in range(len(self.storage.equipment))
        ]

    def has_avatar_with_id(self, avatar_id: int) -> bool:
        if avatar_id_from_int(avatar_id) is None:
            return False
        return self.storage.get_avatar_index_by_id(avatar_id) is not None

    def get_avatar_by_id(self, avatar_id: int) -> PlayerAvatar | None:
        if avatar_id_from_int(avatar_id) is None:
            return None
        index = self.storage.get_avatar_index_by_id(avatar_id)
        if index is None:
            return None
        return self.avatar_at_index(index)

    def get_avatar_with_weapon_uid(self, weapon_uid: int) -> PlayerAvatar | None:
        index = self.storage.get_avatar_index_by_weapon_uid(weapon_uid)
        if index is None:
            return None
        return self.avatar_at_index(index)

    def get_avatar_with_equipment_uid(
        self, equipment_uid: int
    ) -> tuple[int, PlayerAvatar] | None:
        result = self.storage.get_avatar_index_by_equipment_uid(equipment_uid)
        if result is None:
            return None
        avatar_index, slot_index = result
        return slot_index + 1, self.avatar_at_index(avatar_index)

    def update_avatar(self, avatar: PlayerAvatar) -> None:
        index = self.storage.get_avatar_index_by_id(avatar.id)
        if index is None:
            raise ValueError(f"unknown avatar {avatar.id}")
        self.update_avatar_at_index(index, avatar)
        self.append_avatar_to_sync(avatar)

    def update_avatar_at_index(self, index: int, avatar: PlayerAvatar) -> None:
        self.needs_save = True
        sa = self.storage.avatars[index]
        if not _validate_rank_level(avatar.rank, avatar.level):
            raise ValueError(f"bad rank/level: {avatar.rank}/{avatar.level}")
        if not _validate_mindscape_switches(avatar.mindscape_tab):
            raise ValueError("invalid mindscape switches")
        lo, hi = _level_bounds(avatar.rank)
        sa.rank = avatar.rank
        sa.level = avatar.level
        sa.favorite = avatar.favorite
        sa.mindscape_unlocked = avatar.unlocked_talent_num
        sa.mindscape_switches = list(avatar.mindscape_tab)
        if avatar.weapon_show == "locked":
            sa.show_weapon_status = "locked"
        elif avatar.weapon_show == "unlocked_show":
            sa.show_weapon_status = "unlocked_enabled"
        else:
            sa.show_weapon_status = "unlocked_disabled"
        aw = avatar.awake_index_maybe
        if aw is not None and int(aw) == 0:
            aw = None
        sa.awake = 0 if aw is None else int(aw)
        sa.awake_enabled = avatar.awake_enabled
        if avatar.skin_id_maybe is not None:
            if avatar.skin_id_maybe == 0:
                raise ValueError("skin_id_maybe must not be 0")
            sa.dressed_skin_id = int(avatar.skin_id_maybe)
        else:
            sa.dressed_skin_id = 0
        if avatar.form_id_maybe is not None:
            form_index = int(avatar.form_id_maybe) - avatar.id
            if not 0 <= form_index <= 3:
                raise ValueError("bad form_index")
            sa.form_index = form_index
        else:
            sa.form_index = 0
        sa.weapon_uid = avatar.weapon_uid_maybe
        sa.dressed_equipment = [
            avatar.dressed_equipment.get(slot) for slot in range(1, 7)
        ]
        if len(avatar.skill_levels) == 7:
            sa.skill_levels = [int(v) for v in avatar.skill_levels]

    def has_weapon_with_uid(self, uid: int) -> bool:
        return self.storage.get_weapon_index_by_uid(uid) is not None

    # ------------------------------------------------------------------ items
    def get_material_count(self, item_id: int) -> int:
        return int(self.storage.materials.get(int(item_id), 0))

    def add_material(self, item_id: int, count: int) -> None:
        item_id = int(item_id)
        if count <= 0:
            return
        self.storage.materials[item_id] = (
            self.get_material_count(item_id) + int(count)
        )
        self.needs_save = True

    def consume_material(self, item_id: int, count: int) -> bool:
        item_id = int(item_id)
        count = int(count)
        if count < 0:
            return False
        have = self.get_material_count(item_id)
        if have < count:
            return False
        remaining = have - count
        if remaining == 0:
            self.storage.materials.pop(item_id, None)
        else:
            self.storage.materials[item_id] = remaining
        self.needs_save = True
        return True

    def get_weapon_by_uid(self, uid: int) -> PlayerWeapon | None:
        index = self.storage.get_weapon_index_by_uid(uid)
        if index is None:
            return None
        return self.weapon_at_index(index).weapon

    def has_equipment_with_uid(self, uid: int) -> bool:
        return self.storage.get_equipment_index_by_uid(uid) is not None

    def get_equipment_by_uid(self, uid: int) -> PlayerEquipment | None:
        index = self.storage.get_equipment_index_by_uid(uid)
        if index is None:
            return None
        return self.equipment_at_index(index).equipment

    # ------------------------------------------------------------------ mutations
    def append_avatar_to_sync(self, avatar: PlayerAvatar) -> None:
        self.sync.needs_player_sync_notify = True
        self.sync.avatar_list.append(pack.avatar_info(avatar))
        if avatar.id == int(self.storage.role.control_guise_avatar):
            self.sync.control_guise_avatar_changed = True

    def update_control_guise_avatar(self, guise_id: int) -> None:
        self.needs_save = True
        self.storage.role.control_guise_avatar = int(guise_id)
        self.sync.needs_player_sync_notify = True
        self.sync.control_guise_avatar_changed = True

    def enter_main_city_section(self, section: int) -> None:
        self.needs_save = True
        self.sync.reload_hall_scene = True
        self.temp.view_objects = None
        self.storage.big_scene.cur_floor_id = None
        self.storage.main_city.section = int(section)

    def enter_last_scene(self) -> None:
        if self.is_in_big_scene():
            self.sync.reload_big_scene_floor = True
        else:
            self.sync.reload_hall_scene = True

    def enter_big_scene_floor(
        self, floor_id: int, position: list[int], rotation: list[int]
    ) -> None:
        self.needs_save = True
        self.sync.reload_big_scene_floor = True
        self.temp.view_objects = None
        self.storage.big_scene.cur_floor_id = int(floor_id)
        self.storage.big_scene.position = [int(v) for v in position]
        self.storage.big_scene.rotation = [int(v) for v in rotation]

    def update_rollback_point(self, position: list[int], rotation: list[int]) -> None:
        self.needs_save = True
        self.storage.big_scene.position = [int(v) for v in position]
        self.storage.big_scene.rotation = [int(v) for v in rotation]

    def start_big_scene_logic(self) -> bool:
        if self.temp.view_objects is not None:
            return False
        self.sync.big_scene_logic_started = True
        floor_id = self.storage.big_scene.cur_floor_id
        if floor_id is None:
            return False
        floor = assets.floor_table().get(floor_id)
        if floor is None:
            return False
        vo = ViewObjects(list(floor.group_id_list))
        self.temp.view_objects = vo
        self.update_view_object_groups(vo, floor, self.storage.big_scene.position)
        return True

    def update_big_scene_position(self, new_position: list[int]) -> bool:
        vo = self.temp.view_objects
        if vo is None:
            return False
        floor_id = self.storage.big_scene.cur_floor_id
        if floor_id is None:
            return False
        floor = assets.floor_table().get(floor_id)
        if floor is None:
            return False
        self.update_view_object_groups(vo, floor, new_position)
        return True

    def update_view_object_groups(self, vo: ViewObjects, floor: Any, position: list[int]) -> None:
        px, py, pz = int(position[0]), int(position[1]), int(position[2])
        groups = vo.groups
        it = groups.inactive()
        while True:
            group_id = it.next()
            if group_id is None:
                break
            meta = assets.group_table().get_group_metadata(group_id)
            if meta is None:
                continue
            if meta.vo_group_type in (1, 2):
                if not meta.battle_region_areas:
                    it.activate()
                    continue
                for area in meta.battle_region_areas:
                    height_y, ox, oy, oz = area
                    if (
                        py - oy <= height_y
                        and abs(oz - pz) <= 4000
                        and abs(ox - px) <= 4000
                    ):
                        it.activate()
                        continue

    def get_master_view_object_entity_id(self) -> int | None:
        if self.temp.view_objects is not None:
            return self.temp.view_objects.master_entity_id
        return None

    def update_main_city_time(self, time: PlayerTime) -> None:
        self.needs_save = True
        self.storage.time.day = int(time.day)
        self.storage.time.period = int(time.period)
        if self.is_in_hall():
            self.sync.time_modified = True
        elif self.is_in_big_scene():
            self.sync.reload_big_scene_floor = True

    def get_main_city_time(self) -> PlayerTime:
        return PlayerTime(self.storage.time.day, self.storage.time.period)

    def _guise_to_avatar_id(self, guise: int) -> int | None:
        if guise in (MAIN_AVATAR_MALE, MAIN_AVATAR_FEMALE):
            return None
        if avatar_id_from_int(guise) is None:
            return None
        return guise

    def get_control_guise_avatar_id(self) -> int:
        guise = int(self.storage.role.control_guise_avatar)
        avatar_id = self._guise_to_avatar_id(guise)
        if avatar_id is None:
            return guise
        avatar = self.get_avatar_by_id(avatar_id)
        if avatar is None:
            return avatar_id
        return avatar.form_id_maybe if avatar.form_id_maybe is not None else avatar_id

    def get_control_big_scene_avatar_id(self) -> int:
        lineup = self.storage.big_scene.lineup_avatars
        if lineup and lineup[0] is not None:
            return int(lineup[0])
        return 1011

    def is_in_hall(self) -> bool:
        return not self.is_in_big_scene()

    def is_in_big_scene(self) -> bool:
        return self.storage.big_scene.cur_floor_id is not None

    def update_keymap(self, settings_type: int, entries: list[list[int]]) -> None:
        from server import client

        name = client.SETTINGS_TYPE_NAMES.get(settings_type)
        if name is None:
            raise ValueError(f"unknown settings type {settings_type}")
        self.needs_save = True
        self.storage.keymaps[name] = [[int(e[0]), int(e[1])] for e in entries]

    def get_keymap_by_type(self, settings_type: int) -> list[list[int]]:
        from server import client

        name = client.SETTINGS_TYPE_NAMES.get(settings_type)
        if name is None:
            return []
        return self.storage.keymaps.get(name, [])

    def get_battle_avatar_init_by_id(self, avatar_id: int) -> battle.AvatarInit | None:
        avatar = self.get_avatar_by_id(avatar_id)
        if avatar is None:
            return None
        equipment_list: list[PlayerEquipment | None] = [None] * 6
        for i, equip_type in enumerate(sorted(avatar.dressed_equipment)):
            if i >= 6:
                break
            equipment_list[i] = self.get_equipment_by_uid(
                avatar.dressed_equipment[equip_type]
            )
        weapon = (
            self.get_weapon_by_uid(avatar.weapon_uid_maybe)
            if avatar.weapon_uid_maybe is not None
            else None
        )
        return battle.AvatarInit(avatar, weapon, equipment_list)

    def get_big_scene_team(self) -> BigSceneTeam:
        team = BigSceneTeam()
        lineup = self.storage.big_scene.lineup_avatars
        team.lineup_avatar_list = [
            None if (i >= len(lineup) or lineup[i] is None) else int(lineup[i])
            for i in range(3)
        ]
        return team

    def replace_big_scene_team(self, new_team: BigSceneTeam) -> None:
        self.needs_save = True
        self.sync.needs_player_sync_notify = True
        self.sync.big_scene_team_replaced = {"prev": self.get_big_scene_team()}
        self.storage.big_scene.lineup_avatars = [
            None if v is None else int(v) for v in new_team.lineup_avatar_list
        ]

    def is_camera_master_mode_enabled(self) -> bool:
        return bool(self.storage.global_flags.get("camera_master_mode", False))

    def toggle_camera_master_mode(self, enabled: bool) -> None:
        if self.is_camera_master_mode_enabled() != bool(enabled):
            self.needs_save = True
            self.sync.needs_player_sync_notify = True
            self.sync.camera_master_mode_toggled = True
            self.storage.global_flags["camera_master_mode"] = bool(enabled)

    # ------------------------------------------------------------------ notify builders
    def build_player_sync_sc_notify(self) -> ptypes.Message | None:
        if not self.sync.needs_player_sync_notify:
            return None
        misc = ptypes.make("MiscSync")
        notify = ptypes.make("PlayerSyncScNotify", misc=misc)
        if features.avatar_sync:
            notify.avatar = ptypes.make("AvatarSync", avatar_list=self.sync.avatar_list)
        if self.sync.control_guise_avatar_changed:
            notify.self_basic_info = pack.self_basic_info(self)
            guise_base = int(self.storage.role.control_guise_avatar)
            avatar_id = self._guise_to_avatar_id(guise_base)
            if avatar_id is not None:
                avatar = self.get_avatar_by_id(avatar_id)
                guise_skin_id = (
                    (avatar.skin_id_maybe or 0) if avatar is not None else 0
                )
            else:
                guise_skin_id = 0
            misc.player_accessory = ptypes.make(
                "PlayerAccessorySync",
                control_guise_avatar_id=self.get_control_guise_avatar_id(),
                control_guise_avatar_skin_id=guise_skin_id,
            )
        if self.sync.big_scene_team_replaced is not None and features.big_scene_sync:
            prev_team: BigSceneTeam = self.sync.big_scene_team_replaced["prev"]
            new_team = self.get_big_scene_team()
            scene_avatar_list = []
            for avatar_id in prev_team.lineup_avatar_list:
                if avatar_id is None:
                    continue
                scene_avatar_list.append(
                    pack.big_scene_avatar_info_minimal(
                        avatar_id, 100, pack.TEAM_OP_REPLACE_TEAM
                    )
                )
            team_avatar_list = []
            for avatar_id in new_team.lineup_avatar_list:
                if avatar_id is None:
                    continue
                if not prev_team.contains_avatar_id(avatar_id):
                    scene_avatar_list.append(
                        pack.big_scene_avatar_info_minimal(
                            avatar_id, 100, pack.TEAM_OP_REPLACE_TEAM
                        )
                    )
                avatar_init = self.get_battle_avatar_init_by_id(avatar_id)
                if avatar_init is None:
                    continue
                prop_map = battle.PropertyMap()
                battle.make_avatar_properties(prop_map, avatar_init)
                team_avatar_list.append(
                    pack.big_scene_avatar_info(
                        avatar_id, 100, pack.TEAM_OP_NONE, prop_map
                    )
                )
            notify.big_scene = ptypes.make(
                "BigSceneSync",
                scene_avatar_list=scene_avatar_list,
                cur_scene_avatar_list=team_avatar_list,
                is_team_replaced=True,
            )
        if features.photo_camera_sync and self.sync.camera_master_mode_toggled:
            misc.photo_camera = ptypes.make(
                "PhotoCameraSync",
                master_mode=self.is_camera_master_mode_enabled(),
            )
        if self.sync.quick_team_sync:
            misc.quick_team = ptypes.make(
                "QuickTeamSync",
                quick_team_list=[
                    pack.quick_team_message(team)
                    for team in self.storage.quick_teams
                ],
            )
        return notify

    def build_enter_scene_sc_notify(self) -> ptypes.Message | None:
        if not self.sync.reload_hall_scene:
            return None
        return ptypes.make(
            "EnterSceneScNotify", scene=pack.scene_data_for_hall(self)
        )

    def build_hall_refresh(self) -> ptypes.Message | None:
        if self.sync.reload_hall_scene:
            return None
        if not self.sync.time_modified:
            return None
        return pack.hall_refresh(self)

    def build_enter_floor_sc_notify(self) -> ptypes.Message | None:
        if not self.sync.reload_big_scene_floor:
            return None
        floor_id = self.storage.big_scene.cur_floor_id
        if floor_id is None:
            return None
        floor = assets.floor_table().get(floor_id)
        if floor is None:
            return None
        pos = self.storage.big_scene.position
        rot = self.storage.big_scene.rotation
        time = self.get_main_city_time()
        control_entity = ptypes.make(
            "SceneEntityInfo",
            position=ptypes.make("Vector3", x=pos[0], y=pos[1], z=pos[2]),
            rotation=ptypes.make("Vector3"),
        )
        avatar_entity = ptypes.make(
            "SceneAvatarInfo",
            avatar_id=int(self.get_control_big_scene_avatar_id()),
        )
        control_entity.set_oneof("entity", "Avatar", avatar_entity)
        return ptypes.make(
            "EnterFloorScNotify",
            pos=ptypes.make("Vector3", x=pos[0], y=pos[1], z=pos[2]),
            floor_position=ptypes.make(
                "FloorPositionInfo",
                player_position=ptypes.make(
                    "Vector3", x=pos[0], y=pos[1], z=pos[2]
                ),
                player_rotation=ptypes.make(
                    "Vector3", x=rot[0], y=rot[1], z=rot[2]
                ),
            ),
            rollback_point=ptypes.make(
                "RollbackPointInfo",
                position=ptypes.make("Vector3", x=pos[0], y=pos[1], z=pos[2]),
                rotation=ptypes.make("Vector3", x=rot[0], y=rot[1], z=rot[2]),
            ),
            scene_id=floor.scene_config_id,
            floor_id=floor_id,
            day_of_week=time.day,
            time_in_minutes=time.period_minutes(),
            control_entity=control_entity,
        )

    def notify_view_objects(self, sink: Any) -> None:
        vo = self.temp.view_objects
        if vo is None:
            return
        if self.sync.big_scene_logic_started:
            self._notify_master_entity_appearance(sink)
        group_id_list = vo.groups.flush_group_orders()
        if features.big_scene_group_members and group_id_list:
            self._notify_group_member_creation(sink, group_id_list)
            self._notify_group_orders(sink, group_id_list)
            self._notify_group_entities_appearance(vo, sink, group_id_list)

    def _notify_master_entity_appearance(self, sink: Any) -> None:
        avatar_id = self.get_control_big_scene_avatar_id()
        vo = self.temp.view_objects
        assert vo is not None
        entity_id = vo.master_entity_id
        pos = self.storage.big_scene.position
        entity = ptypes.make(
            "SceneEntityInfo",
            entity_id=entity_id,
            position=ptypes.make("Vector3", x=pos[0], y=pos[1], z=pos[2]),
            rotation=ptypes.make("Vector3"),
        )
        entity.set_oneof(
            "entity",
            "Avatar",
            ptypes.make("SceneAvatarInfo", avatar_id=avatar_id),
        )
        sink.notify(
            ptypes.make(
                "SceneEntityAppearScNotify",
                param=0,
                appear_type=1,
                entity_list=[entity],
            )
        )

    @staticmethod
    def _group_config_ids(group: Any) -> list[int]:
        return list(group.gadget_config_ids) + list(group.monster_config_ids)

    def _notify_group_member_creation(self, sink: Any, group_id_list: list[int]) -> None:
        members: list[ptypes.Message] = []
        for group_id in group_id_list:
            group = assets.group_table().get_group_by_id(group_id)
            if group is None:
                continue
            for config_id in self._group_config_ids(group):
                members.append(
                    ptypes.make(
                        "GroupMemberId", group_id=group_id, config_id=config_id
                    )
                )
        sink.notify(
            ptypes.make("GroupMemberCreateScNotify", group_member_list=members)
        )

    def _notify_group_orders(self, sink: Any, group_id_list: list[int]) -> None:
        for group_id in group_id_list:
            group = assets.group_table().get_group_by_id(group_id)
            if group is None:
                continue
            config_ids = self._group_config_ids(group)
            sink.notify(
                ptypes.make(
                    "GroupOrderReadyScNotify",
                    group_info=ptypes.make(
                        "SceneGroupInfo",
                        group_id=group_id,
                        reason=ptypes.make(
                            "GroupOrderReasonInfo", group_order_reason=1
                        ),
                        member_config_id_list=config_ids,
                    ),
                )
            )

    def _notify_group_entities_appearance(
        self, vo: ViewObjects, sink: Any, group_id_list: list[int]
    ) -> None:
        batch: list[ptypes.Message] = []
        group_table = assets.group_table()

        def send() -> None:
            if not batch:
                return
            sink.notify(
                ptypes.make(
                    "SceneEntityAppearScNotify",
                    appear_type=1,
                    entity_list=list(batch),
                    param=0,
                )
            )
            batch.clear()

        def add(entity: ptypes.Message) -> None:
            if len(batch) >= 128:
                send()
            batch.append(entity)

        for group_id in group_id_list:
            group = group_table.get_group_by_id(group_id)
            if group is None:
                continue
            for config_id, gadget_id, position in zip(
                group.gadget_config_ids,
                group.gadget_ids,
                group.gadget_positions,
            ):
                entity_id = vo.next_entity_id(ENTITY_TYPE_GADGET)
                entity = ptypes.make(
                    "SceneEntityInfo",
                    entity_id=entity_id,
                    group_id=group_id,
                    config_id=config_id,
                    position=ptypes.make(
                        "Vector3", x=position.x, y=position.y, z=position.z
                    ),
                    rotation=ptypes.make("Vector3", y=position.euler_y),
                    member_variables=[ptypes.KeyValue(key="OpenType", value=0)],
                )
                entity.set_oneof(
                    "entity",
                    "Gadget",
                    ptypes.make("SceneGadgetInfo", gadget_id=gadget_id),
                )
                add(entity)
            for config_id, monster_id, position in zip(
                group.monster_config_ids,
                group.monster_ids,
                group.monster_positions,
            ):
                entity_id = vo.next_entity_id(ENTITY_TYPE_MONSTER)
                entity = ptypes.make(
                    "SceneEntityInfo",
                    entity_id=entity_id,
                    group_id=group_id,
                    config_id=config_id,
                    position=ptypes.make(
                        "Vector3", x=position.x, y=position.y, z=position.z
                    ),
                    rotation=ptypes.make("Vector3", y=position.euler_y),
                )
                entity.set_oneof(
                    "entity",
                    "Monster",
                    ptypes.make("SceneMonsterInfo", monster_id=monster_id),
                )
                add(entity)
        send()


__all__ = [
    "BigSceneTeam",
    "MAIN_AVATAR_FEMALE",
    "MAIN_AVATAR_MALE",
    "Player",
    "PlayerAvatar",
    "PlayerEquipment",
    "PlayerEquipmentKV",
    "PlayerTime",
    "PlayerWeapon",
    "PlayerWeaponKV",
    "Sync",
    "is_main_avatar",
]

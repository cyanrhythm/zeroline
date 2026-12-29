"""zinni 二进制玩家存档（Player/Storage.zig，file_version = 15）。

布局（全部小端，固定大小）：
  Header(8*u32=32B)
  avatars: bits(u64)*n, id(u32)*n, weapon_uid(u32)*n, dressed_equipment(6*u32)*n
  weapons: weapon(u64)*n, uid(u32)*n
  equipment: Equipment(36B)*n, uid(u32)*n
  main_city(u32), role(3*u32), time(u8), big_scene(40B)
  keyboard keys(i32)*n, keyboard inputs(u32)*n,
  mouse keys(i32)*n, mouse inputs(u32)*n,
  global_flags(u8)
"""
from __future__ import annotations

import struct

from server.game.storage import (
    AvatarStorage,
    EquipProperty,
    EquipmentStorage,
    Storage,
    WeaponStorage,
)

CURRENT_FILE_VERSION = 15
EQUIP_SIZE = 36


class BinStorageError(Exception):
    pass


def _level_bounds(rank: int) -> tuple[int, int]:
    return (1 if rank == 1 else (rank - 1) * 10), rank * 10


def _pack_avatar_bits(avatar: AvatarStorage) -> int:
    if not 1 <= avatar.rank <= 6:
        raise BinStorageError(f"bad rank {avatar.rank} for avatar {avatar.id}")
    min_level, max_level = _level_bounds(avatar.rank)
    if not min_level <= avatar.level <= max_level:
        raise BinStorageError(
            f"bad level {avatar.level} for rank {avatar.rank} (avatar {avatar.id})"
        )
    up_times = avatar.level - min_level
    switches = avatar.mindscape_switches
    if len(switches) != 6:
        raise BinStorageError("mindscape switches must be 6 bools")
    # ShowWeapon packed struct: unlock=bit0, enable=bit1 -> 0/1/3
    status_map = {"locked": 0, "unlocked_disabled": 1, "unlocked_enabled": 3}
    try:
        show_status = status_map[avatar.show_weapon_status]
    except KeyError:
        raise BinStorageError(f"bad show_weapon_status: {avatar.show_weapon_status}")
    if not 0 <= avatar.mindscape_unlocked <= 7:
        raise BinStorageError("bad mindscape unlocked")
    if not 0 <= avatar.awake <= 7:
        raise BinStorageError("bad awake value")
    if not 0 <= avatar.dressed_skin_id <= 0xFFFFFFFF:
        raise BinStorageError("bad skin id")
    if not 0 <= avatar.form_index <= 3:
        raise BinStorageError("bad form index")
    bits = 0
    bits |= (avatar.rank & 0x7) << 0
    bits |= (up_times & 0xF) << 3
    bits |= (1 if avatar.favorite else 0) << 7
    bits |= (avatar.mindscape_unlocked & 0x7) << 8
    for i, flag in enumerate(switches):
        bits |= (1 if flag else 0) << (11 + i)
    bits |= (show_status & 0x3) << 17
    bits |= (avatar.awake & 0x7) << 19
    bits |= (1 if avatar.awake_enabled else 0) << 22
    bits |= (avatar.dressed_skin_id & 0xFFFFFFFF) << 23
    bits |= (avatar.form_index & 0x3) << 55
    return bits


def _unpack_avatar_bits(bits: int, avatar_id: int) -> AvatarStorage:
    rank = bits & 0x7
    up_times = (bits >> 3) & 0xF
    favorite = bool((bits >> 7) & 0x1)
    unlocked = (bits >> 8) & 0x7
    switches = [bool((bits >> (11 + i)) & 0x1) for i in range(6)]
    show_status = (bits >> 17) & 0x3
    awake = (bits >> 19) & 0x7
    awake_enabled = bool((bits >> 22) & 0x1)
    skin_id = (bits >> 23) & 0xFFFFFFFF
    form_index = (bits >> 55) & 0x3
    status_map = {0: "locked", 1: "unlocked_disabled", 3: "unlocked_enabled"}
    return AvatarStorage(
        id=avatar_id,
        rank=rank,
        level=_level_bounds(rank)[0] + up_times,
        favorite=favorite,
        mindscape_unlocked=unlocked,
        mindscape_switches=switches,
        show_weapon_status=status_map.get(show_status, "locked"),
        awake=awake,
        awake_enabled=awake_enabled,
        dressed_skin_id=skin_id,
        form_index=form_index,
    )


def _pack_weapon(weapon: WeaponStorage) -> int:
    return (weapon.id & 0xFFFFFFFF) | ((weapon.refine & 0xFF) << 32)


def _unpack_weapon(value: int) -> tuple[int, int]:
    return value & 0xFFFFFFFF, (value >> 32) & 0xFF


def _pack_equipment(equipment: EquipmentStorage) -> bytes:
    def prop_bytes(prop: EquipProperty | None) -> bytes:
        if prop is None:
            return struct.pack("<HHH", 0, 0, 0)
        return struct.pack("<HHH", prop.key & 0xFFFF, prop.base & 0xFFFF, prop.add & 0xFFFF)

    out = bytearray(EQUIP_SIZE)
    struct.pack_into("<I", out, 0, equipment.id)
    out[4:10] = prop_bytes(equipment.main_property)
    for i in range(4):
        prop = equipment.sub_properties[i] if i < len(equipment.sub_properties) else None
        out[10 + i * 6 : 16 + i * 6] = prop_bytes(prop)
    return bytes(out)


def _unpack_equipment(raw: bytes) -> EquipmentStorage:
    equipment_id = struct.unpack_from("<I", raw, 0)[0]

    def read_prop(offset: int) -> EquipProperty | None:
        key, base, add = struct.unpack_from("<HHH", raw, offset)
        if key == 0:
            return None
        return EquipProperty(key=key, base=base, add=add)

    main = read_prop(4)
    if main is None:
        main = EquipProperty(key=0, base=0, add=0)
    subs = [read_prop(10 + i * 6) for i in range(4)]
    return EquipmentStorage(
        uid=0,
        id=equipment_id,
        main_property=main,
        sub_properties=subs,
    )


def parse_zinni_storage(raw: bytes) -> Storage:
    if len(raw) < 32:
        raise BinStorageError("file too short for header")
    (
        file_version,
        avatar_count,
        weapon_count,
        weapon_uid_counter,
        equipment_count,
        equipment_uid_counter,
        keyboard_count,
        mouse_count,
    ) = struct.unpack_from("<8I", raw, 0)
    if file_version != CURRENT_FILE_VERSION:
        raise BinStorageError(f"unsupported storage version: {file_version}")
    if avatar_count > 2000 or weapon_count > 2000 or equipment_count > 3000:
        raise BinStorageError("header counts exceed limits")
    expected = (
        32
        + avatar_count * (8 + 4 + 4 + 24)
        + weapon_count * (8 + 4)
        + equipment_count * (EQUIP_SIZE + 4)
        + 4  # main_city
        + 12  # role
        + 1  # time
        + 40  # big_scene
        + keyboard_count * 4 * 2
        + mouse_count * 4 * 2
        + 1  # global_flags
    )
    if len(raw) != expected:
        raise BinStorageError(f"unexpected file size {len(raw)}, expected {expected}")

    storage = Storage()
    pos = 32

    def take(size: int) -> bytes:
        nonlocal pos
        chunk = raw[pos : pos + size]
        pos += size
        return chunk

    bits_list = struct.unpack_from(f"<{avatar_count}Q", raw, pos) if avatar_count else ()
    pos += avatar_count * 8
    ids = struct.unpack_from(f"<{avatar_count}I", raw, pos) if avatar_count else ()
    pos += avatar_count * 4
    weapon_uids = struct.unpack_from(f"<{avatar_count}I", raw, pos) if avatar_count else ()
    pos += avatar_count * 4
    dressed: list[tuple[int, ...]] = []
    for _ in range(avatar_count):
        dressed.append(struct.unpack_from("<6I", raw, pos))
        pos += 24
    avatars = []
    for i in range(avatar_count):
        avatar = _unpack_avatar_bits(bits_list[i], ids[i])
        avatar.weapon_uid = weapon_uids[i] if weapon_uids[i] != 0 else None
        avatar.dressed_equipment = [
            uid if uid != 0 else None for uid in dressed[i]
        ]
        avatars.append(avatar)
    storage.avatars = avatars
    storage.weapon_uid_counter = weapon_uid_counter
    storage.equipment_uid_counter = equipment_uid_counter

    weapon_values = struct.unpack_from(f"<{weapon_count}Q", raw, pos) if weapon_count else ()
    pos += weapon_count * 8
    weapon_ids_uids = struct.unpack_from(f"<{weapon_count}I", raw, pos) if weapon_count else ()
    pos += weapon_count * 4
    storage.weapons = []
    for i in range(weapon_count):
        wid, refine = _unpack_weapon(weapon_values[i])
        storage.weapons.append(
            WeaponStorage(uid=weapon_ids_uids[i], id=wid, refine=refine)
        )

    equip_raw = [take(EQUIP_SIZE) for _ in range(equipment_count)]
    equip_uids = (
        struct.unpack_from(f"<{equipment_count}I", raw, pos) if equipment_count else ()
    )
    pos += equipment_count * 4
    storage.equipment = []
    for i in range(equipment_count):
        equipment = _unpack_equipment(equip_raw[i])
        equipment.uid = equip_uids[i]
        storage.equipment.append(equipment)

    storage.main_city.section = struct.unpack_from("<I", raw, pos)[0]
    pos += 4
    role_avatar, role_control, role_guise = struct.unpack_from("<3I", raw, pos)
    pos += 12
    storage.role.avatar = role_avatar
    storage.role.control_avatar = role_control
    storage.role.control_guise_avatar = role_guise
    time_byte = raw[pos]
    pos += 1
    storage.time.day = time_byte & 0x7
    storage.time.period = (time_byte >> 3) & 0x3
    (
        cur_floor_id,
        px,
        py,
        pz,
        rx,
        ry,
        rz,
        l1,
        l2,
        l3,
    ) = struct.unpack_from("<10I", raw, pos)
    pos += 40
    storage.big_scene.cur_floor_id = cur_floor_id if cur_floor_id != 0 else None
    storage.big_scene.position = [
        struct.unpack("<i", struct.pack("<I", px))[0],
        struct.unpack("<i", struct.pack("<I", py))[0],
        struct.unpack("<i", struct.pack("<I", pz))[0],
    ]
    storage.big_scene.rotation = [
        struct.unpack("<i", struct.pack("<I", rx))[0],
        struct.unpack("<i", struct.pack("<I", ry))[0],
        struct.unpack("<i", struct.pack("<I", rz))[0],
    ]
    storage.big_scene.lineup_avatars = [
        l1 if l1 != 0 else None,
        l2 if l2 != 0 else None,
        l3 if l3 != 0 else None,
    ]
    kb_keys = struct.unpack_from(f"<{keyboard_count}i", raw, pos) if keyboard_count else ()
    pos += keyboard_count * 4
    kb_inputs = struct.unpack_from(f"<{keyboard_count}I", raw, pos) if keyboard_count else ()
    pos += keyboard_count * 4
    mouse_keys = struct.unpack_from(f"<{mouse_count}i", raw, pos) if mouse_count else ()
    pos += mouse_count * 4
    mouse_inputs = struct.unpack_from(f"<{mouse_count}I", raw, pos) if mouse_count else ()
    pos += mouse_count * 4
    storage.keymaps = {
        "keyboard": [[int(kb_inputs[i]), int(kb_keys[i])] for i in range(keyboard_count)],
        "mouse": [[int(mouse_inputs[i]), int(mouse_keys[i])] for i in range(mouse_count)],
    }
    flags = raw[pos]
    pos += 1
    storage.global_flags = {"camera_master_mode": bool(flags & 0x1)}
    return storage


def serialize_zinni_storage(storage: Storage) -> bytes:
    out = bytearray()
    keyboard = storage.keymaps.get("keyboard", [])
    mouse = storage.keymaps.get("mouse", [])
    out += struct.pack(
        "<8I",
        CURRENT_FILE_VERSION,
        len(storage.avatars),
        len(storage.weapons),
        storage.weapon_uid_counter,
        len(storage.equipment),
        storage.equipment_uid_counter,
        len(keyboard),
        len(mouse),
    )
    out += struct.pack(
        f"<{len(storage.avatars)}Q",
        *[_pack_avatar_bits(a) for a in storage.avatars],
    ) if storage.avatars else b""
    out += struct.pack(
        f"<{len(storage.avatars)}I", *[a.id for a in storage.avatars]
    ) if storage.avatars else b""
    out += struct.pack(
        f"<{len(storage.avatars)}I",
        *[(a.weapon_uid or 0) for a in storage.avatars],
    ) if storage.avatars else b""
    for avatar in storage.avatars:
        equipped = avatar.dressed_equipment[:6]
        equipped = equipped + [None] * (6 - len(equipped))
        out += struct.pack("<6I", *[(uid or 0) for uid in equipped])
    if storage.weapons:
        out += struct.pack(
            f"<{len(storage.weapons)}Q",
            *[_pack_weapon(w) for w in storage.weapons],
        )
        out += struct.pack(
            f"<{len(storage.weapons)}I", *[w.uid for w in storage.weapons]
        )
    for equipment in storage.equipment:
        out += _pack_equipment(equipment)
    if storage.equipment:
        out += struct.pack(
            f"<{len(storage.equipment)}I", *[e.uid for e in storage.equipment]
        )
    out += struct.pack("<I", storage.main_city.section)
    out += struct.pack(
        "<3I",
        storage.role.avatar,
        storage.role.control_avatar,
        storage.role.control_guise_avatar,
    )
    out.append((storage.time.day & 0x7) | ((storage.time.period & 0x3) << 3))
    pos = storage.big_scene.position
    rot = storage.big_scene.rotation
    lineup = storage.big_scene.lineup_avatars[:3] + [None] * (3 - len(storage.big_scene.lineup_avatars))
    out += struct.pack(
        "<10i",
        storage.big_scene.cur_floor_id or 0,
        pos[0],
        pos[1],
        pos[2],
        rot[0],
        rot[1],
        rot[2],
        lineup[0] or 0,
        lineup[1] or 0,
        lineup[2] or 0,
    )
    if keyboard:
        out += struct.pack(f"<{len(keyboard)}i", *[e[1] for e in keyboard])
        out += struct.pack(f"<{len(keyboard)}I", *[e[0] for e in keyboard])
    if mouse:
        out += struct.pack(f"<{len(mouse)}i", *[e[1] for e in mouse])
        out += struct.pack(f"<{len(mouse)}I", *[e[0] for e in mouse])
    out.append(0x1 if storage.global_flags.get("camera_master_mode") else 0x0)
    return bytes(out)


__all__ = [
    "BinStorageError",
    "CURRENT_FILE_VERSION",
    "EQUIP_SIZE",
    "parse_zinni_storage",
    "serialize_zinni_storage",
]

"""会话级临时状态（对应 zinni src/Player/Temporaries.zig）。"""
from __future__ import annotations

from dataclasses import dataclass, field

from server.game import assets

ENTITY_TYPE_AVATAR = 1
ENTITY_TYPE_MONSTER = 2
ENTITY_TYPE_GADGET = 7


def make_entity_id(entity_type: int, seqn: int) -> int:
    return (seqn & 0xFFFFFF) | ((entity_type & 0xFF) << 24)


class Groups:
    def __init__(self, count_max: int, group_ids: list[int]) -> None:
        self.count_max = count_max
        self.buffer = [0] * count_max
        n = len(group_ids)
        self.buffer[:n] = group_ids
        self.inactive_count = n
        self.active_count = 0
        self.ready_count = 0

    def inactive(self) -> "InactiveIterator":
        return InactiveIterator(self)

    def flush_group_orders(self) -> list[int]:
        if self.active_count < self.ready_count:
            raise AssertionError("active_count < ready_count")
        orders_count = self.active_count - self.ready_count
        active_start = self.count_max - self.active_count
        orders = self.buffer[active_start : active_start + orders_count]
        self.ready_count = self.active_count
        return list(orders)


class InactiveIterator:
    def __init__(self, groups: Groups) -> None:
        self.groups = groups
        self.next_index = 0

    def next(self) -> int | None:
        if self.next_index >= self.groups.inactive_count:
            return None
        value = self.groups.buffer[self.next_index]
        self.next_index += 1
        return value

    def activate(self) -> None:
        g = self.groups
        assert self.next_index != 0 and g.inactive_count != 0
        self.next_index -= 1
        inactive_index = self.next_index
        group_id = g.buffer[inactive_index]
        g.buffer[inactive_index] = g.buffer[g.inactive_count - 1]
        g.inactive_count -= 1
        g.active_count += 1
        active_index = g.count_max - g.active_count
        g.buffer[active_index] = group_id


class ViewObjects:
    def __init__(self, group_id_list: list[int]) -> None:
        self.master_entity_id = make_entity_id(ENTITY_TYPE_AVATAR, 1)
        self.entity_id_seq = 2
        count_max = assets.group_table().group_count
        if count_max < len(group_id_list):
            raise ValueError("group list exceeds storage capacity")
        self.groups = Groups(count_max, list(group_id_list))

    def next_entity_id(self, entity_type: int) -> int:
        seqn = self.entity_id_seq
        self.entity_id_seq = (self.entity_id_seq + 1) & 0xFFFFFF
        return make_entity_id(entity_type, seqn)


@dataclass
class Member:
    template_id: int = 0
    damage: int = 0
    stun: int = 0
    element_abnormal_accumulation: int = 0
    recover: int = 0
    shield: int = 0


@dataclass
class Summary:
    avatars: list[Member] = field(default_factory=list)
    buddy_maybe: Member = field(default_factory=Member)

    def buddy(self) -> Member | None:
        return self.buddy_maybe if self.buddy_maybe.template_id != 0 else None

    def append_avatar(self, member: Member) -> bool:
        if len(self.avatars) >= 3:
            return False
        self.avatars.append(member)
        return True


@dataclass
class HadalOptions:
    zone_id: int = 0
    layer_index: int = 0
    sub_layer_index: int = 0
    layer_id: int = 0
    layer_item_id: int = 0
    first_room_avatar_id_list: list[int] = field(default_factory=list)
    second_room_avatar_id_list: list[int] = field(default_factory=list)
    first_room_buddy_id: int = 0
    second_room_buddy_id: int = 0
    scene_id: int = 0
    quest_id: int = 0
    play_type_id: int = 0


class HadalBattle:
    def __init__(self, options: HadalOptions) -> None:
        self.options = options
        self.room_summary_buffer: list[Summary] = []

    def room_summaries(self) -> list[Summary]:
        return self.room_summary_buffer

    def append_room_summary(self, summary: Summary) -> bool:
        if len(self.room_summary_buffer) >= 2:
            return False
        self.room_summary_buffer.append(summary)
        return True


class Temporaries:
    def __init__(self) -> None:
        self.cur_battle: HadalBattle | None = None
        self.view_objects: ViewObjects | None = None


__all__ = [
    "ENTITY_TYPE_AVATAR",
    "ENTITY_TYPE_GADGET",
    "ENTITY_TYPE_MONSTER",
    "Groups",
    "HadalBattle",
    "HadalOptions",
    "Member",
    "Summary",
    "Temporaries",
    "ViewObjects",
    "make_entity_id",
]

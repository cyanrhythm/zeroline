"""cmd_id -> handler 注册表（对应 zinni src/commands.zig）。"""
from __future__ import annotations

import importlib
import logging
import os
from typing import TYPE_CHECKING, Callable

from server.protocol import ptypes

if TYPE_CHECKING:
    from server.session import Session

Handler = Callable[["Session"], None]

HANDLER_MODULES: tuple[str, ...] = (
    "server.session_handlers_player",
    "server.session_handlers_avatar",
    "server.session_handlers_item",
    "server.session_handlers_quest",
    "server.session_handlers_misc",
    "server.session_handlers_world",
    "server.session_handlers_map",
    "server.session_handlers_hadal_zone",
    "server.session_handlers_buddy",
    "server.session_handlers_big_scene",
    "server.session_handlers_partner",
)

_log = logging.getLogger("zeroline.commands")
_HANDLERS: dict[int, Handler] | None = None


def build_registry() -> dict[int, Handler]:
    """汇总各 session_handlers_*.py 的 HANDLERS（key 可为消息名或 cmd_id）。"""
    registry: dict[int, Handler] = {}
    for module_name in HANDLER_MODULES:
        module = importlib.import_module(module_name)
        for key, handler in getattr(module, "HANDLERS", {}).items():
            if isinstance(key, int):
                cmd_id = key
                name = ptypes.request_message_name(cmd_id) or str(cmd_id)
            else:
                cmd_id = ptypes.get_cmd_id(key)
                if cmd_id is None:
                    raise KeyError(f"{module_name}: unknown message {key}")
                name = key
            if cmd_id in registry:
                raise RuntimeError(f"duplicated handler for cmd_id {cmd_id} ({name})")
            registry[cmd_id] = handler
    return registry


def get_handlers() -> dict[int, Handler]:
    global _HANDLERS
    if _HANDLERS is None:
        _HANDLERS = build_registry()
    return _HANDLERS


def execute(session: "Session") -> None:
    handlers = get_handlers()
    handler = handlers.get(session.command.cmd_id)
    if handler is not None:
        handler(session)
        return
    if session.sink.ack_packet_id != 0:
        _log.debug("unhandled command id: %d", session.command.cmd_id)
        session.sink.respond(ptypes.make("DummyScRsp"))
        if os.environ.get("ZEROLINE_DEBUG_PARTNER") == "1":
            from server.session_handlers_partner import partner_archive_message

            session.sink.respond(partner_archive_message(session.player))


__all__ = ["HANDLER_MODULES", "Handler", "build_registry", "execute", "get_handlers"]

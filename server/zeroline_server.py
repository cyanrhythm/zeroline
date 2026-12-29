"""zeroline 服务端入口与 CLI 分发。

命令与 zinni 对齐：
    serve         启动游戏服务端（默认）
    print-player  将 zinni 二进制/JSON 玩家存档转换为可读 JSON
    pack-player   将 JSON 玩家存档打包为 zinni 二进制格式
    version       打印版本号
"""
from __future__ import annotations

import argparse
import sys
from typing import Sequence

from server import __version__
from server.config import DEFAULT_CONFIG_PATH, Config, ConfigError

DEFAULT_HTTP_LISTEN_ADDRESS = "127.0.0.1:12401"
DEFAULT_GATE_LISTEN_ADDRESS = "127.0.0.1:20501"
DEFAULT_PUBLIC_URL_PREFIX = "http://127.0.0.1:12401"
DEFAULT_STORAGE_PATH = "zeroline-storage"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zeroline",
        description="Zenless Zone Zero offline server (CNPRODWin3.4.0), Python rewrite.",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="<command>")

    serve = subparsers.add_parser(
        "serve",
        help="start the game server (default when no command is given)",
    )
    serve.add_argument(
        "--config-path",
        default=DEFAULT_CONFIG_PATH,
        help=f"path to the configuration file; default is {DEFAULT_CONFIG_PATH!r}",
    )
    serve.add_argument(
        "--http-listen-address",
        default=DEFAULT_HTTP_LISTEN_ADDRESS,
        help=f"address for dispatch and sdk service; default is {DEFAULT_HTTP_LISTEN_ADDRESS!r}",
    )
    serve.add_argument(
        "--gate-listen-address",
        default=DEFAULT_GATE_LISTEN_ADDRESS,
        help=f"address for the game gateway service; default is {DEFAULT_GATE_LISTEN_ADDRESS!r}",
    )
    serve.add_argument(
        "--public-url-prefix",
        default=DEFAULT_PUBLIC_URL_PREFIX,
        help=f"prefix for publicly shared http URLs; default is {DEFAULT_PUBLIC_URL_PREFIX!r}",
    )
    serve.add_argument(
        "--storage-path",
        default=DEFAULT_STORAGE_PATH,
        help=f"path to storage directory; default is {DEFAULT_STORAGE_PATH!r}",
    )
    serve.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        default="INFO",
        help="logging level; default is 'INFO'",
    )
    serve.add_argument(
        "--log-file",
        default=None,
        help="optional path to write logs (in addition to stderr)",
    )

    print_player = subparsers.add_parser(
        "print-player",
        help="print player save data as readable JSON (zinni .bin or .json input)",
    )
    print_player.add_argument("input", nargs="?", help="input player save file")
    print_player.add_argument("--output", help="output file path")

    pack_player = subparsers.add_parser(
        "pack-player",
        help="pack JSON player save data into zinni binary format",
    )
    pack_player.add_argument("input", nargs="?", help="input zon file")
    pack_player.add_argument("--output", help="output file path")

    subparsers.add_parser("version", help="print version number and exit")
    return parser


def _not_implemented(feature: str) -> int:
    print(
        f"zeroline: {feature} is not implemented yet "
        "(skeleton stage; see docs/ROADMAP.md).",
        file=sys.stderr,
    )
    return 2


def _cmd_print_player(args: argparse.Namespace) -> int:
    from pathlib import Path

    from server.game.zon import dump_player_json, load_player_file

    if not args.input:
        print("zeroline: print-player requires an input file", file=sys.stderr)
        return 1
    try:
        storage = load_player_file(args.input)
    except Exception as exc:
        print(f"zeroline: failed to read {args.input}: {exc}", file=sys.stderr)
        return 1
    output_path = args.output or str(Path(args.input).with_suffix(".json"))
    try:
        Path(output_path).write_text(dump_player_json(storage), encoding="utf-8")
    except OSError as exc:
        print(f"zeroline: failed to write {output_path}: {exc}", file=sys.stderr)
        return 1
    print(f"zeroline: created {output_path}")
    return 0


def _cmd_pack_player(args: argparse.Namespace) -> int:
    from pathlib import Path

    from server.game.zon import dump_player_binary, load_player_file

    if not args.input:
        print("zeroline: pack-player requires an input file", file=sys.stderr)
        return 1
    try:
        storage = load_player_file(args.input)
    except Exception as exc:
        print(f"zeroline: failed to read {args.input}: {exc}", file=sys.stderr)
        return 1
    output_path = args.output or str(Path(args.input).with_suffix(".bin"))
    try:
        Path(output_path).write_bytes(dump_player_binary(storage))
    except Exception as exc:
        print(f"zeroline: failed to pack {output_path}: {exc}", file=sys.stderr)
        return 1
    print(f"zeroline: created {output_path}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    try:
        config = Config.load(args.config_path)
    except ConfigError as exc:
        print(f"zeroline: {exc}", file=sys.stderr)
        return 1

    from server.net_server import ServeOptions, run

    options = ServeOptions(
        http_listen_address=args.http_listen_address,
        gate_listen_address=args.gate_listen_address,
        public_url_prefix=args.public_url_prefix,
        storage_path=args.storage_path,
        log_level=args.log_level,
        log_file=args.log_file,
    )
    try:
        return run(config, options)
    except NotImplementedError as exc:
        print(f"zeroline: {exc}", file=sys.stderr)
        return 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(raw_argv)
    command = args.command or "serve"

    if args.command is None:
        # 与 zinni 一致：无子命令时等价于使用默认参数的 serve。
        args = parser.parse_args(["serve", *raw_argv])

    if command == "version":
        print(f"zeroline {__version__}")
        return 0
    if command == "serve":
        return _cmd_serve(args)
    if command == "print-player":
        return _cmd_print_player(args)
    if command == "pack-player":
        return _cmd_pack_player(args)

    parser.error(f"unknown command: {command}")
    return 2

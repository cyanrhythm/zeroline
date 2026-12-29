#!/usr/bin/env python3
"""对同一请求序列比较 zinni 与 zeroline 的响应差异。

默认请求（query_dispatch / loadConfig / query_gateway）会忽略配置相关的
区域名、URL 与随机加密字段；也可以用 --fixture 指定自定义请求序列：

  {
    "requests": [
      {
        "name": "query_dispatch",
        "method": "GET",
        "path": "/query_dispatch?version=CNPRODWin3.4.0",
        "headers": {},
        "body": null,
        "body_base64": null,
        "ignore": ["region_list.*.name", "region_list.*.title"]
      }
    ]
  }
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import urllib.error
import urllib.request
from typing import Any, Sequence

API_VERSION = "CNPRODWin3.4.0"
DEFAULT_REQUESTS: list[dict[str, Any]] = [
    {
        "name": "query_dispatch",
        "method": "GET",
        "path": (
            f"/query_dispatch?version={API_VERSION}&language=2"
            "&channel_id=1&sub_channel_id=1&platform=3"
        ),
        "ignore": [
            "region_list.*.name",
            "region_list.*.title",
            "region_list.*.dispatch_url",
        ],
    },
    {
        "name": "loadConfig",
        "method": "GET",
        "path": "/nap_global/mdk/shield/api/loadConfig?client=3&game_key=nap_global",
        "ignore": [],
    },
    {
        "name": "query_gateway",
        "method": "GET",
        "path": (
            f"/query_gateway?version={API_VERSION}&rsa_ver=3&language=2"
            "&platform=3&channel_id=1&sub_channel_id=1"
        ),
        "ignore": ["content", "sign"],
    },
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--zinni-http", default="http://127.0.0.1:12402")
    parser.add_argument("--zeroline-http", default="http://127.0.0.1:12401")
    parser.add_argument("--fixture", help="request sequence fixture path")
    parser.add_argument("--timeout", type=float, default=5.0)
    return parser


def _segment_match(pattern: str, part: str) -> bool:
    if pattern == "*":
        return True
    if pattern.endswith("*") and not pattern.startswith("*"):
        return part.startswith(pattern[:-1])
    if pattern.startswith("*") and not pattern.endswith("*"):
        return part.endswith(pattern[1:])
    return pattern == part


def _ignored(segments: list[str], ignore: Sequence[str]) -> bool:
    for pattern in ignore:
        parts = pattern.split(".")
        if len(parts) != len(segments):
            continue
        if all(_segment_match(p, s) for p, s in zip(parts, segments)):
            return True
    return False


def _segments_text(segments: list[str]) -> str:
    out = ""
    for part in segments:
        if part.isdigit():
            out += f"[{part}]"
        else:
            out += ("." if out else "") + part
    return out or "<root>"


def deep_diff(
    left: Any,
    right: Any,
    *,
    ignore: Sequence[str] = (),
    segments: list[str] | None = None,
    out: list[str] | None = None,
) -> list[str]:
    segments = [] if segments is None else segments
    out = [] if out is None else out
    if _ignored(segments, ignore):
        return out
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(set(left) | set(right)):
            if key not in left:
                out.append(f"{_segments_text(segments + [key])}: missing on zinni")
            elif key not in right:
                out.append(f"{_segments_text(segments + [key])}: missing on zeroline")
            else:
                deep_diff(
                    left[key],
                    right[key],
                    ignore=ignore,
                    segments=segments + [key],
                    out=out,
                )
        return out
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            out.append(
                f"{_segments_text(segments)}: length {len(left)} != {len(right)}"
            )
        for i in range(min(len(left), len(right))):
            deep_diff(
                left[i],
                right[i],
                ignore=ignore,
                segments=segments + [str(i)],
                out=out,
            )
        return out
    if left != right:
        out.append(f"{_segments_text(segments)}: {left!r} != {right!r}")
    return out


def _send(
    base_url: str,
    request: dict[str, Any],
    timeout: float,
) -> tuple[int, bytes]:
    url = base_url.rstrip("/") + request["path"]
    method = request.get("method", "GET").upper()
    headers = {str(k): str(v) for k, v in (request.get("headers") or {}).items()}
    body: bytes | None = None
    if request.get("body_base64") is not None:
        body = base64.b64decode(request["body_base64"])
    elif request.get("body") is not None:
        raw_body = request["body"]
        if isinstance(raw_body, (dict, list)):
            body = json.dumps(raw_body, separators=(",", ":")).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        elif isinstance(raw_body, str):
            body = raw_body.encode("utf-8")
        else:
            raise ValueError("unsupported body type")
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _parse_body(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {"$base64": base64.b64encode(raw).decode("ascii")}


def load_requests(fixture: str | None) -> list[dict[str, Any]]:
    if fixture is None:
        return [dict(item) for item in DEFAULT_REQUESTS]
    with open(fixture, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    requests = data.get("requests") if isinstance(data, dict) else None
    if not isinstance(requests, list):
        raise ValueError("fixture must contain a 'requests' list")
    return requests


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        requests = load_requests(args.fixture)
    except (OSError, ValueError) as exc:
        print(f"diff_zinni: failed to load fixture: {exc}", file=sys.stderr)
        return 2
    total_diffs = 0
    for request in requests:
        name = request.get("name") or request.get("path", "<request>")
        ignore = list(request.get("ignore") or [])
        try:
            z_status, z_body = _send(args.zinni_http, request, args.timeout)
            o_status, o_body = _send(args.zeroline_http, request, args.timeout)
        except Exception as exc:  # noqa: BLE001 - report and continue
            print(f"[ERROR] {name}: {exc}", file=sys.stderr)
            return 2
        diffs: list[str] = []
        if z_status != o_status:
            diffs.append(f"<status>: {z_status} != {o_status}")
        else:
            diffs = deep_diff(
                _parse_body(z_body),
                _parse_body(o_body),
                ignore=ignore,
            )
        if diffs:
            total_diffs += len(diffs)
            print(f"[DIFF] {name} ({len(diffs)})")
            for line in diffs:
                print(f"  {line}")
        else:
            print(f"[OK] {name}")
    print(
        f"diff_zinni: {len(requests)} request(s), {total_diffs} difference(s)"
    )
    return 1 if total_diffs else 0


if __name__ == "__main__":
    raise SystemExit(main())

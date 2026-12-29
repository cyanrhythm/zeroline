"""网络地址解析辅助。"""
from __future__ import annotations


def parse_host_port(address: str) -> tuple[str, int]:
    """解析 'host:port'（IPv4/主机名）；端口 0 表示随机端口。"""
    if ":" not in address:
        raise ValueError(f"bad listen address (expected host:port): {address!r}")
    host, port_text = address.rsplit(":", 1)
    if not host:
        host = "0.0.0.0"
    try:
        port = int(port_text, 10)
    except ValueError:
        raise ValueError(f"bad port in address: {address!r}") from None
    if not 0 <= port <= 65535:
        raise ValueError(f"port out of range: {address!r}")
    return host, port


def format_host_port(host: str, port: int) -> str:
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


__all__ = ["format_host_port", "parse_host_port"]

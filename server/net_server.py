"""进程生命周期与 HTTP + Gateway 双监听入口。"""
from __future__ import annotations

import logging
import signal
import threading
from dataclasses import dataclass
from pathlib import Path

from server.config import Config
from server.gateway import GatewayServer
from server.http_server import HttpServer
from server.logging_setup import configure_logging
from server.store.store import Store

_log = logging.getLogger("zeroline.server")


@dataclass(frozen=True)
class ServeOptions:
    http_listen_address: str = "127.0.0.1:12401"
    gate_listen_address: str = "127.0.0.1:20501"
    public_url_prefix: str = "http://127.0.0.1:12401"
    storage_path: str = "zeroline-storage"
    log_level: str = "INFO"
    log_file: str | None = None


def run(config: Config, options: ServeOptions) -> int:
    """启动服务端并阻塞直到收到退出信号。"""
    configure_logging(options.log_level, options.log_file)
    storage_path = Path(options.storage_path)
    storage_path.mkdir(parents=True, exist_ok=True)
    store = Store.open(storage_path)
    http = HttpServer(
        config,
        options.http_listen_address,
        store,
        public_url_prefix=options.public_url_prefix,
        gateway_address=options.gate_listen_address,
    )
    gateway = GatewayServer(config, options.gate_listen_address, store)
    stop_event = threading.Event()

    def _handle_signal(signum, frame) -> None:  # type: ignore[no-untyped-def]
        _log.info("received signal %s, shutting down...", signum)
        stop_event.set()

    previous_handlers: dict[int, object] = {}
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            previous_handlers[sig] = signal.signal(sig, _handle_signal)
        except (ValueError, OSError):
            pass

    try:
        http.start()
        gateway.start()
        http_host, http_port = http.address
        gate_host, gate_port = gateway.address
        _log.info("http listening at http://%s:%d", http_host, http_port)
        _log.info("gateway is listening at tcp://%s:%d", gate_host, gate_port)
        _log.info("zeroline is ready (region=%s, version=%s)", config.region_name, config.version.tag)
        while not stop_event.wait(0.5):
            pass
        return 0
    except KeyboardInterrupt:
        _log.info("interrupted, shutting down...")
        return 0
    except OSError as exc:
        _log.error("failed to start server: %s", exc)
        return 1
    finally:
        gateway.shutdown()
        http.shutdown()
        store.close()
        for sig, handler in previous_handlers.items():
            try:
                signal.signal(sig, handler)  # type: ignore[arg-type]
            except (ValueError, OSError):
                pass


__all__ = ["ServeOptions", "run"]

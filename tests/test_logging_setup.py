from __future__ import annotations

import logging
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.logging_setup import clear_logging_handlers, configure_logging
from server.zeroline_server import build_parser


class LoggingSetupTest(unittest.TestCase):
    def tearDown(self) -> None:
        clear_logging_handlers()

    def test_log_file_and_level(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = pathlib.Path(tmp) / "nested" / "zeroline.log"
            configure_logging("DEBUG", str(log_path))
            logger = logging.getLogger("zeroline.test")
            logger.debug("hello-log-file-123")
            for handler in logging.getLogger().handlers:
                handler.flush()
            self.assertTrue(log_path.is_file())
            content = log_path.read_text(encoding="utf-8")
            self.assertIn("DEBUG", content)
            self.assertIn("hello-log-file-123", content)
            # 重复配置不会累积旧 handler
            configure_logging("WARNING", None)
            logger.debug("should-not-appear")
            self.assertFalse(logger.isEnabledFor(logging.DEBUG))
            with self.assertRaises(ValueError):
                configure_logging("NOT_A_LEVEL")

    def test_cli_serve_logging_args(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            ["serve", "--log-level=DEBUG", "--log-file=logs/test.log"]
        )
        self.assertEqual(args.log_level, "DEBUG")
        self.assertEqual(args.log_file, "logs/test.log")
        defaults = parser.parse_args(["serve"])
        self.assertEqual(defaults.log_level, "INFO")
        self.assertIsNone(defaults.log_file)


if __name__ == "__main__":
    unittest.main()

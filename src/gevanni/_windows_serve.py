"""GUI entry point for the Windows logon task that runs gevanni serve."""

import io
import logging
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from logging.handlers import RotatingFileHandler
from pathlib import Path


class _LogStream(io.TextIOBase):
    def __init__(self, logger: logging.Logger, level: int):
        self.logger = logger
        self.level = level
        self.pending = ""

    @property
    def encoding(self):
        return "utf-8"

    def write(self, text):
        self.pending += text
        while "\n" in self.pending:
            line, self.pending = self.pending.split("\n", 1)
            self.logger.log(self.level, "%s", line.rstrip("\r"))
        return len(text)

    def flush(self):
        if self.pending:
            self.logger.log(self.level, "%s", self.pending)
            self.pending = ""


@contextmanager
def _file_logging(root: Path, *, max_bytes=10 * 1024 * 1024, backup_count=3):
    directory = root / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        directory / "serve.log", maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger = logging.getLogger()
    previous_handlers, previous_level = logger.handlers[:], logger.level
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    stdout = _LogStream(logging.getLogger("gevanni.stdout"), logging.INFO)
    stderr = _LogStream(logging.getLogger("gevanni.stderr"), logging.ERROR)
    try:
        with redirect_stdout(stdout), redirect_stderr(stderr):
            yield
    finally:
        stdout.flush()
        stderr.flush()
        logger.handlers = previous_handlers
        logger.setLevel(previous_level)
        handler.close()


def main() -> int:
    """Keep the task running with the service and return failures to Task Scheduler."""
    root = Path.home() / ".gevanni"
    with _file_logging(root):
        try:
            # Initialize file logging before loading the server command.
            from gevanni.cli import app

            result = app(["serve", "--root", str(root)], prog_name="gevanni", standalone_mode=False)
            return result if isinstance(result, int) else 0
        except SystemExit as error:
            return error.code if isinstance(error.code, int) else 1
        except KeyboardInterrupt:
            return 0
        except Exception:
            logging.getLogger(__name__).exception("Could not run the gevanni background service")
            return 1

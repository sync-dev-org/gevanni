"""GUI entry point for the Windows logon task that runs gevanni serve."""

import io
import logging
import os
from contextlib import contextmanager, redirect_stderr, redirect_stdout, suppress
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


class _LogHandler(RotatingFileHandler):
    """Keep the service's calls to the log working when a rotation or a write fails."""

    _reporting = False

    def doRollover(self):
        # Our own handle also blocks a rename on Windows. The next write reopens serve.log.
        stream, self.stream = self.stream, None
        backups = (f"{self.baseFilename}.{number}" for number in range(1, self.backupCount + 1))
        with suppress(OSError):
            stream.close()
            # Windows cannot rename a file that another program has open. Renaming each file to
            # itself finds that out before an old log is removed or moved. The next line retries.
            for name in (self.baseFilename, *backups):
                if os.path.exists(name):
                    os.rename(name, name)
            super().doRollover()

    def handleError(self, record):
        # The report goes to sys.stderr, which writes to this log. Do not report its own failure.
        if self._reporting:
            return
        self._reporting = True
        try:
            super().handleError(record)
        finally:
            self._reporting = False


@contextmanager
def _file_logging(root: Path, *, max_bytes=10 * 1024 * 1024, backup_count=3):
    directory = root / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    handler = _LogHandler(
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
            from gevanni.server import serve

            serve(root, use_uvicorn_log_config=False)
            return 0
        except SystemExit as error:
            return error.code if isinstance(error.code, int) else 1
        except KeyboardInterrupt:
            return 0
        except Exception:
            logging.getLogger(__name__).exception("Could not run the gevanni background service")
            return 1

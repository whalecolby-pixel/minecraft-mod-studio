"""Runs one QProcess per instance (Build, Client 1, Client 2, Server) and streams output."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal


class ProcessManager(QObject):
    output = Signal(str, str)          # instance key, text
    started = Signal(str)              # instance key
    finished = Signal(str, int)        # instance key, exit code

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._processes: dict[str, QProcess] = {}
        # Each run's output is also written to <log_dir>/<key>.log, where the MCP server
        # and the crash explainer read it.
        self.log_dir: Path | None = None
        self.output.connect(self._log)

    def _log(self, key: str, text: str) -> None:
        if not self.log_dir:
            return
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            with open(self.log_dir / f"{key}.log", "a", encoding="utf-8") as handle:
                handle.write(text)
        except OSError:
            pass

    def is_running(self, key: str) -> bool:
        process = self._processes.get(key)
        return bool(process and process.state() != QProcess.NotRunning)

    def running_keys(self) -> list[str]:
        return [key for key in self._processes if self.is_running(key)]

    def start(self, key: str, argv: list[str], cwd: Path, java_home: Path | None = None) -> bool:
        if self.is_running(key):
            self.output.emit(key, f"[studio] {key} is already running\n")
            return False
        process = QProcess(self)
        process.setProcessChannelMode(QProcess.MergedChannels)
        process.setWorkingDirectory(str(cwd))
        env = QProcessEnvironment.systemEnvironment()
        if java_home:
            env.insert("JAVA_HOME", str(java_home))
        env.insert("TERM", "dumb")
        process.setProcessEnvironment(env)
        process.readyReadStandardOutput.connect(lambda: self._read(key, process))
        process.finished.connect(lambda code, _status: self._finished(key, code))
        process.errorOccurred.connect(lambda err: self.output.emit(key, f"[studio] process error: {err}\n"))
        self._processes[key] = process
        if self.log_dir:
            (self.log_dir / f"{key}.log").unlink(missing_ok=True)
        self.output.emit(key, f"[studio] $ {' '.join(argv)}\n")
        process.start(argv[0], argv[1:])
        self.started.emit(key)
        return True

    def stop(self, key: str) -> None:
        process = self._processes.get(key)
        if process and process.state() != QProcess.NotRunning:
            self.output.emit(key, "[studio] stopping...\n")
            process.terminate()
            if not process.waitForFinished(5000):
                process.kill()

    def stop_all(self) -> None:
        for key in list(self._processes):
            self.stop(key)

    def _read(self, key: str, process: QProcess) -> None:
        data = bytes(process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if data:
            self.output.emit(key, data)

    def _finished(self, key: str, code: int) -> None:
        self.output.emit(key, f"[studio] exited with code {code}\n")
        self.finished.emit(key, code)

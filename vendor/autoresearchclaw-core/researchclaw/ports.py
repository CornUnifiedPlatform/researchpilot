"""Private framed IPC: scientific workers never own credentials or executors."""

from __future__ import annotations

import json
import os
import struct
import threading
from pathlib import Path

MAX_FRAME = 64 * 1024 * 1024


class PipeChannel:
    """Two inherited anonymous pipes; unrelated stdout/stderr never enter frames."""

    def __init__(self, read_fd: int, write_fd: int):
        self.read_fd = read_fd
        self.write_fd = write_fd

    def recv(self, size):
        return os.read(self.read_fd, size)

    def sendall(self, data):
        view = memoryview(data)
        while view:
            written = os.write(self.write_fd, view)
            view = view[written:]

    def close(self):
        os.close(self.read_fd)
        os.close(self.write_fd)


class PortError(BaseException):
    """Control/failure boundary that upstream broad Exception handlers cannot swallow."""

    def __init__(self, error: dict):
        self.error = error
        super().__init__(error.get("message", "Parent operation failed"))


def receive(sock) -> dict:
    def exact(size):
        data = bytearray()
        while len(data) < size:
            chunk = sock.recv(size - len(data))
            if not chunk:
                raise EOFError("Private worker channel closed")
            data.extend(chunk)
        return bytes(data)

    size = struct.unpack("!I", exact(4))[0]
    if not 0 < size <= MAX_FRAME:
        raise ValueError("Invalid private frame length")
    value = json.loads(exact(size))
    if not isinstance(value, dict):
        raise ValueError("Private frame must be an object")
    return value


def send(sock, value: dict) -> None:
    body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(body) > MAX_FRAME:
        raise ValueError("Private frame exceeds limit")
    sock.sendall(struct.pack("!I", len(body)) + body)


class RuntimePort:
    def __init__(self, sock, context: dict):
        self.socket = sock
        self.context = context
        self._lock = threading.Lock()
        self._sequence = 0
        self.receipts: list[dict] = []

    def request(self, operation: str, payload: dict) -> dict:
        with self._lock:
            self._sequence += 1
            identity = self._sequence
            send(
                self.socket,
                {"type": "request", "id": identity, "operation": operation, "payload": payload},
            )
            frame = receive(self.socket)
            if frame.get("id") != identity or frame.get("type") != "response":
                raise PortError(
                    {"code": "invalid_ipc_response", "message": "Mismatched parent response"}
                )
            if "error" in frame:
                raise PortError(frame["error"])
            result = frame.get("result")
            if not isinstance(result, dict):
                raise PortError(
                    {"code": "invalid_port_result", "message": "Expected parent object result"}
                )
            receipt = {"operation": operation, "payload": payload, "result": result}
            self.receipts.append(receipt)
            # Persist each completed response before later validation can fail.
            # This is process evidence only; it does not mark the stage successful.
            from researchclaw.pipeline.stages import Stage

            stage = Stage[self.context["stage"].upper()]
            directory = Path(self.context["workspace"]) / f"stage-{int(stage):02d}"
            directory.mkdir(parents=True, exist_ok=True)
            with (directory / "port-receipts.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(receipt, ensure_ascii=False, allow_nan=False) + "\n")
            return result


_runtime: RuntimePort | None = None


def bind(port: RuntimePort) -> None:
    global _runtime
    if _runtime is not None:
        raise RuntimeError("Each process runs exactly one stage")
    _runtime = port


def runtime() -> RuntimePort:
    if _runtime is None:
        raise RuntimeError("Core requires an explicit parent runtime port")
    return _runtime

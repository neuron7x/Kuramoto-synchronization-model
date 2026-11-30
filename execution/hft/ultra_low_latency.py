# Copyright (c) 2023-2026 Yaroslav Vasylenko (neuron7xLab)
# SPDX-License-Identifier: MIT
"""Ultra low latency order management primitives."""

from __future__ import annotations

import asyncio
import mmap
import struct
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional


class HardwareClock:
    """Expose microsecond precision timestamps using ``time.time_ns``."""

    @staticmethod
    def now_us() -> int:
        """Return current wall-clock time as integer microseconds since the Unix epoch.

        Computed as ``time.time_ns() // 1_000`` (floor); no hardware clock is read and the value is
        not monotonic.
        """
        return time.time_ns() // 1_000


class HardwareTimestamp:
    """Helper for hardware derived timestamp payloads."""

    @staticmethod
    def from_raw(seconds: int, nanoseconds: int) -> int:
        """Combine a ``(seconds, nanoseconds)`` pair into integer microseconds.

        Returns ``seconds * 1_000_000 + nanoseconds // 1_000``. Inputs are not range-checked, so
        ``nanoseconds >= 1_000_000_000`` or negative values are folded in arithmetically.
        """
        return seconds * 1_000_000 + nanoseconds // 1_000


class ZeroCopyCodec:
    """Serialize and deserialize orders without intermediate copies."""

    _struct = struct.Struct("!QdI")

    @classmethod
    def encode(cls, sequence: int, price: float, size: int) -> memoryview:
        """Pack ``(sequence, price, size)`` into a newly allocated 20-byte buffer.

        Layout ``!QdI`` (network byte order, no padding): uint64 ``sequence``, float64 ``price``,
        uint32 ``size``. Returns a ``memoryview`` over a fresh ``bytearray``.

        Raises:
            struct.error: if ``sequence`` or ``size`` is negative or exceeds its field width.
        """
        buffer = bytearray(cls._struct.size)
        cls._struct.pack_into(buffer, 0, sequence, price, size)
        return memoryview(buffer)

    @classmethod
    def decode(cls, payload: memoryview) -> tuple[int, float, int]:
        """Unpack ``(sequence, price, size)`` from the first 20 bytes of ``payload``.

        Inverse of :meth:`encode`; bytes after offset 20 are ignored.

        Raises:
            struct.error: if ``payload`` is shorter than 20 bytes.
        """
        return cls._struct.unpack_from(payload, 0)


class DisruptorQueue:
    """Single-producer single-consumer ring buffer inspired by LMAX."""

    def __init__(self, capacity: int) -> None:
        if capacity <= 0 or capacity & (capacity - 1) != 0:
            raise ValueError("capacity must be a power of two")
        self._capacity = capacity
        self._mask = capacity - 1
        self._entries = [None] * capacity
        self._write_sequence = 0
        self._read_sequence = 0
        self._available = threading.Event()

    def publish(self, item: memoryview) -> None:
        """Store ``item`` in the next write slot and set the availability event.

        There is no back-pressure: when the producer is ``capacity`` items ahead of the consumer, an
        unread slot is overwritten without error. No locking; correct only with one producer thread
        and one consumer thread.
        """
        next_seq = self._write_sequence
        index = next_seq & self._mask
        self._entries[index] = item
        self._write_sequence = next_seq + 1
        self._available.set()

    def poll(self) -> Optional[memoryview]:
        """Return the next unread item and clear its slot, or ``None`` if none is unread.

        On the empty path the availability event is cleared before returning ``None``.
        """
        if self._read_sequence >= self._write_sequence:
            self._available.clear()
            return None
        index = self._read_sequence & self._mask
        item = self._entries[index]
        self._entries[index] = None
        self._read_sequence += 1
        return item

    def wait_and_poll(self, timeout: float | None = None) -> Optional[memoryview]:
        """Poll; if empty, wait up to ``timeout`` seconds for a publish and poll once more.

        ``timeout=None`` waits indefinitely. Returns ``None`` on timeout or if the second poll finds
        nothing.
        """
        item = self.poll()
        if item is not None:
            return item
        if not self._available.wait(timeout):
            return None
        return self.poll()


class RDMATransport:
    """Simplified RDMA abstraction for colocated exchange gateways."""

    def __init__(self, send_fn: Callable[[memoryview], None]) -> None:
        self._send = send_fn

    def send(self, frame: memoryview) -> None:
        """Pass ``frame`` unchanged to the injected ``send_fn``; its exceptions propagate."""
        self._send(frame)


class KernelBypassSocket:
    """Facade over a DPDK-backed TX queue."""

    def __init__(self, tx_fn: Callable[[memoryview], None]) -> None:
        self._tx_fn = tx_fn

    def send(self, payload: memoryview) -> None:
        """Pass ``payload`` unchanged to the injected ``tx_fn``; its exceptions propagate."""
        self._tx_fn(payload)


class FPGAIndicatorEngine:
    """Delegate indicator computation to a hardware accelerator."""

    def __init__(self, shared_mem: mmap.mmap) -> None:
        self._shared_mem = shared_mem

    def write_inputs(self, data: bytes) -> None:
        """Write ``data`` at offset 0 of the shared memory map.

        Errors raised by ``mmap.write`` (e.g. ``ValueError`` when ``data`` does not fit) propagate.
        """
        self._shared_mem.seek(0)
        self._shared_mem.write(data)

    def read_output(self, size: int) -> bytes:
        """Read up to ``size`` bytes from offset 0 of the shared memory map.

        Fewer bytes are returned if the map is shorter than ``size``.
        """
        self._shared_mem.seek(0)
        return self._shared_mem.read(size)


@dataclass(slots=True)
class OrderEnvelope:
    """Metadata of an order accepted by :meth:`UltraLowLatencyOMS.submit`.

    ``sequence`` is a microsecond wall-clock reading used as the sequence id; ``timestamp_us`` is a
    second, separate reading (microseconds since the Unix epoch). ``price`` and ``size`` are stored
    as passed, without validation.
    """

    sequence: int
    price: float
    size: int
    timestamp_us: int


class UltraLowLatencyOMS:
    """High-frequency order management system skeleton."""

    def __init__(self, capacity: int, transmitter: RDMATransport | KernelBypassSocket) -> None:
        self._queue = DisruptorQueue(capacity)
        self._transmitter = transmitter

    def submit(self, price: float, size: int) -> OrderEnvelope:
        """Encode an order, enqueue the payload for transmission and return its envelope.

        ``sequence`` is :meth:`HardwareClock.now_us` at call time, so two submits within the same
        microsecond share a sequence id. ``price`` and ``size`` are not validated here.

        Raises:
            struct.error: from :meth:`ZeroCopyCodec.encode` if ``size`` does not fit uint32.
        """
        sequence = HardwareClock.now_us()
        payload = ZeroCopyCodec.encode(sequence, price, size)
        envelope = OrderEnvelope(sequence, price, size, HardwareClock.now_us())
        self._queue.publish(payload)
        return envelope

    async def start(self) -> None:
        """Forward queued payloads to the transmitter until the task is cancelled.

        Each iteration waits up to 1 ms (``wait_and_poll`` in the default executor) for a payload,
        yields to the event loop when none arrives, and otherwise calls ``transmitter.send``. Never
        returns normally; an exception from the transmitter propagates and ends the loop.
        """
        loop = asyncio.get_running_loop()
        while True:
            payload = await loop.run_in_executor(None, self._queue.wait_and_poll, 0.001)
            if payload is None:
                await asyncio.sleep(0)
                continue
            self._transmitter.send(payload)


__all__ = [
    "DisruptorQueue",
    "FPGAIndicatorEngine",
    "HardwareClock",
    "HardwareTimestamp",
    "KernelBypassSocket",
    "OrderEnvelope",
    "RDMATransport",
    "UltraLowLatencyOMS",
    "ZeroCopyCodec",
]

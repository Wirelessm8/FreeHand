#!/usr/bin/env python3
"""Global FIFO for agent turns across chats.

One active turn per slot (capacity = number of workers; derived from the llama
server's -np, currently 1). A chat that wants to start a turn but finds no free
slot joins a global queue. When a turn finishes (busy -> False in Controller.work
finally), the slot is freed and the next queued chat is started. All chats of all
(trusted) users share this one queue.
"""
from __future__ import annotations

import threading


class GlobalFIFO:
    """A capacity-limited FIFO gate over chat turns."""

    def __init__(self, capacity: int = 1, enabled: bool = False) -> None:
        self.capacity = max(1, int(capacity))
        self.enabled = enabled
        self._lock = threading.Lock()
        self._running = 0
        self._pending: list = []            # [(controller, text, images), ...]

    def request(self, controller, text: str, images: list) -> bool:
        """Try to take a slot for a turn. True -> run now; False -> wait in queue."""
        if not self.enabled:
            return True
        with self._lock:
            if self._running < self.capacity and not getattr(controller, "busy", False):
                self._running += 1
                return True
            self._pending.append((controller, text, list(images or [])))
            return False

    def complete(self):
        """A turn finished: free a slot; return the next (controller, text, images)
        to start, or None. Run begin_queued_turn on the result WITHOUT holding our
        lock, so this never nests with a Controller's own lock."""
        if not self.enabled:
            return None
        with self._lock:
            if self._running > 0:
                self._running -= 1
            while self._pending and self._running < self.capacity:
                controller, text, images = self._pending.pop(0)
                if getattr(controller, "busy", False) or getattr(controller, "closed", False):
                    continue
                self._running += 1
                return controller, text, images
            return None

    def state(self) -> dict:
        with self._lock:
            return {"running": self._running, "capacity": self.capacity, "waiting": len(self._pending),
                    "enabled": self.enabled}


GLOBAL_FIFO = GlobalFIFO()

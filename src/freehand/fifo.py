#!/usr/bin/env python3
"""Global FIFO for agent turns across chats.

One active turn per slot (capacity = number of workers; derived from the llama
server's -np, currently 1). A chat that wants to start a turn but finds no free
slot joins a global queue. A chat appears in the queue at most once: every message
sent to it while it waits is appended to that chat's own pending list, so nothing
is lost. When the chat gets a slot, the first message starts the turn and the rest
are handed to it to drain right after -- the chat unloads its whole queue before
the next chat starts. When a turn finishes (busy -> False in Controller.work
finally), the slot is freed and the next queued chat is started.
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
        self._pending: list = []            # [controller, ...] arrival order, no duplicates
        self._msgs: dict = {}               # id(controller) -> [(text, images), ...]

    def request(self, controller, text: str, images: list) -> bool:
        """Try to take a slot for a turn. True -> run now; False -> wait in queue.
        A chat already queued is not listed twice; its message is appended."""
        if not self.enabled:
            return True
        cid = id(controller)
        with self._lock:
            if self._running < self.capacity and not getattr(controller, "busy", False):
                self._running += 1
                return True
            if cid not in self._msgs:
                self._pending.append(controller)
                self._msgs[cid] = []
            self._msgs[cid].append((text, list(images or [])))
            return False

    def complete(self):
        """A turn finished: free a slot; return (controller, [(text, images), ...]) to
        start, or None. The caller runs begin_queued_turn WITHOUT holding our lock,
        so this never nests with a Controller's own lock."""
        if not self.enabled:
            return None
        with self._lock:
            if self._running > 0:
                self._running -= 1
            while self._pending and self._running < self.capacity:
                controller = self._pending.pop(0)
                cid = id(controller)
                msgs = self._msgs.pop(cid, [])
                if not msgs or getattr(controller, "busy", False) or getattr(controller, "closed", False):
                    continue
                self._running += 1
                return controller, msgs
            return None

    def position(self, controller) -> int:
        """1-based position of a queued chat, or 0 if it is not waiting."""
        with self._lock:
            cid = id(controller)
            for i, c in enumerate(self._pending):
                if id(c) == cid:
                    return i + 1
            return 0

    def queued_controllers(self) -> list:
        """The controllers waiting for a slot, in arrival order (a copy)."""
        with self._lock:
            return list(self._pending)

    def state(self) -> dict:
        with self._lock:
            return {"running": self._running, "capacity": self.capacity, "waiting": len(self._pending),
                    "queued_messages": sum(len(v) for v in self._msgs.values()), "enabled": self.enabled}


GLOBAL_FIFO = GlobalFIFO()

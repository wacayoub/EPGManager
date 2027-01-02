# -*- coding: utf-8 -*-
"""rc109: one worker thread for My channels.

The screens hand over small jobs and paint finished results, so the remote
never waits. For each name only the latest job counts, and the lowest
priority number runs first.
"""
from __future__ import print_function

import threading

from .logger import get_logger

log = get_logger(__name__)


class Worker(object):
    def __init__(self):
        self._jobs, self._results = {}, {}
        self._lock, self._wake = threading.Lock(), threading.Event()
        self._closing = False
        threading.Thread(target=self._run, daemon=True).start()

    def submit(self, name, work, priority=5):
        with self._lock:
            self._jobs[name] = (priority, work)
        self._wake.set()

    def take(self, *names):
        """The finished results of these jobs: {name: result}. A job that
        failed gives None."""
        with self._lock:
            return dict((n, self._results.pop(n)) for n in names if n in self._results)

    def close(self):
        self._closing = True
        self._wake.set()

    def _run(self):
        while True:
            self._wake.wait()
            with self._lock:
                if self._closing:
                    return
                if not self._jobs:
                    self._wake.clear()
                    continue
                name = min(self._jobs, key=lambda n: self._jobs[n][0])
                _priority, work = self._jobs.pop(name)
            try:
                result = work()
            except Exception:
                log.exception("My channels: %s", name)
                result = None
            with self._lock:
                self._results[name] = result

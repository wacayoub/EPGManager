# -*- coding: utf-8 -*-
"""Starts the updates of the guide and tells the screens how far they are."""
from __future__ import print_function

from .logger import get_logger
from .config import Config

log = get_logger(__name__)


class Manager(object):
    def __init__(self, config=None):
        self.config = config or Config()
        self._busy = False
        self._cycle_runner = None

    def is_busy(self):
        return self._busy

    # -- v6.3 single automatic EPG cycle --------------------------------
    def run_fast_import_async(self, on_complete=None):
        """Import selected EPG with Native-EPGImport style source handling.

        Internet feeds are fetched directly from their provider at import time
        so the user never has to run a separate Update Source step. Existing
        SRP/channel maps are reused and only missing source maps are built.
        """
        if self._busy:
            log.warning("Fast EPG import requested while Manager is busy")
            return False
        from .epg_cycle import EPGCycleRunner
        runner = EPGCycleRunner(self, self.config, on_complete=on_complete,
                                scope_label="FAST IMPORT")
        self._cycle_runner = runner
        return runner.start()

    def run_catalogue_import_async(self, source_id, on_complete=None):
        """Import exactly one Smart Sources feed.

        Remote feeds are fetched directly from their provider (Native
        EPGImport style). No other selected source participates.
        """
        if self._busy:
            return False
        from .epg_cycle import EPGCycleRunner
        from .source_preferences import FixedCatalogueSelection
        try:
            selection = FixedCatalogueSelection(source_id)
        except Exception:
            log.exception("Invalid catalogue source %s", source_id)
            return False
        runner = EPGCycleRunner(self, self.config, on_complete=on_complete,
                                preferences=selection, scope_label="SOURCE IMPORT")
        self._cycle_runner = runner
        return runner.start()

    def get_cycle_status(self):
        runner = getattr(self, "_cycle_runner", None)
        if runner is None:
            return {"running": False, "done": False, "stage": "IDLE", "elapsed": 0}
        return runner.status()

"""Work that happens without anybody asking: deleting what is due and showing that checkpoints still arrive."""

from __future__ import annotations

import logging
import threading

from . import retention
from .store import CaseStore

log = logging.getLogger("kyc.upkeep")
EVERY = 6 * 60 * 60  # seconds


def start(store: CaseStore) -> threading.Event:
    """Runs at once and then every six hours, until the returned event is set."""
    stop = threading.Event()

    def work() -> None:
        while True:
            for task in (retention.apply, CaseStore.sign_of_life):
                try:
                    task(store)
                except Exception:
                    log.exception("%s failed and will be tried again", task.__name__)
            if stop.wait(EVERY):
                return

    threading.Thread(target=work, name="upkeep", daemon=True).start()
    return stop

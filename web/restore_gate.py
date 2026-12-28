"""No changes while a restore is being prepared or waiting for the restart.

Preparing a restore takes a safety backup of the practice as it stands, and
the next start replaces everything with the older copy. Anything saved in
between was in neither: a client added after "Restore prepared" vanished
from the live database and from every backup (outside review, 2026-12-28).
So from the moment a restore is chosen until EdgeCase is restarted, or the
restore is cancelled, requests that change something are refused.
"""

import threading
from contextlib import contextmanager

from utils import backup

MESSAGE = ("A restore is waiting, so this was not saved. Close EdgeCase and "
           "reopen it to finish the restore, or cancel it on the Backups page.")

_state = threading.Condition()
_changes_running = 0
_preparing = False


def begin_change():
    """Register a request that may write. False means it must be refused."""
    global _changes_running
    with _state:
        if _preparing or backup.check_restore_pending():
            return False
        _changes_running += 1
        return True


def end_change():
    global _changes_running
    with _state:
        _changes_running -= 1
        _state.notify_all()


@contextmanager
def no_changes(timeout=20):
    """Hold off new changes and wait for those already running to finish."""
    global _preparing
    with _state:
        if _preparing:
            raise RuntimeError("A restore is already being prepared.")
        _preparing = True
        try:
            if not _state.wait_for(lambda: _changes_running == 0, timeout):
                raise RuntimeError("EdgeCase is still saving something else. "
                                   "Try again in a moment.")
        except BaseException:
            _preparing = False
            raise
    try:
        yield
    finally:
        with _state:
            _preparing = False

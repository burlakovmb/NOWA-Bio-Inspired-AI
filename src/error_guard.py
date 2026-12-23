"""Report the part of a step that an internal error took away, instead of hiding it (issue #15).

A broad handler keeps a live agent running when one part of a step fails. It must not hide that the part is lost.

``NOWA_STRICT_ERRORS=1`` (set by the core test suite) lets the error through. Production logs a warning, with the
traceback once per place and exception type, and goes on without the lost part.
"""

import logging
import os
import sys

from learning_guard import WakingLearningError

_LOG = logging.getLogger("nowa.errors")

_REPORTED = set()


def strict_errors_enabled() -> bool:
    raw = str(os.environ.get("NOWA_STRICT_ERRORS", "")).strip().lower()
    return raw in {"1", "true", "yes", "on"}


def report_error(place: str, lost: str) -> None:
    """Call it first in an ``except`` block. ``lost`` names what the agent goes on without."""
    error = sys.exc_info()[1]
    # WakingLearningError exists only under NOWA_STRICT_LEARNING, which promises to raise it.
    if strict_errors_enabled() or isinstance(error, WakingLearningError):
        raise
    report = (place, type(error))
    if report not in _REPORTED:
        _REPORTED.add(report)
        _LOG.warning(
            "%s failed; lost: %s (reported once, set NOWA_STRICT_ERRORS=1 to raise)", place, lost, exc_info=True
        )

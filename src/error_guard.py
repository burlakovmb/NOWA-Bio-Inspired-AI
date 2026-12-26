"""Report the part of a step that an internal error took away, instead of hiding it (issue #15).

A broad handler keeps a live agent running when one part of a step fails. It must not hide that the part is lost.

``NOWA_STRICT_ERRORS=1`` (set by the core test suite) lets the error through. Production logs a warning, with the
traceback once per place and exception type, and goes on without the lost part.
"""

import logging
import math
import os
import sys
from typing import Optional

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


def report_input(place: str, value: object, used: str) -> None:
    """Call it when an input of the host is NaN or infinite. ``used`` names what the agent goes on with instead.

    No exception marks such a number, and the clamps of the core turn NaN into the largest signal:
    ``max(0.0, min(1.0, nan))`` is ``1.0``.
    """
    if strict_errors_enabled():
        raise ValueError(f"{place} is {value!r}, not a finite number")
    log_input(place, value, used)


def log_input(place: str, value: object, used: str) -> None:
    """The warning of ``report_input`` alone, for an input whose contract says what a wrong value means."""
    report = (place, ValueError)
    if report not in _REPORTED:
        _REPORTED.add(report)
        _LOG.warning("%s is %r, not a finite number; used: %s (reported once)", place, value, used)


def finite_input(value, place: str, unknown: float, low: Optional[float] = None, high: Optional[float] = None) -> float:
    """One number from the host. A finite one is returned as it is, also outside of ``low`` and ``high``.

    NaN was not measured and gives ``unknown``. An infinite number gives the end of the range on its side, or
    ``unknown`` if the range has none. What is not a number at all raises the error of ``float``.
    """
    number = value if isinstance(value, (int, float)) else float(value)
    if math.isfinite(number):
        return number
    end = None if math.isnan(number) else high if number > 0.0 else low
    used = unknown if end is None else end
    report_input(place, value, str(used))
    return used

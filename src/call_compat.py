"""Call a collaborator that may have a shorter signature, without retrying the call (issue #15).

A host or a test may replace a core component with an object whose method takes fewer arguments. The core used to
find that out by calling and repeating the call with fewer arguments on ``TypeError``. A ``TypeError`` raised
*inside* the method looked the same: the call ran twice and lost the reward or other arguments. Here the signature
is read before the call, the call happens once, and an error raised inside it reaches the caller.
"""

import inspect
import logging
import weakref
from typing import Any, Callable, Dict, Mapping, Optional

_LOG = logging.getLogger("nowa.call_compat")

# Function -> names it takes as keywords, or None when it takes any. inspect.signature costs about 10 us, and the
# agent asks on every step. Bound methods apart: the same function called directly also takes its first parameter.
_FUNCTIONS: "weakref.WeakKeyDictionary[Any, Optional[frozenset]]" = weakref.WeakKeyDictionary()
_METHODS: "weakref.WeakKeyDictionary[Any, Optional[frozenset]]" = weakref.WeakKeyDictionary()
_REPORTED = set()


def _read_keywords(func: Callable[..., Any]) -> Optional[frozenset]:
    try:
        parameters = inspect.signature(func).parameters.values()
    except (TypeError, ValueError):
        return None
    if any(param.kind is inspect.Parameter.VAR_KEYWORD for param in parameters):
        return None
    return frozenset(
        param.name
        for param in parameters
        if param.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    )


def _keywords(func: Callable[..., Any]) -> Optional[frozenset]:
    # A bound method is a new object on every access, its function is not.
    cache, key = (_METHODS, func.__func__) if inspect.ismethod(func) else (_FUNCTIONS, func)
    try:
        return cache[key]
    except KeyError:
        names = cache[key] = _read_keywords(func)
        return names
    except TypeError:  # not hashable or no weak references
        return _read_keywords(func)


def accepted_kwargs(func: Callable[..., Any], kwargs: Mapping[str, Any]) -> Dict[str, Any]:
    """``kwargs`` without the names ``func`` does not take. Each set of dropped names is logged once."""
    names = _keywords(func)
    if names is None:
        return dict(kwargs)
    dropped = tuple(name for name in kwargs if name not in names)
    if dropped:
        owner = func if hasattr(func, "__qualname__") else type(func)
        report = (f"{owner.__module__}.{owner.__qualname__}", dropped)
        if report not in _REPORTED:
            _REPORTED.add(report)
            _LOG.warning("%s does not take %s; called without", report[0], ", ".join(dropped))
    return {name: value for name, value in kwargs.items() if name in names}


def accepts_call(func: Callable[..., Any], /, *args: Any, **kwargs: Any) -> bool:
    """True when ``func(*args, **kwargs)`` fits the signature of ``func``, or the signature cannot be read."""
    try:
        signature = inspect.signature(func)
    except (TypeError, ValueError):
        return True
    try:
        signature.bind(*args, **kwargs)
    except TypeError:
        return False
    return True

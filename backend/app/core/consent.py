"""Per-action cloud consent gate (FR-PRV-02, Privacy Guardian).

Every call to a third-party model (Claude, Gemini, Agent SDK) checks
`cloud_ok()`. It is False by default, so nothing leaves our process unless the
user explicitly allowed cloud processing for this action/session.
"""
from __future__ import annotations

import contextlib
from contextvars import ContextVar

_cloud: ContextVar[bool] = ContextVar("lumina_cloud_ok", default=False)


def cloud_ok() -> bool:
    return _cloud.get()


@contextlib.contextmanager
def cloud_scope(allowed: bool):
    token = _cloud.set(bool(allowed))
    try:
        yield
    finally:
        _cloud.reset(token)

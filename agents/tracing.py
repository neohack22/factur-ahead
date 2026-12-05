"""Tracing Langfuse avec repli silencieux si les clés ne sont pas configurées."""

from __future__ import annotations

import functools
import os
from contextlib import contextmanager

_client = None


def get_langfuse():
    global _client
    if _client is None and os.getenv("LANGFUSE_PUBLIC_KEY"):
        from langfuse import Langfuse

        _client = Langfuse()
    return _client


@contextmanager
def trace(name: str, **meta):
    lf = get_langfuse()
    if lf is None:
        yield _NoopSpan()
        return
    with lf.start_as_current_span(name=name) as span:
        if meta:
            span.update(metadata=meta)
        yield span


def observed(name: str | None = None):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with trace(name or fn.__name__):
                return fn(*args, **kwargs)
        return wrapper
    return deco


class _NoopSpan:
    def update(self, **kwargs):
        pass


def flush():
    if _client is not None:
        _client.flush()

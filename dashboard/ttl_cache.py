"""Tiny in-process TTL cache decorator.

Replaces Streamlit's @st.cache_data for the FastAPI dashboard backend. Keyed on
(args, sorted kwargs); entries expire after `ttl` seconds. Unhashable args
bypass the cache (always recompute) so it degrades safely.
"""
from __future__ import annotations

import functools
import threading
import time
from typing import Callable


def ttl_cache(ttl: float) -> Callable:
    def decorator(fn: Callable) -> Callable:
        store: dict = {}   # key -> (value, expires_at)

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                key = (args, tuple(sorted(kwargs.items())))
                hash(key)
            except TypeError:
                return fn(*args, **kwargs)   # unhashable args — skip cache
            now = time.monotonic()
            hit = store.get(key)
            if hit is not None and now < hit[1]:
                return hit[0]
            value = fn(*args, **kwargs)
            store[key] = (value, now + ttl)
            return value

        wrapper.cache_clear = store.clear   # type: ignore[attr-defined]
        return wrapper

    return decorator


def fresh(every: float, idle: float | None = None) -> Callable:
    """Cache a no-argument function and refresh it in the background.

    A reader gets the last value at once; if it is older than `every` seconds a
    thread starts fetching the next one. So a slow venue never holds up the page.
    A value older than `idle` (nobody was looking) is refetched before answering.
    cache_clear() also discards any fetch already running, so a write can not be
    overwritten by an answer read before it.
    """
    idle = idle if idle is not None else every * 4 + 5

    def decorator(fn: Callable) -> Callable:
        lock = threading.Lock()           # one fetch at a time
        st = {"v": None, "at": None, "gen": 0}

        def fetch(gen):
            v = fn()
            if st["gen"] == gen:
                st["v"], st["at"] = v, time.monotonic()
            return v

        def background(gen):
            try:
                fetch(gen)
            except Exception as e:
                print(f"{fn.__name__}: {type(e).__name__}: {str(e)[:120]}")
            finally:
                lock.release()

        @functools.wraps(fn)
        def wrapper():
            at, now = st["at"], time.monotonic()
            if at is None or now - at > idle:
                with lock:
                    if st["at"] is not None and time.monotonic() - st["at"] <= idle:
                        return st["v"]
                    return fetch(st["gen"])
            if now - at >= every and lock.acquire(blocking=False):
                threading.Thread(target=background, args=(st["gen"],), daemon=True).start()
            return st["v"]

        def clear():
            st["gen"] += 1
            st["at"] = None

        wrapper.cache_clear = clear       # type: ignore[attr-defined]
        return wrapper

    return decorator

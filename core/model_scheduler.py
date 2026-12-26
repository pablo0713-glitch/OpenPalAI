"""Bound model traffic across adapters sharing a provider endpoint."""
from __future__ import annotations

import asyncio
import logging
import math
import time
from contextvars import ContextVar
from email.utils import parsedate_to_datetime
from weakref import WeakValueDictionary

logger = logging.getLogger(__name__)
turn_trace = ContextVar("turn_trace", default="-")
_BACKGROUND = {"stm", "curator", "curator_gate", "consolidation"}
_endpoints = WeakValueDictionary()


class ModelCooldown(Exception):
    status_code = 429

    def __init__(self, seconds):
        self.seconds = seconds
        super().__init__(f"Provider rate limit, retry in {math.ceil(seconds)} seconds")


def retry_delay(exc):
    headers = getattr(getattr(exc, "response", None), "headers", {})
    headers = {k.lower(): v for k, v in headers.items()}
    status = getattr(exc, "status_code", None)
    if status not in (429, 503):
        return None
    for key, scale in (("retry-after-ms", 0.001), ("retry-after", 1)):
        value = headers.get(key)
        if value is None:
            continue
        try:
            delay = float(value) * scale
        except ValueError:
            try:
                delay = parsedate_to_datetime(value).timestamp() - time.time()
            except (ValueError, TypeError, OverflowError):
                continue
        if math.isfinite(delay) and delay > 0:
            return delay
    return 60 if status == 429 else None


class ModelScheduler:
    def __init__(self, local):
        self.limit = 1 if local else 3
        self.condition = asyncio.Condition()
        self.active = 0
        self.waiting_chat = 0
        self.background = None
        self.resume = 0.0

    async def run(self, provider, model, purpose, method, kwargs, *,
                  background_timeout=90, support_timeout=15):
        start = time.monotonic()
        began = None
        outcome = "cancelled"
        try:
            background = purpose in _BACKGROUND
            async with self.condition:
                if not background:
                    self.waiting_chat += 1
                try:
                    while True:
                        remaining = self.resume - time.monotonic()
                        if remaining > 0:
                            raise ModelCooldown(remaining)
                        if self.active < self.limit and not (
                            background and (self.waiting_chat or self.background)
                        ):
                            break
                        # Cancel only the local inference request, never its
                        # parent worker or any persistence operation.
                        if not background and self.limit == 1 and self.background:
                            self.background.cancel()
                        await self.condition.wait()
                finally:
                    if not background:
                        self.waiting_chat -= 1
                        self.condition.notify_all()
                began = time.monotonic()
                request = asyncio.create_task(method(**kwargs))
                self.active += 1
                if background:
                    self.background = request
            try:
                # wait distinguishes cancellation of the caller from preemption.
                timeout = background_timeout if background else (None if purpose == "chat" else support_timeout)
                done, _ = await asyncio.wait([request], timeout=timeout)
                if not done:
                    raise TimeoutError("Supporting model timed out")
                if request.cancelled():
                    raise InterruptedError("Local model yielded to chat")
                result = request.result()
                outcome = "ok"
                return result
            except Exception as exc:
                delay = retry_delay(exc)
                if delay is not None:
                    self.resume = max(self.resume, time.monotonic() + delay)
                    raise ModelCooldown(delay) from exc
                raise
            finally:
                try:
                    if not request.done():
                        request.cancel()
                    await asyncio.gather(request, return_exceptions=True)
                finally:
                    async with self.condition:
                        self.active -= 1
                        if background:
                            self.background = None
                        self.condition.notify_all()
        except Exception as exc:
            outcome = type(exc).__name__
            raise
        finally:
            end = time.monotonic()
            logger.info("Model task=%s provider=%s model=%s calls=%d queue_ms=%.1f run_ms=%.1f outcome=%s turn=%s",
                        purpose, provider, model, int(began is not None),
                        ((began or end) - start) * 1000, (end - (began or end)) * 1000, outcome, turn_trace.get())


def shared_scheduler(endpoint, local):
    key = endpoint.rstrip("/")
    scheduler = _endpoints.get(key)
    if scheduler is None:
        scheduler = _endpoints[key] = ModelScheduler(local)
    return scheduler

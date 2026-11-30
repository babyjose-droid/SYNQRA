"""Background jobs. `inline` runs immediately (tests), `local` uses in-process asyncio tasks (dev),
`sqs` sends to Amazon SQS for the worker service (`python -m synqra_api.worker`)."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from .config import get_settings

log = logging.getLogger("synqra.jobs")
Handler = Callable[[dict[str, Any]], Awaitable[None]]
_handlers: dict[str, Handler] = {}
_background: set[asyncio.Task[None]] = set()


def job(kind: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        _handlers[kind] = fn
        return fn

    return register


async def run_job(kind: str, payload: dict[str, Any]) -> None:
    handler = _handlers.get(kind)
    if handler is None:
        raise KeyError(f"no handler for job kind {kind!r}")
    try:
        await handler(payload)
    except Exception:  # job failures are recorded by handlers; never crash the caller
        log.exception("job %s failed", kind)


async def enqueue(kind: str, payload: dict[str, Any]) -> None:
    mode = get_settings().job_mode
    if mode == "inline":
        await run_job(kind, payload)
    elif mode == "sqs":
        import boto3

        s = get_settings()
        client = boto3.client("sqs", region_name=s.aws_region)
        await asyncio.to_thread(
            client.send_message, QueueUrl=s.sqs_queue_url, MessageBody=json.dumps({"kind": kind, "payload": payload})
        )
    else:
        task = asyncio.create_task(run_job(kind, payload))
        _background.add(task)
        task.add_done_callback(_background.discard)

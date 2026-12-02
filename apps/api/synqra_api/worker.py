"""SQS worker: long-polls the jobs queue and runs handlers. Deployed as a separate ECS service."""

import asyncio
import json
import logging

from . import handlers  # noqa: F401  (registers job handlers)
from .config import get_settings
from .jobs import run_job
from .observability import configure_logging

log = logging.getLogger("synqra.worker")


async def main() -> None:
    import boto3

    s = get_settings()
    if not s.sqs_queue_url:
        raise SystemExit("SQS_QUEUE_URL is required for the worker")
    sqs = boto3.client("sqs", region_name=s.aws_region)
    log.info("worker started")
    while True:
        resp = await asyncio.to_thread(
            sqs.receive_message,
            QueueUrl=s.sqs_queue_url,
            MaxNumberOfMessages=5,
            WaitTimeSeconds=20,
            VisibilityTimeout=900,
        )
        for msg in resp.get("Messages", []):
            body = json.loads(msg["Body"])
            await run_job(body["kind"], body["payload"])
            await asyncio.to_thread(sqs.delete_message, QueueUrl=s.sqs_queue_url, ReceiptHandle=msg["ReceiptHandle"])


if __name__ == "__main__":
    configure_logging("worker")
    asyncio.run(main())

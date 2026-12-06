import asyncio
import logging

from aio_pika.abc import AbstractIncomingMessage
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from shortener.infrastructure.rabbitmq import ClickMessage
from shortener.statistics.application import (
    Statistics,
    UnknownVersion,
)

logger = logging.getLogger(__name__)


async def consume_click(message: AbstractIncomingMessage, statistics: Statistics) -> None:
    try:
        event = ClickMessage.model_validate_json(message.body).to_event()
    except ValidationError:
        logger.warning("Rejecting malformed click event")
        await message.reject(requeue=False)
        return

    try:
        await statistics.record_click(event)
    except UnknownVersion:
        logger.warning("Rejecting click for an unknown target version")
        await message.reject(requeue=False)
        return
    except SQLAlchemyError, OSError:
        logger.exception("Could not record click %s; requeueing", event.event_id)
        await asyncio.sleep(1)
        await message.nack(requeue=True)
        return

    await message.ack()

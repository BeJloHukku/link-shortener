import asyncio

from aio_pika import (
    DeliveryMode,
    Message,
    connect,
)
from aio_pika.abc import (
    AbstractChannel,
    AbstractConnection,
)
from aio_pika.exceptions import (
    CONNECTION_EXCEPTIONS,
    AMQPException,
)
from pamqp.commands import Basic

from shortener.events import ClickEvent
from shortener.infrastructure.rabbitmq import (
    CLICK_QUEUE,
    ClickMessage,
    declare_click_queue,
)
from shortener.links.application import PublicationUnavailable

PUBLISH_TIMEOUT_SECONDS = 1.0


class RabbitClickPublisher:
    def __init__(self, url: str) -> None:
        self._url = url
        self._connection: AbstractConnection | None = None
        self._channel: AbstractChannel | None = None
        self._queue_declared = False
        self._lock = asyncio.Lock()

    async def _publisher_channel(self) -> AbstractChannel:
        async with self._lock:
            if (
                self._connection is None
                or self._connection.is_closed
                or not self._connection.connected.is_set()
            ):
                if self._connection is not None and not self._connection.is_closed:
                    await self._connection.close()
                self._connection = await connect(self._url, timeout=PUBLISH_TIMEOUT_SECONDS)
                self._channel = None

            if self._channel is None or self._channel.is_closed:
                self._queue_declared = False
                self._channel = await self._connection.channel(
                    publisher_confirms=True, on_return_raises=True
                )

            if not self._queue_declared:
                await declare_click_queue(self._channel)
                self._queue_declared = True

            return self._channel

    async def publish(self, event: ClickEvent) -> None:
        message = Message(
            ClickMessage.from_event(event).model_dump_json().encode("utf-8"),
            content_type="application/json",
            delivery_mode=DeliveryMode.PERSISTENT,
            message_id=str(event.event_id),
        )
        try:
            async with asyncio.timeout(PUBLISH_TIMEOUT_SECONDS):
                channel = await self._publisher_channel()
                confirmation = await channel.default_exchange.publish(
                    message, routing_key=CLICK_QUEUE, mandatory=True
                )
        except (AMQPException, *CONNECTION_EXCEPTIONS) as error:
            raise PublicationUnavailable("RabbitMQ did not confirm the event.") from error

        if not isinstance(confirmation, Basic.Ack):
            raise PublicationUnavailable("RabbitMQ did not confirm the event.")

    async def close(self) -> None:
        if self._connection is not None:
            await self._connection.close()

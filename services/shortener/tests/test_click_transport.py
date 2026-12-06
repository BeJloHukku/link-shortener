import asyncio
import json
from datetime import (
    UTC,
    datetime,
)
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pamqp.commands import Basic

from shortener.events import ClickEvent
from shortener.infrastructure.rabbitmq import (
    CLICK_QUEUE,
    ClickMessage,
)
from shortener.links.application import PublicationUnavailable
from shortener.links.infrastructure.publisher import RabbitClickPublisher
from shortener.statistics.infrastructure.consumer import consume_click


@pytest.mark.parametrize("confirmation", [None, Basic.Nack(), Basic.Reject()])
def test_only_positive_broker_confirm_is_accepted(monkeypatch, confirmation):
    publisher = RabbitClickPublisher("amqp://localhost/")
    exchange = SimpleNamespace(publish=AsyncMock(return_value=confirmation))
    channel = SimpleNamespace(default_exchange=exchange)
    monkeypatch.setattr(publisher, "_publisher_channel", AsyncMock(return_value=channel))
    event = ClickEvent(uuid4(), 1, datetime.now(UTC))

    with pytest.raises(PublicationUnavailable):
        asyncio.run(publisher.publish(event))

    args = exchange.publish.await_args
    assert args.kwargs == {"routing_key": CLICK_QUEUE, "mandatory": True}
    assert ClickMessage.model_validate_json(args.args[0].body).to_event() == event


def test_closed_connection_while_opening_channel(monkeypatch):
    publisher = RabbitClickPublisher("amqp://localhost/")
    opening = AsyncMock(side_effect=RuntimeError("AMQP connection closed"))
    monkeypatch.setattr(publisher, "_publisher_channel", opening)
    event = ClickEvent(uuid4(), 1, datetime.now(UTC))

    with pytest.raises(PublicationUnavailable):
        asyncio.run(publisher.publish(event))


@pytest.mark.parametrize("timestamp", ["1730000000", "2026-01-02T03:04:05+01:00"])
def test_worker_rejects_timestamps_outside_the_wire_contract(timestamp):
    payload = json.dumps({"event_id": str(uuid4()), "version_id": 1, "occurred_at": timestamp})
    message = SimpleNamespace(body=payload.encode("utf-8"), ack=AsyncMock(), reject=AsyncMock())
    statistics = SimpleNamespace(record_click=AsyncMock())

    asyncio.run(consume_click(message, statistics))

    message.reject.assert_awaited_once_with(requeue=False)
    message.ack.assert_not_awaited()
    statistics.record_click.assert_not_awaited()

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.fixture
def postgres_url():
    with PostgresContainer("postgres:17", driver="asyncpg") as postgres:
        yield postgres.get_connection_url()


@pytest.fixture
def migrated_database(postgres_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", postgres_url)
    command.upgrade(Config(ALEMBIC_INI), "head")
    return postgres_url


@pytest.fixture
def rabbitmq_endpoint(monkeypatch):
    broker = (
        DockerContainer("rabbitmq:4.1-management")
        .with_env("RABBITMQ_DEFAULT_USER", "stage_test")
        .with_env("RABBITMQ_DEFAULT_PASS", "stage_test")
        .with_exposed_ports(5672)
        .waiting_for(LogMessageWaitStrategy("Server startup complete"))
    )
    with broker:
        host = broker.get_container_host_ip()
        port = broker.get_exposed_port(5672)
        url = f"amqp://stage_test:stage_test@{host}:{port}/"
        monkeypatch.setenv("RABBITMQ_URL", url)
        yield url


@pytest.fixture
def redis_endpoint(monkeypatch):
    cache = (
        DockerContainer("redis:8")
        .with_exposed_ports(6379)
        .waiting_for(LogMessageWaitStrategy("Ready to accept connections"))
    )
    with cache:
        host = cache.get_container_host_ip()
        port = cache.get_exposed_port(6379)
        url = f"redis://{host}:{port}/0"
        monkeypatch.setenv("REDIS_URL", url)
        yield url

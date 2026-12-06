import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


def sql(database_url, statement, params=None):
    async def execute():
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as connection:
                result = await connection.execute(text(statement), params)
                return result.fetchall() if result.returns_rows else None
        finally:
            await engine.dispose()

    return asyncio.run(execute())


def register_and_login(client, credentials):
    response = client.post("/api/auth/register", json=credentials)
    assert response.status_code == 201
    assert response.json().keys() == {"id", "login"}
    assert "session_id" not in response.cookies
    login = client.post("/api/auth/login", json=credentials)
    assert login.status_code == 200
    assert login.json() == response.json()
    return login

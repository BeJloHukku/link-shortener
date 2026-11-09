from datetime import (
    UTC,
    datetime,
    timedelta,
)
from http.cookies import SimpleCookie

import pytest
from fastapi import Response

from auth.api.dependencies import (
    clear_refresh_cookie,
    set_refresh_cookie,
)


@pytest.mark.parametrize("secure", [False, True])
def test_refresh_cookie_attributes_and_removal(secure):
    response = Response()
    expires_at = datetime.now(UTC) + timedelta(seconds=120)
    set_refresh_cookie(response, "refresh.jwt", expires_at=expires_at, secure=secure)
    clear_refresh_cookie(response, secure=secure)
    stored, deleted = (
        SimpleCookie(value)["refresh_token"] for value in response.headers.getlist("Set-Cookie")
    )
    for cookie in (stored, deleted):
        assert cookie["path"] == "/auth"
        assert cookie["httponly"]
        assert cookie["samesite"] == "lax"
        assert bool(cookie["secure"]) == secure
        assert not cookie["domain"]
    assert stored.value == "refresh.jwt"
    assert 118 <= int(stored["max-age"]) <= 120
    assert stored["expires"] == expires_at.strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert not deleted.value
    assert deleted["max-age"] == "0"
    assert deleted["expires"] == "Thu, 01 Jan 1970 00:00:00 GMT"

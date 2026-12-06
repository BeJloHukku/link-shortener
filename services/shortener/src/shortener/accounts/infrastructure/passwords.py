from asyncio import to_thread
from secrets import token_urlsafe

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError


class Argon2Passwords:
    def __init__(self) -> None:
        self._hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
        self._dummy = self._hasher.hash(token_urlsafe(32))

    async def hash(self, password: str) -> str:
        return await to_thread(self._hasher.hash, password)

    async def verify(self, password: str, password_hash: str | None) -> bool:
        try:
            return await to_thread(self._hasher.verify, password_hash or self._dummy, password)
        except VerifyMismatchError:
            return False

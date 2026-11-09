class AuthError(Exception):
    """Base exception for failures that can be presented to an API client."""


class InvalidCredentials(AuthError):
    """The login was rejected."""


class InvalidToken(AuthError):
    """The credential is absent, invalid, expired or no longer usable."""


class EmailTaken(AuthError):
    """The normalized email is already in use."""


class InvalidInput(AuthError):
    """Input violates an application rule."""


class ServiceUnavailable(AuthError):
    """An operation could not complete due to an infrastructure failure."""

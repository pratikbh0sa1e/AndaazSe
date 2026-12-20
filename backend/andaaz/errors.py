"""Custom exceptions and AWS error mapping for Andaaz Se."""

from __future__ import annotations

from botocore.exceptions import BotoCoreError, ClientError

RETRYABLE_AWS_CODES = frozenset(
    {
        "ThrottlingException",
        "Throttling",
        "TooManyRequestsException",
        "ProvisionedThroughputExceededException",
        "ServiceUnavailableException",
        "ServiceUnavailable",
        "ModelTimeoutException",
        "InternalServerException",
        "InternalError",
        "RequestTimeout",
        "SlowDown",
    }
)


class AndaazError(Exception):
    """Base exception for all Andaaz Se errors."""


class ConfigError(AndaazError):
    """Raised when configuration or startup credentials are invalid."""


class InputError(AndaazError):
    """Raised when caller input (e.g. uploaded file) fails validation."""


class NotFoundError(AndaazError):
    """Raised when a requested job or recipe resource does not exist."""


class RateLimitError(AndaazError):
    """Raised when a caller exceeds the configured request rate limit."""

    def __init__(self, message: str, retry_after_s: int = 60) -> None:
        self.retry_after_s = max(1, retry_after_s)
        super().__init__(message)


class ProviderError(AndaazError):
    """Raised when an external or local provider fails."""

    def __init__(
        self,
        service: str,
        code: str,
        retryable: bool = False,
        message: str = "",
    ) -> None:
        self.service = service
        self.code = code
        self.retryable = retryable
        detail = f": {message}" if message else ""
        super().__init__(f"[{service}] {code} (retryable={retryable}){detail}")


def map_boto_error(service: str, exc: Exception) -> ProviderError:
    """Map a botocore ClientError or BotoCoreError to a ProviderError."""
    if isinstance(exc, ProviderError):
        return exc

    if isinstance(exc, ClientError):
        err = exc.response.get("Error", {})
        code = str(err.get("Code", "UnknownClientError"))
        msg = str(err.get("Message", str(exc)))
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
        retryable = code in RETRYABLE_AWS_CODES or (isinstance(status, int) and status >= 500)
        return ProviderError(service=service, code=code, retryable=retryable, message=msg)

    if isinstance(exc, BotoCoreError):
        return ProviderError(
            service=service,
            code=type(exc).__name__,
            retryable=True,
            message=str(exc),
        )

    return ProviderError(
        service=service,
        code=type(exc).__name__,
        retryable=False,
        message=str(exc),
    )

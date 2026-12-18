"""Tests for AWS error mapping and tenacity retry behavior."""

import boto3
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_none

from andaaz.errors import ProviderError, map_boto_error


def test_map_boto_error_throttling_and_access_denied() -> None:
    throttling = ClientError(
        {"Error": {"Code": "ThrottlingException", "Message": "Slow down"}},
        "Converse",
    )
    mapped_retry = map_boto_error("bedrock", throttling)
    assert isinstance(mapped_retry, ProviderError)
    assert mapped_retry.service == "bedrock"
    assert mapped_retry.code == "ThrottlingException"
    assert mapped_retry.retryable is True

    denied = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "No access"}},
        "Converse",
    )
    mapped_fatal = map_boto_error("bedrock", denied)
    assert mapped_fatal.retryable is False


def test_retry_on_throttling_with_stubbed_client() -> None:
    client = boto3.client("sts", region_name="ap-south-1")
    stubber = Stubber(client)
    stubber.add_client_error(
        "get_caller_identity",
        service_error_code="ThrottlingException",
        service_message="Rate exceeded",
    )
    stubber.add_response(
        "get_caller_identity",
        {"UserId": "AIDATEST", "Account": "123456789012", "Arn": "arn:aws:iam::123456789012:root"},
    )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_none(),
        retry=retry_if_exception(lambda e: isinstance(e, ProviderError) and e.retryable),
        reraise=True,
    )
    def call_sts() -> str:
        try:
            resp = client.get_caller_identity()
            return str(resp["Account"])
        except ClientError as exc:
            raise map_boto_error("sts", exc) from exc

    with stubber:
        account = call_sts()

    assert account == "123456789012"

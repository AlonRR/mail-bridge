"""Only a revoked or expired grant marks a mailbox expired; a passing failure does not."""

import pytest
from google.auth.exceptions import RefreshError

from mail_bridge.auth import google_refresh_is_expiry, msal_result_or_raise
from mail_bridge.poll import AuthExpired


def test_msal_token_returned():
    assert msal_result_or_raise("mb", {"access_token": "abc"}) == "abc"


@pytest.mark.parametrize("err", ["invalid_grant", "interaction_required", "consent_required"])
def test_msal_grant_errors_expire(err):
    with pytest.raises(AuthExpired):
        msal_result_or_raise("mb", {"error": err})


def test_msal_no_account_expires():
    with pytest.raises(AuthExpired):
        msal_result_or_raise("mb", None)


def test_msal_other_error_is_transient():
    with pytest.raises(RuntimeError) as e:
        msal_result_or_raise("mb", {"error": "temporarily_unavailable"})
    assert not isinstance(e.value, AuthExpired)


def test_google_invalid_grant_is_expiry():
    assert google_refresh_is_expiry(
        RefreshError("invalid_grant: Token has been expired or revoked.")
    )


def test_google_retryable_is_not_expiry():
    err = RefreshError("server error", retryable=True)
    assert not google_refresh_is_expiry(err)


def test_google_other_error_is_not_expiry():
    assert not google_refresh_is_expiry(RefreshError("internal_failure"))

"""Tests for core/recipient_allowlist.py.

Covers the WORKSPACE_ALLOWED_RECIPIENTS semantics (absent → no-op, empty →
fail-closed, wildcard → allow all, list → exact case-insensitive match),
address extraction (Name <addr> forms, comma-separated strings, calendar
attendee dicts), and the WORKSPACE_ALLOW_PUBLIC_SHARING gate.
"""

import pytest

from core.recipient_allowlist import (
    ALLOWLIST_ENV,
    BLOCK_PERMANENT_DELETIONS_ENV,
    PUBLIC_SHARING_ENV,
    RecipientNotAllowedError,
    allowlist_active,
    enforce_permanent_deletion,
    enforce_public_sharing,
    enforce_recipients,
)


class TestAllowlistActive:
    def test_inactive_when_env_absent(self, monkeypatch):
        monkeypatch.delenv(ALLOWLIST_ENV, raising=False)
        assert allowlist_active() is False

    def test_active_when_env_set(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "a@b.com")
        assert allowlist_active() is True

    def test_active_when_env_empty(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "")
        assert allowlist_active() is True


class TestEnforceRecipients:
    def test_noop_when_env_absent(self, monkeypatch):
        monkeypatch.delenv(ALLOWLIST_ENV, raising=False)
        enforce_recipients(["anyone@example.com"], "send")

    def test_empty_env_blocks_all(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "")
        with pytest.raises(RecipientNotAllowedError):
            enforce_recipients(["anyone@example.com"], "send")

    def test_wildcard_allows_any(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "*")
        enforce_recipients(["anyone@example.com"], "send")

    def test_listed_address_allowed(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "mum@example.com, dad@example.com")
        enforce_recipients(["mum@example.com"], "send")

    def test_unlisted_address_refused(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "mum@example.com")
        with pytest.raises(RecipientNotAllowedError) as exc:
            enforce_recipients(["stranger@example.com"], "send")
        # The refusal names the offending address and the operation so the
        # agent can relay it.
        assert "stranger@example.com" in str(exc.value)
        assert "send" in str(exc.value)

    def test_one_bad_recipient_blocks_whole_send(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "mum@example.com")
        with pytest.raises(RecipientNotAllowedError):
            enforce_recipients(["mum@example.com", "stranger@example.com"], "send")

    def test_case_insensitive(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "Mum@Example.COM")
        enforce_recipients(["mum@example.com"], "send")

    def test_name_addr_form(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "mum@example.com")
        enforce_recipients(["Mum Person <mum@example.com>"], "send")

    def test_comma_separated_string_value(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "mum@example.com,dad@example.com")
        enforce_recipients(["mum@example.com, dad@example.com"], "send")
        with pytest.raises(RecipientNotAllowedError):
            enforce_recipients(["mum@example.com, stranger@example.com"], "send")

    def test_none_entries_skipped(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "mum@example.com")
        enforce_recipients(["mum@example.com", None, None], "send")

    def test_attendee_dicts(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "mum@example.com")
        enforce_recipients([{"email": "mum@example.com"}], "create_event")
        with pytest.raises(RecipientNotAllowedError):
            enforce_recipients([{"email": "stranger@example.com"}], "create_event")

    def test_no_recipients_is_allowed(self, monkeypatch):
        # e.g. a calendar event with no attendees while the list is empty
        monkeypatch.setenv(ALLOWLIST_ENV, "")
        enforce_recipients([], "create_event")
        enforce_recipients([None, None], "create_event")


class TestEnforcePublicSharing:
    def test_noop_when_allowlist_inactive(self, monkeypatch):
        monkeypatch.delenv(ALLOWLIST_ENV, raising=False)
        monkeypatch.delenv(PUBLIC_SHARING_ENV, raising=False)
        enforce_public_sharing("set_drive_file_permissions")

    def test_blocked_when_allowlist_active(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "mum@example.com")
        monkeypatch.delenv(PUBLIC_SHARING_ENV, raising=False)
        with pytest.raises(RecipientNotAllowedError):
            enforce_public_sharing("set_drive_file_permissions")

    def test_explicit_override_allows(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "mum@example.com")
        monkeypatch.setenv(PUBLIC_SHARING_ENV, "true")
        enforce_public_sharing("set_drive_file_permissions")

    def test_falsey_override_still_blocks(self, monkeypatch):
        monkeypatch.setenv(ALLOWLIST_ENV, "mum@example.com")
        monkeypatch.setenv(PUBLIC_SHARING_ENV, "false")
        with pytest.raises(RecipientNotAllowedError):
            enforce_public_sharing("set_drive_file_permissions")


class TestEnforcePermanentDeletion:
    def test_noop_when_env_absent(self, monkeypatch):
        monkeypatch.delenv(BLOCK_PERMANENT_DELETIONS_ENV, raising=False)
        enforce_permanent_deletion("manage_task.delete")

    def test_noop_when_env_falsey(self, monkeypatch):
        monkeypatch.setenv(BLOCK_PERMANENT_DELETIONS_ENV, "false")
        enforce_permanent_deletion("manage_task.delete")

    def test_blocked_when_env_truthy(self, monkeypatch):
        monkeypatch.setenv(BLOCK_PERMANENT_DELETIONS_ENV, "true")
        with pytest.raises(RecipientNotAllowedError) as exc:
            enforce_permanent_deletion("manage_task.delete")
        assert "manage_task.delete" in str(exc.value)

    def test_independent_of_recipient_allowlist(self, monkeypatch):
        # Deletion policy stands alone — no WORKSPACE_ALLOWED_RECIPIENTS needed.
        monkeypatch.delenv(ALLOWLIST_ENV, raising=False)
        monkeypatch.setenv(BLOCK_PERMANENT_DELETIONS_ENV, "1")
        with pytest.raises(RecipientNotAllowedError):
            enforce_permanent_deletion("manage_gmail_label.delete")

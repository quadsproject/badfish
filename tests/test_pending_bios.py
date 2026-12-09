import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from badfish.main import Badfish
from badfish.helpers.exceptions import BadfishException
from tests.test_base import TestBase


class TestPendingBiosAttribute(TestBase):
    """Direct unit tests for the library-only pending-BIOS readers.

    These methods are consumed by QUADS (not exposed on the CLI), so they are
    exercised by constructing a Badfish instance and stubbing http_client.
    """

    def _badfish(self, logger=None):
        badfish = Badfish("test-host", "user", "pass", logger or MagicMock(), 2)
        badfish.bios_uri = "/Systems/System.Embedded.1/Bios/Settings"
        return badfish

    @patch("badfish.main.HTTPClient")
    def test_get_bios_settings_attributes_ok(self, mock_http_client):
        badfish = self._badfish()
        badfish.http_client.get_json = AsyncMock(return_value={"Attributes": {"BootMode": "Uefi"}})
        result = asyncio.get_event_loop().run_until_complete(badfish.get_bios_settings_attributes())
        assert result == {"Attributes": {"BootMode": "Uefi"}}

    @patch("badfish.main.HTTPClient")
    def test_get_bios_settings_attributes_unreadable_raises(self, mock_http_client):
        badfish = self._badfish()
        badfish.http_client.get_json = AsyncMock(return_value=None)
        with pytest.raises(BadfishException):
            asyncio.get_event_loop().run_until_complete(badfish.get_bios_settings_attributes())

    @patch("badfish.main.HTTPClient")
    def test_get_bios_settings_attributes_no_attributes_raises(self, mock_http_client):
        badfish = self._badfish()
        badfish.http_client.get_json = AsyncMock(return_value={"something": "else"})
        with pytest.raises(BadfishException):
            asyncio.get_event_loop().run_until_complete(badfish.get_bios_settings_attributes())

    @patch("badfish.main.HTTPClient")
    def test_get_pending_bios_attribute_found(self, mock_http_client):
        badfish = self._badfish()
        badfish.http_client.get_json = AsyncMock(return_value={"Attributes": {"BootMode": "Uefi"}})
        result = asyncio.get_event_loop().run_until_complete(badfish.get_pending_bios_attribute("BootMode"))
        assert result == "Uefi"

    @patch("badfish.main.HTTPClient")
    def test_get_pending_bios_attribute_absent_returns_none(self, mock_http_client):
        badfish = self._badfish()
        badfish.http_client.get_json = AsyncMock(return_value={"Attributes": {}})
        result = asyncio.get_event_loop().run_until_complete(badfish.get_pending_bios_attribute("BootMode"))
        assert result is None

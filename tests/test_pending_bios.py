import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from badfish.main import Badfish
from badfish.helpers.exceptions import BadfishException

BIOS_SETTINGS_URI = "https://test-host/redfish/v1/Systems/System.Embedded.1/Bios/Settings"


def _badfish():
    badfish = Badfish("test-host", "user", "pass", MagicMock(), 2)
    badfish.bios_uri = "/Systems/System.Embedded.1/Bios/Settings"
    return badfish


class TestPendingBiosAttribute:
    """Direct unit tests for the library-only pending-BIOS readers.

    These methods are consumed by QUADS (not exposed on the CLI), so they are
    exercised by constructing a Badfish instance and stubbing http_client.
    """

    async def test_get_bios_settings_attributes_ok(self):
        badfish = _badfish()
        badfish.http_client.get_json = AsyncMock(return_value={"Attributes": {"BootMode": "Uefi"}})
        result = await badfish.get_bios_settings_attributes()
        assert result == {"Attributes": {"BootMode": "Uefi"}}
        # Pin the wire contract: the reader must hit the pending Bios/Settings
        # endpoint, not the applied /Bios resource.
        badfish.http_client.get_json.assert_awaited_once_with(BIOS_SETTINGS_URI)

    async def test_get_bios_settings_attributes_unreadable_raises(self):
        badfish = _badfish()
        badfish.http_client.get_json = AsyncMock(return_value=None)
        with pytest.raises(BadfishException):
            await badfish.get_bios_settings_attributes()

    async def test_get_bios_settings_attributes_no_attributes_raises(self):
        badfish = _badfish()
        badfish.http_client.get_json = AsyncMock(return_value={"something": "else"})
        with pytest.raises(BadfishException):
            await badfish.get_bios_settings_attributes()

    async def test_get_pending_bios_attribute_found(self):
        badfish = _badfish()
        badfish.http_client.get_json = AsyncMock(return_value={"Attributes": {"BootMode": "Uefi"}})
        result = await badfish.get_pending_bios_attribute("BootMode")
        assert result == "Uefi"
        badfish.http_client.get_json.assert_awaited_once_with(BIOS_SETTINGS_URI)

    async def test_get_pending_bios_attribute_absent_returns_none(self):
        badfish = _badfish()
        badfish.http_client.get_json = AsyncMock(return_value={"Attributes": {}})
        result = await badfish.get_pending_bios_attribute("BootMode")
        assert result is None


class TestSetBiosAttributeRebootFlag:
    """Pin the reboot-gate contract QUADS depends on: it applies attributes and
    sequences its own reboot, so set_bios_attribute(..., reboot=False) must not
    reboot, while the default must."""

    def _badfish_for_set(self):
        badfish = _badfish()
        badfish.get_bios_attributes_registry = AsyncMock(
            return_value={"RegistryEntries": {"Attributes": [{"AttributeName": "BootMode"}]}}
        )
        # Current value differs from the requested one so the change is applied.
        badfish.get_bios_attribute = AsyncMock(return_value="Bios")
        badfish.patch_bios = AsyncMock()
        badfish.reboot_server = AsyncMock()
        return badfish

    async def test_set_bios_attribute_no_reboot(self):
        badfish = self._badfish_for_set()
        await badfish.set_bios_attribute({"BootMode": "Uefi"}, reboot=False)
        badfish.patch_bios.assert_awaited_once_with({"Attributes": {"BootMode": "Uefi"}}, insist=False)
        badfish.reboot_server.assert_not_awaited()

    async def test_set_bios_attribute_default_reboots(self):
        badfish = self._badfish_for_set()
        await badfish.set_bios_attribute({"BootMode": "Uefi"})
        badfish.patch_bios.assert_awaited_once_with({"Attributes": {"BootMode": "Uefi"}}, insist=False)
        badfish.reboot_server.assert_awaited_once()


class TestPatchBiosCacheInvalidation:
    """Pin the read-after-write freshness QUADS depends on: a successful patch_bios
    must drop the cached get_json bodies so a following pending-BIOS read returns
    the post-PATCH value, not the stale pre-PATCH payload."""

    @staticmethod
    def _response(body):
        resp = MagicMock()
        resp.text = AsyncMock(return_value=json.dumps(body))
        return resp

    async def test_patch_bios_clears_cached_get_json(self):
        badfish = _badfish()
        pre = {"Attributes": {"BootMode": "Bios"}}
        post = {"Attributes": {"BootMode": "Uefi"}}
        # Keep the real alru_cache on get_json and feed it through a stubbed
        # get_raw, so the cache is live and only hit on a miss.
        badfish.http_client.get_raw = AsyncMock(side_effect=[self._response(pre), self._response(post)])

        assert await badfish.get_bios_settings_attributes() == pre
        # Second read is served from cache: get_raw is not called again.
        assert await badfish.get_bios_settings_attributes() == pre
        assert badfish.http_client.get_raw.await_count == 1

        # A successful PATCH must invalidate the cache.
        badfish.patch_request = AsyncMock(return_value=MagicMock(status=200))
        await badfish.patch_bios({"Attributes": {"BootMode": "Uefi"}}, insist=False)

        # The next read misses the cache and returns the fresh body.
        assert await badfish.get_bios_settings_attributes() == post
        assert badfish.http_client.get_raw.await_count == 2

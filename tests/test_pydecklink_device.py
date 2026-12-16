"""Tests for pydecklink device bindings (no hardware required)."""

import pytest

import pydecklink

pytestmark = pytest.mark.skipif(
    not getattr(pydecklink, "HAS_SDK", False),
    reason="Built without DeckLink SDK headers",
)


class TestDeviceClassExists:
    """Device class is importable and has expected attributes."""

    def test_device_class_exists(self):
        assert hasattr(pydecklink, "Device")

    def test_device_count_exists(self):
        assert callable(pydecklink.device_count)

    def test_list_devices_exists(self):
        assert callable(pydecklink.list_devices)


class TestDeviceCountNoHardware:
    """device_count returns 0 when no DeckLink hardware is present."""

    def test_device_count_returns_int(self):
        # May return 0 (no hardware) or raise RuntimeError (no driver).
        # Both are acceptable in CI.
        try:
            count = pydecklink.device_count()
            assert isinstance(count, int)
            assert count >= 0
        except RuntimeError:
            # No DeckLink driver installed — acceptable in CI.
            pass


class TestListDevicesNoHardware:
    """list_devices returns empty list when no DeckLink hardware is present."""

    def test_list_devices_returns_list(self):
        try:
            devices = pydecklink.list_devices()
            assert isinstance(devices, list)
        except RuntimeError:
            pass


class TestDeviceInfo:
    """DeviceInfo is importable."""

    def test_device_info_exists(self):
        assert hasattr(pydecklink, "DeviceInfo")


@pytest.mark.hardware
def test_active_profile_is_a_profile_id_or_none():
    """Every sub-device reports a ``ProfileID``, or ``None`` for a profile the
    SDK does not enumerate, such as ``'dflt'`` on DeckLink IP cards (#235)."""
    try:
        count = pydecklink.device_count()
    except RuntimeError:
        pytest.skip("No DeckLink driver installed")
    if count == 0:
        pytest.skip("No DeckLink hardware present")
    for index in range(count):
        profile = pydecklink.Device(index=index).active_profile()
        assert profile is None or isinstance(profile, pydecklink.ProfileID)

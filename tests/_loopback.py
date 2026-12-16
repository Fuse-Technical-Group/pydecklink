"""Loopback topology shared by the over-the-wire hardware tests."""

from __future__ import annotations

import contextlib
import re
import time

import pytest

import pydecklink


def skip_if_half_duplex_self_loopback(
    device: pydecklink.Device, output_index: int, input_index: int
) -> None:
    """Skip when output and input share a sub-device that cannot carry both.

    A half-duplex sub-device (an 8K Pro in FourSubDevicesHalfDuplex, say) is
    an input or an output, never both, so self-loopback fails at
    ``EnableVideoInput``. Loop it through two sub-devices instead.
    """
    if input_index != output_index:
        return
    try:
        duplex = device.get_attribute_int(pydecklink.AttributeID.Duplex)
    except RuntimeError:
        return  # No duplex attribute: nothing says self-loopback cannot work.
    if duplex == pydecklink.DuplexMode.Half.value:
        pytest.skip(
            f"Sub-device {output_index} is half duplex, so it cannot play out "
            "and capture at once. Cable one sub-device's SDI to another's and "
            "set PYDECKLINK_LOOPBACK_OUTPUT / PYDECKLINK_LOOPBACK_INPUT."
        )


#: How long an output's video SDP may take to describe what it sends.
SDP_SETTLE_S = 5.0
_SDP_POLL_S = 0.1


_FMTP = re.compile(r"^a=fmtp:\d+ (.*)$", re.MULTILINE)


def _video_fmtp(sdp: str) -> dict[str, str]:
    """Returns the format parameters of the first ``a=fmtp`` line in ``sdp``.

    SMPTE ST 2110-20 lets a sender omit ``TCS`` for SDR, so a missing ``TCS``
    reads as ``SDR``.
    """
    match = _FMTP.search(sdp)
    if match is None:
        return {}
    params = dict(
        part.strip().partition("=")[::2]
        for part in match.group(1).split(";")
        if part.strip()
    )
    params.setdefault("TCS", "SDR")
    return params


def _wait_for_video_sdp(sender, expected: dict[str, str]) -> None:
    """Waits until the sender's video SDP carries every ``expected`` format
    parameter.

    After the output changes what it sends, the card keeps offering the
    previous SDP for a moment, and updates it one parameter at a time. An
    input pointed at any of those intermediate SDPs never locks.
    """
    deadline = time.monotonic() + SDP_SETTLE_S
    while time.monotonic() < deadline:
        sdp = sender.get_status_string(pydecklink.IPFlowStatusID.SDP)
        params = _video_fmtp(sdp)
        if all(params.get(key) == value for key, value in expected.items()):
            return
        time.sleep(_SDP_POLL_S)
    pytest.skip(f"The output's video SDP never described {expected}")


def _flows_by_type(device: pydecklink.Device, direction) -> dict:
    ext = device.ip_extensions
    if ext is None:
        return {}
    return {f.type: f for f in ext.get_ip_flows() if f.direction == direction}


def connect_ip_flows(
    output_device: pydecklink.Device,
    input_device: pydecklink.Device,
    width: int,
    height: int,
    depth: int = 8,
    colorimetry: str = "BT709",
    tcs: str = "SDR",
) -> None:
    """Points a DeckLink IP input at the output's flows.

    Follows the SDK's DeckLinkIPExample: each essence's input flow takes the
    output flow's SDP as its peer SDP, and the input flow is enabled before
    the output flow. Call it once the output is enabled, so the SDPs describe
    what it sends (SDK manual 2.4.15.1), and before the input is enabled
    (2.4.15.2). ``width``, ``height``, ``depth``, ``colorimetry`` and ``tcs``
    describe the frames the output sends, in the SMPTE ST 2110-20 terms the
    SDP uses (``BT709``, ``BT2100``; ``SDR``, ``PQ``). The call waits until
    the video SDP names them. ``disconnect_ip_flows`` undoes it. On a device
    without IP flows it does nothing. The card needs PTP lock to send, so a
    loopback with no other grandmaster on the fabric needs
    ``ConfigEthernetPTPFollowerOnly`` off.
    """
    senders = _flows_by_type(output_device, pydecklink.IPFlowDirection.Output)
    receivers = _flows_by_type(input_device, pydecklink.IPFlowDirection.Input)
    if not senders or not receivers:
        return
    _wait_for_video_sdp(
        senders[pydecklink.IPFlowType.Video],
        {
            "width": str(width),
            "height": str(height),
            "depth": str(depth),
            "colorimetry": colorimetry,
            "TCS": tcs,
        },
    )
    for kind, sender in senders.items():
        receiver = receivers[kind]
        sdp = sender.get_status_string(pydecklink.IPFlowStatusID.SDP)
        receiver.set_setting_string(pydecklink.IPFlowSettingID.PeerSDP, sdp)
        # The card ignores an SDP it rejects and still reports success.
        if receiver.get_setting_string(pydecklink.IPFlowSettingID.PeerSDP) != sdp:
            pytest.skip(
                f"The input's {kind.name} flow rejected the output's SDP. "
                "Without PTP lock the SDP names no clock, which the card "
                "refuses."
            )
        receiver.enable()
        sender.enable()


def disconnect_ip_flows(
    output_device: pydecklink.Device, input_device: pydecklink.Device
) -> None:
    """Disables the flows ``connect_ip_flows`` enables. Safe to call when it
    never ran, and on a device without IP flows it does nothing."""
    flows = list(
        _flows_by_type(input_device, pydecklink.IPFlowDirection.Input).values()
    ) + list(_flows_by_type(output_device, pydecklink.IPFlowDirection.Output).values())
    for flow in flows:
        with contextlib.suppress(RuntimeError):
            flow.disable()

"""Loopback topology shared by the over-the-wire hardware tests."""

from __future__ import annotations

import contextlib
import re
import time
from collections.abc import Callable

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


#: How long an output's video SDP may take to describe a new mode.
SDP_SETTLE_S = 5.0
_SDP_POLL_S = 0.1


def _wait_for_video_sdp(sender, width: int, height: int) -> None:
    """Wait until the sender's video SDP names a ``width`` x ``height`` frame.

    After the output changes mode, the card keeps offering the previous
    mode's SDP for a moment, and an input pointed at it never locks.
    """
    size = re.compile(rf"\bwidth={width};\s*height={height}\b")
    deadline = time.monotonic() + SDP_SETTLE_S
    while time.monotonic() < deadline:
        if size.search(sender.get_status_string(pydecklink.IPFlowStatusID.SDP)):
            return
        time.sleep(_SDP_POLL_S)
    pytest.skip(f"The output's video SDP never described {width}x{height}")


def connect_ip_flows(
    output_device: pydecklink.Device,
    input_device: pydecklink.Device,
    width: int,
    height: int,
) -> Callable[[], None]:
    """Point a DeckLink IP input at the output's flows; return a disconnect.

    Follows the SDK's DeckLinkIPExample: each essence's input flow takes the
    output flow's SDP as its peer SDP, and the input flow is enabled before
    the output flow. Call it once the output plays, so the SDPs describe what
    is on the wire (SDK manual 2.4.15.1); ``width`` and ``height`` are the
    output's frame size, and the call waits until the video SDP names it. On a
    device without IP flows it does nothing. The card needs PTP lock to send,
    so a loopback with no other grandmaster on the fabric needs
    ``ConfigEthernetPTPFollowerOnly`` off.
    """
    out_ext = output_device.ip_extensions
    in_ext = input_device.ip_extensions
    if out_ext is None or in_ext is None:
        return lambda: None

    def by_type(ext, direction):
        return {f.type: f for f in ext.get_ip_flows() if f.direction == direction}

    senders = by_type(out_ext, pydecklink.IPFlowDirection.Output)
    receivers = by_type(in_ext, pydecklink.IPFlowDirection.Input)
    _wait_for_video_sdp(senders[pydecklink.IPFlowType.Video], width, height)
    enabled = []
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
        enabled += [receiver, sender]

    def disconnect() -> None:
        for flow in enabled:
            with contextlib.suppress(RuntimeError):
                flow.disable()

    return disconnect

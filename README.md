# pydecklink

pydecklink lets a Python program capture video from, and play video out
through, Blackmagic DeckLink cards. It binds the
[Blackmagic DeckLink SDK](https://www.blackmagicdesign.com/developer/product/capture-and-playback)
and hands each frame to Python as a NumPy array in CPU memory, so a program
can read or write pixels without writing C++. Playback is scheduled, which
means each frame is queued for a time on the output's clock rather than
shown whenever it arrives.

Most DeckLink cards move video over SDI cables. The DeckLink IP cards
carry it over Ethernet instead, as SMPTE ST 2110 streams, and pydecklink
also exposes their network settings.

## Requirements

- Linux, macOS, or Windows, with
  [Blackmagic Desktop Video](https://www.blackmagicdesign.com/support/family/capture-and-playback)
  16.0 or later installed. Desktop Video is the driver and runtime the SDK
  talks to. The binding is built against the 16.0 SDK headers, and an older
  runtime doesn't serve the interfaces those headers name.
- Blackmagic DeckLink hardware.
- Python 3.12 or later.

## Installation

Add pydecklink to a project managed by [uv](https://docs.astral.sh/uv/):

```bash
uv add pydecklink
```

With pip, run `pip install pydecklink` instead.

Prebuilt wheels cover three platforms:

- Linux on x86_64.
- macOS 14 or later on Apple silicon.
- Windows on x64.

PyPI carries no source distribution, so on any other platform, build from
a clone of the repository. The build needs a
C++ toolchain and CMake, and [CONTRIBUTING.md](CONTRIBUTING.md) lists what
each platform needs.

## Usage

The following script reports the Desktop Video version, lists the cards
the runtime sees, and prints the display modes the first card can output:

```python
import pydecklink

# Desktop Video runtime version
print(pydecklink.api_version().string)

# Enumerate DeckLink devices
for info in pydecklink.list_devices():
    print(f"{info.index}: {info.model_name}")

# Display modes a device can output
dev = pydecklink.Device(0)
for m in dev.list_output_modes():
    fps = pydecklink.get_mode_fps(m.mode)
    print(f"{m.name}: {m.width}x{m.height} @ {fps:.2f}")
```

### Run the examples

The [`examples/`](examples) directory holds runnable scripts. With
pydecklink installed, run one from a clone of the repository, for example
`python examples/detect_signals.py`.

| Script | What it does |
| --- | --- |
| `passthrough.py` | Loops captured SDI frames straight back out to playback, with no copy. |
| `cuda_passthrough.py` | Runs each captured frame through a CUDA kernel and plays the result out. Drop in your own kernel. |
| `cuda_loopback_latency.py` | Measures end-to-end latency by stamping frames on an output and reading them back on a looped-back input. |
| `cuda_register_pinned.py` | Pins the SDK's own capture buffers for CUDA, for a fast copy to the GPU. |
| `detect_signals.py` | Walks every input and reports which ones carry an active signal. |
| `dump_topology.py` | Prints each device's identity and profile attributes. |
| `keying_sweep.py` | Activates each of a card's profiles in turn and reports which of them can key. |

The CUDA examples need the `cuda-examples` extra. Install it with
`uv add "pydecklink[cuda-examples]"`, or with
`pip install "pydecklink[cuda-examples]"`.

## API

The package ships type stubs (`pydecklink/_bindings.pyi`) and a `py.typed`
marker, so editors and `mypy` see the whole typed surface. The following
sections list the main entry points.

### Device discovery

- `list_devices() -> list[DeviceInfo]` and `device_count() -> int` find
  the cards the runtime sees.
- `api_version() -> APIVersion` reports the Desktop Video runtime version.
- `connector_label(device) -> str | None` names a device's physical SDI
  port.

### Display modes

- `get_mode_width(mode)`, `get_mode_height(mode)`, and `get_mode_fps(mode)`
- `get_mode_frame_duration(mode)`, `get_frame_bytes(mode, pixel_format)`,
  and `get_row_bytes(pixel_format, width)`

### Devices

Open a card with `Device(index)`. A `Device` then offers three ways to move
frames:

- **Capture:** `enable_video_input(...)`, `start_streams()`, and then
  `pop_capture_frame()`, which copies the frame, or
  `pop_capture_frame_ref()`, which doesn't.
- **Scheduled playback:** `enable_video_output(...)`,
  `create_frame_pool(...)`, `acquire_output_frame()`,
  `schedule_output_frame(...)`, and `start_scheduled_playback(...)`.
- **Passthrough without a copy:** `schedule_capture_frame(...)` forwards a
  captured frame straight to the output, with no `memcpy`.

### Frames

`CaptureFrame`, `CaptureFrameRef`, and `MutableFrame` expose pixel data as
a NumPy array through `.data`, alongside `.width`, `.height`, and
`.row_bytes`. `pop_capture_frame_ref()` returns a `CaptureFrameRef`, whose
array is a read-only view of the SDK's own buffer. Keep the frame alive for
as long as you use the array.

A captured frame also reports the colorimetry and HDR10 metadata that
arrived with it. `.colorspace`, `.eotf`, and `.hdr_metadata` (an
`HDRMetadata`) each read `None` when the signal carried none.

An output frame carries the same values. `MutableFrame.set_colorimetry`
writes a frame's colorspace and EOTF, and the EOTF defaults to SDR.
`MutableFrame.set_hdr_metadata` writes them with an HDR10 record and marks
the frame as HDR.

### IP cards

A DeckLink IP card runs its own IP stack. The host therefore has no network
device for the card's media port, and the only way to set the port's
address is through the SDK.

Each Ethernet connector has its own address. Its settings live under
`ConfigurationID.ConfigParamEthernet*`: the address, subnet, gateway, and
the multicast group each stream sends to. `StatusID.ParamEthernet*` reports
what that connector resolved and negotiated. Reach both through the
`*_with_param` accessors, and pass the connector's zero-based index.
`AttributeID.NumberOfEthernetConnectors` counts the connectors.

`ConfigurationID.ConfigEthernetPTP*` covers the device-wide PTP settings,
such as the domain, the priorities, and `FollowerOnly`. Set an address as a
dotted-quad **string**, because `set_config_int` on an address answers
`E_INVALIDARG`:

```python
cfg, status = pydecklink.ConfigurationID, pydecklink.StatusID
dev.set_config_string_with_param(
    cfg.ConfigParamEthernetStaticLocalIPAddress, 1, "192.0.2.40"
)
dev.get_status_int_with_param(status.ParamEthernetLink, 1)
```

`StatisticID` reads PTP lock, temperature, packet counts per connector, and
the optical module's readings, through the `get_statistic_*` accessors.

A card divides into sub-devices, and each sub-device's streams are
`IPFlow` objects. Each flow carries one essence in one direction, and
`dev.ip_extensions.get_ip_flows()` lists them. An output flow's status
reads the SDP (the session description) the card offers. An input flow takes the SDP of the peer it
receives from, and `enable()` starts it.

The card answers success to an SDP it rejects and keeps the previous one,
so read the setting back after you write it:

```python
D, T, S = pydecklink.IPFlowDirection, pydecklink.IPFlowType, pydecklink.IPFlowSettingID
video_in = next(
    f
    for f in dev.ip_extensions.get_ip_flows()
    if f.direction == D.Input and f.type == T.Video
)
video_in.set_setting_string(S.PeerSDP, peer_sdp)
assert video_in.get_setting_string(S.PeerSDP) == peer_sdp
video_in.enable()
```

### Enumerations

The enumerations are `DisplayMode`, `PixelFormat`, `VideoConnection`,
`VideoInputFlag`, `VideoOutputFlag`, `FieldDominance`, `IPFlowDirection`,
and `IPFlowType`. The identifier sets `ConfigurationID`, `AttributeID`,
`StatusID`, and `IPFlow*ID` name what the config, attribute, status, and
flow accessors take.

### Custom memory

`VideoBufferAllocator` and `VideoBufferAllocatorProvider` back capture and
playback with buffers the caller owns, such as CUDA pinned memory. The card
then moves frames to and from those buffers directly, which lets a GPU
pipeline skip a copy.

### Connector profiles

`ProfileManager`, `Profile`, and `ProfileID` switch a card's profile. The
profile sets how many sub-devices the card exposes, and whether each one is
full or half duplex.

## License

BSD-3-Clause. See [LICENSE](LICENSE).

# pydecklink — Python Bindings for Blackmagic DeckLink

## Problem Statement §spec:problem-statement

*Status: complete*

Blackmagic provides no Python interface to the DeckLink SDK. Users who
want to capture or play out video via DeckLink hardware from Python
must shell out to CLI tools, use ctypes against a C wrapper, or write
C++. This blocks adoption in Python-centric video pipelines (ML
inference, QC, monitoring, live production tooling).

pydecklink exposes DeckLink's capture and scheduled playback APIs as a
Python module. It uses CPU buffers (numpy) for frame transfers.

### Scope boundary

pydecklink is an I/O binding library. It owns the DeckLink SDK surface
(capture, scheduled playback, COM lifecycle) and the buffer, lifecycle,
and synchronization primitives consumers build on — allocator-agnostic
pinned-buffer pools, synchronized stream start, and zero-copy capture
references. It does not own pipeline orchestration, threading models,
GPU kernels, or model code, and imports no GPU toolkit
(§spec:gpu-pinned-memory). Those concerns live in the consumer: for
example a depth-matting inference kernel and its host runtime, or a GPU
render pipeline, each composing pydecklink as one interchangeable I/O
backend. Why: keeping the binding free of pipeline
and model assumptions lets it serve any consumer — ML inference, QC,
monitoring, live production tooling — without inheriting one pipeline's
design, and keeps GPU-framework choices on the consumer side.

### Prior art

[bmd-signal-gen](https://github.com/OpenLEDEval/bmd-signal-gen)
wraps a subset of the DeckLink SDK (synchronous single-frame output)
via `extern "C"` + ctypes. It targets macOS only and is not designed
for sustained frame-rate streaming. pydecklink replaces that approach
with nanobind, scheduled playback, capture input, and Linux support.

## Development Environment §spec:development-environment

*Status: complete*

VS Code devcontainer based on `ubuntu:24.04` with devcontainer
features (cmake, ninja, uv). DeckLink SDK headers vendored locally
(committed — Blackmagic's header license permits redistribution).

### Why a devcontainer

Pins the compiler, Python version, and build toolchain for
reproducibility.

### SDK integration

SDK headers are vendored in `vendor/` at a pinned version (16.0).
The build system detects the platform and uses the appropriate SDK
artefacts:

| | Linux | macOS | Windows |
|---|---|---|---|
| SDK artefacts | C++ headers + dispatch source | C++ headers + dispatch source | IDL files → MIDL-generated headers + COM stubs |
| Runtime library | `libDeckLinkAPI.so` via `dlopen` | CoreFoundation `CFPlugIn` | COM interfaces via `CoCreateInstance` |
| Build toolchain | C++ compiler, CMake | Xcode / Apple Clang, CMake | MSVC, Windows SDK (MIDL), CMake |

A platform abstraction layer (`platform.h`) provides type aliases
(`dlstring_t`, `dlbool_t`) and helpers (`DeckLinkStringToStd`,
`CreateDeckLinkIteratorInstance`) that hide platform differences
from all binding code.

CMake conditionally includes SDK sources when present, allowing CI
to build without the SDK on any platform.

**The runtime shall be Desktop Video 16.0 or later.** SDK 16 gave new
interface IDs to `IDeckLinkConfiguration`, `IDeckLinkInput`,
`IDeckLinkOutput`, `IDeckLinkStatus`, `IDeckLinkProfileAttributes`,
`IDeckLinkNotification` and the video-buffer interfaces, and kept the 15.3
shapes under `_v15_3_1` names. A 16 runtime serves both; a 15.x runtime
knows only the old IDs, so a binding built on these headers finds no
configuration, input or output on it. 16.0 is also the first release that
supports the DeckLink IP 100G.

### Constraints

- SDK header version should match installed Desktop Video version.
- Linux container runs as `ubuntu:1000` with `--userns=keep-id`.
  Host DeckLink device nodes (`/dev/blackmagic/*`) passed via
  `--device`. `libDeckLinkAPI.so` bind-mounted from host.
- Windows requires Visual Studio with the Desktop development with
  C++ workload (MSVC + Windows SDK for MIDL).

## Distribution and Platform Support §spec:distribution

*Status: complete*

### Problem

pydecklink publishes binary wheels to PyPI, but declares nowhere which
platforms and OS versions they target. The macOS deployment target is
therefore inherited from whatever the CI runner image happens to default
to. When the `macos-latest` label moved to macOS 26, the published wheel
tag changed from `macosx_15_0_arm64` to `macosx_26_0_arm64` with no
change to the project.

The failure is silent. Installers do not error on an incompatible wheel;
they resolve to the last compatible release, so a consumer on an older
macOS gets a version several releases behind, missing features, with no
diagnostic pointing at the platform tag. Reported in #208.

### Behavior

Published wheels declare a platform floor that is chosen, not inherited:

- macOS wheels target macOS 14 (Sonoma), independent of the runner image.
- The floor moves only by explicit edit. Changing the runner image does
  not move it.

Why macOS 14: it is the oldest release inside Apple's current
security-support window (26, 15, 14). That gives a rule for when the
floor may rise — the window advances — rather than a number chosen once
and left to rot.

macOS is the only platform whose floor needed deciding. Linux wheels take
their baseline from the manylinux build container, which pins it
explicitly; Windows wheels carry no OS-version floor.

Observably:

- A macOS wheel from a tagged build carries the pinned platform tag, not
  the runner's.
- On a macOS release at or above the floor, installing pydecklink
  resolves to the newest published version rather than an older one.
- Changing the CI runner image leaves the published platform tag
  unchanged.

### Installability is not hardware availability

The floor states where pydecklink installs and imports. Operating
DeckLink hardware additionally requires a Blackmagic Desktop Video
release supporting that macOS, which the consumer installs and which
Blackmagic versions on its own schedule (§spec:development-environment).

Why keep them separate: coupling the wheel floor to Desktop Video's own
minimum would bind the package to a third-party support window the
project does not control and cannot verify at build time. A consumer on
an older macOS runs the Desktop Video release that supports it. Wheels
install across the declared range; whether hardware is reachable is a
runtime property the binding already reports (§spec:api-information).

### Every dependency resolves from PyPI

A wheel that names a package absent from PyPI cannot install, and the
installer reports only an unsatisfiable requirement. It is also a
dependency-confusion opening: the unclaimed name is one anyone could
register, and every install would then take theirs. Each entry in
`dependencies` shall therefore name a package published on PyPI, and a
sibling package this binding depends on reaches PyPI before a
pydecklink release that requires it. 0.8.0 declared `pypixelpack`
before pypixelpack had been published, and 1.0.0 carried the same
dependency; neither could install from PyPI until pypixelpack 0.2.0
was.

### Versioning

pydecklink follows Semantic Versioning from 1.0.0. The public API is the
`pydecklink` module's names and signatures — `_bindings.pyi` records
them — together with `pydecklink.packing` and `connector_label`. Two
consequences follow from binding the SDK as it is
(§spec:binding-philosophy):

- **A Blackmagic rename is a major.** Enum members carry the SDK's names,
  so an SDK release that renames or removes one — as 16.0 did with the
  Ethernet IDs — reaches callers as a breaking change.
- **A higher Desktop Video floor is a major.** A header bump whose
  interfaces an older runtime does not serve narrows where the binding
  works, even with no Python name changed
  (§spec:development-environment).

### Citations

- §spec:development-environment — build toolchain, and the SDK-version
  constraint the runtime caveat above refers to.
- §spec:api-information — reports the running Desktop Video runtime, the
  runtime half of the install/operate split.
- §spec:binding-philosophy — why enum names track the SDK's, and so why
  an SDK rename is a major here.
- §spec:pixel-packing — the pypixelpack dependency and its development pin.
- Reported in #208.

## Binding Technology §spec:binding-technology

*Status: complete*

[nanobind](https://github.com/wjakob/nanobind) with
[scikit-build-core](https://github.com/scikit-build/scikit-build-core).

### Why nanobind

- `nb::ndarray<>` for zero-copy numpy buffer integration.
- Low call overhead for frame-rate callbacks.
- Built-in `.pyi` stub generation.
- Stable ABI (abi3) for cross-version binary compatibility.

### Build system

scikit-build-core drives Python packaging (Python ≥3.12). CMake
finds nanobind via `find_package`, conditionally includes vendored
SDK sources when present. CI builds without the SDK; the extension
compiles but has no DeckLink functionality until the SDK is available.

## Device Model §spec:device-model

*Status: complete*

### Why COM lifetime is hidden

The DeckLink SDK uses COM (`AddRef`/`Release`) on all platforms. The
binding manages COM lifetimes via RAII `ComPtr<T>` — Python never
calls `AddRef` or `Release`. This prevents leaks and use-after-free
from Python's non-deterministic GC.

### Why CPU buffers (Phase 1)

The SDK ships deprecated DVP headers for GPU direct (`NVIDIA_GPUDirect/`)
but no maintained GPU RDMA path. Phase 1 uses CPU memory for all
frame transfers. A zero-copy path (`CaptureFrameRef`) avoids memcpy
by holding the SDK's DMA buffer by reference. A pre-allocated output
frame pool avoids per-frame allocation. Together these reduce the
per-frame CPU overhead to ~4.7ms at 4K 59.94 10-bit YUV, leaving
~10ms for processing.

### Custom buffer allocators

The SDK v15.3 provides `IDeckLinkVideoBufferAllocator` and
`IDeckLinkVideoBufferAllocatorProvider` to control how DMA buffers
are allocated. The binding exposes these as `VideoBufferAllocator`
and `VideoBufferAllocatorProvider`. Each `AllocateVideoBuffer` call
returns a `ManagedBuffer` — a per-issuance `IDeckLinkVideoBuffer`
handle wrapping a pooled memory chunk owned by the allocator's
free-list. SDK 16 added `GetSize` to `IDeckLinkVideoBuffer`; the
handle answers it with the pooled chunk's size.

By default, allocators use malloc/free. Users can supply custom
Python callables for alloc/free at construction time. The allocator
provider caches allocators by buffer size so the SDK reuses them
across format changes.

**Capture path**: `enable_video_input_with_allocator()` calls
`IDeckLinkInput::EnableVideoInputWithAllocatorProvider`, directing
the DeckLink DMA engine to write into user-allocated buffers.

**Output path**: `create_frame_pool_pinned()` creates frames via
`IDeckLinkOutput::CreateVideoFrameWithBuffer`, each backed by a
`ManagedBuffer` from the allocator. These frames enter the existing
output pool and are recycled via `ScheduledFrameCompleted`.

This infrastructure is allocator-agnostic. CUDA pinned memory,
HIP pinned memory, or any other page-locked allocator is a
configuration choice, not a code change to pydecklink.

#### COM contract

The handle (`ManagedBuffer`), `VideoBufferAllocator`, and
`VideoBufferAllocatorProvider` all implement `IUnknown::QueryInterface`
to return the correct interface pointer for `IID_IUnknown` and for
the implementing type's own IID, with `AddRef` on success. The SDK
relies on this to wrap our buffers into its internal video-frame
objects. Returning `E_NOINTERFACE` for the type's own IID is a
contract violation that stalls the SDK input pipeline at the
no-signal → signal-locked transition.

#### Buffer recycling

The SDK treats capture buffers as disposable: allocate via
`AllocateVideoBuffer`, DMA-fill, deliver via callback, `Release`
when done. With malloc this is nanoseconds. With GPU pinned
allocators (`cudaHostAlloc`, `hipHostMalloc`, `zeMemAllocHost`)
it is fatal — these are kernel page-table operations (~1 ms each)
that cannot sustain frame-rate alloc/free cycles.

The allocator separates per-issuance lifetime from memory lifetime
to keep COM semantics standard while still pooling the expensive
allocation:

- A *pooled buffer* — the raw memory chunk + size — is owned by
  the allocator's free-list. Created once via the user-supplied
  alloc function; freed via the user-supplied free function only
  when the allocator itself is destroyed.
- A *handle* (`ManagedBuffer` in Python) is a per-issuance COM
  object implementing `IDeckLinkVideoBuffer`. Each
  `AllocateVideoBuffer` returns a fresh handle wrapping a pooled
  buffer popped from the free-list (or freshly allocated when the
  list is empty). When the handle's COM refcount reaches zero,
  the handle destructs (standard COM) and its destructor returns
  the underlying pooled buffer to the free-list. The next
  `AllocateVideoBuffer` reuses that pooled buffer in a fresh
  handle.

This split keeps `Release()→0 → delete this` true for the COM
object, while the pooled memory amortizes across many issuances.
The handle's own heap allocation is a few dozen bytes — negligible
versus the page-locking syscalls the pool exists to avoid.

This recycling is internal to the SDK's COM `Release` path.
Python-owned buffers (created via `allocator.allocate()` for the
output frame pool) are unaffected — those buffers live for the
duration of the pool and recycle at the frame level via
`ScheduledFrameCompleted`.

#### Pre-fill for slow allocators

Recycling closes the loop in steady state but doesn't cover the
no-signal → signal-locked transition: the SDK requests fresh
buffers when its internal pipeline reconfigures, and a Python
allocator callback (which acquires the GIL and dispatches into
Python) takes ~1–10 ms — far longer than the SDK input thread can
tolerate. The thread blocks, no callbacks fire, the pipeline
stalls.

`VideoBufferAllocator.prefill(count)` runs the slow path on the
calling thread before `start_streams`, seating `count` buffers on
the free-list. Mid-stream allocations then take the FAST path
(free-list pop) with no Python involvement. Empirically 2 buffers
cover the transition with `input_queue_depth=1`; 4 is a small
safety margin. Default-malloc allocators don't need pre-fill
because their slow path is microseconds.

### GPU pinned memory integration §spec:gpu-pinned-memory

GPU pinned memory (`cudaHostAlloc`, `hipHostMalloc`,
`zeMemAllocHost`) produces page-locked system RAM mapped into both
CPU and GPU address spaces. Any PCIe device — including DeckLink —
can DMA to/from it. The GPU runtime has no awareness of third-party
DMA; coherency is the application's responsibility.

#### Why pydecklink is allocator-agnostic

Every GPU framework follows "allocator allocates, allocator frees":

| Framework | Allocate | Free |
|---|---|---|
| CUDA | `cudaHostAlloc` | `cudaFreeHost` |
| HIP (AMD) | `hipHostMalloc` | `hipHostFree` |
| Intel Level Zero | `zeMemAllocHost` | `zeMemFree` |

The `alloc(size) → ptr` / `free(ptr, size)` callable interface
accommodates all of them. pydecklink never imports a GPU toolkit.

CUDA and HIP also offer a "register existing memory" path
(`cudaHostRegister` / `hipHostRegister`) that pins malloc'd
buffers after allocation. Intel Level Zero has no equivalent.
The register path is a consumer-side pattern that requires no
pydecklink changes — see `examples/cuda_register_pinned.py`.

`examples/cuda_passthrough.py` is the production-shaped recipe
for the allocator path: capture, kernel dispatch, and consumer
release on separate threads with bounded queues, pinned input
plus pinned output buffer pools, GC tuned for the hot loop,
end-to-end latency reported.

#### Synchronization contract

DeckLink DMA and GPU copies must not overlap on the same buffer:

- Do not `cudaMemcpyAsync` from a buffer while DeckLink is
  writing to it. Wait for the frame callback.
- Do not let DeckLink reuse a buffer while a GPU copy is in
  flight. Hold the `CaptureFrameRef` until the CUDA stream
  completes.
- Triple-buffer pattern: DeckLink writes buffer N, GPU copies
  buffer N-1, GPU processes buffer N-2.

The SDK exposes `IDeckLinkVideoBuffer::StartAccess` /
`EndAccess` as the access-synchronization primitive — independent
of COM refcount. The binding opens an access window for the full
lifetime of the Python wrapper, on both directions:

- Input: `StartAccess(Read)` opens in
  `InputCallback::VideoInputFrameArrived`, closes in the
  `CaptureFrameRef` destructor.
- Output: `StartAccess(ReadAndWrite)` opens in
  `acquire_output_frame` and `create_video_frame`, closes in
  `schedule_output_frame` (when the SDK takes over) or in the
  `MutableFrame` destructor (when the wrapper is dropped without
  scheduling).

Both wrappers are move-only so the access window transfers
cleanly without aliasing. Allocators with non-trivial access
semantics (mapped GPU memory, macOS XPC-marshaled buffers, dmabuf)
implement these as real preparation/coherency operations;
`ManagedBuffer` makes them no-ops because cudaHostAlloc-backed
memory is always CPU-accessible.

#### cudaHostAlloc flags

`cudaHostAllocWriteCombined` bypasses CPU cache — optimal for
frames the CPU does not read (GPU-only processing).
`cudaHostAllocDefault` uses normal caching — required if the CPU
also inspects frame data (metadata extraction, overlay compositing).
HIP provides `hipHostMallocWriteCombined` with identical semantics.

### Why C++ callback queues

SDK callbacks (`VideoInputFrameArrived`, `ScheduledFrameCompleted`)
run on internal SDK threads. Acquiring the GIL at frame rate would
block the SDK thread if Python is slow. Instead, C++ callbacks enqueue
frames into bounded thread-safe queues; Python consumes via blocking
pop. The queue drops oldest frames on overflow, matching hardware
behavior. In zero-copy mode, the callback AddRefs the SDK frame and
enqueues a lightweight reference — no pixel copy.

The bounded depth is exposed as `input_queue_depth` on
`enable_video_input` and `enable_video_input_with_allocator`,
defaulting to 1 — the right cap for real-time consumers (drop
late frames, never lag). Recorder-style consumers can raise it
to absorb consumer-side jitter at the cost of latency and (in
zero-copy mode) buffer-pool pressure: each queued frame holds an
AddRef on a `ManagedBuffer`, keeping it off the allocator's
free-list.

## Python API §spec:python-api

*Status: in progress*

### Device §spec:device

Wraps `IDeckLink`. Created via enumeration or by device index.
Supports context manager protocol.

- `Device(index=0)` — open device by index.
- `Device.model_name → str` — hardware model.
- `Device.display_name → str` — user-visible name.
- `Device.supports_capture → bool` — via `BMDDeckLinkVideoIOSupport`.
- `Device.supports_playback → bool` — via `BMDDeckLinkVideoIOSupport`.
- `Device.supports_input_format_detection → bool`
- `Device.supports_hdr → bool`
- `Device.active_profile() → ProfileID`
- `Device.set_profile(profile_id)` — activates a connector profile.
- `Device.get_attribute_int(attr_id) → int`
- `Device.get_attribute_flag(attr_id) → bool`

Module-level enumeration:

- `device_count() → int`
- `list_devices() → list[DeviceInfo]` — lightweight metadata without
  opening devices.

### Display Modes

`IDeckLinkDisplayMode` properties exposed as a Python object. The record
is `DisplayModeInfo` and the mode itself is the `DisplayMode` enum; the
two were named the other way round here, which left the enum's real name
unwritten and the record's fictional:

- `DisplayModeInfo.mode → DisplayMode` — the `BMDDisplayMode` value.
- `DisplayModeInfo.name → str`
- `DisplayModeInfo.width → int`
- `DisplayModeInfo.height → int`
- `DisplayModeInfo.frame_rate → tuple[int, int]` — (duration, timescale).
- `DisplayModeInfo.field_dominance → FieldDominance`
- `DisplayModeInfo.flags → int` — a bitmask of `DisplayModeFlag` values,
  handed back raw rather than as the enum.

Device-level queries:

- `device.list_output_modes() → list[DisplayModeInfo]`
- `device.get_display_mode(mode) → DisplayModeInfo`
- `device.does_support_video_mode(mode, pixel_format, direction) → bool`

### Capture §spec:capture

The binding implements `IDeckLinkInputCallback` in C++. Captured
frames are copied into a bounded queue. Python consumes frames via
blocking pop.

Setup:

- `device.enable_video_input(mode, pixel_format, flags=0,
  zero_copy=False, input_queue_depth=1)`
- `device.start_streams()`
- `device.stop_streams()`
- `device.disable_video_input()`

Frame retrieval (copy mode):

- `device.pop_capture_frame(timeout_ms=1000) → CaptureFrame | None`

`CaptureFrame` exposes:

- `data → numpy.ndarray` — frame pixels (uint8 view of raw bytes).
- `width, height → int`
- `pixel_format → PixelFormat`
- `stream_time → tuple[int, int]` — (time, duration) at input
  timescale.
- `hardware_reference_timestamp → int`
- `has_signal → bool` — `False` when `bmdFrameHasNoInputSource`.
- `flags`, `colorspace`, `eotf`, `hdr_metadata` — what the frame
  arrived with (§spec:hdr-metadata-capture).

Frame retrieval (zero-copy mode, `zero_copy=True` on
`enable_video_input`):

- `device.pop_capture_frame_ref(timeout_ms=1000)
  → CaptureFrameRef | None`

`CaptureFrameRef` holds the SDK's `IDeckLinkVideoInputFrame` by
reference (AddRef, no pixel copy). Same metadata as `CaptureFrame`
plus `callback_arrived_us` for latency profiling. Can be passed
directly to `schedule_capture_frame` for zero-copy passthrough.

#### Why internal queue (not Python callbacks)

Exposing `VideoInputFrameArrived` as a Python callback requires
acquiring the GIL on the SDK's thread at frame rate. If the Python
callback is slow, it blocks the SDK thread, which stalls all
callbacks for that device. A C++ queue with Python pop decouples the
SDK thread from Python execution. The queue drops oldest frames on
overflow, matching hardware behavior.

### Format Detection §spec:format-detection

When `bmdVideoInputEnableFormatDetection` is passed to
`enable_video_input`, the SDK calls `VideoInputFormatChanged` on
signal changes. The binding handles this by:

1. Stopping streams internally.
2. Reconfiguring with the new mode and pixel format.
3. Restarting streams.
4. Exposing the new format via `device.current_input_format`.

This matches pyntv2's auto-detection pattern but is handled
internally because DeckLink's callback-driven model requires it.

### Playout §spec:playout

Two output modes: synchronous (simple, blocking) and scheduled
(sustained frame-rate streaming).

#### Synchronous (for test patterns, stills)

- `device.enable_video_output(mode, flags=0)`
- `device.display_frame_sync(buffer)` — creates a frame, copies
  buffer data, calls `DisplayVideoFrameSync`. Blocks until displayed.
  The buffer is declared C-contiguous (`nb::c_contig`): the copy reads
  from the raw pointer, so a strided view is copied to a contiguous
  temporary rather than read through.
- `device.disable_video_output()`

#### Scheduled (for sustained streaming)

- `device.enable_video_output(mode, flags=0)`
- `device.schedule_output_frame(mutable_frame, display_time,
  duration, timescale)` — schedules a pre-allocated pool frame
  (see frame pool below).
- `device.schedule_capture_frame(capture_frame_ref, display_time,
  duration, timescale)` — zero-copy: passes the SDK input frame
  directly to `ScheduleVideoFrame`.
- `device.start_scheduled_playback(start_time, timescale, speed=1.0)`
- `device.stop_scheduled_playback()`
- `device.is_scheduled_playback_running → bool`

#### Output frame pool

Pre-allocated frames avoid per-frame `CreateVideoFrame` overhead:

- `device.create_frame_pool(count, width, height, row_bytes,
  pixel_format)` — allocates `count` frames up front.
- `device.acquire_output_frame(timeout_ms) → MutableFrame` — blocks
  until a frame is returned by `ScheduledFrameCompleted`.
- `device.pool_available → int` — frames currently available.

The binding implements `IDeckLinkVideoOutputCallback` in C++. Frame
completion results (completed, late, dropped, flushed) are tracked
internally and exposed via:

- `device.output_status → OutputStatus` — dropped count, late count,
  underrun flag.

Lead — how far scheduled output runs ahead of the card's playhead — is
read from the SDK, not inferred from the pool:

- `device.buffered_video_frame_count → int` — frames scheduled but not
  yet displayed (`GetBufferedVideoFrameCount`).
- `device.scheduled_stream_time(timescale) → (int, float)` — the
  playhead in `timescale` units and the playback speed
  (`GetScheduledStreamTime`). Lead in time is the last scheduled
  display time minus the playhead.

Both raise `RuntimeError` while output is disabled.

#### Keying

`IDeckLinkKeyer`, on a device whose active profile reports
`AttributeID.SupportsExternalKeying` or `SupportsInternalKeying`:

- `device.enable_keyer(external)` — external emits fill and key on
  separate connectors from one scheduled frame; internal composites
  the frame over the input signal.
- `device.set_keyer_level(level)` — 0 (transparent) to 255 (opaque).
- `device.keyer_ramp_up(frames)`, `device.keyer_ramp_down(frames)`.
- `device.disable_keyer()`.

The frame's pixel format shall carry alpha (`Format10BitYUVA`,
`Format8BitARGB`, `Format8BitBGRA`); on a YCbCr connector the card
drops the alpha unless the keyer is enabled. Keying is a property of
the profile, not the card: the manual (section 2.4.11) lists the keying
attributes among what a profile change moves, and its profile tables
label which BNC of a sub-device carries key and fill — a keying
sub-device emits its key on its input BNC. `does_support_video_mode`
with `SupportedVideoModeFlag.Keying` answers for a given mode and
format in the active profile. The interface is acquired on first use and held for the
device's lifetime, like configuration; a device or profile without a
keyer raises on that first call.

**Why one frame and not two streams.** Fill and key scheduled on two
sub-devices are two DMAs and two schedule clocks, and a frame late on
one leaves the pair one frame apart until the next drop. A keyed
frame is one DMA, split on the card, so the pairing is a hardware
property rather than a scheduling one.

### Frame Creation

- `device.create_video_frame(width, height, row_bytes, pixel_format)
  → MutableFrame` — wraps `IDeckLinkOutput::CreateVideoFrame`.
- `MutableFrame.data → numpy.ndarray` — writeable buffer via
  `IDeckLinkVideoBuffer`.
- `MutableFrame.flags → int` — the frame's `BMDFrameFlags` bitmask
  (see `FrameFlag`); reflects `ContainsHDRMetadata` once set.

For the common case (display a single numpy buffer synchronously),
`display_frame_sync` accepts a numpy array directly and handles frame
creation internally. Scheduled playback uses the pool API
(`create_frame_pool` + `acquire_output_frame` +
`schedule_output_frame`).

### HDR Metadata §spec:hdr-metadata

`MutableFrame` carries HDR10 static metadata for output frames —
SMPTE ST 2086 mastering-display colour volume plus CTA-861.3 content
light levels:

- `MutableFrame.set_hdr_metadata(metadata: HDRMetadata)` — attaches
  HDR10 static metadata to the frame and sets
  `FrameFlag.ContainsHDRMetadata`. Written through the frame's
  `IDeckLinkVideoFrameMutableMetadataExtensions` interface.
- `MutableFrame.set_colorimetry(colorspace: Colorspace, eotf: EOTF =
  EOTF.SDR)` — writes `bmdDeckLinkFrameMetadataColorspace` and
  `bmdDeckLinkFrameMetadataHDRElectroOpticalTransferFunc` alone and clears
  `FrameFlag.ContainsHDRMetadata`. Written through the same interface,
  queried on each call as `set_hdr_metadata` queries it.

`EOTF` carries the CTA-861.3 code points the SDK's SignalGenHDR sample
names: `SDR` (0, traditional gamma, SDR luminance range), `HDR` (1,
traditional gamma, HDR luminance range), `PQ` (2) and `HLG` (3). Codes 4–7
are reserved, so a frame carrying one reads `eotf` as `None`.

`HDRMetadata` fields:

- `eotf: EOTF` — electro-optical transfer function.
- `colorspace: Colorspace` — defaults to `Rec2020`.
- display primaries and white point as (x, y) chromaticities —
  default to Rec.2020.
- `max_display_mastering_luminance`,
  `min_display_mastering_luminance` — mastering display luminance
  range in cd/m².
- `max_cll` — maximum content light level, cd/m².
- `max_fall` — maximum frame-average light level, cd/m².

The synchronous single-frame path accepts a caller-built frame so
metadata (and custom-packed pixel data) attaches before display:

- `device.display_frame_sync_frame(mutable_frame)` — displays a
  pre-built `MutableFrame` immediately via `DisplayVideoFrameSync`.

`display_frame_sync(buffer)` remains for the metadata-free common
case.

#### Why a pre-built sync frame

bmd-signal-gen emits one static HDR pattern and holds it — the
immediate `DisplayVideoFrameSync` model, not scheduled playback.
`display_frame_sync(buffer)` builds and destroys its frame
internally, leaving nowhere to attach metadata. A caller-built frame
gives the synchronous and scheduled paths one metadata attachment
point and unblocks custom pixel packing.

#### Why colorimetry without HDR metadata

A Rec.2020 SDR frame, or an HLG frame, signals its colorspace and EOTF and
has no mastering-display record to send. The SDK's SignalGenHDR sample
writes the colorspace and EOTF for every EOTF and sets
`bmdFrameContainsHDRMetadata` only for PQ, clearing it otherwise
(`UpdateFrameMetadata`). `set_hdr_metadata` always sets the flag and writes
every HDR10 float, so on its own it cannot describe such a frame.
`set_colorimetry` is the half of that sequence the sample runs for every
EOTF; `set_hdr_metadata` remains the whole of it for PQ.

#### Why frame-level, not device-level

The SDK carries HDR10 metadata per frame (an `IDeckLinkVideoFrame`
extension), so the setter lives on `MutableFrame`, not `Device`.
`Device.supports_hdr` gates whether the hardware honours it.

### Configuration §spec:configuration

Wraps `IDeckLinkConfiguration`:

- `device.set_config_flag(flag, value)`
- `device.get_config_flag(flag) → bool`
- `device.set_config_int(setting, value)`
- `device.get_config_int(setting) → int`
- `device.set_config_string(setting, value)`
- `device.get_config_string(setting) → str`
- `device.set_config_flag_with_param(flag, param, value)`,
  `device.get_config_flag_with_param(flag, param) → bool`, and the
  `int` and `string` pairs likewise — the SDK 16 `*WithParam` methods, for
  a `ConfigParam*` ID naming one member of a set (§spec:ethernet)
- `device.write_config()` — persists changes via
  `WriteConfigurationToPreferences`.

Used for SDI mode selection (4:4:4 vs 4:2:2), connector mapping, the
Ethernet settings of a DeckLink IP (§spec:ethernet), etc.

The `Device` holds one `IDeckLinkConfiguration` for its lifetime, shared
by every config accessor. DeckLink applies `SetFlag` / `SetInt` to the
live session only while that interface is retained; a transient
per-call interface discards the change the instant it is released, so
runtime configuration silently has no effect. The interface is acquired
lazily on first use.

### Ethernet §spec:ethernet

A DeckLink IP carries its own IP stack. The host sees **no network device**
for the card's media port — no `ip addr`, no `ethtool`, nothing in
`/sys/class/net` — so the address, the PTP role and the output multicast
groups are set through `IDeckLinkConfiguration` or not at all. That is why
these IDs are bound rather than left to a caller: an unbound value is not
merely undocumented, it is unreachable, because nanobind refuses a raw
integer naming no enum member.

**Each connector has its own address.** A DeckLink IP 100G carries two
QSFP28 connectors, the two legs of an ST 2022-7 pair, and each binds its
own address. SDK 16 moved every per-connector setting onto a `Param` ID
taking the connector's zero-based index — `ConfigParamEthernet*`,
`StatusID.ParamEthernet*`, `AttributeID.ParamEthernetMACAddress` —
reached only through the `*_with_param` accessors.
`AttributeID.NumberOfEthernetConnectors` says how many indices exist. The
`Param` IDs reuse the four-character codes 15.3 had for the same settings
unparameterised; 15.3's names are gone, and with them the only path it had
to a second connector. PTP, the NMOS registry and the audio channel order
stay device-wide and unparameterised.

**The addresses are strings, and the link state is an integer.** A
`SetInt` on an address answers `E_INVALIDARG`, which reads as an
unsupported device rather than as the wrong accessor — hence
`set_config_string_with_param`, `get_config_string_with_param` and
`get_status_string_with_param`.

**An address write applies at once.** The connector drops to
`ConnectedUnbound` within tens of milliseconds and rebinds about a second
later, before any `write_config()`. Writing an address is therefore a link
interruption, and a test that writes one waits for the link state it
found before it ends.

`StatusID.ParamEthernetLink` reports one of `bmdEthernetLinkState`:
`Disconnected`, `ConnectedUnbound` or `ConnectedBound`. The resolved
address, mask, gateway and grandmaster identity are **status strings and
are unavailable while the link is down** — `GetString` answers `S_FALSE`
rather than an empty string, so a reader distinguishes *not yet* from
*none*. The configured address is readable at any time; the two differ
whenever DHCP is on or the link is down, so a diagnostic reports both.

`StatusID.ParamEthernetSFPStaticInfo` returns the optical module's
SFF-8636 identity — vendor, part number, compliance code — as a JSON
string, so the module is readable without host privilege; the host sees
no network device to point `ethtool -m` at.

`PTPFollowerOnly` is what keeps the card out of the grandmaster election
where something else on the fabric is the reference.

### Statistics §spec:statistics

Wraps `IDeckLinkStatistics`, new in SDK 16:

- `device.get_statistic_int(statistic_id) → int`
- `device.get_statistic_int_with_param(statistic_id, param) → int`
- `device.get_statistic_string_with_param(statistic_id, param) → str`

`StatisticID` names PTP loss-of-lock events, the PTP DPLL margin of
error, and the on-board temperature in °C, device-wide; and per Ethernet
connector, the received and dropped packet counts and the optical
module's SFF-8636 dynamic readings — temperature, supply voltage, per-lane
bias, transmit and receive power — as JSON. Where the card has
sub-devices, a connector's counters sum across every sub-device sharing
it.

**The JSON's power figures are Blackmagic's, not re-derived.** On the
bench card with CWDM4 modules, the "mW" figures read 7–11 per lane
received and 9–14 transmitted, on a link running without error. The CWDM4
MSA caps each lane's launch at +2.5 dBm (1.78 mW) and puts the receiver's
damage threshold at +3.5 dBm (2.24 mW), so the figures cannot be literal;
a tenfold slip in SFF-8636's 0.1 µW unit would put them in range. The
binding returns the string unaltered, and a consumer reads the powers as
relative — lane against lane, or against their own history.

The on-board temperature moved here from `IDeckLinkStatus`, where SDK
15.3 carried it under a different four-character code.

### IP Flows §spec:ip-flows

Wraps `IDeckLinkIPExtensions` and the `IDeckLinkIPFlow` family, new in
SDK 16. They carry the stream half of a DeckLink IP: the SDP the card
offers for what it sends, and the SDP of the peer it receives. With them a
peer is pointed at the card, and the card at a peer, through the SDK alone.

- `device.ip_extensions → IPExtensions | None` — `None` on a device that
  is not a DeckLink IP
- `IPExtensions.get_ip_flows() → list[IPFlow]` — drains the flow iterator
- `IPExtensions.get_ip_flow_by_id(flow_id) → IPFlow`
- `IPFlow.enable()`, `IPFlow.disable()`
- `IPFlow.get_attribute_int(attr_id)`, `IPFlow.get_status_string(status_id)`,
  `IPFlow.get_setting_string(setting_id)`,
  `IPFlow.set_setting_string(setting_id, value)` — the flow's attribute,
  status and setting interfaces
- `IPFlow.id`, `IPFlow.direction`, `IPFlow.type` — a convenience over
  `get_attribute_int`, typed as `IPFlowDirection` and `IPFlowType`
  (§spec:binding-philosophy)

The accessors bind the one value type each ID set uses: integer attributes,
a string status and a string setting.

Measured on the bench DeckLink IP 100G under Desktop Video 16.4:

**Each sub-device carries six flows.** Video, audio and ancillary, in each
direction — the senders and receivers the card's NMOS node advertises. The
IDs run from zero on every sub-device, so an ID names a flow only within
the `IPExtensions` it came from.

**An essence's two flows share one SDP and one peer SDP.** The status SDP
reads the same through the input and the output flow of an essence: the
card's offer, with a `DUP` group naming both connectors' groups — the ones
`StatusID.ParamEthernetVideoOutputAddress` reports. The peer SDP, likewise,
reads the same through both. What an input flow is bound to is its peer
SDP, never its status SDP.

**The peer SDP survives the handle that set it.** A fresh flow handle reads
back a peer SDP another handle wrote, so the setting interface need not be
held the way the configuration interface is (§spec:configuration).

**A peer SDP the card rejects answers `S_OK` and changes nothing.** An empty
string, text that is not SDP, and an SDP with no media section each leave
the previous value in place, and `SetString` reports success. A caller
reads the setting back to learn whether a write took. It follows that **no
write clears a peer SDP**: once set, a flow holds one, and neither the SDK
nor the card's IS-05 endpoint, which refuses a null transport file, returns
it to none.

**The header's 1000-byte bound is not enforced.** The SDK header limits a
peer SDP to 1000 bytes; the runtime stores and returns one of 4000 bytes
unaltered. The binding enforces neither bound, since it mirrors the SDK.

**`enable()` is IS-05's `master_enable`.** Enabling an input flow sets the
card's NMOS receiver active, with the peer SDP as its transport file, and
`disable()` clears it.

The `IPFlowStatusChanged` and `IPFlowSettingChanged` notifications are not
bound. They belong with the notification queue §spec:device-status
specifies, which the binding does not yet carry.

### Enums

Bound from DeckLink SDK types via `nb::enum_<>`:

One Python name per SDK type, and the whole of what `bind_enums.cpp`
binds — a name absent here is a name a caller cannot reach, because
nanobind refuses a raw value naming no member.

| Python name | SDK type | Notes |
|---|---|---|
| `DisplayMode` | `BMDDisplayMode` | SD through 8K |
| `DisplayModeFlag` | `BMDDisplayModeFlags` | 3D, colourspace support |
| `PixelFormat` | `BMDPixelFormat` | YUV 8/10-bit, RGB 8/10/12-bit |
| `Colorspace` | `BMDColorspace` | Rec.601, Rec.709, Rec.2020 |
| `EOTF` | `EOTF` | SDR, HDR, PQ, HLG: CTA-861.3 codes 0–3 (§spec:hdr-metadata) |
| `VideoInputFlag` | `BMDVideoInputFlags` | Format detection, etc. |
| `VideoOutputFlag` | `BMDVideoOutputFlags` | VANC, RP188, etc. |
| `VideoOutputConversionMode` | `BMDVideoOutputConversionMode` | Letterbox, anamorphic, centre cut |
| `SupportedVideoModeFlag` | `BMDSupportedVideoModeFlags` | What a mode query asks about |
| `VideoConnection` | `BMDVideoConnection` | SDI, HDMI, optical, Ethernet |
| `VideoIOSupport` | `BMDVideoIOSupport` | Capture, playback, or both |
| `FieldDominance` | `BMDFieldDominance` | Progressive, upper, lower |
| `FrameFlag` | `BMDFrameFlags` | HDR, colorspace, no signal |
| `DetectedInputFormat` | `BMDDetectedVideoInputFormatFlags` | YCbCr/RGB, bit depth |
| `OutputFrameResult` | `BMDOutputFrameCompletionResult` | Completed, late, dropped |
| `ConfigurationID` | `BMDDeckLinkConfigurationID` | Every configuration ID, whatever its type — including the per-connector Ethernet and device-wide PTP settings of a DeckLink IP (§spec:ethernet) |
| `AttributeID` | `BMDDeckLinkAttributeID` | Capability query IDs, including the Ethernet connector count and per-connector MAC (§spec:ethernet) |
| `StatusID` | `BMDDeckLinkStatusID` | Reference signal, and the per-connector Ethernet link, addresses and module identity (§spec:ethernet) |
| `StatisticID` | `BMDDeckLinkStatisticID` | PTP lock, temperature, per-connector packet counts and module readings (§spec:statistics) |
| `IPFlowDirection` | `BMDIPFlowDirection` | Output, input (§spec:ip-flows) |
| `IPFlowType` | `BMDIPFlowType` | Video, audio, ancillary |
| `IPFlowAttributeID` | `BMDDeckLinkIPFlowAttributeID` | A flow's ID, direction and type |
| `IPFlowStatusID` | `BMDDeckLinkIPFlowStatusID` | The SDP the card offers |
| `IPFlowSettingID` | `BMDDeckLinkIPFlowSettingID` | The peer SDP an input flow receives |
| `ProfileID` | `BMDProfileID` | Connector profile selection |
| `DuplexMode` | `BMDDuplexMode` | Full, half, simplex, inactive |
| `LinkConfiguration` | `BMDLinkConfiguration` | Single, dual, quad link (§spec:sdi-link-configuration) |

**One enum carries every configuration ID, not one per value type.**
`ConfigFlag` and `ConfigInt` were named here and neither exists: the
binding is `ConfigurationID` throughout, and which of `set_config_flag`,
`set_config_int` or `set_config_string` a given ID takes — and whether it
takes the `_with_param` form — is the SDK's grouping rather than a
separate Python type (§spec:configuration, §spec:ethernet). `DeviceAttribute` and `DisplayModeEnum` were the same
kind of error, for `AttributeID` and `DisplayMode`.

### Format Metadata

Module-level helpers (derived from display mode properties):

- `get_frame_bytes(mode, pixel_format) → int` — total frame size.
  Computed from `width × height × bytes_per_pixel` using SDK row
  bytes.
- `get_mode_width(mode) → int`
- `get_mode_height(mode) → int`
- `get_mode_fps(mode) → float`
- `clock_us() → int` — `CLOCK_MONOTONIC_RAW` in microseconds, for
  latency profiling against `CaptureFrameRef.callback_arrived_us`.
- `device.row_bytes_for_pixel_format(pixel_format, width) → int` —
  queries the output device's expected row stride.

### Custom Buffer Allocators

Wraps `IDeckLinkVideoBufferAllocator`, `IDeckLinkVideoBufferAllocatorProvider`,
and `IDeckLinkVideoBuffer` for user-controlled DMA buffer allocation.

- `VideoBufferAllocator(size, alloc=None, free=None)` — allocator
  producing buffers of `size` bytes. Optional Python callables
  override the default malloc/free.
- `VideoBufferAllocator.allocate() → ManagedBuffer`
- `VideoBufferAllocator.prefill(count) → None` — pre-allocate
  `count` buffers and seat them on the free-list. Required before
  `start_streams` whenever `alloc` is a Python callable; see §spec:device-model
  buffer recycling for why.
- `VideoBufferAllocator.size → int`
- `VideoBufferAllocator.allocated_count → int`
- `VideoBufferAllocator.recycled_count → int` — number of times
  a `ManagedBuffer` has been pushed back onto the free-list.
- `VideoBufferAllocator.free_count → int` — buffers on the free-list
  now. Buffers in use are `allocated_count - free_count`.
- `VideoBufferAllocatorProvider(alloc=None, free=None)` — creates
  allocators on demand, caching by buffer size.
- `VideoBufferAllocatorProvider.get_allocator(buffer_size, width,
  height, row_bytes, pixel_format) → VideoBufferAllocator`
- `ManagedBuffer.data → numpy.ndarray` — writeable uint8 view.
- `ManagedBuffer.size → int`
- `device.enable_video_input_with_allocator(mode, pixel_format,
  flags, allocator_provider, zero_copy=True, input_queue_depth=1)`
  — capture with custom-allocated DMA buffers.
- `device.create_frame_pool_pinned(count, width, height, row_bytes,
  pixel_format, allocator)` — output pool backed by
  allocator-managed buffers via `CreateVideoFrameWithBuffer`.

When `alloc` and `free` are top-level module functions, a reference
cycle forms via the function's `__globals__` that Python's GC
cannot break (the cycle passes through C++). Callers wrap setup
in a function so the allocator and its callbacks are local
variables; the cycle is reclaimed when that function returns.
Both CUDA examples follow this pattern.

### Device Status and Reference Input §spec:device-status

*Status: in progress*

Wraps `IDeckLinkStatus` so Python can observe runtime hardware state
that the existing `IDeckLinkProfileAttributes` surface (static
capabilities) does not cover. The motivating use case is detecting
whether the analog tri-level / black-burst reference input is locked
and to what video mode — needed for any tool that wants to report
genlock health alongside SDI signal status (e.g.
`examples/detect_signals.py`).

Generic accessors mirror the existing attribute surface:

- `device.get_status_flag(status_id) → bool`
- `device.get_status_int(status_id) → int`
- `device.get_status_string(status_id) → str`
- `device.get_status_{flag,int,string}_with_param(status_id, param)` —
  for a `Param` status ID, such as one Ethernet connector's link
  (§spec:ethernet)
- `StatusID` enum bound from `BMDDeckLinkStatusID`.

Narrow convenience for the reference input:

- `device.reference_status → ReferenceStatus` — snapshot of current
  reference-signal state. Raises `RuntimeError` if the device's
  `HasReferenceInput` attribute is false (no physical REF BNC).
- `ReferenceStatus.locked → bool` — from
  `bmdDeckLinkStatusReferenceSignalLocked`.
- `ReferenceStatus.mode → DisplayMode | None` — `BMDDisplayMode` from
  `bmdDeckLinkStatusReferenceSignalMode`, mapped to the existing
  `DisplayMode` enum. `None` when not locked or mode is
  `bmdModeUnknown`.
- `ReferenceStatus.flags → int` — raw
  `bmdDeckLinkStatusReferenceSignalFlags` (e.g. dual-link).

Push notifications mirror the SDK's `IDeckLinkNotificationCallback`:

- `device.subscribe_status_changes() → StatusChangeQueue` — registers
  a C++ callback against `IDeckLinkNotification::Subscribe(bmdStatusChanged)`
  and enqueues `(status_id, value)` events into a bounded queue.
- `StatusChangeQueue.pop(timeout_ms=1000) → StatusChange | None`
- `StatusChangeQueue.close()` — unsubscribes and drains.
- `StatusChange.id → StatusID`
- `StatusChange.kind → "flag" | "int"`
- `StatusChange.flag_value → bool` (if `kind == "flag"`)
- `StatusChange.int_value → int` (if `kind == "int"`)

The synchronous getter and the notification queue are independent:
consumers may use either or both.

#### Why mirror the SDK's push shape

The SDK is push-driven for status changes
(`IDeckLinkNotificationCallback`). The capture path is
poll-from-Python because acquiring the GIL on the SDK's frame-rate
thread would stall the SDK; that argument does not apply to status
events, which fire on the order of seconds. Matching the SDK's
native shape avoids the latency floor of polling and lets a UI react
to a genlock drop without a polling loop. The synchronous getter is
retained for one-shot diagnostics where setting up a subscription is
overkill.

#### Why generic + narrow

The generic `get_status_flag` / `get_status_int` accessors mirror the
existing `get_attribute_int` / `get_attribute_flag` pattern, give
Python access to the rest of `IDeckLinkStatus` (PCIe link width, busy
state, current input video mode, fan/temperature where supported)
without further binding work, and keep `ReferenceStatus` as a
narrowly-typed convenience on the most common path.

#### Why per-`IDeckLink`, not per-physical-card

`IDeckLinkStatus` is queried per `IDeckLink` interface. On
multi-sub-device cards (e.g. DeckLink 8K Pro with four sub-devices)
all sub-devices belonging to the same physical card report identical
reference-signal status, because they share one REF BNC. The binding
does not de-duplicate this — that is consumer policy. Consumers that
want one row per physical card can group sub-devices by
`get_attribute_int(AttributeID.TopologicalID)`, which the SDK
guarantees is constant across sub-devices of the same card while
`PersistentID` varies.

#### Capability gating

`device.reference_status` checks `HasReferenceInput` before issuing
the underlying `GetFlag` call and raises `RuntimeError` with a
descriptive message when the device has no reference port. The
generic `get_status_flag` / `get_status_int` accessors do not gate;
they surface the SDK's `HRESULT` failure as `RuntimeError`, matching
how `get_attribute_int` already behaves.

### Connector Labeling

*Status: complete*

Multi-sub-device DeckLinks (8K Pro, Quad 2, Duo 2) expose each
SDI connector as a distinct `IDeckLink` device. The SDK
enumerates them in a logical order — `BMDDeckLinkSubDeviceIndex`
runs 0..N-1 — that does not match the SDI port labels printed
on the card. On a DeckLink 8K Pro in
`bmdProfileFourSubDevicesHalfDuplex`, sub-device 1 maps to SDI 3
and sub-device 2 maps to SDI 2 — the two are transposed
relative to logical numbering.

The parenthesized number in `IDeckLink::GetDisplayName` (e.g.
"DeckLink 8K Pro (3)") tracks the sub-device index, *not* the
SDI port label. Naïve `display_name` parsing lands on the wrong
connector for any card whose mapping is non-identity.

The SDK provides no programmatic physical-port query. The
binding ships a static lookup table sourced from BMD's SDK 15.3
manual section 2.4.11, exposed as:

- `pydecklink.connector_label(device) → str | None` — returns
  the printed SDI port label (e.g. `"SDI 1"`, `"SDI 1+2"`) for
  known `(model, profile, sub_device_index)` tuples; returns
  `None` for unmapped cards or profiles. The function reads the
  device's current state on each call, so a runtime profile
  switch is reflected on the next call without device re-open.

A module-level function rather than a `Device` property because
the lookup is package-side data (a hand-maintained table from
BMD's manual), not an SDK-derived attribute. Keeping it
explicit avoids confusion at the call site about what the SDK
exposes versus what the binding interpolates, and avoids
monkey-patching the nanobind-generated `Device` class — which
breaks stub generation.

The system shall:

- Return the correct printed SDI port label for every device
  whose `(model_name_prefix, profile, sub_device_index)` tuple
  matches an entry in the static table.
- Return `None` (not raise) for any tuple not in the table, so
  callers can fall back to raw attributes
  (`get_attribute_int(AttributeID.SubDeviceIndex)`,
  `display_name`).
- Re-evaluate on every call so a runtime profile switch is
  reflected without device re-open.

#### Why a static table

The SDK's silence on this is structural: the connector mapping
is hardware-internal, not surfaced by any attribute or interface.
Reverse-engineering it by parsing `display_name` is unsafe (the
parenthesized number is logical, not physical) and would silently
land on the wrong port for any card with non-identity mapping.

Maintenance cost is small: BMD ships at most a handful of
multi-sub-device cards per year, and additions are mechanical
(consult the manual, append a row). Returning `None` for
unmapped cards keeps the API honest — the binding never
synthesizes a guess from a partial signal.

#### Scope boundaries

- `connector_label` covers SDI ports only. HDMI, optical SDI,
  and analog connectors on hybrid cards are not labeled — those
  cards are typically single-sub-device and the question does
  not arise.
- The reverse mapping (`label → device`) is left to the caller:
  `next(d for d in (Device(i) for i in range(device_count())) if connector_label(d) == "SDI 3")`.

## Target Workflow §spec:target-workflow

*Status: complete*

Same goal as pyntv2: an ML inference passthrough pipeline. Capture a
live SDI signal, process frames on CPU, play out the result — all
from Python, at frame rate.

The input format is auto-detected. The output is configured to match.
Frames transfer between the DeckLink card and CPU memory. GPU
processing requires explicit CPU↔GPU copies (see §spec:device-model).

## Integration Testing §spec:integration-testing

*Status: complete*

Integration tests require DeckLink hardware. Tests run locally with
`pytest -m hardware`.

### Device enumeration

Verify at least one device is found. Check model name, display name,
capability flags.

### Signal detection

Connect an SDI source. Verify `enable_video_input` with format
detection resolves the correct mode and pixel format.

### Capture

Capture N frames, verify frame data is non-zero, timestamps are
monotonically increasing, no dropped frames.

### Playout

Schedule N frames of a known pattern, verify zero dropped frames and
stable output status.

### Passthrough (loopback)

Play out on a DeckLink output and capture the same signal on a DeckLink
input joined by an SDI cable; verify frame data integrity end-to-end.
Two topologies satisfy this: a single full-duplex device looped SDI
OUT → its own SDI IN (the default — output and input resolve to the
same index), or a multi-sub-device card / two cards with the endpoints
set via `PYDECKLINK_LOOPBACK_OUTPUT` / `PYDECKLINK_LOOPBACK_INPUT` to
match the physical cabling. Why configurable: the SDI cable, not
software, decides which ports are joined, and the binding cannot infer
it — so the loopback endpoints are a deployment fact, defaulting to
self-loopback and overridable per rig. Tests skip (not fail) when no
signal reaches the input, so the suite stays clean on hosts without the
cable.

Two hardware-observed requirements shape the self-loopback path. The
output and input share one `Device` handle — two separate handles to the
same full-duplex device do not route output → input, so the capture never
locks. The output is forced to 4:2:2 YCbCr (`Config444SDIVideoOutput` =
False) so the SDI wire carries the 8-bit YUV that is generated; at the
card's 4:4:4 RGB default the output is converted to RGB on the wire and a
fixed-mode YUV input cannot match it. With 4:2:2 in effect a fixed-mode
YUV capture locks, and a known luma-band pattern round-trips faithfully —
so the integrity check asserts the recovered spatial structure, not a
mere non-blank heuristic. Forcing 4:2:2 depends on runtime configuration
actually applying (§spec:configuration).

### Custom-allocator + zero-copy + signal-locked recycling

Streams signal-locked frames through a custom allocator (Python
`libc.malloc` / `libc.free` callbacks via ctypes), zero-copy
delivery, `prefill(4)`. Asserts:

- frames are delivered (input thread didn't stall);
- `recycled_count > 0` (free-list cycle is closed at runtime);
- `allocated_count` stable after prefill (no SLOW path during
  streaming).

Each assertion guards a distinct failure mode of the recycling
path: stall on slow allocator, broken Release-to-free-list cycle,
SLOW-path growth on the SDK input thread.

## Secondary Use Case: Test Pattern Generation §spec:test-pattern-generation

*Status: not started*

### Problem

bmd-signal-gen reaches DeckLink through its own `extern "C"` + ctypes
wrapper over the SDK (§spec:problem-statement, prior art). That wrapper
duplicates what pydecklink already binds, so every SDK revision costs two
implementations, and it is macOS-only — signal-gen cannot follow
pydecklink onto Linux or Windows. Retiring it removes the duplicate
binding and the platform ceiling in one step.

The blocker was HDR10 metadata signalling, signal-gen's core function.
§spec:hdr-metadata closed it. pydecklink's output surface is now
sufficient for signal-gen's whole wrapper.

### Behavior

pydecklink covers signal-gen's output path end to end: device
enumeration and open, output enable/disable, display-mode selection,
caller-built frames, pixel packing (§spec:pixel-packing), HDR10 metadata
attachment, synchronous display, HDR capability query, and the running
Desktop Video runtime version. Signal-gen's pattern generation (solids,
gradients, charts) produces integer pixel arrays that
`pydecklink.packing` packs into `MutableFrame.data`; HDR patterns attach
metadata to that frame and display it synchronously (§spec:hdr-metadata).

Two surfaces differ in shape from the wrapper's and are load-bearing for
the port:

- **Pixel format is per frame, not device state.** The wrapper holds a
  current format on the device (`set_pixel_format`, then create-frame).
  pydecklink takes it as an argument to frame creation and display. Why:
  the SDK requires the format at every frame-construction call regardless,
  so holding a second copy in the binding adds state that can drift from
  what the caller passes. A consumer wanting device-scoped format holds it
  itself, where its lifetime is visible.
- **Supported formats are a predicate, not a list.** The SDK offers
  `DoesSupportVideoMode` and no enumeration; pydecklink mirrors that with
  `does_support_video_mode` (§spec:binding-philosophy). Why: the wrapper's
  "supported format list" is itself derived by testing a hardcoded
  candidate array against that predicate. Binding an enumeration would
  invent SDK surface and freeze a candidate list in the wrong repo. The
  consumer keeps the loop, now over `PixelFormat`.

The compile-time SDK header version is readable alongside the runtime
`api_version()`. Why: the wrapper exposed both, and the pair is what
diagnoses header/runtime skew — a runtime version alone cannot show that
the installed Desktop Video predates the headers pydecklink built
against.

Observably:

- Every capability signal-gen's ctypes wrapper exposes is reachable
  through pydecklink's public API, with no DeckLink SDK symbol imported by
  signal-gen.
- An HDR test pattern built as an integer pixel array, packed, given HDR10
  metadata, and displayed synchronously produces the signalling a
  downstream analyzer reports — the wrapper's behaviour, unchanged.
- The compile-time SDK header version and the runtime Desktop Video
  version are separately readable, and differ when the installed runtime
  and vendored headers disagree.

### Scope boundary

pydecklink supplies the I/O surface and nothing above it. The
`FrameOutput` protocol, its mock implementation, backend selection, and
pattern generation stay in signal-gen. Why: §spec:problem-statement's
scope boundary keeps pipeline orchestration and consumer abstractions out
of the binding. Signal-gen's mock is a test double for *its own* protocol,
letting pattern and CLI tests run without hardware; it stands in for a
consumer-side interface, not for the SDK, so it has no counterpart here.
Mirroring pyntv2's integration path, the protocol is narrow enough that
either backend satisfies it, which lets signal-gen cut over incrementally
rather than in one commit.

Work to retire the wrapper is tracked in bmd-signal-gen. This section
records only what pydecklink owes that migration and why the surface takes
the shape it does.

### Citations

- §spec:problem-statement — scope boundary this section stays inside;
  names bmd-signal-gen as prior art and its macOS-only ctypes approach.
- §spec:hdr-metadata — the metadata surface that unblocked the migration.
- §spec:pixel-packing — packs signal-gen's pixel arrays; the layouts
  now live in pypixelpack, with signal-gen's `cpp/pixel_packing.{h,cpp}`
  as prior art.
- §spec:binding-philosophy — mirror-the-SDK principle behind the
  predicate-not-enumeration and per-frame-format decisions.

## Pixel Packing §spec:pixel-packing

*Status: complete*

`pydecklink.packing` is an opt-in module that packs integer RGB/YUV
pixel values into DeckLink's in-memory layouts and unpacks the inverse.
`pack(pixels, pixel_format, row_bytes) → uint8` produces a 1-D buffer
(length `height × row_bytes`) ready for `MutableFrame.data`;
`unpack(data, pixel_format, width, height, row_bytes) → ndarray` recovers
pixel values from a raw `CaptureFrame.data`. The module is imported
explicitly; importing `pydecklink` alone pulls in no pixel-packing code.

The layouts and their codecs live in
[pypixelpack](https://github.com/Fuse-Technical-Group/pypixelpack), a
sibling package keyed on layout names (`argb`, `bgra`, `r210`, `r10b`,
`r10l`, `v210`, `ay10`, `r12b`, `r12l`) and generic over the array namespace, so
one codec packs on numpy here and on torch in a GPU consumer. This
repository holds what is Blackmagic-specific: `_FORMATS`, the map from
`PixelFormat` to a layout name, and the `pack`/`unpack` surface that
takes the enum. Array conventions are pypixelpack's (`§spec:layouts`
there). The DeckLink SDK 15.3 manual
section 3.4 remains the byte-layout authority.

**Two constraints, for two audiences.** The published wheel declares
`pypixelpack>=0.3,<1`, which an install resolves from PyPI
(§spec:distribution). A build from this checkout instead resolves
exactly `pypixelpack==0.3.0` from PyPI, through `constraint-dependencies`
in `[tool.uv]`, which never reaches the published metadata; CI therefore
tests the wheel an install gets. A PyPI version is a pin where a git tag
is not: PyPI never accepts a replacement file for a released version,
while any collaborator can move a tag, and `uv.lock` is not committed
here to expose a moved one. The exact version is what keeps the
byte-exact tests here from drifting under a substituted dependency.

### Why the layouts moved out

The first cut co-located packing with the enum "until packing earns an
independent release lifecycle". It did: a GPU render pipeline converts
RGB→v210 on the device and DMAs the packed result into a pinned SDK
frame.
Routing that through a NumPy host packer would drag every frame back
across PCIe, so it kept its own copy — the stranded-code outcome this
section exists to prevent, reached from the other direction. A shared,
namespace-generic implementation is the only shape both consumers can
use. Only `_FORMATS` touches the enum, so keeping that map here invites
no version skew.

### Why in pydecklink, above the binding

The enum map is format knowledge, not consumer logic, and generic to any
DeckLink RGB playout or capture consumer, so it belongs with the enum.
It sits strictly above the binding: §spec:problem-statement's scope
boundary keeps the transport thin — `MutableFrame.data` and
`display_frame_sync` take a raw `uint8` buffer plus `row_bytes` and do no
pixel interpretation. Putting packing in the core would break that
contract; an opt-in module resolves the tension. The core gains no pixel
semantics, and consumers that need packing import it deliberately —
the convenience-layer-above-a-faithful-surface pattern of
§spec:binding-philosophy. §spec:hdr-metadata names custom pixel packing
as the consumer-side complement to caller-built frames; this module is
where that packing enters.

The buffer it hands over is declared C-contiguous; the contract is stated
with the transport (§spec:python-api).

### Why this is not video conversion

§spec:non-goals excludes colour-space conversion and scaling. Packing is
neither: it rearranges given integer pixel values into a byte layout
without altering colorimetry, resolution, or sample values. `unpack ∘
pack` is identity. The non-goal stands. pypixelpack's scope does reach
encoding — matrix, range, subsampling (`§spec:encoding` there) — but
this module exposes only its layouts; the non-goal is a boundary on what
pydecklink offers, not on what its dependency can do.

### Behaviour

- `pack` output is byte-exact against hand-computed reference vectors
  from the SDK 15.3 section 3.4 layout tables, `pack` → `unpack`
  round-trips to identity for every format `_FORMATS` names, and 12-bit
  `R12B` / `R12L` is correct across the 8-pixel / 36-byte group boundary.
- `Format10BitYUVA` packs four channels, `[Y, Cb, Cr, A]`, and
  `get_row_bytes` reports the SDK's 256-byte line alignment for it.
- Importing `pydecklink` leaves the transport surface unchanged and
  pulls in no packing code.
- `display_frame_sync` accepts a non-contiguous `uint8` view.
- A packed buffer survives the real output → SDI → capture path
  bit-exactly, exercising the shared pack → DMA → wire → capture → unpack
  path (§spec:integration-testing): v210 (4:2:2) at HD1080p25 on
  single-link HD-SDI, and r210 (10-bit RGB 4:4:4) at 4K 2160p30 on
  single-link 12G-SDI. 4:4:4 doubles the sample rate of 4:2:2, so RGB
  needs a 4K/12G mode to fit the link; and the SDI output link
  configuration is forced to single link — the default is dual link,
  which splits the raster across two cables and drops half the picture
  over a single-cable loopback.

### Citations

- §spec:problem-statement — thin-transport scope boundary the module
  layers above.
- §spec:binding-philosophy — convenience-layer-above-faithful-surface
  principle.
- §spec:non-goals — video-conversion exclusion this section is careful
  not to cross.
- §spec:hdr-metadata — names custom pixel packing as the consumer-side
  complement this section supplies.
- pypixelpack `§spec:layouts`, `§spec:backend`, `§spec:consumers` — the
  layouts, the namespace-generic codec, and the GPU consumer that forced
  the move.
- DeckLink SDK 15.3 manual section 3.4 — byte-layout authority and
  byte-exactness oracle.
- Reported in #195; hoisted per #221 and #222.

## Explicit Non-Goals (Phase 1) §spec:non-goals

*Status: complete*

- **GPU RDMA.** The allocator infrastructure, free-list recycling,
  and `prefill` API support GPU pinned memory
  (§spec:gpu-pinned-memory). Wiring a specific GPU allocator (CUDA,
  HIP, Level Zero) is a consumer step; pydecklink imports no GPU
  toolkit. True GPU RDMA — DMA from PCIe direct into GPU VRAM,
  bypassing host memory — is not implemented; the SDK's deprecated
  DVP / GPUDirect headers have no maintained path.
- **Audio.** Deferred. The SDK supports audio scheduling; the binding
  does not expose it yet.
- **Ancillary data.** Timecode, closed captions — deferred.
- **Deck control.** `IDeckLinkDeckControl` (tape transport) is not
  bound.
- **Reference signal generation.** Capture/playback DeckLinks have
  no reference-output role — the REF BNC is input-only (genlock /
  tri-level sync in). Reference-generator products (Mini Sync
  Generator, Sync Generator 4K) are out of scope; only reference
  *input* status is exposed (§spec:device-status).
- **Video conversion.** No color space conversion, scaling. The SDK
  has some hardware conversion modes; exposing them is deferred.

## Binding Philosophy §spec:binding-philosophy

*Status: complete*

pydecklink exposes the Blackmagic DeckLink SDK to Python. The binding
mirrors the SDK surface by default: Python class names, method names,
and call sequences correspond to SDK counterparts. Deviation requires
a documented incompatibility with Python's execution model. Convenience
layers atop the faithful surface are permitted; replacing the faithful
surface is not.

### Why state the principle

Without it, every spec section re-litigates whether to mirror the SDK
or invent a Python-shaped alternative. §spec:device-model ("Why C++ callback queues")
and §spec:device-status ("Why mirror the SDK's push shape") invoke the same GIL
argument under different framing. Naming the principle gives future
sections a citation target.

### Documented deviations

| Deviation | Section | Why |
|---|---|---|
| COM lifetime hidden behind `ComPtr<T>` | §spec:device-model | Python GC is non-deterministic; COM refcounting is not |
| `IDeckLinkInputCallback` → C++ queue + Python pop | §spec:device-model, §spec:capture | GIL acquisition on the frame-rate thread stalls the SDK |
| `IDeckLinkVideoOutputCallback` tracked internally | §spec:playout | Same as above |
| `VideoInputFormatChanged` reconfigure done internally | §spec:format-detection | SDK requires synchronous reconfigure from inside the callback |
| `IDeckLinkNotificationCallback` → queue | §spec:device-status | Carry of the §spec:device-model queue shape; the section's own rationale notes the GIL argument is weaker at sub-Hz event rate |

### When convenience layers are permitted

Both conditions must hold:

- The underlying SDK interface is also bound, so callers retain full
  expressiveness.
- The convenience behavior is expressible in terms of the underlying
  surface.

Example: `Device.set_profile(profile_id)` is a convenience over
`ProfileManager.get_profile(...).set_active()`. Both layers are bound
so callers needing peer enumeration or activation-completion
callbacks are not locked out (§spec:profile-change-notifications).

### Scope

The principle governs the Python surface — class names, methods, call
sequences, synchronous vs. push shapes. It does not govern internal
implementation: C++ helpers, thread pools, and buffer pools are chosen
for correctness and performance, not SDK fidelity.

### Citations

- §spec:device-model Device Model, §spec:capture Capture — frame-rate queue precedent.
- §spec:device-status Device Status — push-shape-via-queue precedent.
- §spec:profile-change-notifications — first new-direction citation.

## Canonical GPU Passthrough §spec:canonical-gpu-passthrough

*Status: complete*

### Problem

The headline deliverable consumers expect from pydecklink is:
SDI cable → GPU kernel → SDI cable, at frame rate, with the most
performant IO the library can provide. The library has all the
building blocks — pinned-allocator capture
(§spec:gpu-pinned-memory), scheduled playback with custom
allocators (§spec:device-model), zero-copy frame relay (§spec:python-api), latency floor
characterization (§spec:latency-characterization) — but lacked a
single example tying them together as a consumer-facing recipe.

Each composition decision a consumer would otherwise make —
threading model, preroll depth, output queue depth, format
detection sequencing, allocator wiring, GC tuning, signal-loss
recovery — is independent and easy to get wrong. Wrong choices
manifest as elevated latency, output drops, or silent stalls.
This extends the Target Workflow (§spec:target-workflow), which described a CPU
passthrough pipeline because it predates GPU-direct DMA support.

### Behavior

`examples/cuda_passthrough.py` ships an end-to-end SDI → CUDA →
SDI loop. The example owns every operational decision; the
consumer owns only the kernel.

The kernel seam is a Python callable
`kernel(stream, d_input, d_output, width, height, frame_bytes)
-> None`. Default implementation is identity —
`cudaMemcpyAsync` device-to-device on the stream — so consumers
run the example unchanged to verify wiring.

Capture, kernel dispatch, and consumer-release run on separate
threads with bounded queues, mirroring `cuda_loopback_latency.py`'s
bidirectional shape (capture thread + consumer thread + main
keeper thread). Input is auto-detected via the SDK's
FormatDetection with a bounded probe; output mode matches by
construction. Bounded waits on signal lock and detection surface
misconfiguration as `RuntimeError`, not silent multi-minute spins.
Per-frame end-to-end latency (input callback → output schedule)
and `OutputStatus` health counters print at exit.

CLI: `uv run examples/cuda_passthrough.py --input <N> --output <M>
[--pixel-format 8bit|10bit] [--frames|--duration]`. Consumers
import the example as a module and pass their own callable to
`run_passthrough`.

### Why an example, not a library API

Locking the recipe into the library would over-constrain
consumers who legitimately need different shapes — multi-card
configs, asymmetric in/out modes, NUMA-pinned threading,
non-CUDA frameworks. An example documents the canonical recipe
while leaving the library surface unconstrained. The
canonical-ness is editorial, not enforced by the API.

### Why a Python callable seam, not a kernel-source string

Consumer kernels arrive in many shapes — NVRTC-compiled source
strings, cupy `RawKernel` objects, numba CUDA functions,
hand-launched kernels via `cuLaunchKernel`. A Python callable
operating on a CUDA stream + device pointers covers all of them
with microsecond-scale per-frame overhead. A kernel-source-only
seam would foreclose cupy and numba consumers; an
NVRTC-compile-and-launch seam would foreclose pre-compiled
launches.

### Why bidirectional in one example, not separate halves

Latency, queue depth, and preroll decisions span both halves —
splitting them invites recomposition errors of the kind §spec:target-workflow
already warned against. The headline value of the recipe is the
loop, not either half in isolation. Consumers who need only one
half read the corresponding half of `cuda_passthrough.py` and
elide the other.

### Why CUDA-only initial scope (no CPU fallback)

A CPU fallback would dilute what the example demonstrates: the
GPU-passthrough latency floor and integration shape. CPU-touching
of frame data adds 5–15ms at 4K10-bit, which would swamp the
SDI/SDK contribution. Consumers without CUDA already have
`passthrough.py` (zero-copy SDI → SDI, no GPU touch); the
canonical CPU recipe and canonical GPU recipe are distinct
deliverables.

HIP and Level Zero variants become reasonable once consumer
demand exists; the underlying `VideoBufferAllocator` /
`VideoBufferAllocatorProvider` surface is framework-agnostic
(§spec:gpu-pinned-memory), so they're additive examples, not API
changes.

### Tradeoffs accepted

- **Opinionated defaults.** Threading model, preroll depth, queue
  sizes, GC tuning are baked. Consumers with different operating
  points compose from lower-level CUDA examples.
- **Per-frame Python call overhead.** The kernel callable is
  invoked from Python on the hot path. Microsecond-scale,
  negligible against the frame period.
- **Single CUDA stream.** The example uses one stream end-to-end.
  Consumers wanting overlapped compute + copy across multiple
  streams compose their own.

### API surface impact

Purely additive — no library API changes. The example consumes
the existing `VideoBufferAllocator` /
`VideoBufferAllocatorProvider` / `create_frame_pool_pinned` /
`schedule_output_frame` surface.

## Synchronized Output Fanout §spec:synchronized-output-fanout

*Status: complete*

### Problem

Live SDI distribution requires N output ports to present the same
frame at the same wall-clock instant — drift between ports defeats
the purpose of distribution. The canonical CUDA passthrough recipe
(§spec:canonical-gpu-passthrough) drives a single output. A consumer
who wants to fan one captured input out to multiple synchronized
outputs must either run N independent passthrough pipelines (which
free-run against each other) or compose their own threading harness
around the SDK's sync-group feature with no reference for how it
integrates with the GPU passthrough path.

The Blackmagic SDK exposes a sync-group mechanism
(`BMDDeckLinkSupportsSynchronizeToPlaybackGroup` capability,
`bmdDeckLinkConfigPlaybackGroup` int config, and the
`bmdVideoOutputSynchronizeToPlaybackGroup` enable flag) that aligns
scheduled-playback timing across all outputs assigned to the same
group. pydecklink already exposes the enable flag
(`VideoOutputFlag.SynchronizeToPlaybackGroup`) but does not bind the
config key needed to assign a group ID, so the feature is unreachable
from Python today.

### Behavior

`examples/cuda_passthrough.py` auto-fans the kernel result out to
every sub-device on the host other than the input. With a 4-sub-device
card, that yields 1 input + 3 synchronized outputs; with a 2-sub-device
card, 1 input + 1 output (the sync group degenerates and is not
configured). The example caps at the available hardware — there is no
CLI knob for output selection.

When fanout is engaged (≥ 2 outputs), every output is probed for
`SupportsSynchronizeToPlaybackGroup` (fail fast on unsupported
hardware), assigned to a per-process playback group, and enabled
with the `SynchronizeToPlaybackGroup` flag. The capture thread
submits one H2D, the kernel, and N parallel D2H copies on the
CUDA stream into N pinned output frames (one per output); the
consumer thread waits on the post-D2H event and schedules every
output at the same display time.

Per-frame end-to-end latency reports remain on the input → primary
output path. Each output reports its `OutputStatus` health counters
in the final summary; cross-output drift is observable as divergence
between counters.

### Why drop on any output stall, treated as anomaly

A sync group makes all grouped outputs present each scheduled frame
at the same instant; in steady state they release pinned buffers in
lockstep and equal-depth pools refill in lockstep. One output's pool
starving while the others have free slots is incoherent in a working
sync group. It indicates one of: the group is misconfigured or never
engaged, an output's underlying device has lost its signal lock or
hit a hardware fault, or pool depths are not equal across outputs.

Partial scheduling would create a permanent timing offset on the
starved output that the SDK does not auto-correct, so the example
drops the captured frame across **all** outputs. The condition is
non-fatal — the run continues so the operator can collect a full
sample — but reported under an explicit `[anomaly]` block in the
final summary distinct from the normal `dropped=` line, because
these drops are not equivalent to "consumer behind" or "no signal."
A `WARNING` on stderr fires once per run on first occurrence so a
human spot-checking output sees it without spam.

### Why no CLI selection of outputs

This is an example, not a configurable application. The example's
job is to demonstrate one canonical recipe end-to-end on the user's
hardware; "which sub-devices to use" is a deployment concern that
belongs in consumer code, not example flags. Auto-discovery
(`device_count()` minus the input index) covers the typical
workstation topology — one DeckLink card, one input cable, the
remaining sub-devices fanned out — without any user configuration.
Consumers with multi-card or selective-output deployments adapt
the example to their own enumeration.

### Why N D2H copies, not one D2H plus CPU fanout

Two alternatives for getting kernel output into N pinned buffers:

1. **N D2H copies on the CUDA stream** (chosen). Per output, one
   `cudaMemcpyAsync(host_out_i, slot.d_output, ...)` after the
   kernel. N independent DMA transactions on the same stream. One
   device output buffer regardless of N. N pinned host buffers,
   each owned by its output's pool.
2. **One D2H + N CPU memcpys.** Single D2H into a staging pinned
   buffer, then `mf.data[:] = staging` on each output's acquired
   frame. CPU memcpy on the hot path costs 5–15 ms for 4K10-bit
   per output, blowing the per-frame budget at 4K59.94p.

The canonical recipe explicitly avoids CPU pixel touches
(§spec:canonical-gpu-passthrough). The N-D2H approach inherits that
property and scales linearly in PCIe bandwidth.

### Why a per-process group ID, not a fixed constant

The group ID is an opaque integer the SDK uses to associate outputs.
A fixed constant works for a single example process but breaks when
two consumer processes run on the same machine — both groups
collide in the SDK and timing becomes undefined. Each
`run_passthrough` invocation derives a group ID from `os.getpid()`
truncated to the SDK's `int64_t` range. Same-process retries reuse
the PID; cross-process invocations get distinct IDs.

### Tradeoffs accepted

- **Auto-discovery, no CLI flag for outputs.** The example uses
  every non-input sub-device the host exposes. Operators with
  selective deployments compose their own caller around
  `run_passthrough`.
- **Single CUDA stream.** Inherits the canonical recipe's
  single-stream choice. N D2H copies serialize on the same stream
  the kernel runs on; overlapping kernel/copy across multiple
  streams is a future enhancement.
- **Same mode and pixel format on all outputs.** The sync group
  requires a common cadence; mixed-rate fanout is out of scope.
  Outputs inherit the auto-detected input mode.
- **No cross-card fanout.** The example assumes all sub-devices
  share a clock domain (one card). Multi-card sync requires genlock
  via the REF input and is out of scope for this section (§spec:device-status
  territory).

### API surface impact

Two additive enum values:

- `ConfigurationID.PlaybackGroup` — wraps
  `bmdDeckLinkConfigPlaybackGroup`. Used by `set_config_int` to
  assign each output to a shared group before
  `enable_video_output`.
- `AttributeID.SupportsSynchronizeToPlaybackGroup` — wraps
  `BMDDeckLinkSupportsSynchronizeToPlaybackGroup`. Used by the
  example to detect hardware support and fail fast on devices that
  cannot participate in a playback group.

`VideoOutputFlag.SynchronizeToPlaybackGroup` is already exposed.
No changes to the signatures of `enable_video_output`,
`set_config_int`, `get_attribute_flag`, or
`schedule_output_frame`.

Engaging the group depends on the held configuration interface
(§spec:configuration): `set_config_int(PlaybackGroup, ...)` reaches the
hardware only because the `Device` retains its `IDeckLinkConfiguration`
across the subsequent `enable_video_output`. A transient interface
discards the group assignment before output is enabled, so each output
carries the synchronize flag but is never assigned to the group — the
outputs free-run and the same-instant guarantee is silently lost.

### Citations

- Blackmagic DeckLink SDK 15.3 ReadMe — "SynchronizedPlayback"
  sample, `bmdVideoOutputSynchronizeToPlaybackGroup`,
  `bmdDeckLinkConfigPlaybackGroup`,
  `BMDDeckLinkSupportsSynchronizeToPlaybackGroup`.
- §spec:configuration — the held configuration interface this section
  relies on to assign the playback group.
- §spec:canonical-gpu-passthrough — the single-output recipe this
  section extends.
- §spec:gpu-pinned-memory — the allocator pattern reused per output.

## SDI Output Link Configuration §spec:sdi-link-configuration

*Status: complete*

### Behavior

`LinkConfiguration` is bound from `BMDLinkConfiguration`
(`SingleLink`, `DualLink`, `QuadLink`), so callers select the SDI output
link mode by name rather than by raw FourCC:

- `device.set_config_int(ConfigurationID.ConfigSDIOutputLinkConfiguration,
  LinkConfiguration.SingleLink.value)`

`.value` is required: the nanobind enum is a plain `enum.Enum` that does
not implicitly convert to `set_config_int`'s `int64_t` argument.

The config **defaults to dual link** on at least some devices. Dual link
splits the raster across two physical SDI cables; on a single-cable
connection the second link's half of the picture is silently dropped —
no error, just every other line blank. Single-cable output on a
multi-link-capable device must therefore force single link. This was
found validating 4K RGB loopback (§spec:pixel-packing): the packed frame
was correct, but half the lines never crossed the wire until the link
config was forced to single.

### Why not change the default

The default is the SDK's, and dual/quad link is correct on rigs actually
wired for it; silently overriding it would break those. The binding's job
is to expose the control and name the values (§spec:binding-philosophy),
not to second-guess the hardware wiring — which only the operator knows.

### Citations

- §spec:pixel-packing — 4K RGB wire validation that surfaced the
  dual-link default.
- §spec:configuration — the `set_config_int` surface this enum feeds.
- §spec:binding-philosophy — mirror-the-SDK principle; the value enum
  completes the already-bound config ID.
- DeckLink SDK 15.3 `DeckLinkAPIConfiguration.h` — `BMDLinkConfiguration`,
  `bmdDeckLinkConfigSDIOutputLinkConfiguration`.

## HDR Metadata Capture §spec:hdr-metadata-capture

*Status: complete*

### Behavior

`CaptureFrame` and `CaptureFrameRef` report the colorimetry and HDR10
static metadata a frame arrived with, mirroring the output write surface
(§spec:hdr-metadata). Each reads the captured frame's
`IDeckLinkVideoFrameMetadataExtensions`, the read interface, whose IID
differs from the mutable one used on output:

- `frame.flags → int` — the `BMDFrameFlags` bitmask (see `FrameFlag`),
  as on `MutableFrame`.
- `frame.colorspace → Colorspace | None` —
  `bmdDeckLinkFrameMetadataColorspace`.
- `frame.eotf → EOTF | None` —
  `bmdDeckLinkFrameMetadataHDRElectroOpticalTransferFunc`.
- `frame.hdr_metadata → HDRMetadata | None` — `None` unless
  `FrameFlag.ContainsHDRMetadata` is set. Reuses the `HDRMetadata` type:
  primaries, white point, mastering luminance range, `max_cll`,
  `max_fall`.

A value the frame does not carry, or one the Python enum names no member
for, reads `None`: nanobind refuses to cast a raw value. A float the SDK
does not report reads `NaN` rather than an `HDRMetadata` default that
would look received. `CaptureFrame` reads the metadata on the SDK's
callback thread, beside its pixel copy; `CaptureFrameRef` reads it from
the held frame on each access.

### Measured over SDI

A DeckLink 8K Pro under Desktop Video 16.4, one sub-device's SDI output
cabled to another's input, 1080p60 10-bit YCbCr 4:2:2, the output frame
held with `display_frame_sync_frame`:

| Sent | `flags` | `colorspace` | `eotf` | `hdr_metadata` |
|---|---|---|---|---|
| No metadata | `0x0` | `Rec709` | `SDR` (0) | `None` |
| `set_hdr_metadata(EOTF.HDR, Rec709)` | `0x0` | `Rec709` | `SDR` (0) | `None` |
| `set_hdr_metadata(EOTF.PQ, Rec2020, max_cll=4000)` | `0x2` | `Rec2020` | `PQ` | every field as sent |
| `set_hdr_metadata(EOTF.HLG, Rec2020)` | `0x2` | `Rec2020` | `HLG` | eotf and colorspace; every float `NaN` |

- **SDI carries the whole HDR10 record.** Primaries, white point,
  mastering luminance and both light levels round-trip at the precision
  sent. The zero-copy and copy paths read the same values.
- **Traditional-gamma HDR arrives as SDR with no metadata.** The card
  signals neither `ContainsHDRMetadata` nor code 1 for a frame sent with
  `EOTF.HDR`, so the input reports code 0 and the frame reads exactly as
  the plain frame does.
- **Every SDI input reports a colorspace.** A 1080p signal without
  metadata reads `Rec709`.
- **Colorimetry alone arrives as sent.** A DeckLink IP 100G under Desktop
  Video 16.5, looped back to itself over its IP flows, captures a frame
  sent with `set_colorimetry(Rec2020, EOTF.SDR)` as `Rec2020` and `SDR`,
  without `ContainsHDRMetadata`, and with `hdr_metadata` `None`.
- **HLG carries no mastering volume.** The SDK answers `GetFloat` with
  failure for each HDR10 float, hence `NaN`.

### Why symmetric with output

§spec:binding-philosophy mirrors the SDK surface. The SDK exposes frame
metadata on both the mutable (output) and read-only (input) extension;
§spec:hdr-metadata bound only the write half. The read half gives a
monitoring consumer the incoming HDR state and makes §spec:hdr-metadata
verifiable over a loopback (§spec:integration-testing).

### Citations

- §spec:hdr-metadata — the output write counterpart and shared
  `HDRMetadata` type.
- §spec:capture — the `CaptureFrame` / `CaptureFrameRef` surface this
  extends.
- §spec:binding-philosophy — mirror-the-SDK principle.
- DeckLink SDK 16.0 `DeckLinkAPI.h` — `IDeckLinkVideoFrameMetadataExtensions`,
  `BMDDeckLinkFrameMetadataID`, `bmdFrameContainsHDRMetadata`.
- CTA-861.3 — EOTF code points.

## Latency Characterization §spec:latency-characterization

*Status: in progress*

### Problem

Capture-side delivery latency is instrumented
(`CaptureFrameRef.callback_arrived_us` to consumer release in
`examples/cuda_passthrough.py`), but no measurement crosses the
cable. Consumers building real-time passthrough cannot answer:

- Does the pipeline contain hidden buffering — driver queue, SDK
  input queue, output preroll — that adds frames of latency?
- How much GPU kernel time can a consumer spend before the pipeline
  forces an extra frame of headroom or starts dropping?

Without numbers, consumers over-provision headroom or accept blind
drift.

### Behavior

A CUDA loopback fingerprint benchmark
(`examples/cuda_loopback_latency.py`) operates two DeckLink devices
wired in loopback and reports:

- **Round-trip latency** in microseconds and in frame periods, by
  stamping a sequence number into the active video region of each
  output frame and recovering it from the corresponding capture.
- **Kernel time** measured separately at sub-microsecond resolution,
  decomposing total cable-to-cable cost into a fixed ex-kernel
  component (cable + DeckLink + queue + DMA) and a variable kernel
  component. A consumer's projected RTT for any kernel = ex-kernel +
  measured kernel time.
- **Output health**: `OutputStatus.completed / late / dropped /
  underrun` correlated with the active configuration.

Configurable per run:

- **Output clock source**: free-running (card crystal) or REF-locked
  (output PLL locked to tri-level / black-burst reference at REF IN).
  The SDK exposes no mechanism to lock the output PLL to the SDI
  input clock; REF-locked operation requires an externally supplied
  reference signal at REF IN. For loopback topologies (BNC jumper
  between two sub-devices) the input clock is the output clock by
  construction, so free-run mode is sufficient to characterize the
  kernel-time floor.
- **Headroom**: integer frame periods between input frame N's arrival
  and the scheduled display time of the corresponding output frame.
- **Phase offset**: sub-frame timing offset between REF VBI and output
  VBI, via `bmdDeckLinkConfigReferenceInputTimingOffset`. Meaningful
  only when REF IN is connected. Adjusts where each output frame
  boundary lands relative to REF, controlling the scheduling slack
  between an arrived input frame and the next available output frame
  slot when input and REF share an upstream clock domain.
- **Preroll depth**: frames queued before `start_scheduled_playback`.

Sweep mode reports the minimum stable configuration — the smallest
(headroom, phase_offset, preroll) combination that holds zero
`late + dropped + underrun` over a sustained run.

### Why fingerprint pixels

The SDK exposes input-side timestamps but no output-side egress
timestamp — `schedule_output_frame` records queue insertion, not SDI
clock-out. Round-trip latency must be measured by stamping a known
value into output pixel data and recovering it on capture. Recovery
happens in the same pinned buffer used for H2D, with no extra device
transfers.

### Why GPU-only fingerprint touches

The CPU does not read or write framebuffers on either the output
or the input path. A real consumer pipeline runs cable → DeckLink
DMA → pinned host → CUDA H2D DMA → kernel → CUDA D2H DMA → pinned
host → DeckLink DMA → cable, with no CPU-side pixel work; the
benchmark mirrors that path so the floor it reports is meaningful
to such consumers.

- Output: a small device staging buffer holds two v210 groups
  (32 bytes) carrying the 8-byte sequence number across 8 luma
  slots. A CUDA kernel writes it; `cudaMemcpyAsync` D2H copies
  those 32 bytes into the pinned output frame at the start of
  active video. `schedule_output_frame` triggers SDK DMA
  host→wire.
- Input: SDK DMA wire→pinned host (existing path).
  `cudaMemcpyAsync` H2D copies the frame to a device pool slot.
  A decode kernel reads the fingerprint groups from the device
  pointer, extracts the 8 luma slots, and writes the recovered
  sequence number to a small result buffer. `cudaMemcpyAsync`
  D2H lifts the result back. Events bracket the decode kernel
  for sub-µs kernel-time measurement.

The decode kernel is also the timed kernel for ex-kernel
decomposition — it does real work (parse v210 bit-packing, read
8 luma values, write the recovered uint64), so `kernel_us`
reflects a genuine GPU operation rather than the event-pair
overhead floor.

### Why 10-bit YUV (v210), not 8-bit

The fingerprint is written into the luma slots of a 10-bit YUV
4:2:2 buffer in v210 packing. v210 is the standard production
capture format on this card (matches the default in
`cuda_passthrough.py`); running the latency benchmark on a
different pixel format would measure the wrong DMA path. SDI
transmission of v210 is bit-exact on the wire — no format
conversion at either the output or the input — so the 10-bit
luma values written by the encode kernel arrive intact at the
decode kernel.

Encoding: each byte of the 64-bit sequence is placed in the low
8 bits of a 10-bit luma slot OR'd with `0x100`, putting every
encoded luma value in `[256, 511]`. Spans 8 of the 12 luma slots
across 2 v210 groups (32 bytes of buffer touched, no chroma slot
disturbed). Decoding inverts: read those 8 luma slots, take the
low 8 bits of each, reassemble the uint64.

The `| 0x100` lift is required: SMPTE 425M reserves luma values
`0x000-0x003` and `0x3FC-0x3FF` as in-band sync codes, and the
DeckLink hardware silently rewrites any reserved code that
appears in active video to `0x004`. Without the lift, a sequence
byte of zero (common — every seq < 256 has seven zero bytes)
would arrive on capture as 4, corrupting the recovery for
nearly every frame.

### Why decompose kernel time from ex-kernel cost

A consumer's effective latency depends on their kernel. The fixed
ex-kernel cost is what no consumer can change; the kernel time is
what they control. With a no-op fingerprint kernel, the benchmark
measures the floor; consumers add their own measured kernel time to
project total RTT for their workload. The decomposition is what
makes the benchmark useful as a planning input rather than a single
opaque number.

### Why REF-locked output with phase offset

The SDK does not expose a path to lock the output PLL to the SDI
input clock. Documented output PLL sources are limited to the local
crystal (free-run), REF IN (tri-level / black-burst), and peer
sub-device PLLs on the 8K Pro. Achieving deterministic
input-to-output phase therefore requires an external arrangement
where both the upstream SDI source and the DeckLink's REF IN derive
from a common clock — a sync generator or facility reference driving
both. Under that arrangement, `bmdDeckLinkConfigReferenceInputTimingOffset`
controls where output VBI falls relative to REF, and by transitivity
relative to input.

For the benchmark's physical loopback topology (BNC jumper between
two DeckLink sub-devices on one card), the input clock is by
construction the output clock — the cable carries the output's
serial bitstream straight into the input deserializer. Free-run mode
is sufficient to characterize the ex-kernel floor and the
kernel-time component; REF-locked mode with phase offset is
exercised to measure the achievable sub-frame headroom, which
requires an external reference driving REF IN.

### Why phase adjust matters

Without sub-frame phase control, headroom is integer frame periods. A
kernel running in 0.3 frame periods still requires a full frame of
headroom in the integer model — 0.7 frames (~12ms at 60p) wasted to
alignment. With phase offset, output VBI shifts forward by the
kernel's worst-case duration plus a safety margin, recovering the
wasted phase as latency reduction.

### Why a sweep, not a fixed configuration

Preroll establishes the initial queue depth at
`start_scheduled_playback`; steady-state headroom is the gap between
current playback time and the scheduled display time of new frames.
Both contribute to latency, both have empirical floors bounded by GPU
jitter and SDK queue draining. The floor is hardware-, driver-, and
mode-specific. The sweep finds it by reducing knobs until
`late + dropped + underrun` first becomes nonzero over a sustained
run, then backing off one step. A fixed configuration would either
leave latency on the table or fail intermittently in the field.

### Why CUDA-only (initial scope)

The fingerprint approach generalizes to any GPU framework, but the
immediate consumer is the existing CUDA pinned-memory pipeline
(`examples/cuda_passthrough.py`). HIP and Level Zero variants
become reasonable when the corresponding consumer examples exist;
until then they would test paths nobody runs.

### API surface impact

The benchmark is an example, not a public API. It surfaces small
additions justified by the same need any latency-sensitive consumer
faces:

- `ConfigurationID.ConfigReferenceInputTimingOffset` — sub-frame timing offset
  between REF and output VBI. Without it, consumers pass raw FourCC
  values to `set_config_int`.
- `AttributeID.SupportsFullFrameReferenceInputTimingOffset` —
  capability flag gating the supported range of the offset above.
  When true, the offset accepts ± half the total pixels in the
  video frame; when false (or absent), the offset is limited to
  ±511 pixels. Consumers that compute a sweep range need this to
  pick a safe upper bound.

Existing surface used by the benchmark:
`CaptureFrameRef.callback_arrived_us`, `OutputStatus`, `clock_us()`,
`schedule_output_frame`, `pop_capture_frame_ref`, `set_config_int`.
No helper for input-driven scheduling is added here; if the pattern
proves common a future spec section may propose one.

### Scope

- One pixel format and frame rate per run. Primary characterization
  mode: 4K UHD 59.94p 10-bit YUV 4:2:2 (`Mode4K2160p5994` /
  `Format10BitYUV` / v210). 4K59.94 + v210 is the repo-wide
  default for examples and benchmarks (see
  `cuda_passthrough.py`) and matches standard production
  capture; the latency benchmark inherits both. Other modes
  parameterized; fingerprint encoding is mode-aware.
- Two DeckLink sub-devices wired in physical loopback (BNC jumper
  between SDI ports). Sub-devices on the same card in half-duplex
  profile are valid — the SDK exposes them as independent
  `IDeckLink` interfaces, one configured for output and one for
  input. Genuine two-card configurations are also supported but
  not required.
- No HDR, audio, ancillary data. Fingerprint occupies active video
  only.
- REF-locked mode requires the operator to supply an external
  reference at REF IN. Free-run mode requires no REF wiring; in
  loopback topologies the input and output share a clock by physical
  construction.

### Citations

- §spec:device-model Device Model — buffer recycling and queue depth context.
- §spec:playout Playout — scheduled playback semantics.
- §spec:configuration Configuration — config-int surface this section extends.
- §spec:device-status Device Status — soft dependency. `ReferenceStatus.locked` is
  useful for interpreting whether input-locked output mode actually
  engaged, but the benchmark does not require §spec:device-status to ship.

## API Information §spec:api-information

*Status: complete*

`pydecklink.api_version() -> APIVersion` reports the running Desktop
Video runtime version (`libDeckLinkAPI.so` / CoreFoundation plug-in /
COM server). The SDK header version is pinned at build time (16.0,
vendored); the runtime version is opaque without this surface, so
diagnostics, bug reports, and CI fingerprints had to shell out to a
Blackmagic CLI to recover what is already inside the process.

### Why module-level, not per-device

`IDeckLinkAPIInformation` is a process-global singleton, not a
per-`IDeckLink` interface. A module-level function matches what is
being queried, mirroring `device_count()` and `list_devices()` which
expose process-global SDK state. Attaching it to `Device` would imply
the version varies per-device.

### Why a structured return, not a bare string

Diagnostic loggers want a string; threshold gates want the parts.
Returning both views in one value avoids re-parsing the version the
caller just received, and costs nothing — the SDK exposes both as
separate reads on the same singleton. A bare string locks future
callers out of the parts; a bare tuple is unfriendly to logs.

### Why RuntimeError on absent runtime

When Desktop Video is missing,
`CreateDeckLinkAPIInformationInstance()` returns null. Returning
`None` would conflate "we don't know the version" with "we cannot
talk to the SDK at all" — the latter is what the caller needs to act
on. The existing device-enumeration path (`bind_device.h`) already
raises `RuntimeError` with install guidance for the same failure;
matching that shape keeps one failure idiom across the binding.

### Scope

- Reads `BMDDeckLinkAPIVersion` only — the only attribute
  `BMDDeckLinkAPIInformationID` defines in SDK 16.0.
- The reported version is the runtime, not the vendored SDK headers
  pydecklink builds against. Detecting mismatch between the two is
  left to consumers; a runtime older than 16.0 is the mismatch that
  matters (§spec:development-environment).

### Citations

- §spec:development-environment Development Environment — vendored SDK header version (16.0)
  that this surface complements at runtime.
- §spec:device Device — module-level enumeration pattern
  (`device_count()`, `list_devices()`) this function follows.

## Profile Change Notifications §spec:profile-change-notifications

*Status: complete*

### Problem

`IDeckLinkProfile::SetActive` is asynchronous. The SDK header is
explicit: "Activation is not complete until
`IDeckLinkProfileCallback::ProfileActivated` is called"
(`DeckLinkAPI.h:1506`). Without a callback surface, consumers must
poll `Device.active_profile()` until it matches the requested ID.
The SDK also signals teardown intent through `ProfileChanging`,
which fires synchronously with a flag indicating whether active
streams will be forced to stop — without it, consumers cannot
release I/O interfaces cleanly across a profile switch.

### Behavior

The binding exposes the SDK's profile-management interfaces as
faithful Python equivalents per §spec:binding-philosophy. `Profile`,
`ProfileManager`, and `ProfileCallback` wrap `IDeckLinkProfile`,
`IDeckLinkProfileManager`, and `IDeckLinkProfileCallback` respectively;
`Device.profile_manager` returns the per-device manager (or `None`
on single-profile cards). The authoritative surface — method
signatures, return types, docstrings — lives in
`src/pydecklink/_bindings.pyi`.

`Device.set_profile` is retained as a convenience equivalent to
`device.profile_manager.get_profile(id).set_active()`;
`Device.active_profile` reads `BMDDeckLinkProfileID` from
`IDeckLinkProfileAttributes` and is unchanged.

### Why a subclassable callback, not a queue

Existing push-callback bindings (§spec:device-model capture, §spec:playout output, §spec:device-status
status) surface a Python pop queue. §spec:device-model and §spec:playout are forced by
frame-rate GIL contention; §spec:device-status carries the queue shape forward
without that constraint. Profile changes fire on activation only —
orders of magnitude below sub-Hz — so the frame-rate GIL argument
does not apply, and §spec:binding-philosophy permits new sections
to follow the SDK shape when the original incompatibility does not
hold.

A queue would also break the `ProfileChanging` contract. The SDK
pauses the profile switch until the callback returns, giving the
consumer a synchronous teardown window. Enqueue-and-return semantics
would let the SDK proceed with firmware reconfiguration before
Python could release I/O.

### Why no built-in blocking helper

A `set_profile(wait=True, timeout_s=...)` convenience would force a
timeout-default decision with no defensible answer and hide the
`ProfileChanging` phase where teardown lives. Consumers compose a
blocking pattern with `threading.Event` and a callback subclass.

### Why per-`IDeckLink`, not card-level aggregation

`IDeckLinkProfileManager` is queried per `IDeckLink`. Activating a
profile cascades to peer sub-devices on the same physical card; the
SDK fires `ProfileChanging` and `ProfileActivated` on every affected
`IDeckLink` whose manager has a callback registered. The binding
does not aggregate across sub-devices, matching the §spec:device-status
per-`IDeckLink` precedent. Consumers wanting card-level coordination
register a callback on each sub-device or iterate
`Profile.get_peers()` from any one of them.

### Citations

- §spec:binding-philosophy — principle this section follows.
- §spec:device Device — existing `set_profile` / `active_profile` retained
  as convenience.
- §spec:device-status Device Status — per-`IDeckLink` precedent for callbacks that
  cascade across sub-devices.
- DeckLink SDK 15.3 `DeckLinkAPI.h:1488-1536` — `IDeckLinkProfile`,
  `IDeckLinkProfileIterator`, `IDeckLinkProfileCallback`,
  `IDeckLinkProfileManager`.

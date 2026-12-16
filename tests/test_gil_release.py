"""Blocking SDK calls run with the GIL released (no hardware required).

A binding that holds the GIL while the driver works stalls every other
Python thread in the process for the length of the call. An application
that schedules output on one thread and prepares the next frame on another
then sees its frame thread's timing absorb the driver's.

Holding it can also deadlock. Stopping or disabling capture waits for the
SDK's capture thread, and that thread may be waiting for the GIL to call a
Python allocator, so the two wait on each other.

This reads the binding source rather than timing a call, so it runs on any
host: each call into the SDK that can wait on the driver must sit inside a
``nb::gil_scoped_release`` scope in its binding.
"""

import pathlib
import re

import pytest

_EXT = pathlib.Path(__file__).parent.parent / "src" / "pydecklink_ext"

# Per binding source, the SDK calls in it that hand a frame to the driver or
# wait on it.
_BLOCKING = {
    "bind_output.cpp": ("ScheduleVideoFrame", "DisplayVideoFrameSync"),
    "bind_input.cpp": ("StopStreams", "DisableVideoInput"),
}


def _bindings(text: str) -> dict[str, str]:
    """Each ``device.def("name", ...)`` binding's source, up to the next."""
    starts = [
        (m.start(), m.group(1)) for m in re.finditer(r'device\.def\("(\w+)"', text)
    ]
    ends = [s for s, _ in starts[1:]] + [len(text)]
    return {
        name: text[start:end] for (start, name), end in zip(starts, ends, strict=True)
    }


def _calls(source: str) -> list[tuple[str, str, str]]:
    found = []
    for name, body in _bindings((_EXT / source).read_text()).items():
        for call in _BLOCKING[source]:
            for match in re.finditer(rf"\b{call}\(", body):
                found.append((name, call, body[: match.start()]))
    return found


@pytest.mark.parametrize("source", sorted(_BLOCKING))
def test_the_bindings_make_blocking_calls(source):
    """Guards the guard: a refactor that renames the bindings or moves them
    out of this file must not leave the test below checking nothing."""
    assert {call for _, call, _ in _calls(source)} == set(_BLOCKING[source])


@pytest.mark.parametrize(
    ("binding", "call", "before"),
    [call for source in sorted(_BLOCKING) for call in _calls(source)],
    ids=lambda v: v if isinstance(v, str) and len(v) < 40 else "",
)
def test_a_blocking_sdk_call_runs_with_the_gil_released(binding, call, before):
    assert "nb::gil_scoped_release" in before, (
        f"{binding} calls {call} while holding the GIL; release it for the call"
    )

#pragma once

#include <nanobind/nanobind.h>
#include "bind_device.h"
#include "frame_metadata.h"
#include <atomic>
#include <condition_variable>
#include <cstring>
#include <mutex>
#include <optional>
#include <queue>
#include <vector>

namespace nb = nanobind;

// steady_clock_us() is provided by platform.h (included via bind_device.h).

/// Captured frame data, copied from the SDK's callback thread.
struct CaptureFrame {
    std::vector<uint8_t> pixels;
    long width = 0;
    long height = 0;
    long row_bytes = 0;
    _BMDPixelFormat pixel_format = bmdFormatUnspecified;
    int64_t stream_time = 0;
    int64_t stream_duration = 0;
    int64_t hw_ref_timestamp = 0;
    bool has_signal = true;
    FrameMetadata metadata;  // Read on the callback thread; see §spec:hdr-metadata-capture.
};

/// Zero-copy captured frame holding a ref to the SDK's IDeckLinkVideoInputFrame.
///
/// Per SDK §2.5.53.2, ``StartAccess(Read)``/``EndAccess(Read)`` is the
/// access-synchronization primitive — it bounds the interval the
/// consumer is reading the buffer's contents. Independent of the COM
/// refcount on the wrapping IDeckLinkVideoInputFrame.
///
/// The right place to pair them is the lifetime of the
/// ``CaptureFrameRef`` itself: open the read window when the SDK
/// delivers the frame to our InputCallback, close it when the consumer
/// drops their last reference. ``BufferHandle`` makes both calls
/// no-ops, but allocators that need real preparation (mapped GPU
/// memory, macOS XPC-marshaled, dmabuf) depend on us honoring the
/// pairing — so we do it correctly even though it's free in our case.
///
/// Move-only: the access window is a non-copyable resource. After a
/// move, the source no longer owns the window.
struct CaptureFrameRef {
    ComPtr<IDeckLinkVideoInputFrame> frame;
    ComPtr<IDeckLinkVideoBuffer> buf;  // For StartAccess/EndAccess.
    bool access_open = false;          // True if we owe an EndAccess(Read).
    bool has_signal = true;
    int64_t stream_time = 0;
    int64_t stream_duration = 0;
    int64_t hw_ref_timestamp = 0;
    int64_t callback_arrived_us = 0;  // CLOCK_MONOTONIC_RAW, microseconds

    CaptureFrameRef() = default;
    CaptureFrameRef(const CaptureFrameRef&) = delete;
    CaptureFrameRef& operator=(const CaptureFrameRef&) = delete;

    CaptureFrameRef(CaptureFrameRef&& o) noexcept
        : frame(std::move(o.frame)),
          buf(std::move(o.buf)),
          access_open(o.access_open),
          has_signal(o.has_signal),
          stream_time(o.stream_time),
          stream_duration(o.stream_duration),
          hw_ref_timestamp(o.hw_ref_timestamp),
          callback_arrived_us(o.callback_arrived_us) {
        o.access_open = false;
    }

    CaptureFrameRef& operator=(CaptureFrameRef&& o) noexcept {
        if (this != &o) {
            close_access();
            frame = std::move(o.frame);
            buf = std::move(o.buf);
            access_open = o.access_open;
            o.access_open = false;
            has_signal = o.has_signal;
            stream_time = o.stream_time;
            stream_duration = o.stream_duration;
            hw_ref_timestamp = o.hw_ref_timestamp;
            callback_arrived_us = o.callback_arrived_us;
        }
        return *this;
    }

    ~CaptureFrameRef() { close_access(); }

    void close_access() {
        if (access_open && buf) {
            buf->EndAccess(bmdBufferAccessRead);
        }
        access_open = false;
    }

    long width() const { return frame ? frame->GetWidth() : 0; }
    long height() const { return frame ? frame->GetHeight() : 0; }
    long row_bytes() const { return frame ? frame->GetRowBytes() : 0; }
    _BMDPixelFormat pixel_format() const {
        return frame ? static_cast<_BMDPixelFormat>(frame->GetPixelFormat())
                     : bmdFormatUnspecified;
    }
    /// Read from the held SDK frame on each call (§spec:hdr-metadata-capture).
    FrameMetadata metadata() const { return read_frame_metadata(frame.get()); }
};

/// Information about the currently detected input format.
struct InputFormatInfo {
    _BMDDisplayMode mode = bmdModeUnknown;
    _BMDPixelFormat pixel_format = bmdFormatUnspecified;
    _BMDVideoInputFlags flags = bmdVideoInputFlagDefault;
};

/// C++ implementation of IDeckLinkInputCallback.
/// Copies frame data into a bounded thread-safe queue.
class InputCallback : public IDeckLinkInputCallback {
public:
    // Copy-construct input_: shares a ref with the caller's ComPtr.
    // The cycle this creates (input <-> callback) is broken by
    // Device's destructor calling input_->SetCallback(nullptr).
    InputCallback(const ComPtr<IDeckLinkInput>& input, size_t input_queue_depth = 1, bool zero_copy = false)
        : ref_count_(1), input_(input), input_queue_depth_(input_queue_depth),
          format_detection_enabled_(false), zero_copy_(zero_copy) {}

    void set_format_detection(bool enabled) {
        format_detection_enabled_ = enabled;
    }

    void set_timescale(int64_t ts) { timescale_ = ts; }

    /// Keeps the provider the input was enabled with, so a format change
    /// re-enables capture into the same allocators.
    void set_allocator_provider(IDeckLinkVideoBufferAllocatorProvider* provider) {
        if (provider) provider->AddRef();
        allocator_provider_ = ComPtr<IDeckLinkVideoBufferAllocatorProvider>(provider);
    }

    // IUnknown
    HRESULT QueryInterface(REFIID, void**) override { return E_NOINTERFACE; }
    ULONG AddRef() override { return ++ref_count_; }
    ULONG Release() override {
        ULONG c = --ref_count_;
        if (c == 0) delete this;
        return c;
    }

    HRESULT VideoInputFormatChanged(
            BMDVideoInputFormatChangedEvents events,
            IDeckLinkDisplayMode* newMode,
            BMDDetectedVideoInputFormatFlags flags) override {
        if (!format_detection_enabled_) return S_OK;
        // A field-dominance change alone keeps the capture mode valid.
        if (!(events & (bmdVideoInputDisplayModeChanged |
                        bmdVideoInputColorspaceChanged)))
            return S_OK;

        // Determine new pixel format from detected flags.
        _BMDPixelFormat new_pf = bmdFormat8BitYUV;
        if (flags & bmdDetectedVideoInputRGB444) {
            if (flags & bmdDetectedVideoInput12BitDepth)
                new_pf = bmdFormat12BitRGB;
            else if (flags & bmdDetectedVideoInput10BitDepth)
                new_pf = bmdFormat10BitRGB;
            else
                new_pf = bmdFormat8BitARGB;
        } else {
            // YCbCr
            if (flags & bmdDetectedVideoInput10BitDepth)
                new_pf = bmdFormat10BitYUV;
            else
                new_pf = bmdFormat8BitYUV;
        }

        BMDDisplayMode new_mode = newMode->GetDisplayMode();

        // Keep the flags the caller enabled with; only the 3D bit follows
        // the signal.
        uint32_t new_flags = current_format().flags;
        if (flags & bmdDetectedVideoInputDualStream3D)
            new_flags |= bmdVideoInputDualStream3D;
        else
            new_flags &= ~static_cast<uint32_t>(bmdVideoInputDualStream3D);

        // The restart sequence from SDK manual §2.4.6 and its
        // AutomaticModeDetection sample: pause, re-enable in place, drop
        // frames buffered in the old format, start.
        input_->PauseStreams();
        // A plain EnableVideoInput drops the allocator provider, and capture
        // falls back to SDK-owned buffers.
        HRESULT hr = allocator_provider_
            ? input_->EnableVideoInputWithAllocatorProvider(
                  new_mode, new_pf, new_flags, allocator_provider_.get())
            : input_->EnableVideoInput(new_mode, new_pf, new_flags);
        input_->FlushStreams();
        input_->StartStreams();

        // Report the new format only once the input runs in it.
        if (hr == S_OK)
            set_current_format(static_cast<_BMDDisplayMode>(new_mode), new_pf,
                               static_cast<_BMDVideoInputFlags>(new_flags));

        return S_OK;
    }

    HRESULT VideoInputFrameArrived(
            IDeckLinkVideoInputFrame* videoFrame,
            IDeckLinkAudioInputPacket*) override {
        if (!videoFrame) return S_OK;

        int64_t arrived_us = steady_clock_us();
        bool has_signal = !(videoFrame->GetFlags() & bmdFrameHasNoInputSource);
        int64_t st = 0, sd = 0, hw_time = 0, hw_dur = 0;
        videoFrame->GetStreamTime(&st, &sd, timescale_);
        videoFrame->GetHardwareReferenceTimestamp(timescale_, &hw_time, &hw_dur);

        if (zero_copy_) {
            // Zero-copy path: AddRef the SDK frame, open the read access
            // window, and enqueue. The window stays open for the
            // lifetime of the CaptureFrameRef; its destructor closes it.
            CaptureFrameRef cfr;
            videoFrame->AddRef();
            cfr.frame = ComPtr<IDeckLinkVideoInputFrame>(videoFrame);
            videoFrame->QueryInterface(IID_IDeckLinkVideoBuffer,
                                       (void**)cfr.buf.put());
            if (cfr.buf) {
                if (cfr.buf->StartAccess(bmdBufferAccessRead) == S_OK) {
                    cfr.access_open = true;
                }
            }
            cfr.has_signal = has_signal;
            cfr.stream_time = st;
            cfr.stream_duration = sd;
            cfr.hw_ref_timestamp = hw_time;
            cfr.callback_arrived_us = arrived_us;

            {
                std::lock_guard<std::mutex> lock(ref_queue_mutex_);
                if (ref_queue_.size() >= input_queue_depth_)
                    ref_queue_.pop();
                ref_queue_.push(std::move(cfr));
            }
            ref_queue_cv_.notify_one();
        } else {
            // Copy path: memcpy pixel data into CaptureFrame.
            CaptureFrame cf;
            cf.width = videoFrame->GetWidth();
            cf.height = videoFrame->GetHeight();
            cf.row_bytes = videoFrame->GetRowBytes();
            cf.pixel_format = static_cast<_BMDPixelFormat>(videoFrame->GetPixelFormat());
            cf.has_signal = has_signal;
            cf.stream_time = st;
            cf.stream_duration = sd;
            cf.hw_ref_timestamp = hw_time;
            cf.metadata = read_frame_metadata(videoFrame);

            ComPtr<IDeckLinkVideoBuffer> buf;
            videoFrame->QueryInterface(IID_IDeckLinkVideoBuffer, (void**)buf.put());
            if (buf) {
                buf->StartAccess(bmdBufferAccessRead);
                void* bytes = nullptr;
                buf->GetBytes(&bytes);
                if (bytes) {
                    size_t total = static_cast<size_t>(cf.row_bytes) * cf.height;
                    cf.pixels.resize(total);
                    std::memcpy(cf.pixels.data(), bytes, total);
                }
                buf->EndAccess(bmdBufferAccessRead);
            }

            {
                std::lock_guard<std::mutex> lock(queue_mutex_);
                if (queue_.size() >= input_queue_depth_)
                    queue_.pop();
                queue_.push(std::move(cf));
            }
            queue_cv_.notify_one();
        }

        return S_OK;
    }

    std::optional<CaptureFrame> pop(int timeout_ms) {
        std::unique_lock<std::mutex> lock(queue_mutex_);
        if (!queue_cv_.wait_for(lock, std::chrono::milliseconds(timeout_ms),
                                [this] { return !queue_.empty(); })) {
            return std::nullopt;
        }
        CaptureFrame f = std::move(queue_.front());
        queue_.pop();
        return f;
    }

    std::optional<CaptureFrameRef> pop_ref(int timeout_ms) {
        std::unique_lock<std::mutex> lock(ref_queue_mutex_);
        if (!ref_queue_cv_.wait_for(lock, std::chrono::milliseconds(timeout_ms),
                                    [this] { return !ref_queue_.empty(); })) {
            return std::nullopt;
        }
        CaptureFrameRef f = std::move(ref_queue_.front());
        ref_queue_.pop();
        return f;
    }

    InputFormatInfo current_format() const {
        std::lock_guard<std::mutex> lock(format_mutex_);
        return current_format_;
    }

    void set_current_format(_BMDDisplayMode mode, _BMDPixelFormat pf, _BMDVideoInputFlags flags) {
        std::lock_guard<std::mutex> lock(format_mutex_);
        current_format_.mode = mode;
        current_format_.pixel_format = pf;
        current_format_.flags = flags;
    }

private:
    std::atomic<ULONG> ref_count_;
    ComPtr<IDeckLinkInput> input_;  // Owns a ref; cycle broken by ~Device.
    size_t input_queue_depth_;
    bool format_detection_enabled_;
    bool zero_copy_;
    int64_t timescale_ = 10000000;  // Default 10MHz.
    ComPtr<IDeckLinkVideoBufferAllocatorProvider> allocator_provider_;

    std::mutex queue_mutex_;
    std::condition_variable queue_cv_;
    std::queue<CaptureFrame> queue_;

    std::mutex ref_queue_mutex_;
    std::condition_variable ref_queue_cv_;
    std::queue<CaptureFrameRef> ref_queue_;

    mutable std::mutex format_mutex_;
    InputFormatInfo current_format_;
};

void init_decklink_input(nb::module_& m, nb::class_<Device>& device);

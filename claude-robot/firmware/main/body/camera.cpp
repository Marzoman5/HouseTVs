// The camera (GC0308, 640 x 480): our own settings, and running only while a picture is taken. Left on, it would write
// 20 MB/s into a memory that manages 40, all day and from the battery.
#include <errno.h>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <esp_timer.h>
#include <esp_video_device.h>
#include <esp_video_ioctl.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <cstdlib>
#include <mutex>
#include "board.h"
#include "body.h"

namespace body {

static const char* TAG = "camera";
static constexpr int kW = 640, kH = 480, kBuffers = 2;

// The sensor's registers: colour, noise and brightness curve as Espressif sets them for 320 x 240, where the colours are
// right (their 640 x 480 set comes out purple), but every pixel, and exposure in steps of 1/120 s: lamps here run on 60 Hz.
struct Reg {
    uint8_t at, value;
};
static const Reg kRegs[] = {
#include "camera_regs.inc"
};

static int s_fd = -1;
static uint8_t* s_buffer[kBuffers];
static std::mutex s_mutex;

static bool queue(int i)
{
    v4l2_buffer b = {};
    b.type        = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    b.memory      = V4L2_MEMORY_MMAP;
    b.index       = i;
    return ioctl(s_fd, VIDIOC_QBUF, &b) == 0;
}

static const char* open_camera()
{
    if (s_fd >= 0) return nullptr;
    const int fd = open(ESP_VIDEO_DVP_DEVICE_NAME, O_RDWR);
    if (fd < 0) return "no camera";
    static esp_cam_sensor_format_t format;  // the driver keeps a pointer to it
    v4l2_requestbuffers r = {};
    r.count               = kBuffers;
    r.type                = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    r.memory              = V4L2_MEMORY_MMAP;
    bool ok               = ioctl(fd, VIDIOC_G_SENSOR_FMT, &format) == 0 && format.width == kW && format.height == kH;
    format.regs           = kRegs;
    format.regs_size      = sizeof(kRegs) / sizeof(Reg);
    ok = ok && ioctl(fd, VIDIOC_S_SENSOR_FMT, &format) == 0 && ioctl(fd, VIDIOC_REQBUFS, &r) == 0;
    for (int i = 0; ok && i < kBuffers; i++) {
        v4l2_buffer b = {};
        b.type        = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        b.memory      = V4L2_MEMORY_MMAP;
        b.index       = i;
        ok            = ioctl(fd, VIDIOC_QUERYBUF, &b) == 0;
        void* p       = ok ? mmap(nullptr, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset) : nullptr;
        ok            = ok && p && p != MAP_FAILED;
        s_buffer[i]   = (uint8_t*)p;
    }
    if (!ok) {
        ESP_LOGE(TAG, "could not be set up, errno %d", errno);
        close(fd);
        return "the camera could not be set up";
    }
    s_fd = fd;
    return nullptr;
}

// How bright a picture is, 0 to 255, from one pixel in 1000.
static int brightness(const uint8_t* yuyv)
{
    uint32_t sum = 0, n = 0;
    for (int i = 0; i < kW * kH * 2; i += 1998, n++) sum += yuyv[i];
    return sum / n;
}

// Starts the camera, waits until the brightness holds still and keeps that picture. The caller owns the JPEG.
static const char* take(int quality, uint8_t** jpeg, size_t* size)
{
    if (const char* problem = open_camera()) return problem;
    int type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    for (int i = 0; i < kBuffers; i++)
        if (!queue(i)) return "the camera did not answer";
    if (ioctl(s_fd, VIDIOC_STREAMON, &type) != 0) return "the camera did not start";
    const int64_t began = esp_timer_get_time();
    v4l2_buffer b       = {};
    b.type              = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    b.memory            = V4L2_MEMORY_MMAP;
    int before = -100, now = 0, frames = 0;
    bool got = false;
    while (ioctl(s_fd, VIDIOC_DQBUF, &b) == 0) {
        now = brightness(s_buffer[b.index]);
        if (++frames > 2 && (std::abs(now - before) <= 2 || frames >= 12)) {
            got = true;
            break;
        }
        before = now;
        if (!queue(b.index)) break;
    }
    ioctl(s_fd, VIDIOC_STREAMOFF, &type);
    if (!got) return "the camera did not answer";
    const int64_t taken = esp_timer_get_time();
    if (!make_jpeg(s_buffer[b.index], kW, kH, Pixels::Yuyv, quality, jpeg, size)) return "could not make the picture";
    ESP_LOGI(TAG, "%d frames in %d ms, brightness %d, JPEG in %d ms", frames, int((taken - began) / 1000), now,
             int((esp_timer_get_time() - taken) / 1000));
    return nullptr;
}

const char* cmd_camera_photo(const Args& args, cJSON* out, Link& from)
{
    uint8_t* jpeg = nullptr;
    size_t size   = 0;
    {
        std::lock_guard lock(s_mutex);
        if (const char* problem = take(args.num("quality"), &jpeg, &size)) return problem;
    }
    const int id    = next_blob_id();
    const bool sent = send_blob(id, jpeg, size, from);
    free(jpeg);
    cJSON_AddNumberToObject(out, "id", id);
    cJSON_AddNumberToObject(out, "size", size);
    cJSON_AddNumberToObject(out, "w", kW);
    cJSON_AddNumberToObject(out, "h", kH);
    return sent ? nullptr : "sending stopped part way";
}

}  // namespace body

// Shared by the files in this folder.
#pragma once
#include <cJSON.h>
#include <atomic>
#include <cstdint>
#include <memory>
#include <string>
#include <string_view>
#include "command.h"
#include "frame.h"

namespace body {

[[noreturn]] void run();  // called once by app_main

// Messages in and out.
void queue_request(std::string&& json, std::shared_ptr<Link> from);
void emit(const char* event, cJSON* data);  // to whoever said hello last; frees data
bool send_blob(int id, const uint8_t* data, size_t size, Link& to);
int next_blob_id();

// Links.
void usb_start();
void wifi_start();
void wifi_serve();  // accept commands over Wi-Fi until the next restart
std::string wifi_token();
bool wifi_state(std::string& ip, int& rssi);  // false while not connected

// Parts. Each start() is called once, before any command runs.
void face_start();
void face_update();  // the face and screen calls run with the screen locked
void face_connected(bool yes);
void emit_tap(const char* event);  // the point being touched now
void screen_hide();
void sound_start();
void sound_stop_all();
extern std::atomic<int> g_mouth;  // 0-100 from the sound being played, or -1
void sensors_start();
void sensors_update();
bool turn_rate(float& dps);  // how fast the head turns, to the robot's right, whatever way it tilts
void neck_start();
void neck_relax();
void ir_start();
void ir_stop();
void nfc_stop();

}  // namespace body

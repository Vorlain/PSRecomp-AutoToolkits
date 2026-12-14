#pragma once
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <xinput.h>
#pragma comment(lib, "xinput.lib")
#endif

enum class RecompPadBackend : uint8_t {
    None = 0,
    XInput = 1,
    DualShock4_HID = 2,
    DualSense_HID = 3,
};

enum class DualSenseTriggerMode : uint8_t {
    Off = 0x00,
    Feedback = 0x01,      // Continuous resistance starting at position (0..9) with strength (0..8)
    Weapon = 0x02,        // Two-stage trigger break / recoil snap (start 2..7, end 3..8, force 0..8)
    Vibration = 0x06,     // Pulsing trigger rumble (freq Hz, amplitude 0..8, start pos 0..9)
};

struct RecompTriggerProfile {
    DualSenseTriggerMode mode = DualSenseTriggerMode::Off;
    uint8_t start_pos = 0;
    uint8_t end_pos = 0;
    uint8_t force = 0;
    uint8_t frequency = 0;
};

struct RecompPadState {
    RecompPadBackend backend = RecompPadBackend::None;
    bool connected = false;

    // Standardized PlayStation button bitmask
    // 0:Cross, 1:Circle, 2:Square, 3:Triangle, 4:L1, 5:R1, 6:L2, 7:R2,
    // 8:Share/Select, 9:Options/Start, 10:L3, 11:R3, 12:Up, 13:Down, 14:Left, 15:Right, 16:PS, 17:TouchpadClick
    uint32_t buttons = 0;

    // Normalized sticks (-1.0f .. +1.0f) & analog triggers (0.0f .. 1.0f)
    float lx = 0.0f, ly = 0.0f;
    float rx = 0.0f, ry = 0.0f;
    float l2 = 0.0f, r2 = 0.0f;

    // DualSense / DS4 Touchpad (1920x1080) & 6-Axis IMU
    bool touch_active[2]{false, false};
    uint16_t touch_x[2]{0, 0};
    uint16_t touch_y[2]{0, 0};
    float gyro[3]{0.0f, 0.0f, 0.0f};
    float accel[3]{0.0f, 0.0f, 0.0f};

    // Outputs: Haptics / Rumble, Lightbar RGB, Player LEDs, & PS5 Adaptive Triggers
    uint8_t rumble_left = 0;   // Heavy / Low-freq motor (0..255)
    uint8_t rumble_right = 0;  // Light / High-freq motor (0..255)
    uint8_t led_r = 0x00, led_g = 0x43, led_b = 0x9C; // Default PlayStation Blue
    uint8_t player_leds = 0x04; // Center LED on DualSense
    RecompTriggerProfile l2_trigger{};
    RecompTriggerProfile r2_trigger{};
};

class RecompInputManager {
    std::array<RecompPadState, 4> pads_{};

    static float norm_stick(int16_t v, int16_t deadzone) {
        if (v > -deadzone && v < deadzone) return 0.0f;
        float f = static_cast<float>(v) / 32767.0f;
        return f < -1.0f ? -1.0f : (f > 1.0f ? 1.0f : f);
    }

    static void encode_dualsense_trigger(uint8_t dst[11], const RecompTriggerProfile& p) {
        std::memset(dst, 0, 11);
        dst[0] = static_cast<uint8_t>(p.mode);
        if (p.mode == DualSenseTriggerMode::Feedback) {
            uint16_t mask = 0;
            for (uint8_t i = p.start_pos; i < 10; ++i) mask |= (1u << i);
            dst[1] = static_cast<uint8_t>(mask & 0xFF);
            dst[2] = static_cast<uint8_t>((mask >> 8) & 0x03);
            dst[3] = p.force & 0x07;
        } else if (p.mode == DualSenseTriggerMode::Weapon) {
            uint16_t start_end = (1u << (p.start_pos & 0x0F)) | (1u << (p.end_pos & 0x0F));
            dst[1] = static_cast<uint8_t>(start_end & 0xFF);
            dst[2] = static_cast<uint8_t>((start_end >> 8) & 0x03);
            dst[3] = p.force & 0x07;
        } else if (p.mode == DualSenseTriggerMode::Vibration) {
            uint16_t mask = 0;
            for (uint8_t i = p.start_pos; i < 10; ++i) mask |= (1u << i);
            dst[1] = static_cast<uint8_t>(mask & 0xFF);
            dst[2] = static_cast<uint8_t>((mask >> 8) & 0x03);
            dst[3] = p.force & 0x07;
            dst[9] = p.frequency;
        }
    }

public:
    // Builds a standard 48-byte DualSense USB HID Output Report (Report ID 0x02)
    static void build_dualsense_hid_output(const RecompPadState& pad, uint8_t out_report[48]) {
        std::memset(out_report, 0, 48);
        out_report[0] = 0x02; // USB Output Report ID
        out_report[1] = 0xFF; // Enable Rumble + Right/Left Trigger Effects
        out_report[2] = 0xF7; // Enable Mic LED, Player LEDs, Lightbar RGB
        out_report[3] = pad.rumble_right;
        out_report[4] = pad.rumble_left;
        encode_dualsense_trigger(&out_report[11], pad.r2_trigger);
        encode_dualsense_trigger(&out_report[22], pad.l2_trigger);
        out_report[44] = pad.player_leds;
        out_report[45] = pad.led_r;
        out_report[46] = pad.led_g;
        out_report[47] = pad.led_b;
    }

    // Builds a standard 32-byte DualShock 4 USB HID Output Report (Report ID 0x05)
    static void build_ds4_hid_output(const RecompPadState& pad, uint8_t out_report[32]) {
        std::memset(out_report, 0, 32);
        out_report[0] = 0x05;
        out_report[1] = 0xFF;
        out_report[4] = pad.rumble_right;
        out_report[5] = pad.rumble_left;
        out_report[6] = pad.led_r;
        out_report[7] = pad.led_g;
        out_report[8] = pad.led_b;
    }

    void poll_all() {
#ifdef _WIN32
        for (DWORD i = 0; i < 4; ++i) {
            XINPUT_STATE xs{};
            if (XInputGetState(i, &xs) == ERROR_SUCCESS) {
                auto& p = pads_[i];
                p.backend = RecompPadBackend::XInput;
                p.connected = true;
                uint32_t b = 0;
                WORD w = xs.Gamepad.wButtons;
                if (w & XINPUT_GAMEPAD_A) b |= (1u << 0);
                if (w & XINPUT_GAMEPAD_B) b |= (1u << 1);
                if (w & XINPUT_GAMEPAD_X) b |= (1u << 2);
                if (w & XINPUT_GAMEPAD_Y) b |= (1u << 3);
                if (w & XINPUT_GAMEPAD_LEFT_SHOULDER) b |= (1u << 4);
                if (w & XINPUT_GAMEPAD_RIGHT_SHOULDER) b |= (1u << 5);
                if (xs.Gamepad.bLeftTrigger > 30) b |= (1u << 6);
                if (xs.Gamepad.bRightTrigger > 30) b |= (1u << 7);
                if (w & XINPUT_GAMEPAD_BACK) b |= (1u << 8);
                if (w & XINPUT_GAMEPAD_START) b |= (1u << 9);
                if (w & XINPUT_GAMEPAD_LEFT_THUMB) b |= (1u << 10);
                if (w & XINPUT_GAMEPAD_RIGHT_THUMB) b |= (1u << 11);
                if (w & XINPUT_GAMEPAD_DPAD_UP) b |= (1u << 12);
                if (w & XINPUT_GAMEPAD_DPAD_DOWN) b |= (1u << 13);
                if (w & XINPUT_GAMEPAD_DPAD_LEFT) b |= (1u << 14);
                if (w & XINPUT_GAMEPAD_DPAD_RIGHT) b |= (1u << 15);
                p.buttons = b;
                p.lx = norm_stick(xs.Gamepad.sThumbLX, XINPUT_GAMEPAD_LEFT_THUMB_DEADZONE);
                p.ly = norm_stick(xs.Gamepad.sThumbLY, XINPUT_GAMEPAD_LEFT_THUMB_DEADZONE);
                p.rx = norm_stick(xs.Gamepad.sThumbRX, XINPUT_GAMEPAD_RIGHT_THUMB_DEADZONE);
                p.ry = norm_stick(xs.Gamepad.sThumbRY, XINPUT_GAMEPAD_RIGHT_THUMB_DEADZONE);
                p.l2 = static_cast<float>(xs.Gamepad.bLeftTrigger) / 255.0f;
                p.r2 = static_cast<float>(xs.Gamepad.bRightTrigger) / 255.0f;

                XINPUT_VIBRATION vib{};
                vib.wLeftMotorSpeed = static_cast<WORD>(p.rumble_left) * 257;
                vib.wRightMotorSpeed = static_cast<WORD>(p.rumble_right) * 257;
                XInputSetState(i, &vib);
            } else {
                pads_[i].connected = false;
            }
        }
#endif
    }

    RecompPadState& pad(size_t index = 0) { return pads_[index & 3]; }
    const RecompPadState& pad(size_t index = 0) const { return pads_[index & 3]; }
};

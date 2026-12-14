#pragma once
#include "recomp_input.hpp"
#include <vector>

#ifdef _WIN32
#include <setupapi.h>
#pragma comment(lib, "setupapi.lib")

// Minimal Windows HID structures so no external WDK headers are required
struct RecompHiddAttributes {
    ULONG Size;
    USHORT VendorID;
    USHORT ProductID;
    USHORT VersionNumber;
};

using HidD_GetHidGuid_t = void(__stdcall*)(GUID*);
using HidD_GetAttributes_t = BOOLEAN(__stdcall*)(HANDLE, RecompHiddAttributes*);

class SonyHidDriver {
    HANDLE dev_handle_ = INVALID_HANDLE_VALUE;
    bool is_dualsense_ = false;

public:
    ~SonyHidDriver() { close(); }

    void close() {
        if (dev_handle_ != INVALID_HANDLE_VALUE) {
            CloseHandle(dev_handle_);
            dev_handle_ = INVALID_HANDLE_VALUE;
        }
    }

    bool open_first_sony_pad() {
        if (dev_handle_ != INVALID_HANDLE_VALUE) return true;
        HMODULE hid_mod = LoadLibraryA("hid.dll");
        if (!hid_mod) return false;

        auto get_guid = reinterpret_cast<HidD_GetHidGuid_t>(GetProcAddress(hid_mod, "HidD_GetHidGuid"));
        auto get_attr = reinterpret_cast<HidD_GetAttributes_t>(GetProcAddress(hid_mod, "HidD_GetAttributes"));
        if (!get_guid || !get_attr) return false;

        GUID hid_guid{};
        get_guid(&hid_guid);
        HDEVINFO info = SetupDiGetClassDevsA(&hid_guid, nullptr, nullptr, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE);
        if (info == INVALID_HANDLE_VALUE) return false;

        SP_DEVICE_INTERFACE_DATA if_data{};
        if_data.cbSize = sizeof(SP_DEVICE_INTERFACE_DATA);

        for (DWORD idx = 0; SetupDiEnumDeviceInterfaces(info, nullptr, &hid_guid, idx, &if_data); ++idx) {
            DWORD req_len = 0;
            SetupDiGetDeviceInterfaceDetailA(info, &if_data, nullptr, 0, &req_len, nullptr);
            if (req_len == 0) continue;

            std::vector<uint8_t> buf(req_len, 0);
            auto* detail = reinterpret_cast<SP_DEVICE_INTERFACE_DETAIL_DATA_A*>(buf.data());
            detail->cbSize = sizeof(SP_DEVICE_INTERFACE_DETAIL_DATA_A);
            if (!SetupDiGetDeviceInterfaceDetailA(info, &if_data, detail, req_len, nullptr, nullptr)) continue;

            HANDLE h = CreateFileA(detail->DevicePath, GENERIC_READ | GENERIC_WRITE,
                                   FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, nullptr);
            if (h == INVALID_HANDLE_VALUE) continue;

            RecompHiddAttributes attr{};
            attr.Size = sizeof(RecompHiddAttributes);
            if (get_attr(h, &attr) && attr.VendorID == 0x054C) {
                if (attr.ProductID == 0x0CE6 || attr.ProductID == 0x0DF2) {
                    dev_handle_ = h;
                    is_dualsense_ = true;
                    SetupDiDestroyDeviceInfoList(info);
                    return true;
                }
                if (attr.ProductID == 0x05C4 || attr.ProductID == 0x09CC) {
                    dev_handle_ = h;
                    is_dualsense_ = false;
                    SetupDiDestroyDeviceInfoList(info);
                    return true;
                }
            }
            CloseHandle(h);
        }
        SetupDiDestroyDeviceInfoList(info);
        return false;
    }

    void sync_pad(RecompPadState& pad) {
        if (!open_first_sony_pad()) return;
        pad.backend = is_dualsense_ ? RecompPadBackend::DualSense_HID : RecompPadBackend::DualShock4_HID;
        pad.connected = true;

        OVERLAPPED ov{};
        DWORD written = 0;
        if (is_dualsense_) {
            uint8_t out[48];
            RecompInputManager::build_dualsense_hid_output(pad, out);
            WriteFile(dev_handle_, out, sizeof(out), &written, &ov);
        } else {
            uint8_t out[32];
            RecompInputManager::build_ds4_hid_output(pad, out);
            WriteFile(dev_handle_, out, sizeof(out), &written, &ov);
        }
    }
};
#endif

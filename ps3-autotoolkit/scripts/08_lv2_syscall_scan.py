#!/usr/bin/env python3
import argparse
import json
import struct
from pathlib import Path

LV2_SYSCALL_NAMES = {
    1: "sys_process_getpid",
    3: "sys_process_exit",
    # Numbers as in the runtime's runtime/syscalls/lv2_syscall_table.h. 41 is the
    # thread exit and 42 is unassigned (ENOSYS); a thread is created with 52 and
    # started with 53.
    41: "_sys_ppu_thread_exit",
    43: "sys_ppu_thread_yield",
    44: "sys_ppu_thread_join",
    48: "sys_ppu_thread_get_priority",
    52: "_sys_ppu_thread_create",
    53: "sys_ppu_thread_start",
    90: "sys_semaphore_create",
    92: "sys_semaphore_wait",
    94: "sys_semaphore_post",
    100: "sys_mutex_create",
    101: "sys_mutex_destroy",
    102: "sys_mutex_lock",
    104: "sys_mutex_unlock",
    105: "sys_cond_create",
    107: "sys_cond_wait",
    108: "sys_cond_signal",
    114: "sys_semaphore_get_value",
    116: "sys_lwcond_signal_all",
    128: "sys_event_queue_create",
    130: "sys_event_queue_receive",
    141: "sys_timer_usleep",
    142: "sys_timer_sleep",
    145: "sys_time_get_current_time",
    147: "sys_time_get_timebase_frequency",
    156: "sys_spu_image_open",
    160: "sys_raw_spu_create",
    169: "sys_spu_initialize",
    170: "sys_spu_thread_group_create",
    173: "sys_spu_thread_group_start",
    324: "sys_memory_container_create",
    330: "sys_mmapper_allocate_address",
    348: "sys_memory_allocate",
    349: "sys_memory_free",
    352: "sys_memory_get_user_memory_size",
    666: "sys_rsx_device_open",
    668: "sys_rsx_memory_allocate",
    670: "sys_rsx_context_allocate",
    672: "sys_rsx_iomap",
    674: "sys_rsx_context_attribute",
    675: "sys_rsx_device_map",
    801: "sys_fs_open",
    802: "sys_fs_read",
    803: "sys_fs_write",
    804: "sys_fs_close",
    808: "sys_fs_stat",
    811: "sys_fs_mkdir",
}

def scan_lv2_syscalls(elf_path: Path) -> list[dict]:
    data = elf_path.read_bytes()
    if len(data) < 0x40 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 2:
        return []

    e_phoff = struct.unpack(">Q", data[0x20:0x28])[0]
    e_phentsize, e_phnum = struct.unpack(">HH", data[0x36:0x3A])

    found = {}
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + 56 > len(data):
            break
        p_type, p_flags, p_offset, p_vaddr, _, p_filesz, _, _ = struct.unpack(">IIQQQQQQ", data[off:off + 56])
        if p_type != 1 or not (p_flags & 1):  # PT_LOAD + PF_X
            continue

        code = data[p_offset:p_offset + p_filesz]
        for pos in range(4, len(code) - 3, 4):
            insn = struct.unpack(">I", code[pos:pos + 4])[0]
            if insn == 0x44000002:  # PowerPC 'sc'
                # Look back up to 4 instructions for 'li r11, imm' (0x3960xxxx)
                sys_num = None
                for back in range(1, 5):
                    if pos - back * 4 < 0:
                        break
                    prev = struct.unpack(">I", code[pos - back * 4:pos - (back - 1) * 4])[0]
                    if (prev & 0xFFFF0000) == 0x39600000:
                        sys_num = prev & 0xFFFF
                        break
                if sys_num is not None:
                    entry = found.setdefault(sys_num, {
                        "id": sys_num,
                        "name": LV2_SYSCALL_NAMES.get(sys_num, f"sys_unk_{sys_num}"),
                        "call_sites": []
                    })
                    entry["call_sites"].append(hex(p_vaddr + pos))

    return [found[k] for k in sorted(found.keys())]

def generate_lv2_stubs(syscalls: list[dict], out_cpp: Path):
    lines = [
        "// Auto-generated PS3 LV2 Kernel Syscall HLE Stubs",
        "#include <cstdint>",
        "#include <cstdio>",
        "",
        "extern \"C\" int64_t ps3_lv2_syscall_dispatch(uint32_t syscall_id) {",
        "    switch (syscall_id) {"
    ]
    for sc in syscalls:
        lines.append(f"        case {sc['id']}u: // {sc['name']} ({len(sc['call_sites'])} sites)")
        lines.append(f"            return 0;")
    lines.extend([
        "        default:",
        "            std::printf(\"[LV2-STUB] Unhandled syscall %u\\n\", syscall_id);",
        "            return 0;",
        "    }",
        "}"
    ])
    out_cpp.parent.mkdir(parents=True, exist_ok=True)
    out_cpp.write_text("\n".join(lines), encoding="utf-8")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    all_sc = []
    for elf in (proj / "work" / "elf").glob("*.elf"):
        all_sc.extend(scan_lv2_syscalls(elf))

    (proj / "work" / "lv2_syscalls.json").write_text(json.dumps(all_sc, indent=2), encoding="utf-8")
    generate_lv2_stubs(all_sc, proj / "src" / "lv2_syscall_stubs.cpp")
    print(f"[OK] Discovered {len(all_sc)} unique LV2 kernel syscalls -> src/lv2_syscall_stubs.cpp")

if __name__ == "__main__":
    main()
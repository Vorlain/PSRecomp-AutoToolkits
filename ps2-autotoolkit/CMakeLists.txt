cmake_minimum_required(VERSION 3.16)
project(ps2_recomp_project C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Build generic C++ PS2 hardware core (MemoryBus, DMAC, INTC, OpenGL GS, CDVD, Pad)
add_subdirectory(ps2_cpp)

# If translated ELF C sources exist under port/gen, build the native executable
file(GLOB GEN_SRCS "${CMAKE_CURRENT_SOURCE_DIR}/port/gen/*.c")
if(GEN_SRCS)
    add_executable(ps2_recomp
        ps2_baseline/ps2_generic_main.c
        ps2_baseline/ps2_ee.c
        ps2_baseline/ps2_bios.c
        ${GEN_SRCS}
    )
    target_include_directories(ps2_recomp PRIVATE
        ps2_baseline
        ps2_cpp/include
        port/gen
    )
    target_link_libraries(ps2_recomp PRIVATE ps2_core opengl32 ws2_32 winmm xinput)
    if(MSVC)
        target_compile_options(ps2_recomp PRIVATE /Od /W1 /MP)
    endif()
endif()

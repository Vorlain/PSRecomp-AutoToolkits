cmake_minimum_required(VERSION 3.20)
project(ps2_cpp_core CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(ps2_core STATIC
    src/ps2_memory_bus.cpp
    src/ps2_dmac_vif.cpp
    src/ps2_gs.cpp
    src/ps2_ee_kernel.cpp
    src/ps2_iop_devices.cpp
    src/ps2_network.cpp
    src/ps2_bridge.cpp
)

target_include_directories(ps2_core PUBLIC include)
target_link_libraries(ps2_core PUBLIC opengl32 ws2_32 winmm xinput)

add_executable(ps2_hw_test tests/ps2_hw_test.cpp)
target_link_libraries(ps2_hw_test PRIVATE ps2_core)

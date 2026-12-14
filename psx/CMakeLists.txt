cmake_minimum_required(VERSION 3.16)
project(PSX_Recomp C CXX)
set(CMAKE_CXX_STANDARD 17)

add_library(psx_core STATIC
    psx_baseline/psx_cpu.c
    psx_baseline/psx_gte.c
    psx_baseline/psx_cdrom.c
    psx_baseline/psx_gpu_host.c
    psx_baseline/psx_gpu_cdrom.c
)
target_include_directories(psx_core PUBLIC psx_baseline src)
if(WIN32)
    target_link_libraries(psx_core PUBLIC user32 gdi32)
endif()

file(GLOB RECOMP_SRCS "src/*.cpp")
add_executable(${PROJECT_NAME}
    psx_baseline/psx_generic_main.c
    ${RECOMP_SRCS}
)
target_link_libraries(${PROJECT_NAME} PRIVATE psx_core)

cmake_minimum_required(VERSION 3.13)

include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)

project(galaksija2 C CXX ASM)
set(CMAKE_C_STANDARD 11)

pico_sdk_init()

add_executable(galaksija2
    src/main.c
    src/emu.c
    src/ay.c
    src/led.c
    src/usb_descriptors.c
    src/msc_disk.c
    src/z80.c
)

pico_generate_pio_header(galaksija2 ${CMAKE_CURRENT_LIST_DIR}/pio/ws2812.pio)

target_include_directories(galaksija2 PRIVATE src)
target_compile_definitions(galaksija2 PRIVATE Z80_NO_STDIO)

target_link_libraries(galaksija2
    pico_stdlib
    pico_multicore
    pico_flash
    hardware_clocks
    hardware_flash
    hardware_pio
    pico_unique_id
    tinyusb_device
)

pico_add_extra_outputs(galaksija2)

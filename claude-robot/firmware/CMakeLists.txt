cmake_minimum_required(VERSION 3.22)
# Windows can't take the long command lines otherwise.
if(CMAKE_GENERATOR MATCHES "^Ninja")
    set(CMAKE_NINJA_FORCE_RESPONSE_FILE TRUE CACHE INTERNAL "")
endif()
set(PROJECT_VER "0.2.0")
add_compile_options(-Wno-missing-field-initializers)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(stackchan-body)

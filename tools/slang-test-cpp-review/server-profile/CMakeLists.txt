cmake_minimum_required(VERSION 3.24)
project(slang_native_server_profile LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_MSVC_RUNTIME_LIBRARY MultiThreaded)
get_filename_component(ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../../.." ABSOLUTE)
add_subdirectory("${ROOT}/tools/slang-test-cpp" coordinator-config EXCLUDE_FROM_ALL)
add_executable(test-server-profile
    "${ROOT}/cmake/slang-app.manifest"
    "${OVERLAY}/tools/test-server/test-server-main.cpp"
    "${OVERLAY}/source/compiler-core/slang-json-rpc-connection.cpp"
    "${ROOT}/tools/test-server/test-server-diagnostics.cpp"
)
if(WAKE_VARIANT)
    target_sources(test-server-profile PRIVATE "${OVERLAY}/source/core/slang-http.cpp")
endif()
if(TRACE_INPUT_WAITS)
    target_compile_definitions(test-server-profile PRIVATE SLANG_TRACE_INPUT_WAITS)
endif()
target_include_directories(test-server-profile PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}" "${ROOT}/tools/test-server" "${ROOT}/source/compiler-core" "${ROOT}/source/core"
    $<TARGET_PROPERTY:slang-test-cpp,INCLUDE_DIRECTORIES>)
target_compile_definitions(test-server-profile PRIVATE SLANG_ENABLE_MIMALLOC=1 NOMINMAX WIN32_LEAN_AND_MEAN
    _CRT_SECURE_NO_WARNINGS)
target_compile_options(test-server-profile PRIVATE /bigobj /Zc:__cplusplus /utf-8)
target_link_directories(test-server-profile PRIVATE "${DIST}/../lib")
target_link_libraries(test-server-profile PRIVATE $<TARGET_PROPERTY:slang-test-cpp,LINK_LIBRARIES>)

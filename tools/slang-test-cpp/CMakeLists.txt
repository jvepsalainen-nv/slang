cmake_minimum_required(VERSION 3.24)
project(slang_test_cpp_trial LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 20)
get_filename_component(SOURCE "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
set(EXTERNAL "${SOURCE}/external" CACHE PATH "Initialized external tree from the fixture revision")
if(NOT DIST)
    message(FATAL_ERROR "DIST must name the bin directory of the pinned Release distribution")
endif()
set(CMAKE_MSVC_RUNTIME_LIBRARY MultiThreaded)
# The pinned core.lib calls mi_malloc/mi_free. Use Slang's own mimalloc submodule.
set(MI_OVERRIDE OFF)
set(MI_BUILD_SHARED OFF)
set(MI_BUILD_STATIC ON)
set(MI_BUILD_OBJECT OFF)
set(MI_BUILD_TESTS OFF)
set(MI_INSTALL_TOPLEVEL OFF)
add_subdirectory("${EXTERNAL}/mimalloc" mimalloc EXCLUDE_FROM_ALL)
if(SLANG_RHI_AGILITY_SDK_VERSION)
    set(SLANG_RHI_ENABLE_AGILITY_SDK ON)
endif()
configure_file("${EXTERNAL}/slang-rhi/include/slang-rhi-config.h.in" "${CMAKE_BINARY_DIR}/slang-rhi-config.h")
file(GLOB test_sources "${SOURCE}/tools/slang-test/*.cpp")

set(spv "${SOURCE}/tools/spvdb/lib")
add_executable(slang-test-cpp coordinator.cpp control.cpp artifacts.cpp trace.cpp worker.cpp worker-process-win.cpp ${test_sources}
    "${spv}/parser/parser.cpp" "${spv}/module/module.cpp" "${spv}/interpreter/interpreter.cpp"
    "${spv}/interpreter/glsl_std_450.cpp" "${spv}/interpreter/image_sampler.cpp" "${spv}/api/spvdb.cpp")
target_sources(slang-test-cpp PRIVATE "${SOURCE}/cmake/slang-app.manifest")
target_include_directories(slang-test-cpp PRIVATE "${CMAKE_BINARY_DIR}" "${SOURCE}" "${SOURCE}/include" "${SOURCE}/source"
    "${SOURCE}/tools" "${SOURCE}/tools/slang-test" "${SOURCE}/prelude" "${spv}" "${DIST}/../include"
    "${EXTERNAL}/unordered_dense/include" "${EXTERNAL}/spirv-headers/include"
    "${EXTERNAL}/nlohmann-json/include" "${EXTERNAL}/stb" "${EXTERNAL}/slang-rhi/include")
target_compile_definitions(slang-test-cpp PRIVATE SLANG_CPP_TRIAL=1 SLANG_ENABLE_MIMALLOC=1 SLANG_ENABLE_SPVDB=1 SPVDB_SKIP_STB_IMAGE_IMPL=1 NOMINMAX WIN32_LEAN_AND_MEAN
    _CRT_SECURE_NO_WARNINGS)
target_compile_options(slang-test-cpp PRIVATE /bigobj /Zc:__cplusplus /utf-8)
target_link_directories(slang-test-cpp PRIVATE "${DIST}/../lib")
target_link_libraries(slang-test-cpp PRIVATE compiler-core core slang mimalloc-static
    advapi32 user32 psapi dbghelp ws2_32 ole32 oleaut32 shlwapi shell32 bcrypt version)

add_executable(test-server
    "${SOURCE}/tools/test-server/test-server-main.cpp"
    "${SOURCE}/tools/test-server/test-server-diagnostics.cpp"
    "${SOURCE}/cmake/slang-app.manifest")
target_include_directories(test-server PRIVATE $<TARGET_PROPERTY:slang-test-cpp,INCLUDE_DIRECTORIES>)
target_compile_definitions(test-server PRIVATE SLANG_ENABLE_MIMALLOC=1 NOMINMAX WIN32_LEAN_AND_MEAN
    _CRT_SECURE_NO_WARNINGS)
target_compile_options(test-server PRIVATE /bigobj /Zc:__cplusplus /utf-8)
target_link_directories(test-server PRIVATE "${DIST}/../lib")
target_link_libraries(test-server PRIVATE $<TARGET_PROPERTY:slang-test-cpp,LINK_LIBRARIES>)
add_dependencies(slang-test-cpp test-server)

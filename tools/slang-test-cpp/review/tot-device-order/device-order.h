#pragma once

#if !defined(_WIN32)
namespace DeviceOrder
{
inline bool begin() { return true; }
inline void markWorker(int, const char* const*) {}
inline const char* file = nullptr;
inline const char* test = nullptr;
struct FileScope { FileScope(const char*, const char*, bool, bool, int) {} };
inline void enterRenderer(int&, const char* const*, bool) {}
template<typename Key> void observe(const Key&) {}
template<typename Files> bool apply(Files&, bool) { return true; }
}
#else
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cctype>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <map>
#include <numeric>
#include <set>
#include <string>
#include <vector>
#include <process.h>
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

namespace DeviceOrder
{
inline std::wstring env(const wchar_t* name)
{
    const DWORD size = GetEnvironmentVariableW(name, nullptr, 0);
    if (!size) return {};
    std::wstring value(size, L'\0');
    const DWORD copied = GetEnvironmentVariableW(name, value.data(), size);
    if (!copied || copied >= size) return {};
    value.resize(copied);
    return value;
}

inline std::string hex(const std::string& value)
{
    const char* digits = "0123456789abcdef";
    std::string out;
    for (unsigned char ch : value)
    {
        out.push_back(digits[ch >> 4]);
        out.push_back(digits[ch & 15]);
    }
    return out;
}

inline std::string fileID(const char* path)
{
    auto utf8 = std::filesystem::u8path(path).lexically_normal().generic_u8string();
    return std::string(utf8.begin(), utf8.end());
}

inline bool primary = false, training = false;
inline std::filesystem::path directory;
inline std::set<std::string> discovered;
inline bool begin()
{
    directory = env(L"SLANG_TOT_DEVICE_RUN_DIR");
    if (directory.empty() || !env(L"SLANG_TOT_DEVICE_OWNER_PID").empty()) return true;
    training = env(L"SLANG_TOT_DEVICE_TRAIN") == L"1";
    std::error_code error;
    if (!std::filesystem::is_directory(directory, error) || !directory.is_absolute()) return false;
    for (auto name : {L"cache", L"keys", L"starts"})
    {
        std::filesystem::create_directories(directory / name, error);
        if (error) return false;
    }
    primary = SetEnvironmentVariableW(L"SLANG_TOT_DEVICE_OWNER_PID", std::to_wstring(_getpid()).c_str()) != 0;
    return primary;
}

inline void markWorker(int argc, const char* const* argv)
{
    const auto owner = env(L"SLANG_TOT_DEVICE_OWNER_PID");
    if (owner.empty()) return;
    for (int i = 1; i + 1 < argc; ++i)
        if (std::string(argv[i]) == "-parent-pid" && owner == std::filesystem::u8path(argv[i + 1]).wstring())
        {
            SetEnvironmentVariableW(L"SLANG_TOT_DEVICE_WORKER_PID", std::to_wstring(_getpid()).c_str());
            break;
        }
}

inline bool directWorker()
{
    static const bool result = env(L"SLANG_TOT_DEVICE_WORKER_PID") == std::to_wstring(_getpid());
    return result;
}

// Keep ownership attached to the invoking file even when a test runs a different shader.
inline thread_local const char* file = nullptr;
inline thread_local const char* test = nullptr;
inline void started(const char* path, const char* name, int slot)
{
    static thread_local std::string previous;
    if (previous == path) return;
    previous = path;
    const auto id = hex(fileID(path));
    if (!discovered.count(id)) return;
    static std::atomic<unsigned long> nextInstance{0};
    static thread_local std::ofstream out(directory / L"starts" /
        (std::to_wstring(_getpid()) + L"-" + std::to_wstring(GetCurrentThreadId()) + L"-" +
         std::to_wstring(nextInstance.fetch_add(1)) + L".tsv"));
    const auto stamp = std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
    out << stamp << '\t' << id << '\t' << hex(name) << '\t' << slot << '\n';
}
struct FileScope
{
    const char* oldFile = file;
    const char* oldTest = test;
    FileScope(const char* path, const char* name, bool retry, bool executing, int slot)
    {
        const bool realFile = primary && executing && !retry && path && *path;
        if (realFile) started(path, name, slot);
        file = realFile && training ? path : nullptr;
        test = name;
    }
    ~FileScope() { file = oldFile; test = oldTest; }
};

inline thread_local bool isPrivate = false;
inline void enterRenderer(int& argc, const char* const* argv, bool privateSession)
{
    file = test = nullptr;
    isPrivate = privateSession;
    if (argc >= 4 && directWorker() && env(L"SLANG_TOT_DEVICE_TRAIN") == L"1" &&
        std::string(argv[argc - 3]) == "--slang-tot-device-owner")
    {
        file = argv[argc - 2];
        test = argv[argc - 1];
        argc -= 3;
    }
}

template<typename Key>
void observe(const Key& key)
{
    if (!file || !test) return;
    // Called with the cache lock held. Each DLL instance belongs to one worker generation.
    static std::ofstream out(std::filesystem::path(env(L"SLANG_TOT_DEVICE_RUN_DIR")) / L"keys" /
        (std::to_wstring(_getpid()) + L"-" + std::to_wstring(GetTickCount64()) + L".tsv"));
    out << hex(fileID(file)) << '\t' << hex(test) << '\t' << int(isPrivate) << '\t'
        << int(key.deviceType) << '\t' << key.enableValidation << '\t' << key.enableRayTracingValidation << '\t'
        << hex(key.profileName) << '\t' << key.targetFlags << '\t' << int(key.defaultMatrixLayoutMode) << '\t'
        << key.nvapiExtUavSlot << '\t' << key.dx12ExperimentalFeatures << std::endl;
}

template<typename Files>
bool apply(Files& files, bool userOrdered)
{
    if (!primary) return true;
    std::map<std::string, unsigned long> ranks;
    const auto manifest = env(L"SLANG_TOT_DEVICE_MANIFEST");
    if (!manifest.empty() && !userOrdered)
    {
        std::ifstream in{std::filesystem::path(manifest)};
        if (!in) return false;
        std::string line;
        while (std::getline(in, line))
        {
            const auto tab = line.find('\t');
            if (tab == std::string::npos || tab == 0 || tab % 2) return false;
            const auto path = line.substr(0, tab), rank = line.substr(tab + 1);
            if (path.find_first_not_of("0123456789abcdef") != std::string::npos || rank.empty() ||
                rank.find_first_not_of("0123456789") != std::string::npos || rank.size() > 9) return false;
            if (!ranks.emplace(path, std::stoul(rank)).second) return false;
        }
        if (!in.eof() || ranks.empty()) return false;
    }
    std::vector<std::string> paths;
    std::vector<size_t> positions, permutation;
    for (decltype(files.getCount()) i = 0; i < files.getCount(); ++i)
    {
        paths.push_back(hex(fileID(files[i].getBuffer())));
        discovered.insert(paths.back());
        if (ranks.count(paths.back())) positions.push_back(size_t(i));
        permutation.push_back(size_t(i));
    }
    auto sorted = positions;
    std::stable_sort(sorted.begin(), sorted.end(), [&](size_t a, size_t b)
                     { return ranks.at(paths[a]) < ranks.at(paths[b]); });
    for (size_t j = 0; j < positions.size(); ++j) permutation[positions[j]] = sorted[j];
    auto original = files;
    std::ofstream proof(directory / L"order.tsv");
    if (!proof) return false;
    for (size_t j = 0; j < permutation.size(); ++j)
    {
        auto i = permutation[j];
        files[static_cast<decltype(files.getCount())>(j)] = original[static_cast<decltype(files.getCount())>(i)];
        const auto rank = ranks.find(paths[i]);
        proof << i << '\t' << j << '\t' << (rank == ranks.end() ? -1L : long(rank->second))
              << '\t' << paths[i] << '\n';
    }
    proof.close();
    return bool(proof);
}
} // namespace DeviceOrder
#endif

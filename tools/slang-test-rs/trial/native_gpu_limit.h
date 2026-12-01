// Windows comparison build only. The stock Slang runner is built from its unmodified source.
#pragma once
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <semaphore>
#include <stdexcept>
#include <string>
#include <unordered_map>

namespace trial_limit
{
struct Policy
{
    const int limit;
    std::counting_semaphore<> permits;
    std::unordered_map<std::string, bool> classes;
    std::atomic<int> active{0}, peak{0}, admitted{0}, unknown{0};

    static int readLimit()
    {
        const char* text = std::getenv("SLANG_TRIAL_GPU_LIMIT");
        if (!text) return 0;
        const int n = std::atoi(text);
        if (n < 1 || n > 1024) throw std::runtime_error("invalid SLANG_TRIAL_GPU_LIMIT");
        return n;
    }
    Policy() : limit(readLimit()), permits(limit)
    {
        if (!limit) return;
        const char* file = std::getenv("SLANG_TRIAL_CLASS_FILE");
        if (!file) throw std::runtime_error("missing shared trial class list");
        std::ifstream input(file);
        if (!input) throw std::runtime_error("cannot open shared trial class list");
        std::string line;
        while (std::getline(input, line))
        {
            if (line.size() < 3 || line[1] != '\t' || (line[0] != '0' && line[0] != '1'))
                throw std::runtime_error("invalid shared trial class list entry");
            if (!classes.emplace(line.substr(2), line[0] == '1').second)
                throw std::runtime_error("duplicate trial class entry");
        }
    }
    ~Policy()
    {
        if (limit)
            std::fprintf(stderr, "trial native GPU cap=%d peak=%d admissions=%d native-only=%d\n",
                         limit, peak.load(), admitted.load(), unknown.load());
    }
};
inline Policy& policy() { static Policy value; return value; }

struct Permit
{
    bool acquired = false;
    Permit(const char* caseId, unsigned nativeApis)
    {
        auto& p = policy();
        if (!p.limit) return;
        const auto it = p.classes.find(caseId);
        // Classify shared IDs with the same manifest as Rust. A native-only ID uses its native mask.
        if (it == p.classes.end()) ++p.unknown;
        constexpr unsigned gpuMask = 1u | 2u | 4u | 8u | 32u | 64u;
        if (!(it == p.classes.end() ? bool(nativeApis & gpuMask) : it->second)) return;
        p.permits.acquire();
        acquired = true;
        ++p.admitted;
        const int n = ++p.active;
        int previous = p.peak.load();
        while (previous < n && !p.peak.compare_exchange_weak(previous, n)) {}
    }
    ~Permit()
    {
        if (acquired)
        {
            auto& p = policy();
            --p.active;
            p.permits.release();
        }
    }
    Permit(const Permit&) = delete;
    Permit& operator=(const Permit&) = delete;
};
}

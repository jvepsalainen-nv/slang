#pragma once
#include <chrono>
#include <cstdio>
#include <cstdlib>

// Temporary, investigation-only checkpoints. No production behavior changes.
struct InvestigationTimer
{
    using Clock = std::chrono::steady_clock;
    const char* scope;
    bool enabled = std::getenv("SLANG_INVESTIGATION_TIMING") != nullptr;
    Clock::time_point last = Clock::now();
    const char* names[32];
    double values[32];
    int count = 0;
    InvestigationTimer(const char* name) : scope(name) {}
    void mark(const char* name)
    {
        if (!enabled) return;
        auto now = Clock::now();
        names[count] = name;
        values[count++] = std::chrono::duration<double, std::milli>(now - last).count();
        last = now;
    }
    ~InvestigationTimer()
    {
        if (!enabled) return;
        mark("cleanup");
        std::fprintf(stderr, "INVESTIGATION %s", scope);
        for (int i = 0; i < count; ++i)
            std::fprintf(stderr, " %s=%.6f", names[i], values[i]);
        std::fprintf(stderr, "\n");
    }
};

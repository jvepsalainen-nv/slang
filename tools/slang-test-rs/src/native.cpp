// The C++ side of the two test-plugin interfaces. The Rust host owns library lifetimes.
#include "slang-test/filecheck.h"
#if defined(_WIN32)
#include <windows.h>
extern "C" HANDLE own_worker_tree(HANDLE process)
{
    HANDLE job = CreateJobObjectW(nullptr, nullptr);
    if (!job) return nullptr;
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits)) ||
        !AssignProcessToJobObject(job, process))
    {
        const auto error = GetLastError();
        CloseHandle(job);
        SetLastError(error);
        return nullptr;
    }
    return job;
}
#endif
using Factory = SlangResult (*)(const SlangUUID&, void**);
using RegisterUnit = void (*)(void*, const char*, uint32_t);
extern "C" uint32_t probe_backends(decltype(&slang_createGlobalSession) factory)
{
    slang::IGlobalSession* session = nullptr;
    if (SLANG_FAILED(factory(SLANG_API_VERSION, &session)) || !session) return 0;
    uint32_t mask = 0;
    for (int i = 1; i < SLANG_PASS_THROUGH_COUNT_OF; ++i)
        if (SLANG_SUCCEEDED(session->checkPassThroughSupport(SlangPassThrough(i)))) mask |= 1u << i;
    session->release();
    return mask;
}
extern "C" int check_text(Factory factory, const char* file, const char* prefix,
                          const char* output, Slang::IFileCheck::ReportDiagnostic callback, void* context)
{
    Slang::IFileCheck* checker = nullptr;
    if (SLANG_FAILED(factory(Slang::IFileCheck::getTypeGuid(), reinterpret_cast<void**>(&checker))) || !checker)
        return int(TestResult::Fail);
    const auto result = checker->performTest("slang-test", file, prefix, output, "actual-output",
                                              callback, context, false);
    checker->release();
    return int(result);
}
extern "C" bool list_units(UnitTestGetModuleFunc factory, RegisterUnit callback, void* context)
{
    auto module = factory();
    if (!module) return false;
    for (SlangInt i = 0; i < module->getTestCount(); ++i)
        callback(context, module->getTestName(i), module->getTestUsedApis(i));
    return true;
}

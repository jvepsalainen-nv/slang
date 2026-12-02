#pragma once

#include "slang-test/test-context.h"

#include <functional>
#include <string>
#include <vector>

namespace SlangTrial
{
using RunItem = std::function<void(int)>;

// The native adapter owns directive expansion, expected results and unit registry lifetimes.
// Each file callback executes all selected directives in source order.
bool accepts(TestContext& context, const Slang::String& path);
struct Case
{
    Slang::String name;
    std::function<void()> execute;
    std::vector<std::string> outputs;
};
struct FileGroup
{
    Slang::String path;
    Slang::List<Case> cases;
    Slang::List<Slang::String> outputs;
    bool usesDevice = false;
};
SlangResult prepareFile(TestContext& context, FileGroup& group, const Slang::String* source);
SlangResult runModule(
    TestContext& context,
    const char* name,
    TestCategory* unit,
    TestCategory* smoke);
void retryFile(TestContext& context, FileTestInfo* failure);
void dispatchUnits(
    TestContext& context,
    const Slang::List<Slang::String>& names,
    const Slang::List<Slang::RenderApiFlags>& apis,
    const RunItem& run);
SlangResult runSuite(TestContext& context, TestCategory* unit, TestCategory* smoke);
} // namespace SlangTrial

#pragma once

#include "compiler-core/slang-test-server-protocol.h"
#include "core/slang-process-util.h"
#include "slang-test/test-context.h"

namespace SlangTrial
{
SlangResult request(TestContext&, SpawnType, const TestServerProtocol::ExecuteToolTestArgs&,
                    Slang::ExecuteResult&);
SlangResult request(TestContext&, SpawnType, const TestServerProtocol::ExecuteUnitTestArgs&,
                    Slang::ExecuteResult&);
void stopWorkers();
#ifdef __linux__
int runWorkerGuardian(const char* executable, const char* owner);
#endif
} // namespace SlangTrial

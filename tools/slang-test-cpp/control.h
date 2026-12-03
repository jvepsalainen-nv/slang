#pragma once

namespace SlangTrial
{
// Removes prototype options, preserving the remaining native runner arguments and their order.
bool configureCommandLine(int& argc, char** argv);
bool initializeSupervisor();
bool cancellationRequested();
} // namespace SlangTrial

#pragma once

#include <nlohmann/json.hpp>

namespace SlangTrial
{
using Json = nlohmann::json;
void trace(const char* type, Json data = Json::object());
void beginAccounting();
void registerCase(const char* name, bool retry);
void commitCase(const char* name, const char* event, int result);
void finishAccounting();
void infrastructureFailure();
bool infrastructureFailed();
} // namespace SlangTrial

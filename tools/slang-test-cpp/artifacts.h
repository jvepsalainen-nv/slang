#pragma once

#include <filesystem>
#include <map>
#include <memory>
#include <string>
#include <vector>

namespace SlangTrial
{
// Keep the exact products of earlier directives alive through a deferred native retry.
struct Product
{
    std::shared_ptr<std::vector<char>> bytes;
    std::string digest;
};
using Products = std::map<std::string, Product>;
struct ArtifactContext
{
    Products products;
    std::vector<std::string> outputs;
    ArtifactContext();
    ~ArtifactContext();
    ArtifactContext(const ArtifactContext&) = delete;
};
ArtifactContext& artifacts();
bool verifyProducts(const Products& products, const std::string& consumer);
bool restoreProducts(const Products& products);
struct OutputStamp
{
    std::string path;
    bool existed = false;
    std::filesystem::file_time_type modified{};
};
bool inspectOutputs(const std::vector<std::string>& paths, std::vector<OutputStamp>& stamps);
bool verifyOutputs(const std::vector<OutputStamp>& before, const std::string& name);
} // namespace SlangTrial

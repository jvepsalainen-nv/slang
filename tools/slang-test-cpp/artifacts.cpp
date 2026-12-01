#include "artifacts.h"

#include "core/slang-crypto.h"
#include "trace.h"

#include <fstream>

namespace SlangTrial
{
namespace
{
thread_local ArtifactContext* current = nullptr;
}
ArtifactContext::ArtifactContext()
{
    SLANG_RELEASE_ASSERT(!current);
    current = this;
}
ArtifactContext::~ArtifactContext()
{
    current = nullptr;
}
ArtifactContext& artifacts()
{
    SLANG_RELEASE_ASSERT(current);
    return *current;
}
namespace fs = std::filesystem;

bool inspectOutputs(const std::vector<std::string>& paths, std::vector<OutputStamp>& stamps)
{
    for (const auto& path : paths)
    {
        std::error_code error;
        OutputStamp stamp{path};
        stamp.existed = fs::exists(fs::u8path(path), error);
        if (stamp.existed)
            stamp.modified = fs::last_write_time(fs::u8path(path), error);
        if (error)
            return false;
        stamps.push_back(std::move(stamp));
    }
    return true;
}

bool verifyOutputs(const std::vector<OutputStamp>& before, const std::string& name)
{
    constexpr size_t maxRetainedBytes = 64 * 1024 * 1024;
    for (const auto& stamp : before)
    {
        auto path = fs::u8path(stamp.path);
        std::error_code error;
        auto modified = fs::last_write_time(path, error);
        if (error || (stamp.existed && modified == stamp.modified))
            return false;
        // A consumer may import this module implicitly. Capture its provenance while the
        // producing group owns the path. Other outputs need the freshness check above.
        if (path.extension() != ".slang-module")
            continue;
        auto size = fs::file_size(path, error);
        if (error || size > maxRetainedBytes)
            return false;
        auto bytes = std::make_shared<std::vector<char>>(size_t(size));
        std::ifstream file(path, std::ios::binary);
        if (!file.read(bytes->data(), std::streamsize(size)))
            return false;
        auto digest = Slang::SHA1::compute(bytes->data(), SlangInt(size)).toString();
        artifacts().products[stamp.path] = {std::move(bytes), digest.getBuffer()};
        trace(
            "module_produced",
            {{"case", name}, {"path", stamp.path}, {"sha1", digest.getBuffer()}});
    }
    return true;
}

bool verifyProducts(const Products& products, const std::string& consumer)
{
    for (const auto& [path, product] : products)
    {
        std::ifstream in(fs::u8path(path), std::ios::binary);
        if (!in)
            return false;
        Slang::SHA1 hash;
        char buf[16384];
        while (in.read(buf, sizeof(buf)) || in.gcount())
            hash.update(buf, size_t(in.gcount()));
        if (!in.eof())
            return false;
        auto actual = hash.finalize().toString();
        trace(
            "module_input_verified",
            {{"case", consumer},
             {"path", path},
             {"expected_sha1", product.digest},
             {"observed_sha1", actual.getBuffer()}});
        if (product.digest != actual.getBuffer())
            return false;
    }
    return true;
}

bool restoreProducts(const Products& products)
{
    for (const auto& [path, product] : products)
    {
        std::ofstream out(fs::u8path(path), std::ios::binary | std::ios::trunc);
        out.write(product.bytes->data(), std::streamsize(product.bytes->size()));
        out.close();
        if (!out)
            return false;
    }
    return true;
}
} // namespace SlangTrial

// Diagnostic alternative for the one synchronous, indefinite server-side stdin wait.
#pragma once
#include "core/slang-stream.h"

#include <windows.h>
#ifdef SLANG_TRACE_INPUT_WAITS
#include "input-wait.h"
#endif

namespace ServerProfile
{
class WakeInput final : public Slang::Stream
{
public:
    explicit WakeInput(Slang::Stream* base)
        : m_base(base)
    {
    }
    SlangResult read(void* buffer, size_t length, size_t& actual) override
    {
        if (!m_waitNext)
            return m_base->read(buffer, length, actual);
        m_waitNext = false;
        actual = 0;
        if (!length || m_eof)
            return SLANG_OK;
        DWORD count = 0;
#ifdef SLANG_TRACE_INPUT_WAITS
        ServerProfile::InputWait wait(-1);
#endif
        if (!ReadFile(GetStdHandle(STD_INPUT_HANDLE), buffer, DWORD(length), &count, nullptr))
        {
            const DWORD err = GetLastError();
            if (err != ERROR_BROKEN_PIPE && err != ERROR_PIPE_NOT_CONNECTED &&
                err != ERROR_HANDLE_EOF)
                return SLANG_FAIL;
            m_eof = true;
        }
        actual = count;
        return SLANG_OK;
    }
    void arm() { m_waitNext = true; }
    Slang::Int64 getPosition() override { return m_base->getPosition(); }
    SlangResult seek(Slang::SeekOrigin origin, Slang::Int64 pos) override
    {
        return m_base->seek(origin, pos);
    }
    SlangResult write(const void* buf, size_t len) override { return m_base->write(buf, len); }
    bool canRead() override { return m_base->canRead(); }
    bool canWrite() override { return m_base->canWrite(); }
    bool isEnd() override { return m_eof || m_base->isEnd(); }
    void close() override
    {
        m_base->close();
        m_eof = true;
    }
    SlangResult flush() override { return m_base->flush(); }

private:
    Slang::RefPtr<Slang::Stream> m_base;
    bool m_waitNext = false, m_eof = false;
};

inline const void* wakeConnection = nullptr;
inline WakeInput* wakeInput = nullptr;
} // namespace ServerProfile

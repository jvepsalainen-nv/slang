# Native test-server responsiveness on Windows

A warm native UTF-8 unit request took a median 15.45 ms with the diagnostic server's normal polling behavior and 0.070 ms when its idle stdin read waited for pipe input. Both settings used the same executable, JSON-RPC framing, compiler session and unit DLL. The stock executable measured 15.38 ms. Elapsed time starts immediately before writing the request and ends after reading its validated reply. Each cell has 60 exchanges on the same eight physical cores across three rotated repetitions. [Raw exchanges and protocol checks](pipe-protocol.json) · [Executable identities](build.json)

| Idle interval before sending | Stock median / p95 | Diagnostic polling median / p95 | Diagnostic wakeup median / p95 |
|---|---:|---:|---:|
| Immediate | 15.38 / 16.30 ms | 15.45 / 17.02 ms | 0.070 / 0.206 ms |
| 2 ms | 13.33 / 14.04 ms | 13.31 / 14.73 ms | 0.105 / 0.317 ms |
| 35 ms | 11.67 / 14.38 ms | 11.65 / 15.74 ms | 0.168 / 0.377 ms |

The native Windows stream calls `PeekNamedPipe` and returns zero bytes when input is unavailable. The framing loop yields and then sleeps with exponential backoff up to 32 ms. A fast request can arrive while the server is sleeping. The diagnostic variant arms one blocking read at the point where a dedicated, indefinitely waiting stdin connection needs more bytes. The coordinator retains ownership of deadlines and process termination. Two requests in one write, fragmented frames, a bad method followed by a valid call, EOF after a complete final request and EOF inside an incomplete frame all preserved the stock protocol behavior. [Implementation and reproduction](../../server-profile/README.md)

The native server already caches its global compiler session, loaded tool libraries and unit modules. One native call runs per process. The unit reporter and tool output writers are mutable shared state. Concurrent calls in the same process would require a separate isolation design. The pipe change can be evaluated independently with either coordinator.

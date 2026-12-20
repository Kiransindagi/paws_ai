# AI Providers

PAWS AI uses a provider-independent `AIProvider` interface managed by `AIProviderManager`. Rule-based classification and deterministic analytics work fully **without any AI provider**.

## Supported Providers

| Provider | Execution | Default Base URL | API Key | Embeddings | Notes |
| --- | --- | --- | --- | --- | --- |
| **Ollama** | Local | `http://127.0.0.1:11434` | None | Yes | Default provider; supports local inventory & RAM checks |
| **LM Studio** | Local | `http://127.0.0.1:1234/v1` | Optional | Yes | OpenAI-compatible local server |
| **llama.cpp** | Local | `http://127.0.0.1:8080/v1` | Optional | Yes | OpenAI-compatible local server |
| **Custom OpenAI-Compatible** | Configurable | `http://127.0.0.1:8000/v1` | Optional | Configurable | Point to any compatible local or remote endpoint |
| **OpenAI** | Cloud | `https://api.openai.com/v1` | Required | Yes | Requires local-only off + explicit cloud consent |
| **NVIDIA NIM** | Cloud | `https://integrate.api.nvidia.com/v1` | Required | Yes | Requires local-only off + explicit cloud consent |
| **Google Gemini** | Cloud | `https://generativelanguage.googleapis.com/v1beta` | Required | Yes | Uses `x-goog-api-key` header; requires local-only off + consent |

## Privacy Gates (Enforced in `AIProviderManager`)

- **`local_only_mode = True` by default** — blocks every cloud provider before any outbound network call.
- **`cloud_consent_granted = False` by default** — even with local-only disabled, cloud calls stay blocked until you explicitly grant consent.
- **No silent local-to-cloud fallback** — `allow_local_to_cloud_fallback` defaults to `False`. Switching providers never silently weakens privacy settings.
- **Credential storage** — API keys are stored in **Windows Credential Manager** (via Win32 DPAPI), never in SQLite or `QSettings`. Saved keys are never shown again in the settings dialog. Headless/CI overrides use `PAWS_<PROVIDER>_API_KEY`.

## Hardware-Aware Local Operation

- **4 GB RAM / no GPU:** use rules-only mode or an explicitly consented cloud provider.
- **8 GB RAM:** small local models (for example `qwen3:0.6b`) may fit depending on competing apps, or use cloud/rules-only mode.
- **16 GB+ RAM:** larger quantized local models become practical when sufficient free memory is available.

PAWS AI checks available RAM (and GPU VRAM when detectable), model size, KV-cache overhead, and a 1 GiB safety reserve before launching local inference. It **never** downloads or forces a large local model automatically.

## Provider Compatibility References

- [OpenAI API Docs](https://platform.openai.com/docs/api-reference)
- [Google Gemini API Docs](https://ai.google.dev/gemini-api/docs)
- [NVIDIA NIM API Docs](https://docs.api.nvidia.com/nim/)
- [Ollama API Docs](https://github.com/ollama/ollama/blob/main/docs/api.md)
- [LM Studio Server Docs](https://lmstudio.ai/docs/app/api)
- [llama.cpp Server Docs](https://github.com/ggerganov/llama.cpp/tree/master/examples/server)

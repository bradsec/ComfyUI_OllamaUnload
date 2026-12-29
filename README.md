# Ollama Unload - Custom node for ComfyUI

A single utility node that unloads one or all Ollama models from memory mid-workflow, freeing GPU VRAM before an image-generation step runs on the same card.

![node screenshot](samples/node.png)

The node will be located under **Add Node > Ollama**. Node name: **Ollama Unload (free VRAM)**.

Designed for use in conjunction with the [stavsap/comfyui-ollama](https://github.com/stavsap/comfyui-ollama) node pack (or any similar pack that runs Ollama from ComfyUI). Those packs generate from a model; this node frees the VRAM that model holds. It talks to Ollama directly over its HTTP API, so it does not depend on any specific pack and works alongside whichever one you use.

## The problem it solves

Running Ollama (for LLM prompt building, captioning, vision analysis) and a diffusion model (Flux, SDXL, Wan) on one GPU means they compete for VRAM. A large model like `gemma4:26b` (17 GB) plus a Flux2 image model will not co-reside on a 24 GB card, so the sampler hits `torch.OutOfMemoryError`.

Setting `keep_alive` to 5+ minutes (on the **Ollama Connectivity** node from the [stavsap/comfyui-ollama](https://github.com/stavsap/comfyui-ollama) pack) keeps a multi-stage LLM chain fast: the model stays resident across all your stages instead of reloading 17 GB between each one. The downside is it is still resident when the image sampler starts, which causes the OOM. Setting `keep_alive` to 0 avoids the OOM but reloads the model every stage and is much slower.

This node gives you both: keep `keep_alive` at 5+ minutes on the Ollama Connectivity node so every LLM stage runs fast, then drop this node after the last LLM stage to evict the model the moment the LLM work is done, freeing the full card for image generation.

Example pipeline this is built for: 4 sequential Ollama stages (vision analysis, prompt write, edit, negative prompt) running on `gemma4:26b`, followed by a Flux2 image generation on the same GPU.

It uses Ollama's documented graceful unload (`POST /api/generate` with `keep_alive: 0`), not a process kill. Killing `ollama serve` just makes it respawn and reload the model.

## Nodes included

- **Ollama Unload (free VRAM)** - unloads Ollama model(s) and optionally frees ComfyUI's own VRAM.

## Compatibility

Tested on ComfyUI 0.50.0 with frontend 1.62.3 and Python 3.12. The package registers through the V3 API (`comfy_entrypoint`) when `comfy_api.v0_0_2` provides the features it needs, and falls back to V1 `NODE_CLASS_MAPPINGS` on older builds. It never registers both.

## Installation

### ComfyUI Manager (recommended)

In ComfyUI, open **Manager > Custom Nodes Manager**, search for **ComfyUI_OllamaUnload**, click **Install**, then restart ComfyUI.

### Manual install

Clone into your ComfyUI `custom_nodes` directory and restart ComfyUI:

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/bradsec/ComfyUI_OllamaUnload
```

Restart ComfyUI. No extra dependencies are required.

## Quick start

### Usage (important: wiring forces correct order)

ComfyUI only guarantees a node runs before the nodes that **consume its output**. To make the unload happen before image sampling, put it inline in the prompt path:

```
your final prompt string -> [Ollama Unload].passthrough in
[Ollama Unload].passthrough out -> CLIP Text Encode -> KSampler
```

The sampler waits for this node to finish. Independent model loaders may run earlier. Leave `model` empty to request unloading all resident Ollama models.

Recommended companion settings:
- Ollama Connectivity node (from [stavsap/comfyui-ollama](https://github.com/stavsap/comfyui-ollama)) `keep_alive`: 5 minutes or more, so all LLM stages stay fast and the model stays resident between them.
- ComfyUI launch: low `--reserve-vram` (e.g. `1`) so image gen gets the whole card once the LLM is gone.

## Inputs

| Input | Type | Default | Description |
|---|---|---|---|
| `passthrough` | any (optional) | - | Wire your final prompt/conditioning through here so the node runs BEFORE the sampler. See Usage. |
| `url` | STRING | `http://127.0.0.1:11434` | Ollama base URL. |
| `model` | STRING | `` (empty) | Exact model to unload, e.g. `gemma4:26b`. Empty unloads every loaded model. A named model that is not currently loaded is skipped (it is never loaded just to unload it). |
| `wait` | BOOLEAN | `true` | Poll `/api/ps` until the target models disappear or the polling window expires. |
| `timeout` | INT | `60` | Polling window in seconds (1 to 600). Each unload request has a separate timeout capped at 30 seconds. |
| `free_comfy_vram` | BOOLEAN | `true` | Also unload ComfyUI's own models and empty the CUDA cache. |

## Outputs

| Output | Type | Description |
|---|---|---|
| `passthrough` | any | The value you wired into `passthrough`, passed through unchanged. |
| `status` | STRING | Human-readable result, e.g. `unload requested: gemma4:26b; comfy vram freed`. |

## Testing

### 1. Unit tests (no ComfyUI, no Ollama needed)

HTTP is mocked, so this runs anywhere:

```bash
cd ComfyUI_OllamaUnload
python -m unittest test_ollama_unload -v
```

Tests use a fake Ollama service and cover unload requests, skipped models, timeouts, malformed responses and failed status polls.

### 2. Live unload test (real Ollama, no ComfyUI)

Load a model, then unload it through the core and watch VRAM free:

```bash
# terminal 1: watch the model and GPU
watch -n 0.5 'ollama ps; echo; nvidia-smi --query-gpu=memory.used,memory.free --format=csv,noheader,nounits'

# terminal 2: load a model, then unload via the node core
ollama run gemma4:26b "hi" --keepalive 5m
python -c "import ollama_unload_core as c; print(c.unload_ollama('http://127.0.0.1:11434', model='', wait=True, timeout=60, free_comfy_vram=False))"
```

Check `ollama ps` and the returned status. A model still listed at timeout produces a warning and the workflow continues. If the status checks keep failing until the timeout, the status says the unload could not be confirmed. An unreachable server or invalid model list at the start raises an error. The node does not measure free VRAM.

### 3. In ComfyUI

1. Restart ComfyUI so the node loads. Confirm it appears once under **Add Node > Ollama** and there is no import error in `user/comfyui.log`.
2. Wire it inline as in Usage above.
3. Run the workflow with the terminal 1 watch command open. Compare `ollama ps` with the node's `status` output.

---

## Support

If you find this useful, please consider [starring the repo](https://github.com/bradsec/ComfyUI_OllamaUnload). Stars help other people discover these nodes.

You can also support development through [Ko-fi](https://ko-fi.com/bradsec) or [report a problem](https://github.com/bradsec/ComfyUI_OllamaUnload/issues).

## Credits and acknowledgements

- **ComfyUI** by the [ComfyUI team](https://github.com/Comfy-Org/ComfyUI), [GNU GPL v3](https://github.com/Comfy-Org/ComfyUI/blob/master/LICENSE). Hosts the node and provides VRAM management.
- **Ollama** by the [Ollama team](https://github.com/ollama/ollama), [MIT License](https://github.com/ollama/ollama/blob/main/LICENSE). Provides the HTTP API for listing and unloading models.
- **comfyui-ollama** by [stavsap](https://github.com/stavsap/comfyui-ollama), [Apache License 2.0](https://github.com/stavsap/comfyui-ollama/blob/main/LICENSE). Optional companion pack used in the example workflow.

## License

[MIT License](LICENSE)

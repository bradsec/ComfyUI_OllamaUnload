"""OllamaUnload V1 and V3 adapters for ollama_unload_core.unload_ollama."""

import importlib
from .ollama_unload_core import unload_ollama


# ---- V1 wildcard type (matches any upstream socket) ----
class _AnyType(str):
    def __ne__(self, other):
        return False


ANY = _AnyType("*")

_URL_DEFAULT = "http://127.0.0.1:11434"
_URL_TIP = "Ollama server base URL, e.g. http://127.0.0.1:11434."
_MODEL_TIP = "Exact model name to unload (e.g. gemma4:26b). Empty = unload every loaded model."
_WAIT_TIP = "Poll /api/ps for removal. A timeout adds a warning to status."
_TIMEOUT_TIP = "Polling window in seconds. Each unload request has a separate timeout capped at 30 seconds."
_VRAM_TIP = "Also unload ComfyUI's own models and empty the CUDA cache."
_PASS_TIP = "Wire your final prompt/conditioning through here so this node runs BEFORE the sampler."
_STATUS_TIP = "Human-readable result of the unload."


# ---- V1 node ----
class OllamaUnloadV1:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "url": ("STRING", {"default": _URL_DEFAULT, "tooltip": _URL_TIP}),
                "model": ("STRING", {"default": "", "tooltip": _MODEL_TIP}),
                "wait": ("BOOLEAN", {"default": True, "tooltip": _WAIT_TIP}),
                "timeout": ("INT", {"default": 60, "min": 1, "max": 600, "tooltip": _TIMEOUT_TIP}),
                "free_comfy_vram": ("BOOLEAN", {"default": True, "tooltip": _VRAM_TIP}),
            },
            "optional": {
                "passthrough": (ANY, {"tooltip": _PASS_TIP}),
            },
        }

    RETURN_TYPES = (ANY, "STRING")
    RETURN_NAMES = ("passthrough", "status")
    FUNCTION = "run"
    CATEGORY = "Ollama"
    DESCRIPTION = "Unload one or all Ollama models to free VRAM. Wire a prompt through passthrough to force it to run before image sampling."

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")  # always run; never use a cached result

    def run(self, url, model, wait, timeout, free_comfy_vram, passthrough=None):
        status = unload_ollama(url, model, wait, timeout, free_comfy_vram)
        return (passthrough if passthrough is not None else "", status)


NODE_CLASS_MAPPINGS = {"OllamaUnload": OllamaUnloadV1}
NODE_DISPLAY_NAME_MAPPINGS = {"OllamaUnload": "Ollama Unload (free VRAM)"}


# ---- V3 node (import-guarded) ----
try:
    _api = importlib.import_module("comfy_api.v0_0_2")
except ModuleNotFoundError as exc:
    if exc.name not in ("comfy_api", "comfy_api.v0_0_2"):
        raise
    _api = None

io = getattr(_api, "io", None)
if (hasattr(_api, "ComfyExtension")
        and all(hasattr(io, name) for name in ("ComfyNode", "Schema", "NodeOutput"))
        and all(hasattr(getattr(io, name, None), "Input") for name in ('String', 'Int', 'Boolean', 'AnyType'))
        and all(hasattr(getattr(io, name, None), "Output") for name in ('String', 'AnyType'))):
    ComfyExtension = _api.ComfyExtension

    class OllamaUnload(io.ComfyNode):
        @classmethod
        def define_schema(cls) -> io.Schema:
            schema = io.Schema(
                node_id="OllamaUnload",
                display_name="Ollama Unload (free VRAM)",
                category="Ollama",
                description="Unload one or all Ollama models to free VRAM. Wire a prompt through passthrough to force it to run before image sampling.",
                inputs=[
                    io.String.Input("url", default=_URL_DEFAULT, tooltip=_URL_TIP),
                    io.String.Input("model", default="", tooltip=_MODEL_TIP),
                    io.Boolean.Input("wait", default=True, tooltip=_WAIT_TIP),
                    io.Int.Input("timeout", default=60, min=1, max=600, tooltip=_TIMEOUT_TIP),
                    io.Boolean.Input("free_comfy_vram", default=True, tooltip=_VRAM_TIP),
                    io.AnyType.Input("passthrough", optional=True, tooltip=_PASS_TIP),
                ],
                outputs=[
                    io.AnyType.Output(id="passthrough", display_name="passthrough", tooltip=_PASS_TIP),
                    io.String.Output(id="status", display_name="status", tooltip=_STATUS_TIP),
                ],
            )
            if hasattr(schema, "search_aliases"):
                schema.search_aliases = ["release Ollama VRAM"]
            return schema

        @classmethod
        def fingerprint_inputs(cls, **kwargs):
            return float("nan")  # always run

        @classmethod
        def execute(cls, url, model, wait, timeout, free_comfy_vram, passthrough=None) -> io.NodeOutput:
            status = unload_ollama(url, model, wait, timeout, free_comfy_vram)
            return io.NodeOutput(passthrough if passthrough is not None else "", status)

    class OllamaUnloadExtension(ComfyExtension):
        async def get_node_list(self):
            return [OllamaUnload]

    async def comfy_entrypoint() -> "OllamaUnloadExtension":
        return OllamaUnloadExtension()

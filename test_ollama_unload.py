"""Unit tests for the OllamaUnload shared core.

Pure logic, no ComfyUI and no running Ollama required: HTTP is mocked.
Run: python -m unittest test_ollama_unload -v
"""

import unittest
import ollama_unload_core as core


class FakeOllama:
    """Replaces core._http_json with an in-memory Ollama."""

    def __init__(self, loaded):
        self.loaded = list(loaded)
        self.unload_calls = []

    def __call__(self, url, payload=None, method=None, timeout=10):
        if url.endswith("/api/ps"):
            return {"models": [{"name": n} for n in self.loaded]}
        if url.endswith("/api/generate"):
            model = payload["model"]
            assert payload.get("keep_alive") == 0, "unload must send keep_alive=0"
            self.unload_calls.append(model)
            self.loaded = [m for m in self.loaded if m != model]
            return {"done": True}
        return {}


class TestRegistration(unittest.TestCase):
    def test_v3_entrypoint_is_exclusive(self):
        import importlib.util
        import sys
        from unittest.mock import Mock, patch

        api = Mock(ComfyExtension=object)
        api.io.ComfyNode = object
        spec = importlib.util.spec_from_file_location("test_pack", "__init__.py")
        pack = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"test_pack": pack, "comfy_api.v0_0_2": api}):
            spec.loader.exec_module(pack)
            self.assertTrue(callable(pack.comfy_entrypoint))
            self.assertFalse(hasattr(pack, "NODE_CLASS_MAPPINGS"))


class TestUnloadCore(unittest.TestCase):
    def setUp(self):
        self._orig = core._http_json

    def tearDown(self):
        core._http_json = self._orig

    def test_failed_poll_does_not_confirm_unload(self):
        fake = FakeOllama(["model"])

        def request(url, *args, **kwargs):
            if fake.unload_calls:
                raise OSError("connection lost")
            return fake(url, *args, **kwargs)

        core._http_json = request
        status = core.unload_ollama("http://localhost", timeout=1, free_comfy_vram=False)
        self.assertRegex(status, "WARNING: could not confirm.*connection lost")

    def test_brief_poll_failure_recovers(self):
        fake = FakeOllama(["model"])
        failures = [OSError("connection lost")]

        def request(url, *args, **kwargs):
            if fake.unload_calls and failures:
                raise failures.pop()
            return fake(url, *args, **kwargs)

        core._http_json = request
        self.assertNotIn("WARNING", core.unload_ollama("http://localhost", timeout=5, free_comfy_vram=False))

    def test_invalid_model_list(self):
        core._http_json = lambda *args, **kwargs: {"models": [None]}
        with self.assertRaisesRegex(RuntimeError, "models"):
            core.unload_ollama("http://localhost", free_comfy_vram=False)

    def test_unload_specific_model(self):
        fake = FakeOllama(["gemma4:26b", "nomic-embed"])
        core._http_json = fake
        status = core.unload_ollama("http://x:11434/", model="gemma4:26b",
                                    wait=True, timeout=5, free_comfy_vram=False)
        self.assertIn("unload requested: gemma4:26b", status)
        self.assertNotIn("WARNING", status)
        self.assertEqual(fake.loaded, ["nomic-embed"])
        self.assertEqual(fake.unload_calls, ["gemma4:26b"])

    def test_empty_model_unloads_all(self):
        fake = FakeOllama(["gemma4:26b", "nomic-embed"])
        core._http_json = fake
        status = core.unload_ollama("http://x:11434", model="",
                                    wait=True, timeout=5, free_comfy_vram=False)
        self.assertEqual(fake.loaded, [])
        self.assertEqual(sorted(fake.unload_calls), ["gemma4:26b", "nomic-embed"])
        self.assertNotIn("WARNING", status)

    def test_nothing_loaded(self):
        core._http_json = FakeOllama([])
        status = core.unload_ollama("http://x:11434", model="",
                                    wait=True, timeout=5, free_comfy_vram=False)
        self.assertEqual(status, "no models loaded")

    def test_unreachable_raises(self):
        def boom(*a, **k):
            raise OSError("connection refused")
        core._http_json = boom
        with self.assertRaises(RuntimeError) as ctx:
            core.unload_ollama("http://x:11434", model="",
                               wait=True, timeout=2, free_comfy_vram=False)
        self.assertIn("cannot reach Ollama", str(ctx.exception))

    def test_url_trailing_slash_normalized(self):
        fake = FakeOllama(["gemma4:26b"])
        core._http_json = fake
        core.unload_ollama("http://x:11434///", model="gemma4:26b",
                           wait=False, timeout=2, free_comfy_vram=False)
        self.assertEqual(fake.unload_calls, ["gemma4:26b"])

    def test_explicit_model_not_loaded_is_skipped(self):
        # F1: a named model that is not resident must NOT be sent to
        # /api/generate (which would load-then-unload it).
        fake = FakeOllama(["other-model"])
        core._http_json = fake
        status = core.unload_ollama("http://x:11434", model="gemma4:26b",
                                    wait=True, timeout=5, free_comfy_vram=False)
        self.assertEqual(fake.unload_calls, [])
        self.assertIn("not loaded", status)
        self.assertEqual(fake.loaded, ["other-model"])

    def test_warns_if_still_resident(self):
        # Unload that never frees the model -> WARNING after timeout.
        class StuckOllama(FakeOllama):
            def __call__(self, url, payload=None, method=None, timeout=10):
                if url.endswith("/api/generate"):
                    self.unload_calls.append(payload["model"])
                    return {"done": True}  # does NOT remove from loaded
                return super().__call__(url, payload, method, timeout)
        core._http_json = StuckOllama(["gemma4:26b"])
        status = core.unload_ollama("http://x:11434", model="gemma4:26b",
                                    wait=True, timeout=1, free_comfy_vram=False)
        self.assertIn("WARNING", status)
        self.assertIn("gemma4:26b", status)


if __name__ == "__main__":
    unittest.main(verbosity=2)

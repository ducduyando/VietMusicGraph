from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import requests

from vietmusicgraph.models.ollama_runtime import LocalModel


class InferenceResumeTests(unittest.TestCase):
    def test_interrupted_inference_resumes_and_uses_revision_scoped_cache(self):
        response = {"message": {"content": "{}"}, "eval_count": 2, "done_reason": "stop"}
        show = {
            "details": {"family": "example", "quantization_level": "Q4_K_M"},
            "model_info": {"general.parameter_count": 10},
        }
        with (
            TemporaryDirectory() as directory,
            patch.object(LocalModel, "_get") as get,
            patch.object(LocalModel, "_post") as post,
        ):
            get.side_effect = lambda route: {
                "/api/tags": {"models": [{"name": "test:small", "digest": "revision-a", "size": 100}]},
                "/api/version": {"version": "fixture"},
                "/api/ps": {"models": []},
            }[route]
            post.side_effect = [show, requests.ReadTimeout("interrupted"), response]
            runtime = LocalModel(
                "http://127.0.0.1:11434",
                "test:small",
                Path(directory),
                seed=1,
                context=64,
                tokens=16,
                timeout=1,
            )
            with self.assertRaises(requests.ReadTimeout):
                runtime.generate("test prompt")
            self.assertFalse(list(Path(directory).glob("*.json")))
            self.assertEqual(runtime.generate("test prompt")["text"], "{}")
            self.assertTrue(runtime.generate("test prompt")["cache_hit"])
            self.assertEqual(post.call_count, 3)
            runtime.metadata = {**runtime.metadata, "revision": "revision-b"}
            runtime._post = Mock(return_value=response)
            runtime.generate("test prompt")
            runtime._post.assert_called_once()

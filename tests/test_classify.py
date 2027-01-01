import unittest

from helpers import pr
from mailbox.classify import classify, title_tags
from mailbox.config import load_categories

DIMS = load_categories()


def tags(**kw):
    return classify(pr(**kw), DIMS)


class ClassifyTest(unittest.TestCase):
    def test_title_tags(self):
        self.assertEqual(title_tags("[ROCm][CI/Build] x"), {"rocm", "ci/build", "ci", "build"})

    def test_rocm_dsv41_perf(self):
        t = tags(title="[ROCm][Perf][DSv4.1] Prefill indexer top-512")
        self.assertEqual(t["model"], ["dsv41-flash"])
        self.assertEqual(t["feature"], ["rocm"])
        self.assertEqual(t["type"], ["perf"])

    def test_vit_cuda_graph(self):
        t = tags(title="[MM][CG] Support ViT encoder CUDA Graph for SiglipEmbeddingModel")
        self.assertIn("vit-cuda-graph", t["feature"])
        self.assertIn("multimodal", t["feature"])

    def test_amd_kernels_repo(self):
        t = tags(repo="Inferact/amd-kernels", title="[MoE] fused_ep_mxfp4 ...")
        self.assertIn("amd-kernels", t["feature"])
        self.assertIn("moe-eplb", t["feature"])

    def test_path_rule(self):
        t = tags(title="Speed up things", files=["vllm/multimodal/inputs.py"])
        self.assertEqual(t["feature"], ["multimodal"])

    def test_other(self):
        t = tags(title="Something plain")
        self.assertEqual(t, {"model": ["other"], "feature": ["other"], "type": ["other"]})

    def test_ci_label_alone_is_not_ci(self):
        self.assertEqual(tags(title="[Perf] x", labels=["ci/build"])["type"], ["perf"])


if __name__ == "__main__":
    unittest.main()

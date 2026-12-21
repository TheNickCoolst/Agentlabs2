import unittest

from agentlab.embeddings import (LocalHashEmbedding, cosine_similarity,
                                 semantic_rank, try_external_adapter)


class EmbeddingTests(unittest.TestCase):
    def test_local_embedding_is_deterministic_and_normalized(self):
        adapter = LocalHashEmbedding(dimensions=8)
        first = adapter.embed("calculate sum")
        second = adapter.embed("calculate sum")
        self.assertEqual(first, second)
        self.assertAlmostEqual(sum(value * value for value in first) ** 0.5, 1.0, places=6)

    def test_semantic_rank_returns_items(self):
        items = [{"key": "a", "content": "sum numbers"}, {"key": "b", "content": "sort words"}]
        ranked = semantic_rank(items, "add numbers")
        self.assertEqual(len(ranked), 2)
        self.assertIn(ranked[0][1]["key"], {"a", "b"})

    def test_local_embedding_rejects_bad_dimensions(self):
        with self.assertRaises(ValueError):
            LocalHashEmbedding(dimensions=0)

    def test_try_external_adapter_uses_create_adapter_factory(self):
        import sys
        import types

        class FakeAdapter:
            def embed(self, text):
                return [1.0]

        module = types.ModuleType("fake_embedding_module")
        module.create_adapter = lambda: FakeAdapter()
        sys.modules["fake_embedding_module"] = module
        try:
            adapter = try_external_adapter("fake_embedding_module")
            self.assertIsNotNone(adapter)
            self.assertEqual(adapter.embed("x"), [1.0])
        finally:
            del sys.modules["fake_embedding_module"]

    def test_try_external_adapter_returns_none_for_missing_module(self):
        self.assertIsNone(try_external_adapter("definitely_missing_module_xyz"))


if __name__ == "__main__":
    unittest.main()
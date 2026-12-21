import unittest

from agentlab.embeddings import LocalHashEmbedding, cosine_similarity, semantic_rank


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


if __name__ == "__main__":
    unittest.main()
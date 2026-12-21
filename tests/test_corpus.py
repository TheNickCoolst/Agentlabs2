import unittest

from agentlab.corpus import select_tasks, tasks_for_split


class CorpusTests(unittest.TestCase):
    def test_select_tasks_default_split(self):
        tasks = select_tasks("test")
        self.assertTrue(tasks)
        self.assertEqual(len(tasks), len(tasks_for_split("test")))


if __name__ == "__main__":
    unittest.main()
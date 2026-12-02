"""Fixed allocation math, independent of any Windows volume."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui.write_budget import host_backup_budget, target_budget


class AllocationBudgetTests(unittest.TestCase):
    def test_prices_each_resource_before_rounding_that_resource(self):
        budget = target_budget((1, 4096, 4097), (8193, 4095), (2048, 8192), 4096,
                               directory_clusters=4)
        self.assertEqual(budget.media, (4096, 4096, 8192))
        self.assertEqual(budget.stages, (12288, 4096))
        self.assertEqual(budget.backups, (4096, 8192))
        self.assertEqual(budget.remaining(), 61440)
        self.assertEqual(budget.remaining(3, 1, 0), 32768)
        self.assertEqual(budget.remaining(3, 2, 0), 28672)
        self.assertEqual(budget.remaining(3, 2, 1), 24576)
        self.assertEqual(budget.remaining(3, 2, 2), budget.directory)

    def test_host_copies_are_separate_and_large_counts_remain_exact(self):
        sizes = (1, (1 << 53) + 1)
        self.assertEqual(host_backup_budget(sizes, 512, directory_clusters=2),
                         ((512, (1 << 53) + 512), 1024))
        self.assertEqual(host_backup_budget((2048, 8192), 4096, directory_clusters=2, control_sizes=(1, 8193)),
                         ((4096, 8192), 24576))
        large_clusters = target_budget((1, 1, 1), (1, 1), (1, 1), 128 << 10, directory_clusters=4)
        self.assertEqual(large_clusters.remaining(), 11 * (128 << 10))

    def test_impossible_geometry_sizes_and_progress_are_rejected(self):
        args = ((1, 1, 1), (1, 1), (1, 1))
        for cluster in (0, 513, True, 1 << 26):
            with self.subTest(cluster=cluster), self.assertRaisesRegex(ValueError, "geometry"):
                target_budget(*args, cluster, directory_clusters=1)
        with self.assertRaisesRegex(ValueError, "slack"):
            target_budget(*args, 4096, directory_clusters=0)
        with self.assertRaisesRegex(ValueError, "sizes"):
            target_budget((0, 1, 1), *args[1:], 4096, directory_clusters=1)
        with self.assertRaisesRegex(ValueError, "sizes"):
            host_backup_budget((1, 1, 1), 4096, directory_clusters=1)
        budget = target_budget(*args, 4096, directory_clusters=2)
        for progress in ((2, 1, 0), (3, 1, 2), (4, 0, 0), (1, False, 0)):
            with self.subTest(progress=progress), self.assertRaisesRegex(ValueError, "progress"):
                budget.remaining(*progress)


if __name__ == "__main__":
    unittest.main()

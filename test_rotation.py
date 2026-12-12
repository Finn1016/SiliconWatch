import unittest

from catalog import rotation
from main import config, ROOT


class Rotation(unittest.TestCase):
    def test_schedule(self):
        core=config(ROOT/"watch.toml")
        full=rotation(core,ROOT,"full",8)["watch"]
        self.assertEqual(len(full),112)
        self.assertEqual(len({w["sku"] for w in full}),112)
        batches=[rotation(core,ROOT,"rotate",hour)["watch"] for hour in [8,14,20,23]]
        self.assertEqual({w["sku"] for batch in batches for w in batch},{w["sku"] for w in full})
        for batch in batches:
            self.assertLess(len(batch),55)
            for w in batch:
                self.assertEqual(sum(i["group"]==w["group"] for i in batch),
                                 sum(i["group"]==w["group"] for i in full))
            urls={w["url"] for w in batch}
            replay=rotation(core,ROOT,"full",8,urls)
            self.assertEqual({w["url"] for w in replay["watch"]},urls)

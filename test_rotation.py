import unittest
from collections import Counter
from datetime import datetime, time

from catalog import rotation
from main import config, planned_slot, ROOT


class Rotation(unittest.TestCase):
    def test_schedule(self):
        core=config(ROOT/"watch.toml")
        full=rotation(core,ROOT,"full")["watch"]
        self.assertEqual(len(full),112)
        self.assertEqual(len({w["sku"] for w in full}),112)
        fixed={w["sku"] for w in core["watch"]}
        hits=Counter()
        assigned={}
        for slot in range(1,5):
            batch=rotation(core,ROOT,"rotate",slot)["watch"]
            self.assertEqual(len(batch),37)
            for w in batch:
                hits[w["sku"]]+=1
                if w["sku"] not in fixed:
                    key=w["category"],w["group"]
                    self.assertEqual(assigned.setdefault(key,slot),slot)
            urls={w["url"] for w in batch}
            replay=rotation(core,ROOT,"full",urls=urls)
            self.assertEqual({w["url"] for w in replay["watch"]},urls)
        self.assertEqual(hits,{w["sku"]:4 if w["sku"] in fixed else 1 for w in full})

    def test_slot_boundaries(self):
        for h,m,slot in [(0,1,4),(8,9,4),(8,10,1),(14,0,1),(14,9,1),
                         (14,10,2),(20,12,3),(23,11,4)]:
            self.assertEqual(planned_slot({},datetime(2026,12,13,h,m))[0],slot)
        self.assertEqual(planned_slot({},datetime(2026,12,13,14,12),1),(1,time(8,10)))

    def test_custom_schedule(self):
        settings={"slot_times":[time(7),time(13,59),time(19),time(22)]}
        now=datetime(2026,12,13,14,1)
        self.assertEqual(planned_slot(settings,now),(2,time(13,59)))
        with self.assertRaises(ValueError):
            planned_slot({"slot_times":[time(8)]*4},now)

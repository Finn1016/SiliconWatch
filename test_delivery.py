from io import StringIO
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path

from delivery import bundle


class Delivery(TestCase):
    @patch("delivery.ZipFile")
    def test_only_this_report(self, z):
        with patch.object(Path,"is_file",return_value=True):
            bundle(Path("reports/000001-abc.html"))
        args=z.return_value.__enter__.return_value.write.call_args_list
        self.assertEqual(len(args),6)
        z.return_value.__enter__.return_value.writestr.assert_not_called()
        self.assertIn("000001-abc-groups.csv",[a.args[1] for a in args])
        self.assertEqual(args[0].args[1],"index.html")
        self.assertTrue(all(x.args[0].name.startswith("000001-abc") for x in args))

    @patch("delivery.ZipFile")
    def test_missing_candidates(self,z):
        with patch.object(Path,"is_file",lambda p:not p.name.endswith("-candidates.html")), \
             patch("sys.stderr",new_callable=StringIO) as errors:
            bundle("reports/test.html")
        name,message=z.return_value.__enter__.return_value.writestr.call_args.args
        self.assertEqual(name,"missing.txt")
        self.assertEqual(message,errors.getvalue())
        self.assertIn("test-candidates.html",message)
        self.assertNotIn("groups.csv",message)

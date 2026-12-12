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
        self.assertEqual(len(args),5)
        self.assertEqual(args[0].args[1],"index.html")
        self.assertTrue(all(x.args[0].name.startswith("000001-abc") for x in args))

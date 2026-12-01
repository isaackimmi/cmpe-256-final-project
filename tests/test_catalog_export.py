"""Build-tool test: publication safety; requires the catalog-build dependencies."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.build_tripworld_catalog import publish_validated


class CatalogExportTests(unittest.TestCase):
    def test_failed_validation_preserves_previous_database(self):
        with tempfile.TemporaryDirectory() as directory:
            final = Path(directory)/'destinations.sqlite'
            temporary = Path(directory)/'new.building'
            final.write_bytes(b'previous validated artifact')
            temporary.write_bytes(b'unvalidated artifact')
            with patch('scripts.build_tripworld_catalog.subprocess.run',
                       side_effect=subprocess.CalledProcessError(1,['verify'])):
                with self.assertRaises(subprocess.CalledProcessError):
                    publish_validated(temporary,final,['verify'])
            self.assertEqual(final.read_bytes(),b'previous validated artifact')
            self.assertFalse(temporary.exists())


if __name__=='__main__':
    unittest.main()

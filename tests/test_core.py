import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app

class Tests(unittest.TestCase):
    def test_scan_subdirs(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"sub").mkdir()
            (root/"sub"/"scan.PDF").write_bytes(b"%PDF-")
            (root/"sub"/"scan.txt").write_text("nothing")
            self.assertEqual(list(app.scan_pdfs(root)),[root/"sub"/"scan.PDF"])

    def test_backup_cannot_overlap(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"cloud"
            root.mkdir()
            with self.assertRaises(ValueError):
                app.check_paths(root,root/"backup")
            with self.assertRaises(ValueError):
                app.check_paths(root,Path(d))

    def test_backup_original(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"cloud"
            root.mkdir()
            original=root/"test.pdf"
            original.write_bytes(b"%PDF-original")
            target=app.backup_pdf(original,root,Path(d)/"backups")
            self.assertEqual(target.read_bytes(),b"%PDF-original")

    def test_signature_updates(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"test.pdf"
            p.write_bytes(b"%PDF-original")
            one=app.signature(p)
            p.write_bytes(b"%PDF-newlarger")
            self.assertNotEqual(one,app.signature(p))

if __name__=="__main__":
    unittest.main()

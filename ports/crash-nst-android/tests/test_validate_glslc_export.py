import hashlib, json, os, sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_glslc_export import REQUIRED, TITLE_ID, ExportError, extract_verified, validate_archive

class ExportValidationTests(unittest.TestCase):
    def make_zip(self, root, title_id=TITLE_ID, corrupt_hash=False, missing=None):
        files = {}
        for name in REQUIRED:
            payload = b"synthetic-test-payload:" + name.encode()
            data = bytearray(0x48 + len(payload))
            data[:4] = bytes.fromhex("91688619")
            data[0x44:0x48] = len(data).to_bytes(4, "little")
            data[0x48:] = payload
            files[name] = bytes(data)
        if missing:
            files.pop(missing)
        entries = []
        for name, data in files.items():
            digest = hashlib.sha256(data).hexdigest()
            entries.append({"name": name, "size_bytes": len(data), "sha256": "0" * 64 if corrupt_hash else digest})
        manifest = {"schema_version": 1, "title_id": title_id, "files": entries}
        path = root / "capture.zip"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest))
            for name, data in files.items():
                zf.writestr(name, data)
        return path

    def test_valid_archive(self):
        with tempfile.TemporaryDirectory() as td:
            result = validate_archive(self.make_zip(Path(td)))
            self.assertEqual(result["title_id"], TITLE_ID)
            self.assertEqual(set(result["files"]), REQUIRED)

    def test_wrong_title_id_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ExportError):
                validate_archive(self.make_zip(Path(td), title_id="0100000000000000"))

    def test_hash_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ExportError):
                validate_archive(self.make_zip(Path(td), corrupt_hash=True))

    def test_missing_capture_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ExportError):
                validate_archive(self.make_zip(Path(td), missing=sorted(REQUIRED)[0]))

    def test_invalid_glslc_header_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = self.make_zip(root)
            with zipfile.ZipFile(path, "r") as zf:
                manifest = json.loads(zf.read("manifest.json"))
                files = {name: zf.read(name) for name in REQUIRED}
            bad_name = sorted(REQUIRED)[0]
            files[bad_name] = b"not-a-glslc" + files[bad_name][11:]
            entries = []
            for name, data in files.items():
                entries.append({"name": name, "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            manifest["files"] = entries
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("manifest.json", json.dumps(manifest))
                for name, data in files.items(): zf.writestr(name, data)
            with self.assertRaises(ExportError): validate_archive(path)

    def test_extract_only_after_validation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out = root / "captures"
            extract_verified(self.make_zip(root), out)
            self.assertEqual({p.name for p in out.iterdir()}, REQUIRED)

    def test_conflict_preflight_prevents_partial_install(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            archive = self.make_zip(root)
            out = root / "captures"
            out.mkdir()
            second = sorted(REQUIRED)[1]
            (out / second).write_bytes(b"different existing capture")
            with self.assertRaises(ExportError):
                extract_verified(archive, out)
            self.assertFalse((out / sorted(REQUIRED)[0]).exists())

    def test_symbolic_link_destination_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            archive = self.make_zip(root)
            real = root / "real"
            real.mkdir()
            link = root / "linked"
            try:
                link.symlink_to(real, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("directory symlinks are unavailable")
            with self.assertRaises(ExportError):
                extract_verified(archive, link)

    def test_symbolic_link_capture_target_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            archive = self.make_zip(root)
            out = root / "captures"
            out.mkdir()
            target = out / sorted(REQUIRED)[0]
            outside = root / "outside"
            outside.write_bytes(b"keep")
            try:
                target.symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("file symlinks are unavailable")
            with self.assertRaises(ExportError):
                extract_verified(archive, out)
            self.assertEqual(outside.read_bytes(), b"keep")

if __name__ == "__main__":
    unittest.main()

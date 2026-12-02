from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patches" / "droidplay-f9c4792"
JAVA = PATCH / "crash" / "LauncherShaderCaptures.java"
PATCHER = PATCH / "apply_patch.py"

class ShaderPatchContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.java = JAVA.read_text(encoding="utf-8")
        cls.patcher = PATCHER.read_text(encoding="utf-8")

    def test_patch_is_pinned_to_audited_upstream(self):
        self.assertIn("f9c4792d9a86ba67381562739c069f40d037943f", self.patcher)
        self.assertIn("98277ec6df05816028859829c6131c9066d1a2b0", self.patcher)
        self.assertIn("Refusing patch", self.patcher)

    def test_export_is_limited_to_crash_and_two_shader_names(self):
        self.assertIn('TITLE_ID = "0100D1B006744000"', self.java)
        self.assertIn('VERTEX = "5bd75993ec1facc2.glslc"', self.java)
        self.assertIn('PIXEL = "88e276f8d34c2fbc.glslc"', self.java)
        self.assertIn('if (g == null || !TITLE_ID.equalsIgnoreCase(g.id)) return null;', self.java)
        self.assertNotIn("listFiles()", self.java)
        self.assertIn("canonical.getName().equals(name)", self.java)

    def test_saf_contract_and_recreation_state(self):
        for value in (
            "Intent.ACTION_CREATE_DOCUMENT",
            "Intent.CATEGORY_OPENABLE",
            'setType("application/zip")',
            "putString(PREF, g.id)",
            "getString(PREF, null)",
            "ContentResolver().openOutputStream",
        ):
            if value == "ContentResolver().openOutputStream":
                self.assertIn("getContentResolver().openOutputStream", self.java)
            else:
                self.assertIn(value, self.java)

    def test_glslc_header_hash_and_size_are_checked(self):
        for value in (
            "SHA-256",
            "MAX_FILE_BYTES",
            "MAX_TOTAL_BYTES",
            "0x91",
            "0x68",
            "0x86",
            "0x19",
            "0x44",
            "GLSLC embedded length mismatch",
            "capture changed during export",
            "capture grew during export",
            "copied + n > capture.size",
        ):
            self.assertIn(value, self.java)

    def test_patch_uses_unique_upstream_integration_anchors(self):
        for anchor in (
            "    LauncherSaves saves; LauncherRemove remove;\\n",
            'games = new File(ext, "games"); internal = getFilesDir(); saves = new LauncherSaves(this); remove = new LauncherRemove(this);',
            "    @Override protected void onActivityResult(int req, int res, Intent data) { if (!saves.result(req, res, data)) super.onActivityResult(req, res, data); }",
            "        list.addView(saves.rows(game));",
        ):
            self.assertIn(anchor, self.patcher)
        self.assertIn("replace_once(", self.patcher)
        self.assertIn("expected one", self.patcher)
        for replacement in (
            "LauncherShaderCaptures shaderCaptures;",
            "shaderCaptures = new LauncherShaderCaptures(this);",
            "!saves.result(req, res, data) && !shaderCaptures.result(req, res, data)",
            "View shaderRows = shaderCaptures.rows(game); if (shaderRows != null) list.addView(shaderRows);",
        ):
            self.assertIn(replacement, self.patcher)

    def test_activity_result_dispatch_preserves_save_picker(self):
        self.assertIn("static final int EXPORT = 24", self.java)
        self.assertIn(
            "!saves.result(req, res, data) && !shaderCaptures.result(req, res, data)",
            self.patcher,
        )
        self.assertIn("if (request != EXPORT) return false;", self.java)

    def test_source_is_not_written_back_or_deleted(self):
        self.assertNotIn("FileOutputStream", self.java)
        self.assertNotIn("delete(", self.java)
        self.assertNotIn("DocumentsContract.deleteDocument", self.java)
        self.assertIn("Shader export failed", self.java)

if __name__ == "__main__":
    unittest.main()

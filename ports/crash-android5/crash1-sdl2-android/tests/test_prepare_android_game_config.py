import importlib.util
import tempfile
import unittest
from pathlib import Path
import tomllib


SCRIPT = Path(__file__).resolve().parents[1] / "prepare_android_game_config.py"
SPEC = importlib.util.spec_from_file_location("prepare_android_game_config", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class PrepareAndroidGameConfigTests(unittest.TestCase):
    def test_rewrites_all_host_paths_and_preserves_runtime_settings(self):
        source_text = """[binary]
path = "C:/private/build/Crash Bandicoot (USA).bin.boot.exe"

[disc]
exe_path = "C:/private/build/Crash Bandicoot (USA).bin.boot.exe"
cue_path = "C:/private/build/Crash Bandicoot (USA).cue"

[memory_init]
"0x80010000" = "0x12345678"

[bss_mirrors]
"0x80020000" = "0x80021000"

[timing]
fps = 60
"""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "crash_recomp.toml"
            destination = root / "assets" / "game.toml"
            source.write_text(source_text, encoding="utf-8")
            MODULE.prepare_config(source, destination)
            output_text = destination.read_text(encoding="utf-8")
            parsed = tomllib.loads(output_text)
            self.assertEqual(parsed["binary"]["path"], MODULE.ANDROID_EXE_PATH)
            self.assertEqual(parsed["disc"]["exe_path"], MODULE.ANDROID_EXE_PATH)
            self.assertEqual(parsed["disc"]["cue_path"], MODULE.ANDROID_CUE_PATH)
            self.assertEqual(parsed["memory_init"]["0x80010000"], "0x12345678")
            for key, value in MODULE.ANDROID_MEMORY_INIT.items():
                self.assertEqual(parsed["memory_init"][key], value)
            self.assertEqual(parsed["bss_mirrors"]["0x80020000"], "0x80021000")
            for key, value in MODULE.ANDROID_BSS_MIRRORS.items():
                self.assertEqual(parsed["bss_mirrors"][key], value)
            self.assertEqual(parsed["timing"]["fps"], 60)
            for key, value in MODULE.ANDROID_TIMING.items():
                self.assertEqual(parsed["timing"][key], value)
            self.assertNotIn("C:/private/build", output_text)

    def test_adds_disc_table_to_analyzer_output_that_has_only_binary_table(self):
        source_text = '''[binary]
path = "/private/build/Crash Bandicoot (USA).bin.boot.exe"

[memory_init]
"0x80010000" = "0x12345678"
'''
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "analyzer.toml"
            destination = root / "game.toml"
            source.write_text(source_text, encoding="utf-8")
            MODULE.prepare_config(source, destination)
            parsed = tomllib.loads(destination.read_text(encoding="utf-8"))
            self.assertEqual(parsed["binary"]["path"], MODULE.ANDROID_EXE_PATH)
            self.assertEqual(parsed["disc"]["exe_path"], MODULE.ANDROID_EXE_PATH)
            self.assertEqual(parsed["disc"]["cue_path"], MODULE.ANDROID_CUE_PATH)
            self.assertEqual(parsed["memory_init"]["0x80010000"], "0x12345678")
            for key, value in MODULE.ANDROID_MEMORY_INIT.items():
                self.assertEqual(parsed["memory_init"][key], value)
            for key, value in MODULE.ANDROID_BSS_MIRRORS.items():
                self.assertEqual(parsed["bss_mirrors"][key], value)
            for key, value in MODULE.ANDROID_TIMING.items():
                self.assertEqual(parsed["timing"][key], value)

    def test_adds_all_runtime_tables_when_analyzer_emits_only_binary(self):
        source_text = "[binary]\npath = \"/private/Crash Bandicoot (USA).bin.boot.exe\"\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "analyzer.toml"
            destination = root / "game.toml"
            source.write_text(source_text, encoding="utf-8")
            MODULE.prepare_config(source, destination)
            parsed = tomllib.loads(destination.read_text(encoding="utf-8"))
            self.assertEqual(parsed["memory_init"], MODULE.ANDROID_MEMORY_INIT)
            self.assertEqual(parsed["bss_mirrors"], MODULE.ANDROID_BSS_MIRRORS)
            self.assertEqual(parsed["timing"], MODULE.ANDROID_TIMING)

    def test_rejects_conflicting_required_bss_mirror(self):
        source_text = "[binary]\npath = \"/private/game.exe\"\n\n[bss_mirrors]\ncd_sync_byte = \"0x80000000\"\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "analyzer.toml"
            destination = root / "game.toml"
            source.write_text(source_text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "conflicts with the required Android runtime value"):
                MODULE.prepare_config(source, destination)
            self.assertFalse(destination.exists())

    def test_rejects_conflicting_cd_command_mirror(self):
        source_text = (
            '[binary]\npath = "/private/game.exe"\n\n'
            '[bss_mirrors]\ncd_command_byte = "0x80000000"\n'
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "analyzer.toml"
            destination = root / "game.toml"
            source.write_text(source_text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "conflicts with the required Android runtime value"):
                MODULE.prepare_config(source, destination)
            self.assertFalse(destination.exists())

    def test_rejects_conflicting_required_runtime_mapping(self):
        source_text = "[binary]\npath = \"/private/game.exe\"\n\n[memory_init]\n\"0x80055864\" = \"0xDEADBEEF\"\n"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "analyzer.toml"
            destination = root / "game.toml"
            source.write_text(source_text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "conflicts with the required Android runtime value"):
                MODULE.prepare_config(source, destination)
            self.assertFalse(destination.exists())

    def test_fails_closed_when_binary_table_is_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "bad.toml"
            destination = root / "out.toml"
            source.write_text('name = "not an analyzer config"\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"must contain \[binary\].path"):
                MODULE.prepare_config(source, destination)
            self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()

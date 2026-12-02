#!/usr/bin/env python3
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
HORIZON_REV = "68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29"
MIXINS_REV = "a2af5c0dd4117d51ecd70066ba7a00b4a2c10dab"
MIXINS_REPO = "https://github.com/horizon-rust/horizon-mixins"

def run(command, cwd=None):
    print("+", " ".join(map(str, command)), flush=True)
    subprocess.run([str(x) for x in command], cwd=cwd, check=True)

def install_mixins():
    cargo = shutil.which("cargo")
    if not cargo:
        raise SystemExit("Rust/Cargo is required. Install Rust first.")
    root = ROOT / ".build/horizon-mixins"
    executable = root / "bin" / ("horizon-mixins.exe" if os.name == "nt" else "horizon-mixins")
    marker = root / ".pinned-revision"
    marker_value = MIXINS_REV + "\n" + "12510e0e885d1250acfc164b8f9bb2e0d4aa2f6a"
    if executable.is_file() and marker.is_file() and marker.read_text(encoding="utf-8") == marker_value:
        return executable
    rustup = shutil.which("rustup")
    if rustup:
        run([rustup, "toolchain", "install", "1.95.0"])
        cargo_command = [cargo, "+1.95.0"]
    else:
        cargo_command = [cargo]
    source_root = ROOT / ".build/horizon-mixins-source"
    run([sys.executable, ROOT / "scripts/restore_horizon_mixins_source.py", "--out", source_root])
    run([*cargo_command, "install", "--locked", "--path",
         source_root / "crates/horizon-mixins-cli", "--root", root, "--force", "horizon-mixins-cli"])
    if not executable.is_file():
        raise SystemExit(f"Pinned horizon-mixins binary was not created: {executable}")
    root.mkdir(parents=True, exist_ok=True)
    marker.write_text(marker_value, encoding="utf-8")
    return executable

def verify_source(source):
    hooks = source / "crates/horizon-client/src/game/native_hooks.rs"
    build = source / "tools/android_build.py"
    if not hooks.is_file() or not build.is_file():
        raise SystemExit("The selected folder is not a complete Horizon 0.7.8 source tree.")
    text = hooks.read_text(encoding="utf-8")
    marker = "pub(crate) const NATIVE_HOOKS_API: u32 = 80;"
    if marker not in text:
        raise SystemExit("The source does not expose native hooks API 80; refusing to apply this port.")
    git = shutil.which("git")
    if git and (source / ".git").exists():
        revision = subprocess.check_output([git, "rev-parse", "HEAD"], cwd=source, text=True).strip()
        if revision != HORIZON_REV:
            raise SystemExit(f"Wrong Horizon revision: {revision}. Expected {HORIZON_REV} (v0.7.8).")
    else:
        marker = source / ".horizon-revision"
        if not marker.is_file() or marker.read_text(encoding="utf-8").strip() != HORIZON_REV:
            raise SystemExit("Use a git checkout at the exact v0.7.8 commit, or add a verified .horizon-revision marker.")

def verify_jade_compatibility(jade_source):
    import json
    import re

    native_path = jade_source / "horizon-native.json"
    manifest_path = jade_source / "mixins/jade/horizon-mixin.toml"
    if not native_path.is_file() or not manifest_path.is_file():
        raise SystemExit("The selected Jade source is incomplete.")

    native = json.loads(native_path.read_text(encoding="utf-8"))
    manifest = manifest_path.read_text(encoding="utf-8")
    revision_match = re.search(r'^horizon_revision\s*=\s*"([0-9a-f]+)"', manifest, re.MULTILINE)
    manifest_revision = revision_match.group(1) if revision_match else "missing"
    native_revision = native.get("horizon", "missing")
    native_hooks = native.get("hooks", "missing")

    if manifest_revision != HORIZON_REV or native_revision != HORIZON_REV or native_hooks != 80:
        raise SystemExit(
            "Jade is not compatible with the pinned Horizon 0.7.8 source. "
            f"Jade manifest revision={manifest_revision}, native revision={native_revision}, "
            f"hooks API={native_hooks}; required revision={HORIZON_REV}, hooks API=80. "
            "Do not rewrite Jade metadata or force-apply hooks: its Rust source uses newer Horizon APIs. "
            "Port Jade's implementation to Horizon 0.7.8 before building."
        )


def expose_pinned_jade_hooks(source):
    import json

    registry_path = source / "native-hooks.json"
    native_hooks = source / "crates/horizon-client/src/game/native_hooks.rs"
    if not registry_path.is_file() or not native_hooks.is_file():
        raise SystemExit("Horizon native hook registry or implementation file is missing.")

    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    if not isinstance(registry.get("hooks"), list):
        raise SystemExit("Unexpected Horizon native-hooks.json schema.")

    fragments = [
        "screen_mouse_scrolled.json",
        "screen_key_input.json",
        "client_resources_reloaded.json",
        "native_perform_console_command.json",
    ]
    known = {item.get("name") for item in registry["hooks"]}
    implementation = native_hooks.read_text(encoding="utf-8")
    additions = []
    for filename in fragments:
        path = source / "tools/native-hook-fragments" / filename
        if not path.is_file():
            raise SystemExit(f"Missing pinned Horizon hook fragment: {path}")
        fragment = json.loads(path.read_text(encoding="utf-8"))
        for hook in fragment.get("hooks", []):
            name = hook.get("name")
            target = hook.get("target", "")
            method = target.rsplit("::", 1)[-1]
            if not name or not method or method not in implementation:
                raise SystemExit(f"Jade hook implementation is absent in pinned Horizon: {name}")
            if name not in known:
                hook["version"] = int(hook.get("version", 1))
                additions.append(hook)
                known.add(name)

    if additions:
        registry["hooks"].extend(additions)
        registry_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    print("Pinned Horizon hook registry: added " + ", ".join(x["name"] for x in additions), flush=True)


def copy_prepared_data(source, stage):
    prepared = source / ".local/horizon-client"
    if prepared.is_dir():
        destination = stage / ".local/horizon-client"
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(prepared, destination, dirs_exist_ok=True)
    controls = source / ".local/android/bedrock-controls.zip"
    if controls.is_file():
        destination = stage / ".local/android/bedrock-controls.zip"
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(controls, destination)

def patch_android_cpal_manifest(source):
    # CPAL 0.16 switched Android from Oboe to direct AAudio and therefore
    # requires API 26. PavoHorizon still targets API 22, so retain CPAL 0.15.3:
    # its Oboe backend falls back to OpenSL ES on older Android releases.
    manifests = [
        (source / "crates/horizon-client-render/Cargo.toml",
         'cpal = { version = "0.16", optional = true }',
         'cpal = { version = "0.15.3", optional = true }'),
        (source / "crates/horizon-dualsense/Cargo.toml",
         'cpal = "0.16"',
         'cpal = "0.15.3"'),
    ]
    for manifest, old, new in manifests:
        content = manifest.read_text(encoding="utf-8")
        content = replace_once_or_already(
            content, old, new, f"CPAL Android API-22-compatible version in {manifest}"
        )
        manifest.write_text(content, encoding="utf-8")
    print("Android audio: CPAL 0.15.3 / Oboe selected for API-22 compatibility in both consumers.", flush=True)


def patch_android_mod_bundle_cpal(bundle):
    # The bundled Simple Voice Chat client also uses CPAL. Keep the Android
    # bundle aligned with Horizon's API-22-compatible lockfile; do not alter
    # the repository's desktop/dev dependency manifest.
    manifest = bundle / "crates/svc_client/Cargo.toml"
    content = manifest.read_text(encoding="utf-8")
    content = replace_once_or_already(
        content, 'cpal = "0.16"', 'cpal = "0.15.3"',
        "Simple Voice Chat Android CPAL dependency",
    )
    manifest.write_text(content, encoding="utf-8")
    print("Android mod bundle: Simple Voice Chat uses CPAL 0.15.3.", flush=True)


def patch_android_microphone(stage):
    manifest = stage / "packaging/android/AndroidManifest.xml"
    text = manifest.read_text(encoding="utf-8")
    permission = '    <uses-permission android:name="android.permission.RECORD_AUDIO" />'
    if "android.permission.RECORD_AUDIO" not in text:
        needle = '    <uses-permission android:name="android.permission.INTERNET" />'
        if needle not in text:
            raise SystemExit("Could not locate the INTERNET permission in AndroidManifest.xml.")
        text = text.replace(needle, needle + "\n" + permission)
    feature = '    <uses-feature android:name="android.hardware.microphone" android:required="false" />'
    if "android.hardware.microphone" not in text:
        needle = '    <uses-feature android:name="android.hardware.touchscreen" android:required="false" />'
        if needle not in text:
            raise SystemExit("Could not locate the touchscreen feature in AndroidManifest.xml.")
        text = text.replace(needle, needle + "\n" + feature)
    manifest.write_text(text, encoding="utf-8")

    java = stage / "packaging/android/java/dev/horizon/android/HorizonActivity.java"
    source = ROOT / "android/HorizonActivity.java"
    if not source.is_file():
        raise SystemExit(f"Missing microphone permission adapter: {source}")
    shutil.copy2(source, java)

def replace_once_or_already(text, old, new, label):
    old_count = text.count(old)
    new_count = text.count(new)
    if old_count == 1 and new_count == 0:
        return text.replace(old, new, 1)
    if old_count == 0 and new_count == 1:
        return text
    raise SystemExit(
        f"Could not uniquely locate {label} (old={old_count}, already-patched={new_count})."
    )


def patch_android_identity(stage):
    import re

    manifest = stage / "packaging/android/AndroidManifest.xml"
    manifest_text = manifest.read_text(encoding="utf-8")
    manifest_text = replace_once_or_already(
        manifest_text,
        'android:label="Horizon Android"',
        'android:label="PavoHorizon"',
        "Android application label",
    )
    manifest.write_text(manifest_text, encoding="utf-8")

    gradle = stage / "packaging/android/build.gradle"
    gradle_text = gradle.read_text(encoding="utf-8")
    old_app_id = "applicationId providers.gradleProperty('appId').getOrElse('dev.horizon.android')"
    new_app_id = "applicationId providers.gradleProperty('appId').getOrElse('com.ale5is.pavohorizon')"
    gradle_text = replace_once_or_already(
        gradle_text, old_app_id, new_app_id, "default Android application ID"
    )
    old_version_code = "versionCode providers.gradleProperty('devVersionCode').getOrElse('30').toInteger()"
    new_version_code = "versionCode providers.gradleProperty('pavoVersionCode').getOrElse('31').toInteger()"
    old_version_name = "versionName '0.7.8' + (providers.gradleProperty('devVersionCode').isPresent() ? '-dev.' + providers.gradleProperty('devBuild').get() : '')"
    new_version_name = "versionName providers.gradleProperty('pavoVersionName').getOrElse('1.0.0')"
    gradle_text = replace_once_or_already(
        gradle_text, old_version_code, new_version_code, "Android version code"
    )
    gradle_text = replace_once_or_already(
        gradle_text, old_version_name, new_version_name, "Android version name"
    )
    gradle.write_text(gradle_text, encoding="utf-8")

    android_build = stage / "tools/android_build.py"
    build_text = android_build.read_text(encoding="utf-8")
    old_check_arg = "*(['--app-id', 'dev.horizon.android.dev'] if args.dev_build else [])"
    new_check_arg = "*(['--app-id', 'dev.horizon.android.dev'] if args.dev_build else ['--app-id', 'com.ale5is.pavohorizon'])"
    build_text = replace_once_or_already(
        build_text, old_check_arg, new_check_arg, "upstream Android package audit argument"
    )
    android_build.write_text(build_text, encoding="utf-8")

    checker = stage / "tools/check_android_release.py"
    checker_text = checker.read_text(encoding="utf-8")
    old_default = "def audit(path, aapt2, public=False, app_id='dev.horizon.android'):"
    new_default = "def audit(path, aapt2, public=False, app_id='com.ale5is.pavohorizon'):"
    old_choices = "parser.add_argument('--app-id', choices=['dev.horizon.android', 'dev.horizon.android.dev'], default='dev.horizon.android')"
    new_choices = "parser.add_argument('--app-id', choices=['dev.horizon.android', 'dev.horizon.android.dev', 'com.ale5is.pavohorizon'], default='com.ale5is.pavohorizon')"
    checker_text = replace_once_or_already(
        checker_text, old_default, new_default, "Android release audit default package ID"
    )
    checker_text = replace_once_or_already(
        checker_text, old_choices, new_choices, "Android release audit CLI package choices"
    )
    checker.write_text(checker_text, encoding="utf-8")

    print("Android identity: label=PavoHorizon, applicationId=com.ale5is.pavohorizon; release audit aligned; Gradle project name preserved for upstream build compatibility.", flush=True)




def patch_android_api22_compatibility(stage):
    # Horizon 0.7.8 defaults ARM64 to API 28 and legacy ARMv7 to API 27.
    # PavoHorizon's Android 5.1 target requires API 22 for both the NDK
    # compiler target and the packaged manifest.
    android_build = stage / "tools/android_build.py"
    build_text = android_build.read_text(encoding="utf-8")
    old_floor = "    # NDK spells the ARMv7 compiler triple differently from Rust. Android 8.1\n    # is the legacy build's floor; the modern builds keep their existing floor."
    new_floor = "    # NDK spells the ARMv7 compiler triple differently from Rust.\n    # PavoHorizon targets Android 5.1 (API 22) on ARMv7 and ARM64."
    old_min_sdk = "    min_sdk = 27 if legacy else 28"
    new_min_sdk = "    min_sdk = 22"
    # The pinned upstream comment is documentation only and may be changed by
    # upstream without changing the actual SDK policy. The assignment is the
    # authoritative patch point; do not fail the Android build because a comment
    # differs. Accept an already-patched assignment for idempotent reruns.
    floor_count = build_text.count(old_min_sdk)
    if floor_count == 1:
        build_text = build_text.replace(old_min_sdk, new_min_sdk, 1)
    elif floor_count == 0 and new_min_sdk not in build_text:
        raise SystemExit(
            "Could not locate Horizon's min_sdk assignment "
            f"(expected {old_min_sdk!r} or already-patched {new_min_sdk!r})."
        )
    elif floor_count > 1:
        raise SystemExit("Horizon min_sdk assignment is ambiguous; refusing to patch.")
    if build_text.count(old_floor) == 1:
        build_text = build_text.replace(old_floor, new_floor, 1)
    android_build.write_text(build_text, encoding="utf-8")

    gradle = stage / "packaging/android/build.gradle"
    gradle_text = gradle.read_text(encoding="utf-8")
    old_gradle_floor = "minSdk providers.gradleProperty('minSdk').getOrElse('28').toInteger()"
    new_gradle_floor = "minSdk providers.gradleProperty('minSdk').getOrElse('22').toInteger()"
    gradle_text = replace_once_or_already(
        gradle_text, old_gradle_floor, new_gradle_floor, "Android Gradle minimum SDK fallback"
    )

    old_key_password = "            keyPassword 'android'"
    new_key_password = (
        "            keyPassword 'android'\n"
        "            enableV1Signing true\n"
        "            enableV2Signing true\n"
    )
    if gradle_text.count(new_key_password) == 1 and gradle_text.count(old_key_password) == 1:
        pass  # Already patched; old_key_password is the first line of the new block.
    elif gradle_text.count(old_key_password) == 1 and gradle_text.count(new_key_password) == 0:
        gradle_text = gradle_text.replace(old_key_password, new_key_password, 1)
    else:
        raise SystemExit("Could not uniquely locate the persistent Android signing configuration.")
    gradle.write_text(gradle_text, encoding="utf-8")
    print("Android compatibility: minSdk=22 and persistent APK v1+v2 signing enabled.", flush=True)

def write_pavo_launcher_icon(path):
    import struct
    import zlib

    size = 192
    pixels = bytearray()
    dark = (22, 24, 31, 255)
    light = (236, 237, 243, 255)
    muted = (236, 237, 243, 92)
    accent = (154, 134, 255, 255)

    def inside_round_tile(x, y):
        radius = 42
        cx = min(max(x, radius), size - radius - 1)
        cy = min(max(y, radius), size - radius - 1)
        return (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2

    def in_p(x, y):
        stem = 55 <= x < 78 and 39 <= y < 153
        top = 78 <= x < 128 and 39 <= y < 62
        right = 128 <= x < 151 and 62 <= y < 96
        middle = 78 <= x < 128 and 96 <= y < 119
        return stem or top or right or middle

    for y in range(size):
        pixels.append(0)
        for x in range(size):
            if not inside_round_tile(x, y):
                pixels.extend((0, 0, 0, 0))
                continue
            color = dark
            if in_p(x, y):
                color = light if y < 96 else muted
            if 0 <= y < 12:
                color = accent
            pixels.extend(color)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(pixels), 9))
    png += chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def patch_android_launcher_branding(stage):
    launcher = stage / "crates/horizon-client/src/android/launcher_pages.rs"
    source = launcher.read_text(encoding="utf-8")

    replacements = [
        (
            '    StarlingDownload,\n',
            '',
            "StarlingDownload action",
        ),
        (
            '''                ui.text(
                    Face::SemiBold,
                    15.0,
                    content_x + 22.0,
                    card_y + 84.0,
                    my3_text(),
                    "Horizon Android is becoming Starling",
                );
                let notice = "Some Horizon Android features are still being transferred and merged. Export your worlds through Android Files (SAF) before moving.";''',
            '''                ui.text(
                    Face::SemiBold,
                    15.0,
                    content_x + 22.0,
                    card_y + 84.0,
                    my3_text(),
                    "PavoHorizon para Android",
                );
                let notice = match self.catalog.config.language.as_str() {
                    "es_es" => "Tu instancia de PavoHorizon está lista. Puedes exportar tus mundos desde Archivos de Android (SAF) cuando lo necesites.",
                    "pt_br" => "Sua instância do PavoHorizon está pronta. Você pode exportar seus mundos pelos Arquivos do Android (SAF) quando quiser.",
                    "fr_fr" => "Votre instance PavoHorizon est prête. Vous pouvez exporter vos mondes depuis les fichiers Android (SAF) à tout moment.",
                    "it_it" => "La tua istanza PavoHorizon è pronta. Puoi esportare i tuoi mondi dai File Android (SAF) quando vuoi.",
                    "de_de" => "Deine PavoHorizon-Instanz ist bereit. Du kannst deine Welten jederzeit über Android-Dateien (SAF) exportieren.",
                    "ja_jp" => "PavoHorizon の準備ができました。Android のファイル (SAF) からいつでもワールドをエクスポートできます。",
                    "zh_cn" => "PavoHorizon 已准备就绪。你可以随时通过 Android 文件 (SAF) 导出世界。",
                    _ => "Your PavoHorizon instance is ready. You can export your worlds from Android Files (SAF) whenever you need.",
                };''',
            "Android launcher migration notice",
        ),
        (
            '        ui.horizon_logo(18.0, 12.0, 28.0);',
            '        ui.rounded(18.0, 12.0, 28.0, 28.0, 8.0, my3_accent());\n        ui.text(Face::SemiBold, 20.0, 24.0, 14.0, my3_on_accent(), "P");',
            "Replace Android launcher Horizon logo with P mark",
        ),
        (
            '        ui.text(Face::SemiBold, 16.0, 54.0, 10.0, my3_text(), "Horizon");',
            '        ui.text(Face::SemiBold, 16.0, 54.0, 10.0, my3_text(), "PavoHorizon");',
            "Android launcher top-left title",
        ),
        (
            '''        let version_line = format!("Android {}", crate::backend::VERSION);
        let fitted_version = ui.fit_text(Face::Regular, 11.0, &version_line, brand_w);
        ui.text(
            Face::Regular,
            11.0,
            54.0,
            30.0,
            my3_muted(),
            &fitted_version,
        );
''',
            '''        ui.text(Face::Regular, 11.0, 54.0, 30.0, my3_muted(), "1.0.0");
''',
            "Show PavoHorizon app version below wordmark",
        ),
        (
            '''                let migration_y = line_y + 24.0;
                let migration_w = (content_w - 52.0) * 0.5;
                button(
                    &mut ui,
                    &mut self.targets,
                    [content_x + 22.0, migration_y, migration_w, 34.0],
                    "Download Starling",
                    Action::StarlingDownload,
                    false,
                );
                button(
                    &mut ui,
                    &mut self.targets,
                    [
                        content_x + 30.0 + migration_w,
                        migration_y,
                        migration_w,
                        34.0,
                    ],
                    "Export worlds (SAF)",
                    Action::WorldFiles,
                    false,
                );''',
            '''                let migration_y = (line_y + 24.0).min(card_y + card_h - 40.0);
                let export_width = (content_w - 182.0).max(80.0);
                button(
                    &mut ui,
                    &mut self.targets,
                    [content_x + 22.0, migration_y, export_width, 34.0],
                    "Exportar mundos (SAF)",
                    Action::WorldFiles,
                    false,
                );
                let language_label = match self.catalog.config.language.as_str() {
                    "es_es" => "Español",
                    "pt_br" => "Português",
                    "fr_fr" => "Français",
                    "it_it" => "Italiano",
                    "de_de" => "Deutsch",
                    "ja_jp" => "日本語",
                    "zh_cn" => "简体中文",
                    _ => "English",
                };
                button(
                    &mut ui,
                    &mut self.targets,
                    [content_x + content_w - 140.0, migration_y, 118.0, 34.0],
                    language_label,
                    Action::CycleLanguage,
                    false,
                );''',
            "Android launcher migration buttons",
        ),
        (
            '''            Some(Action::StarlingDownload) => {
                if !crate::platform::open_url(
                    "https://github.com/JuanLuci/starling/releases/latest",
                ) {
                    self.catalog.status =
                        "Open github.com/JuanLuci/starling/releases to download Starling.".into();
                }
            }
''',
            '',
            "Starling download action handler",
        ),
        (
            '''                    "In Android Files, select a complete world folder, then Copy to a folder you choose. Keep Horizon Android installed until you verify your worlds in Starling."
                } else { "Open system Files > Horizon Android > Worlds. Copy complete world folders while the game is closed." }.into();''',
            '''                    "En Android Files, selecciona una carpeta de mundo completa y cópiala a la ubicación que prefieras."
                } else { "Abre Archivos > PavoHorizon > Worlds. Copia carpetas completas de mundos con el juego cerrado." }.into();''',
            "World export migration text",
        ),
        (
            '''                } else { "Open system Files > Horizon Android." }.into();''',
            '''                } else { "Abre Archivos del sistema > PavoHorizon." }.into();''',
            "Game files fallback label",
        ),
        (
            '''                "Exit Horizon Android?",''',
            '''                "Exit PavoHorizon?",''',
            "Exit confirmation title",
        ),
        (
            '''                    "Open the system Files app and choose Horizon Android.".into()''',
            '''                    "Open the system Files app and choose PavoHorizon.".into()''',
            "System Files fallback label",
        ),
        (
            '''                    "Reports are saved under Horizon Android > Reports.".into()''',
            '''                    "Reports are saved under PavoHorizon > Reports.".into()''',
            "Reports folder fallback label",
        ),
    ];

    for (old, new, label) in replacements:
        count = source.count(old)
        if count != 1:
            raise SystemExit(f"Could not uniquely locate {label} in pinned Horizon source (found {count}).")
        source = source.replace(old, new, 1)

    if "Starling" in source or "starling" in source:
        raise SystemExit("Starling references remain in the patched Android launcher source.")
    if "Horizon Android" in source:
        raise SystemExit("Old Horizon Android app branding remains in the patched launcher source.")

    launcher.write_text(source, encoding="utf-8")
    write_pavo_launcher_icon(stage / "packaging/android/res/drawable-nodpi/launcher_icon.png")
    print("Android launcher branding: PavoHorizon P icon; Starling migration/download entry removed; world export retained.", flush=True)


def patch_pavo_native_builds(source):
    launcher = source / "launcher" / "src"
    module_file = launcher / "native_mods.rs"
    module_dir = launcher / "native_mods"
    main_file = launcher / "main.rs"
    mods_page = launcher / "mods_page.rs"

    renamed_file = launcher / "pavo_native_builds.rs"
    renamed_dir = launcher / "pavo_native_builds"

    # ARM64 and ARMv7 are built sequentially from the same pinned source
    # checkout. The first pass renames/disables this module, so subsequent
    # passes must validate and reuse that already-patched state.
    if renamed_file.exists() or renamed_dir.exists():
        if not (renamed_file.is_file() and renamed_dir.is_dir() and main_file.is_file() and mods_page.is_file()):
            raise SystemExit("Pinned launcher Pavo Native Builds patch is only partially present.")
        module = renamed_file.read_text(encoding="utf-8")
        main = main_file.read_text(encoding="utf-8")
        page = mods_page.read_text(encoding="utf-8")
        if module.count("pub const ENABLED: bool = false;") != 1:
            raise SystemExit("Existing Pavo Native Builds module is not safely disabled.")
        if main.count("if !pavo_native_builds::ENABLED {") != 1:
            raise SystemExit("Existing Pavo Native Builds entry-point guard is missing or duplicated.")
        if page.count("if !pavo_native_builds::ENABLED {") != 1:
            raise SystemExit("Existing Pavo Native Builds UI guard is missing or duplicated.")
        remaining = [
            str(path) for path in (source / "launcher").rglob("*.rs")
            if "native_mods" in path.read_text(encoding="utf-8")
        ]
        if remaining:
            raise SystemExit("Old native_mods identifiers remain in launcher sources: " + ", ".join(remaining))
        print("Pavo Native Builds: existing disabled patch verified (idempotent rerun).", flush=True)
        return

    required = [module_file, module_dir, main_file, mods_page]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise SystemExit("Pinned launcher native-build sources are incomplete: " + ", ".join(missing))

    for path in (source / "launcher").rglob("*.rs"):
        text = path.read_text(encoding="utf-8")
        renamed = text.replace("native_mods", "pavo_native_builds")
        if renamed != text:
            path.write_text(renamed, encoding="utf-8")

    module_file.rename(renamed_file)
    module_dir.rename(renamed_dir)

    module = renamed_file.read_text(encoding="utf-8")
    anchor = "use std::process::{Command, Stdio};\n"
    if module.count(anchor) != 1:
        raise SystemExit("Could not locate Pavo Native Builds module imports.")
    module = module.replace(anchor, anchor + "\n/// Experimental native mod compilation is intentionally disabled for this port.\npub const ENABLED: bool = false;\n", 1)
    renamed_file.write_text(module, encoding="utf-8")

    main = main_file.read_text(encoding="utf-8")
    build_anchor = "    fn build_native(&mut self, anyway: bool) {\n"
    if main.count(build_anchor) != 1:
        raise SystemExit("Could not locate the native-build entry point in the launcher.")
    main = main.replace(
        build_anchor,
        build_anchor
        + '        if !pavo_native_builds::ENABLED {\n'
        + '            self.native_error = Some(tr("Pavo Native Builds is disabled in this version.").into());\n'
        + '            return;\n'
        + '        }\n',
        1,
    )
    main_file.write_text(main, encoding="utf-8")

    page = mods_page.read_text(encoding="utf-8")
    page_anchor = "    pub(super) fn native_build(&self, cx: &mut Context<Self>) -> Option<Div> {\n"
    if page.count(page_anchor) != 1:
        raise SystemExit("Could not locate the native-build launcher panel.")
    page = page.replace(
        page_anchor,
        page_anchor + "        if !pavo_native_builds::ENABLED {\n            return None;\n        }\n",
        1,
    )
    page = page.replace(
        'trf("Native build of {instance}", &name)',
        'trf("Pavo Native Builds · {instance}", &name)',
        1,
    )
    mods_page.write_text(page, encoding="utf-8")

    remaining = []
    for path in (source / "launcher").rglob("*.rs"):
        if "native_mods" in path.read_text(encoding="utf-8"):
            remaining.append(str(path))
    if remaining:
        raise SystemExit("Old native_mods identifiers remain in launcher sources: " + ", ".join(remaining))

    print("Pavo Native Builds: module renamed; UI hidden and build entry point blocked (ENABLED=false).", flush=True)


def patch_android_language(stage):
    import json

    catalog = stage / "crates/horizon-client/src/android/catalog.rs"
    source = catalog.read_text(encoding="utf-8")
    anchor = "    pub server: String,\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not locate Android launcher language config field.")
    source = source.replace(
        anchor,
        anchor
        + '    #[serde(default = "default_language")]\n    pub language: String,\n'
        + '    #[serde(default = "default_language_auto")]\n    pub language_auto: bool,\n',
        1,
    )
    anchor = "fn default_true() -> bool {\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not locate Android launcher config defaults.")
    language_defaults = """unsafe extern "C" {
    fn __system_property_get(name: *const std::ffi::c_char, value: *mut std::ffi::c_char) -> i32;
}

fn default_language_auto() -> bool { true }

fn android_system_property(name: &str) -> Option<String> {
    let key = std::ffi::CString::new(name).ok()?;
    let mut value = [0 as std::ffi::c_char; 92];
    let length = unsafe { __system_property_get(key.as_ptr(), value.as_mut_ptr()) };
    if length <= 0 {
        return None;
    }
    let bytes = unsafe {
        std::slice::from_raw_parts(value.as_ptr().cast::<u8>(), length as usize)
    };
    let result = String::from_utf8_lossy(bytes).trim().to_ascii_lowercase();
    if result.is_empty() { None } else { Some(result) }
}

fn default_language() -> String {
    for property in [
        "persist.sys.locale",
        "persist.sys.language",
        "ro.product.locale",
        "ro.product.locale.language",
    ] {
        let Some(locale) = android_system_property(property) else { continue };
        let language = locale.split(|c| c == '-' || c == '_').next().unwrap_or("");
        let code = match language {
            "es" => "es_es", "pt" => "pt_br", "fr" => "fr_fr",
            "it" => "it_it", "de" => "de_de", "ja" => "ja_jp",
            "zh" => "zh_cn", "en" => "en_us", _ => continue,
        };
        return code.into();
    }
    "en_us".into()
}

"""
    source = source.replace(anchor, language_defaults + anchor, 1)
    anchor = "        let mut config: Self = serde_json::from_value(value.clone()).unwrap_or_default();\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not locate Android launcher config loading.")
    source = source.replace(
        anchor,
        anchor
        + """        if config.language_auto {
            config.language = default_language();
        }
        let options_path = config.game_home(home).join("options.txt");
        let mut game_settings = horizon_client::settings::Settings::load(&options_path);
        if game_settings.language != config.language {
            game_settings.language = config.language.clone();
            let _ = game_settings.save(&options_path);
        }
""",
        1,
    )
    catalog.write_text(source, encoding="utf-8")

    account_translations = {
    "es": {
        "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.": "El inicio de sesión de Microsoft llegará próximamente. Mientras tanto, puedes jugar sin conexión: funcionan el modo individual, la LAN y los servidores en modo offline.",
        "This account doesn't own Minecraft: Java Edition.": "Esta cuenta no tiene Minecraft: Java Edition.",
        "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.": "Esta cuenta todavía no tiene un perfil de Minecraft. Crea uno en minecraft.net y vuelve a iniciar sesión.",
        "The Microsoft account now has another Minecraft profile. Sign in again.": "La cuenta Microsoft ahora tiene otro perfil de Minecraft. Vuelve a iniciar sesión.",
        "Your Microsoft sign-in expired. Sign in again.": "Tu inicio de sesión de Microsoft caducó. Vuelve a iniciar sesión.",
        "Sign-in was declined in the browser.": "Se rechazó el inicio de sesión en el navegador.",
        "The sign-in code expired. Start again.": "El código de inicio de sesión caducó. Vuelve a empezar.",
        "The sign-in code was not recognised. Start again.": "No se reconoció el código de inicio de sesión. Vuelve a empezar.",
        "Microsoft refused this launcher's app registration (client ID).": "Microsoft rechazó el registro de la aplicación de este launcher (ID de cliente).",
        "Microsoft sign-in failed.": "Falló el inicio de sesión de Microsoft.",
        "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.": "Esta cuenta Microsoft todavía no tiene un perfil de Xbox. Inicia sesión en xbox.com para crearlo y vuelve a intentarlo.",
        "Xbox Live is not available in your country or region.": "Xbox Live no está disponible en tu país o región.",
        "This account needs adult verification on xbox.com before it can play.": "Esta cuenta necesita una verificación de adulto en xbox.com antes de poder jugar.",
        "This is a child account: an adult has to add it to a Microsoft family first.": "Esta es una cuenta infantil: un adulto debe agregarla primero a una familia de Microsoft."
    },
    "pt-br": {
        "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.": "O login da Microsoft estará disponível em breve. Até lá, você pode jogar offline: modo solo, LAN e servidores offline funcionam.",
        "This account doesn't own Minecraft: Java Edition.": "Esta conta não possui Minecraft: Java Edition.",
        "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.": "Esta conta ainda não tem um perfil do Minecraft. Crie um em minecraft.net e entre novamente.",
        "The Microsoft account now has another Minecraft profile. Sign in again.": "A conta Microsoft agora tem outro perfil do Minecraft. Entre novamente.",
        "Your Microsoft sign-in expired. Sign in again.": "Seu login da Microsoft expirou. Entre novamente.",
        "Sign-in was declined in the browser.": "O login foi recusado no navegador.",
        "The sign-in code expired. Start again.": "O código de acesso expirou. Comece novamente.",
        "The sign-in code was not recognised. Start again.": "O código de acesso não foi reconhecido. Comece novamente.",
        "Microsoft refused this launcher's app registration (client ID).": "A Microsoft recusou o registro do aplicativo deste launcher (ID do cliente).",
        "Microsoft sign-in failed.": "Falha no login da Microsoft.",
        "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.": "Esta conta Microsoft ainda não tem um perfil do Xbox. Entre em xbox.com para criá-lo e tente novamente.",
        "Xbox Live is not available in your country or region.": "O Xbox Live não está disponível no seu país ou região.",
        "This account needs adult verification on xbox.com before it can play.": "Esta conta precisa de verificação de adulto em xbox.com antes de jogar.",
        "This is a child account: an adult has to add it to a Microsoft family first.": "Esta é uma conta infantil: um adulto precisa adicioná-la primeiro a uma família Microsoft."
    },
    "fr": {
        "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.": "La connexion Microsoft sera bientôt disponible. En attendant, vous pouvez jouer hors ligne : solo, LAN et serveurs hors ligne fonctionnent.",
        "This account doesn't own Minecraft: Java Edition.": "Ce compte ne possède pas Minecraft: Java Edition.",
        "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.": "Ce compte n’a pas encore de profil Minecraft. Créez-en un sur minecraft.net, puis reconnectez-vous.",
        "The Microsoft account now has another Minecraft profile. Sign in again.": "Le compte Microsoft possède maintenant un autre profil Minecraft. Reconnectez-vous.",
        "Your Microsoft sign-in expired. Sign in again.": "Votre connexion Microsoft a expiré. Reconnectez-vous.",
        "Sign-in was declined in the browser.": "La connexion a été refusée dans le navigateur.",
        "The sign-in code expired. Start again.": "Le code de connexion a expiré. Recommencez.",
        "The sign-in code was not recognised. Start again.": "Le code de connexion n’a pas été reconnu. Recommencez.",
        "Microsoft refused this launcher's app registration (client ID).": "Microsoft a refusé l’enregistrement de l’application de ce launcher (ID client).",
        "Microsoft sign-in failed.": "Échec de la connexion Microsoft.",
        "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.": "Ce compte Microsoft n’a pas encore de profil Xbox. Connectez-vous sur xbox.com pour en créer un, puis réessayez.",
        "Xbox Live is not available in your country or region.": "Xbox Live n’est pas disponible dans votre pays ou votre région.",
        "This account needs adult verification on xbox.com before it can play.": "Ce compte nécessite une vérification par un adulte sur xbox.com avant de pouvoir jouer.",
        "This is a child account: an adult has to add it to a Microsoft family first.": "Il s’agit d’un compte enfant : un adulte doit d’abord l’ajouter à une famille Microsoft."
    },
    "de": {
        "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.": "Die Microsoft-Anmeldung kommt bald. Bis dahin kannst du offline spielen: Einzelspieler, LAN und Offline-Server funktionieren.",
        "This account doesn't own Minecraft: Java Edition.": "Dieses Konto besitzt Minecraft: Java Edition nicht.",
        "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.": "Dieses Konto hat noch kein Minecraft-Profil. Erstelle eines auf minecraft.net und melde dich erneut an.",
        "The Microsoft account now has another Minecraft profile. Sign in again.": "Das Microsoft-Konto hat jetzt ein anderes Minecraft-Profil. Bitte erneut anmelden.",
        "Your Microsoft sign-in expired. Sign in again.": "Deine Microsoft-Anmeldung ist abgelaufen. Bitte erneut anmelden.",
        "Sign-in was declined in the browser.": "Die Anmeldung wurde im Browser abgelehnt.",
        "The sign-in code expired. Start again.": "Der Anmeldecode ist abgelaufen. Starte erneut.",
        "The sign-in code was not recognised. Start again.": "Der Anmeldecode wurde nicht erkannt. Starte erneut.",
        "Microsoft refused this launcher's app registration (client ID).": "Microsoft hat die App-Registrierung dieses Launchers abgelehnt (Client-ID).",
        "Microsoft sign-in failed.": "Microsoft-Anmeldung fehlgeschlagen.",
        "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.": "Dieses Microsoft-Konto hat noch kein Xbox-Profil. Melde dich auf xbox.com an, um eines zu erstellen, und versuche es erneut.",
        "Xbox Live is not available in your country or region.": "Xbox Live ist in deinem Land oder deiner Region nicht verfügbar.",
        "This account needs adult verification on xbox.com before it can play.": "Dieses Konto benötigt vor dem Spielen eine Altersbestätigung auf xbox.com.",
        "This is a child account: an adult has to add it to a Microsoft family first.": "Dies ist ein Kinderkonto: Ein Erwachsener muss es zuerst einer Microsoft-Familie hinzufügen."
    },
    "ja": {
        "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.": "Microsoftサインインは近日対応予定です。それまではオフラインでプレイできます。シングルプレイ、LAN、オフラインサーバーが利用できます。",
        "This account doesn't own Minecraft: Java Edition.": "このアカウントはMinecraft: Java Editionを所有していません。",
        "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.": "このアカウントにはMinecraftプロフィールがありません。minecraft.netで作成してから再度サインインしてください。",
        "The Microsoft account now has another Minecraft profile. Sign in again.": "Microsoftアカウントに別のMinecraftプロフィールが設定されています。再度サインインしてください。",
        "Your Microsoft sign-in expired. Sign in again.": "Microsoftのサインインの有効期限が切れました。再度サインインしてください。",
        "Sign-in was declined in the browser.": "ブラウザーでサインインが拒否されました。",
        "The sign-in code expired. Start again.": "サインインコードの有効期限が切れました。最初からやり直してください。",
        "The sign-in code was not recognised. Start again.": "サインインコードが認識されませんでした。最初からやり直してください。",
        "Microsoft refused this launcher's app registration (client ID).": "Microsoftがこのランチャーのアプリ登録（クライアントID）を拒否しました。",
        "Microsoft sign-in failed.": "Microsoftのサインインに失敗しました。",
        "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.": "このMicrosoftアカウントにはXboxプロフィールがありません。xbox.comに一度サインインして作成し、再試行してください。",
        "Xbox Live is not available in your country or region.": "お住まいの国または地域ではXbox Liveを利用できません。",
        "This account needs adult verification on xbox.com before it can play.": "このアカウントでプレイするには、xbox.comで成人による確認が必要です。",
        "This is a child account: an adult has to add it to a Microsoft family first.": "これは子ども用アカウントです。大人が先にMicrosoftファミリーへ追加する必要があります。"
    },
    "zh": {
        "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.": "Microsoft 登录功能即将推出。在此之前可以离线游玩：单人、局域网和离线模式服务器均可使用。",
        "This account doesn't own Minecraft: Java Edition.": "此账户未拥有 Minecraft: Java Edition。",
        "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.": "此账户尚无 Minecraft 资料。请在 minecraft.net 创建资料后重新登录。",
        "The Microsoft account now has another Minecraft profile. Sign in again.": "Microsoft 账户现在关联了另一个 Minecraft 资料。请重新登录。",
        "Your Microsoft sign-in expired. Sign in again.": "Microsoft 登录已过期。请重新登录。",
        "Sign-in was declined in the browser.": "浏览器中的登录请求已被拒绝。",
        "The sign-in code expired. Start again.": "登录代码已过期。请重新开始。",
        "The sign-in code was not recognised. Start again.": "无法识别登录代码。请重新开始。",
        "Microsoft refused this launcher's app registration (client ID).": "Microsoft 拒绝了此启动器的应用注册（客户端 ID）。",
        "Microsoft sign-in failed.": "Microsoft 登录失败。",
        "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.": "此 Microsoft 账户尚无 Xbox 资料。请先登录 xbox.com 创建资料，然后重试。",
        "Xbox Live is not available in your country or region.": "Xbox Live 在你所在的国家或地区不可用。",
        "This account needs adult verification on xbox.com before it can play.": "此账户需要先在 xbox.com 完成成人验证才能进行游戏。",
        "This is a child account: an adult has to add it to a Microsoft family first.": "这是儿童账户：必须先由成年人将其添加到 Microsoft 家庭组。"
    }
}
    for locale, translations in account_translations.items():
        locale_file = stage / "launcher" / "lang" / f"{locale}.json"
        if not locale_file.is_file():
            raise SystemExit(f"Missing launcher locale file: {locale_file}")
        locale_data = json.loads(locale_file.read_text(encoding="utf-8"))
        locale_data.update(translations)
        locale_file.write_text(json.dumps(locale_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    core_lang = stage / "crates/horizon-client-core/src/lang.rs"
    core_source = core_lang.read_text(encoding="utf-8")
    bundled_anchor = '            _ => return None,\n'
    if core_source.count(bundled_anchor) != 1:
        raise SystemExit("Could not locate bundled Horizon language dispatch.")
    bundled_languages = ''.join(
        f'            "assets/horizon/lang/{code}.json" => include_str!("../../horizon-client/assets/horizon/lang/{code}.json"),\n'
        for code in ("pt_br", "fr_fr", "it_it", "de_de", "ja_jp")
    )
    core_source = core_source.replace(bundled_anchor, bundled_languages + bundled_anchor, 1)
    core_lang.write_text(core_source, encoding="utf-8")

    options_ui = stage / "crates/horizon-client-render/src/options_ui.rs"
    options_source = options_ui.read_text(encoding="utf-8")
    option_replacements = [
        ('            Page::Touch => "Touch Controls",', '            Page::Touch => "horizon.pages.touch",', "Touch controls page title"),
        ('Row::Header("Movement & Look Sensitivity")', 'Row::Header("horizon.touch.movement")', "Touch movement section"),
        ('Row::Header("Control Hub & Feedback")', 'Row::Header("horizon.touch.feedback")', "Touch feedback section"),
        ('Row::Header("HUD Buttons & Layout")', 'Row::Header("horizon.touch.hud")', "Touch HUD section"),
        ('Row::Header("Joystick, Actions & Gyroscope")', 'Row::Header("horizon.touch.actions")', "Touch actions section"),
        ("Opt::TouchMode => \"Control scheme\",", "Opt::TouchMode => \"horizon.touch.control_scheme\",", "Touch control scheme label"),
        ("Opt::TouchCrosshairGestures => \"Touch gestures\",", "Opt::TouchCrosshairGestures => \"horizon.touch.gestures\",", "Touch gestures label"),
        ("Opt::TouchAttackButtonLook => \"Look while attacking\",", "Opt::TouchAttackButtonLook => \"horizon.touch.look_while_attacking\",", "Look while attacking label"),
        ("Opt::TouchSensitivityHorizontal => \"Horizontal sensitivity\",", "Opt::TouchSensitivityHorizontal => \"horizon.touch.horizontal_sensitivity\",", "Horizontal sensitivity label"),
        ("Opt::TouchSensitivityVertical => \"Vertical sensitivity\",", "Opt::TouchSensitivityVertical => \"horizon.touch.vertical_sensitivity\",", "Vertical sensitivity label"),
        ("Opt::TouchControlHub => \"Control hub button\",", "Opt::TouchControlHub => \"horizon.touch.control_hub_button\",", "Control hub button label"),
        ("Opt::TouchUiVibration => \"UI vibration\",", "Opt::TouchUiVibration => \"horizon.touch.ui_vibration\",", "UI vibration label"),
        ("Opt::TouchGameVibration => \"Gameplay vibration\",", "Opt::TouchGameVibration => \"horizon.touch.gameplay_vibration\",", "Gameplay vibration label"),
        ("Opt::TouchAutoSprint => \"Auto Sprint\",", "Opt::TouchAutoSprint => \"horizon.touch.auto_sprint\",", "Auto Sprint label"),
        ("Opt::TouchSensitivity => \"Touch sensitivity\",", "Opt::TouchSensitivity => \"horizon.touch.sensitivity\",", "Touch sensitivity label"),
        ("Opt::TouchAnalog => \"360-degree movement\",", "Opt::TouchAnalog => \"horizon.touch.analog_movement\",", "Analog movement label"),
        ("Opt::TouchCircleSize => \"Touch circle size\",", "Opt::TouchCircleSize => \"horizon.touch.circle_size\",", "Touch circle size label"),
        ("Opt::TouchAttackSide => \"Attack indicator side\",", "Opt::TouchAttackSide => \"horizon.touch.attack_indicator_side\",", "Attack indicator label"),
        ("Opt::TouchHorizontalMargin => \"HUD margins: left / right\",", "Opt::TouchHorizontalMargin => \"horizon.touch.hud_margin_horizontal\",", "Horizontal HUD margin label"),
        ("Opt::TouchVerticalMargin => \"HUD margins: top / bottom\",", "Opt::TouchVerticalMargin => \"horizon.touch.hud_margin_vertical\",", "Vertical HUD margin label"),
        ("Opt::TouchOffhand => \"Swap hands button\",", "Opt::TouchOffhand => \"horizon.touch.swap_hands\",", "Swap hands label"),
        ("Opt::TouchShield => \"Raise shield with\",", "Opt::TouchShield => \"horizon.touch.raise_shield_with\",", "Raise shield label"),
        ("Opt::TouchButtonScale => \"Control button size\",", "Opt::TouchButtonScale => \"horizon.touch.button_size\",", "Button size label"),
        ("Opt::TouchInteract => \"Interact button\",", "Opt::TouchInteract => \"horizon.touch.interact_button\",", "Interact button label"),
        ("Opt::TouchLeftHand => \"Left handed\",", "Opt::TouchLeftHand => \"horizon.touch.left_handed\",", "Left handed label"),
        ("Opt::TouchSprintButton => \"Sprint button\",", "Opt::TouchSprintButton => \"horizon.touch.sprint_button\",", "Sprint button label"),
        ("Opt::TouchSprintToggle => \"Toggle sprint button\",", "Opt::TouchSprintToggle => \"horizon.touch.toggle_sprint_button\",", "Toggle sprint label"),
        ("Opt::TouchInventoryControls => \"Controls in inventory\",", "Opt::TouchInventoryControls => \"horizon.touch.inventory_controls\",", "Inventory controls label"),
        ("Opt::TouchDynamicJoystick => \"Dynamic joystick\",", "Opt::TouchDynamicJoystick => \"horizon.touch.dynamic_joystick\",", "Dynamic joystick label"),
        ("Opt::TouchDynamicAreaX => \"Dynamic joystick width\",", "Opt::TouchDynamicAreaX => \"horizon.touch.dynamic_joystick_width\",", "Dynamic joystick width label"),
        ("Opt::TouchDynamicAreaY => \"Dynamic joystick height\",", "Opt::TouchDynamicAreaY => \"horizon.touch.dynamic_joystick_height\",", "Dynamic joystick height label"),
        ("Opt::AndroidGyroscope => \"Gyroscope aiming\",", "Opt::AndroidGyroscope => \"horizon.touch.gyroscope_aiming\",", "Gyroscope aiming label"),
        ("Opt::AndroidGyroSensitivity => \"Gyroscope sensitivity\",", "Opt::AndroidGyroSensitivity => \"horizon.touch.gyroscope_sensitivity\",", "Gyroscope sensitivity label"),
        ("Opt::AndroidInputMode => \"Input device\",", "Opt::AndroidInputMode => \"horizon.touch.input_device\",", "Input device label"),
        ("Opt::TouchSwapJumpSneak => \"Swap jump / sneak\",", "Opt::TouchSwapJumpSneak => \"horizon.touch.swap_jump_sneak\",", "Swap jump sneak label"),
        ("Text::literal(\"Controller Settings...\")", "tr(\"horizon.pages.open.controller\")", "Controller settings button"),
        ("Text::literal(\"Touch Controls...\")", "tr(\"horizon.pages.touch\")", "Touch settings button"),
        ("        if let Some(value) = touch_value {\n            return Text::literal(format!(\"{c}: {value}\"));\n        }", "        if let Some(value) = touch_value {\n            let label = crate::lang::get_or(c, c);\n            let value = match value.as_str() {\n                \"ON\" => crate::lang::get_or(\"horizon.value.on\", \"ON\"),\n                \"OFF\" => crate::lang::get_or(\"horizon.value.off\", \"OFF\"),\n                \"Joystick & aim crosshair\" => crate::lang::get_or(\"horizon.touch.scheme.joystick_crosshair\", \"Joystick & aim crosshair\"),\n                _ => crate::lang::get_or(&value, &value),\n            };\n            return Text::literal(format!(\"{label}: {value}\"));\n        }", "Translate touch option values"),
    ]
    for old, new, label in option_replacements:
        count = options_source.count(old)
        if count != 1:
            raise SystemExit(f"Could not uniquely locate {label} (found {count}).")
        options_source = options_source.replace(old, new, 1)
    options_ui.write_text(options_source, encoding="utf-8")

    locale_translations = {
        "pt_br": {
            "horizon.pages.shader_packs": "Pacotes de shaders",
            "horizon.pages.shader_options": "Opções de shaders",
            "horizon.shader_options.profile": "Perfil",
            "Preset": "Predefinição", "LOD Distance": "Distância LOD",
            "Far Detail": "Detalhe distante", "Cave Culling": "Oclusão de cavernas",
            "Entity Culling": "Oclusão de entidades", "Chunk Updates": "Atualizações de chunks",
            "Upload Budget": "Limite de envio", "Sky": "Céu", "Fog": "Névoa",
            "Weather": "Clima", "Animated Textures": "Texturas animadas",
            "Present Mode": "Modo de apresentação", "Frame Pacing": "Ritmo de quadros",
            "Worker Threads": "Threads de trabalho", "Resolution Scale": "Escala de resolução",
            "Anti-aliasing": "Antisserrilhamento", "Upscaling": "Ampliação",
            "HDR Settings...": "Configurações HDR...", "Paper White": "Branco de referência",
            "Peak Brightness": "Brilho máximo", "Black Level": "Nível de preto",
            "UI Brightness": "Brilho da interface", "Battery Mode": "Modo de bateria",
            "Graphics API": "API gráfica", "Performance Overlay": "Sobreposição de desempenho",
            "Full Detail Distance": "Distância de detalhe completo", "On": "Ligado",
            "Off": "Desligado", "Unlimited": "Ilimitado", "Auto": "Automático",
            "Custom": "Personalizado", "Performance": "Desempenho", "Balanced": "Equilibrado",
            "Quality": "Qualidade", "Ultra Performance": "Desempenho ultra",
            "Native": "Nativo", "Full": "Completo", "Reduced": "Reduzido",
            "Efficient": "Eficiente", "Precise": "Preciso", "Auto (VSync)": "Automático (VSync)",
            "Immediate": "Imediato", "No cost": "Sem custo", "Low cost": "Custo baixo",
            "Medium cost": "Custo médio", "High cost": "Custo alto", "Saves time": "Economiza tempo",
            "Rendering": "Renderização", "Display": "Tela", "Preferences": "Preferências",
            "Overlay": "Sobreposição", "HDR": "HDR", "Graphics": "Gráficos",
            "Graphics: Advanced": "Gráficos: avançado", "Graphics: HDR": "Gráficos: HDR",
            "Advanced...": "Avançado...", "Simple...": "Simples...", "Done": "Concluído"
        },
        "fr_fr": {
            "horizon.pages.shader_packs": "Packs de shaders",
            "horizon.pages.shader_options": "Options des shaders",
            "horizon.shader_options.profile": "Profil",
            "Preset": "Préréglage", "LOD Distance": "Distance LOD",
            "Far Detail": "Détails lointains", "Cave Culling": "Occlusion des grottes",
            "Entity Culling": "Occlusion des entités", "Chunk Updates": "Mises à jour des chunks",
            "Upload Budget": "Budget de transfert", "Sky": "Ciel", "Fog": "Brouillard",
            "Weather": "Météo", "Animated Textures": "Textures animées",
            "Present Mode": "Mode de présentation", "Frame Pacing": "Rythme des images",
            "Worker Threads": "Threads de travail", "Resolution Scale": "Échelle de résolution",
            "Anti-aliasing": "Anticrénelage", "Upscaling": "Mise à l’échelle",
            "HDR Settings...": "Paramètres HDR...", "Paper White": "Blanc papier",
            "Peak Brightness": "Luminosité maximale", "Black Level": "Niveau de noir",
            "UI Brightness": "Luminosité de l’interface", "Battery Mode": "Mode batterie",
            "Graphics API": "API graphique", "Performance Overlay": "Superposition des performances",
            "Full Detail Distance": "Distance de détail complet", "On": "Activé",
            "Off": "Désactivé", "Unlimited": "Illimité", "Auto": "Automatique",
            "Custom": "Personnalisé", "Performance": "Performances", "Balanced": "Équilibré",
            "Quality": "Qualité", "Ultra Performance": "Performances ultra",
            "Native": "Natif", "Full": "Complet", "Reduced": "Réduit",
            "Efficient": "Efficace", "Precise": "Précis", "Auto (VSync)": "Automatique (VSync)",
            "Immediate": "Immédiat", "No cost": "Sans coût", "Low cost": "Coût faible",
            "Medium cost": "Coût moyen", "High cost": "Coût élevé", "Saves time": "Économise du temps",
            "Rendering": "Rendu", "Display": "Affichage", "Preferences": "Préférences",
            "Overlay": "Superposition", "HDR": "HDR", "Graphics": "Graphismes",
            "Graphics: Advanced": "Graphismes : avancés", "Graphics: HDR": "Graphismes : HDR",
            "Advanced...": "Avancé...", "Simple...": "Simple...", "Done": "Terminé"
        },
        "it_it": {
            "horizon.pages.shader_packs": "Pacchetti shader",
            "horizon.pages.shader_options": "Opzioni shader",
            "horizon.shader_options.profile": "Profilo",
            "Preset": "Preimpostazione", "LOD Distance": "Distanza LOD",
            "Far Detail": "Dettaglio distante", "Cave Culling": "Occlusione caverne",
            "Entity Culling": "Occlusione entità", "Chunk Updates": "Aggiornamenti chunk",
            "Upload Budget": "Limite di caricamento", "Sky": "Cielo", "Fog": "Nebbia",
            "Weather": "Meteo", "Animated Textures": "Texture animate",
            "Present Mode": "Modalità presentazione", "Frame Pacing": "Ritmo dei fotogrammi",
            "Worker Threads": "Thread di lavoro", "Resolution Scale": "Scala di risoluzione",
            "Anti-aliasing": "Antialiasing", "Upscaling": "Upscaling",
            "HDR Settings...": "Impostazioni HDR...", "Paper White": "Bianco carta",
            "Peak Brightness": "Luminosità massima", "Black Level": "Livello del nero",
            "UI Brightness": "Luminosità interfaccia", "Battery Mode": "Modalità batteria",
            "Graphics API": "API grafica", "Performance Overlay": "Overlay prestazioni",
            "Full Detail Distance": "Distanza dettaglio completo", "On": "Attivo",
            "Off": "Disattivato", "Unlimited": "Illimitato", "Auto": "Automatico",
            "Custom": "Personalizzato", "Performance": "Prestazioni", "Balanced": "Bilanciato",
            "Quality": "Qualità", "Ultra Performance": "Prestazioni ultra",
            "Native": "Nativo", "Full": "Completo", "Reduced": "Ridotto",
            "Efficient": "Efficiente", "Precise": "Preciso", "Auto (VSync)": "Automatico (VSync)",
            "Immediate": "Immediato", "No cost": "Nessun costo", "Low cost": "Costo basso",
            "Medium cost": "Costo medio", "High cost": "Costo elevato", "Saves time": "Risparmia tempo",
            "Rendering": "Rendering", "Display": "Schermo", "Preferences": "Preferenze",
            "Overlay": "Overlay", "HDR": "HDR", "Graphics": "Grafica",
            "Graphics: Advanced": "Grafica: avanzata", "Graphics: HDR": "Grafica: HDR",
            "Advanced...": "Avanzate...", "Simple...": "Semplici...", "Done": "Fatto"
        },
        "de_de": {
            "horizon.pages.shader_packs": "Shader-Pakete",
            "horizon.pages.shader_options": "Shader-Optionen",
            "horizon.shader_options.profile": "Profil",
            "Preset": "Voreinstellung", "LOD Distance": "LOD-Entfernung",
            "Far Detail": "Ferne Details", "Cave Culling": "Höhlen-Ausblendung",
            "Entity Culling": "Objekt-Ausblendung", "Chunk Updates": "Chunk-Aktualisierungen",
            "Upload Budget": "Übertragungsbudget", "Sky": "Himmel", "Fog": "Nebel",
            "Weather": "Wetter", "Animated Textures": "Animierte Texturen",
            "Present Mode": "Präsentationsmodus", "Frame Pacing": "Frame-Taktung",
            "Worker Threads": "Arbeitsthreads", "Resolution Scale": "Auflösungsskalierung",
            "Anti-aliasing": "Kantenglättung", "Upscaling": "Hochskalierung",
            "HDR Settings...": "HDR-Einstellungen...", "Paper White": "Papierweiß",
            "Peak Brightness": "Spitzenhelligkeit", "Black Level": "Schwarzwert",
            "UI Brightness": "Oberflächenhelligkeit", "Battery Mode": "Akkumodus",
            "Graphics API": "Grafik-API", "Performance Overlay": "Leistungsanzeige",
            "Full Detail Distance": "Volle Detailentfernung", "On": "Ein",
            "Off": "Aus", "Unlimited": "Unbegrenzt", "Auto": "Automatisch",
            "Custom": "Benutzerdefiniert", "Performance": "Leistung", "Balanced": "Ausgewogen",
            "Quality": "Qualität", "Ultra Performance": "Ultraleistung",
            "Native": "Nativ", "Full": "Voll", "Reduced": "Reduziert",
            "Efficient": "Effizient", "Precise": "Präzise", "Auto (VSync)": "Automatisch (VSync)",
            "Immediate": "Sofort", "No cost": "Kostenlos", "Low cost": "Geringe Kosten",
            "Medium cost": "Mittlere Kosten", "High cost": "Hohe Kosten", "Saves time": "Spart Zeit",
            "Rendering": "Rendering", "Display": "Anzeige", "Preferences": "Einstellungen",
            "Overlay": "Overlay", "HDR": "HDR", "Graphics": "Grafik",
            "Graphics: Advanced": "Grafik: erweitert", "Graphics: HDR": "Grafik: HDR",
            "Advanced...": "Erweitert...", "Simple...": "Einfach...", "Done": "Fertig"
        },
        "ja_jp": {
            "horizon.pages.shader_packs": "シェーダーパック",
            "horizon.pages.shader_options": "シェーダー設定",
            "horizon.shader_options.profile": "プロファイル",
            "Preset": "プリセット", "LOD Distance": "LOD 距離",
            "Far Detail": "遠景の詳細", "Cave Culling": "洞窟のカリング",
            "Entity Culling": "エンティティのカリング", "Chunk Updates": "チャンク更新",
            "Upload Budget": "アップロード量", "Sky": "空", "Fog": "霧",
            "Weather": "天候", "Animated Textures": "アニメーションテクスチャ",
            "Present Mode": "表示モード", "Frame Pacing": "フレームペーシング",
            "Worker Threads": "ワーカースレッド", "Resolution Scale": "解像度スケール",
            "Anti-aliasing": "アンチエイリアス", "Upscaling": "アップスケーリング",
            "HDR Settings...": "HDR 設定...", "Paper White": "ペーパーホワイト",
            "Peak Brightness": "ピーク輝度", "Black Level": "黒レベル",
            "UI Brightness": "UI の明るさ", "Battery Mode": "バッテリーモード",
            "Graphics API": "グラフィックス API", "Performance Overlay": "パフォーマンス表示",
            "Full Detail Distance": "詳細描画距離", "On": "オン", "Off": "オフ",
            "Unlimited": "無制限", "Auto": "自動", "Custom": "カスタム",
            "Performance": "パフォーマンス", "Balanced": "バランス",
            "Quality": "品質", "Ultra Performance": "ウルトラパフォーマンス",
            "Native": "ネイティブ", "Full": "最大", "Reduced": "低減",
            "Efficient": "効率的", "Precise": "高精度", "Auto (VSync)": "自動 (VSync)",
            "Immediate": "即時", "No cost": "負荷なし", "Low cost": "低負荷",
            "Medium cost": "中負荷", "High cost": "高負荷", "Saves time": "時間を節約",
            "Rendering": "レンダリング", "Display": "ディスプレイ", "Preferences": "設定",
            "Overlay": "オーバーレイ", "HDR": "HDR", "Graphics": "グラフィックス",
            "Graphics: Advanced": "グラフィックス：詳細", "Graphics: HDR": "グラフィックス：HDR",
            "Advanced...": "詳細...", "Simple...": "シンプル...", "Done": "完了"
        }
    }
    for locale, translations in locale_translations.items():
        locale_file = stage / f"crates/horizon-client/assets/horizon/lang/{locale}.json"
        locale_file.write_text(
            json.dumps(translations, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    control_translations = {
    "en_us": {
        "horizon.options.controller": "Controller",
        "horizon.options.vibration": "Vibration",
        "horizon.options.adaptive_triggers": "Adaptive Triggers",
        "horizon.options.lightbar": "Lightbar",
        "horizon.options.look_sensitivity": "Look Sensitivity",
        "horizon.options.invert_x": "Invert Look X",
        "horizon.options.invert_y": "Invert Look Y",
        "horizon.options.sneak_button": "Sneak Button",
        "horizon.options.move_deadzone": "Move Deadzone",
        "horizon.options.look_deadzone": "Look Deadzone",
        "horizon.options.button_glyphs": "Button Glyphs",
        "horizon.options.menu_navigation": "Menu Navigation",
        "horizon.options.on_screen_keyboard": "On-Screen Keyboard",
        "horizon.options.chat_delay": "Chat Delay",
        "horizon.options.lightbar.health": "Health",
        "horizon.options.lightbar.dimension": "Dimension",
        "horizon.options.glyphs.auto": "Auto",
        "horizon.options.glyphs.xbox": "Xbox",
        "horizon.options.glyphs.playstation": "PlayStation",
        "horizon.options.glyphs.nintendo": "Nintendo",
        "horizon.options.menu_focus": "Focus",
        "horizon.options.menu_pointer": "Pointer",
        "horizon.options.keyboard.auto": "Auto",
        "horizon.options.keyboard.horizon": "Horizon",
        "horizon.options.keyboard.steam": "Steam",
        "horizon.options.unavailable": "This feature is not yet available in Horizon.",
        "horizon.options.search": "Search settings...",
        "horizon.pages.controller": "Controller Settings",
        "horizon.pages.controller_binds": "Controller Binds",
        "horizon.pages.controller.tooltip": "Controllers: their buttons, sticks, vibration and menu navigation.",
        "horizon.pages.open.controller": "Controller Settings...",
        "horizon.pages.open.controller_binds": "Controller Binds...",
        "horizon.pages.touch": "Touch Controls",
        "horizon.touch.movement": "Movement & Look Sensitivity",
        "horizon.touch.feedback": "Control Hub & Feedback",
        "horizon.touch.hud": "HUD Buttons & Layout",
        "horizon.touch.actions": "Joystick, Actions & Gyroscope",
        "horizon.touch.customize": "Customize Touch & GoyControl Layout...",
        "horizon.touch.control_scheme": "Control scheme",
        "horizon.touch.gestures": "Touch gestures",
        "horizon.touch.look_while_attacking": "Look while attacking",
        "horizon.touch.horizontal_sensitivity": "Horizontal sensitivity",
        "horizon.touch.vertical_sensitivity": "Vertical sensitivity",
        "horizon.touch.control_hub_button": "Control hub button",
        "horizon.touch.ui_vibration": "UI vibration",
        "horizon.touch.gameplay_vibration": "Gameplay vibration",
        "horizon.touch.auto_sprint": "Auto Sprint",
        "horizon.touch.sensitivity": "Touch sensitivity",
        "horizon.touch.analog_movement": "360-degree movement",
        "horizon.touch.circle_size": "Touch circle size",
        "horizon.touch.attack_indicator_side": "Attack indicator side",
        "horizon.touch.hud_margin_horizontal": "HUD margins: left / right",
        "horizon.touch.hud_margin_vertical": "HUD margins: top / bottom",
        "horizon.touch.swap_hands": "Swap hands button",
        "horizon.touch.raise_shield_with": "Raise shield with",
        "horizon.touch.button_size": "Control button size",
        "horizon.touch.interact_button": "Interact button",
        "horizon.touch.left_handed": "Left handed",
        "horizon.touch.sprint_button": "Sprint button",
        "horizon.touch.toggle_sprint_button": "Toggle sprint button",
        "horizon.touch.inventory_controls": "Controls in inventory",
        "horizon.touch.dynamic_joystick": "Dynamic joystick",
        "horizon.touch.dynamic_joystick_width": "Dynamic joystick width",
        "horizon.touch.dynamic_joystick_height": "Dynamic joystick height",
        "horizon.touch.gyroscope_aiming": "Gyroscope aiming",
        "horizon.touch.gyroscope_sensitivity": "Gyroscope sensitivity",
        "horizon.touch.input_device": "Input device",
        "horizon.touch.swap_jump_sneak": "Swap jump / sneak",
        "horizon.value.on": "ON",
        "horizon.value.off": "OFF",
        "horizon.touch.scheme.joystick_crosshair": "Joystick & aim crosshair",
    },
    "es_es": {
        "horizon.options.controller": "Mando",
        "horizon.options.vibration": "Vibración",
        "horizon.options.adaptive_triggers": "Gatillos adaptativos",
        "horizon.options.lightbar": "Barra de luz",
        "horizon.options.look_sensitivity": "Sensibilidad de la cámara",
        "horizon.options.invert_x": "Invertir cámara horizontal",
        "horizon.options.invert_y": "Invertir cámara vertical",
        "horizon.options.sneak_button": "Botón de agacharse",
        "horizon.options.move_deadzone": "Zona muerta de movimiento",
        "horizon.options.look_deadzone": "Zona muerta de cámara",
        "horizon.options.button_glyphs": "Iconos de botones",
        "horizon.options.menu_navigation": "Navegación por menús",
        "horizon.options.on_screen_keyboard": "Teclado en pantalla",
        "horizon.options.chat_delay": "Retraso del chat",
        "horizon.options.lightbar.health": "Salud",
        "horizon.options.lightbar.dimension": "Dimensión",
        "horizon.options.glyphs.auto": "Automático",
        "horizon.options.glyphs.xbox": "Xbox",
        "horizon.options.glyphs.playstation": "PlayStation",
        "horizon.options.glyphs.nintendo": "Nintendo",
        "horizon.options.menu_focus": "Enfoque",
        "horizon.options.menu_pointer": "Puntero",
        "horizon.options.keyboard.auto": "Automático",
        "horizon.options.keyboard.horizon": "Horizon",
        "horizon.options.keyboard.steam": "Steam",
        "horizon.options.unavailable": "Esta función todavía no está disponible en Horizon.",
        "horizon.options.search": "Buscar ajustes...",
        "horizon.pages.controller": "Ajustes del mando",
        "horizon.pages.controller_binds": "Asignaciones del mando",
        "horizon.pages.controller.tooltip": "Mandos: botones, palancas, vibración y navegación por los menús.",
        "horizon.pages.open.controller": "Ajustes del mando...",
        "horizon.pages.open.controller_binds": "Asignaciones del mando...",
        "horizon.pages.touch": "Controles táctiles",
        "horizon.touch.movement": "Movimiento y sensibilidad de cámara",
        "horizon.touch.feedback": "Centro de controles y respuesta",
        "horizon.touch.hud": "Botones y distribución del HUD",
        "horizon.touch.actions": "Joystick, acciones y giroscopio",
        "horizon.touch.customize": "Personalizar controles táctiles y GoyControl...",
        "horizon.touch.control_scheme": "Esquema de controles",
        "horizon.touch.gestures": "Gestos táctiles",
        "horizon.touch.look_while_attacking": "Mirar al atacar",
        "horizon.touch.horizontal_sensitivity": "Sensibilidad horizontal",
        "horizon.touch.vertical_sensitivity": "Sensibilidad vertical",
        "horizon.touch.control_hub_button": "Botón del centro de control",
        "horizon.touch.ui_vibration": "Vibración de interfaz",
        "horizon.touch.gameplay_vibration": "Vibración del juego",
        "horizon.touch.auto_sprint": "Carrera automática",
        "horizon.touch.sensitivity": "Sensibilidad táctil",
        "horizon.touch.analog_movement": "Movimiento de 360 grados",
        "horizon.touch.circle_size": "Tamaño del círculo táctil",
        "horizon.touch.attack_indicator_side": "Lado del indicador de ataque",
        "horizon.touch.hud_margin_horizontal": "Márgenes del HUD: izquierda / derecha",
        "horizon.touch.hud_margin_vertical": "Márgenes del HUD: arriba / abajo",
        "horizon.touch.swap_hands": "Botón para cambiar de mano",
        "horizon.touch.raise_shield_with": "Levantar escudo con",
        "horizon.touch.button_size": "Tamaño de los botones de control",
        "horizon.touch.interact_button": "Botón de interacción",
        "horizon.touch.left_handed": "Zurdo",
        "horizon.touch.sprint_button": "Botón de correr",
        "horizon.touch.toggle_sprint_button": "Botón para alternar carrera",
        "horizon.touch.inventory_controls": "Controles en el inventario",
        "horizon.touch.dynamic_joystick": "Joystick dinámico",
        "horizon.touch.dynamic_joystick_width": "Ancho del joystick dinámico",
        "horizon.touch.dynamic_joystick_height": "Alto del joystick dinámico",
        "horizon.touch.gyroscope_aiming": "Apuntado con giroscopio",
        "horizon.touch.gyroscope_sensitivity": "Sensibilidad del giroscopio",
        "horizon.touch.input_device": "Dispositivo de entrada",
        "horizon.touch.swap_jump_sneak": "Intercambiar salto / agacharse",
        "horizon.value.on": "ACTIVADO",
        "horizon.value.off": "DESACTIVADO",
        "horizon.touch.scheme.joystick_crosshair": "Joystick y mira",
    },
    "pt_br": {
        "horizon.options.controller": "Controle",
        "horizon.options.vibration": "Vibração",
        "horizon.options.adaptive_triggers": "Gatilhos adaptáveis",
        "horizon.options.lightbar": "Barra de luz",
        "horizon.options.look_sensitivity": "Sensibilidade da câmera",
        "horizon.options.invert_x": "Inverter câmera horizontal",
        "horizon.options.invert_y": "Inverter câmera vertical",
        "horizon.options.sneak_button": "Botão de agachar",
        "horizon.options.move_deadzone": "Zona morta de movimento",
        "horizon.options.look_deadzone": "Zona morta da câmera",
        "horizon.options.button_glyphs": "Ícones dos botões",
        "horizon.options.menu_navigation": "Navegação pelos menus",
        "horizon.options.on_screen_keyboard": "Teclado na tela",
        "horizon.options.chat_delay": "Atraso do chat",
        "horizon.options.lightbar.health": "Vida",
        "horizon.options.lightbar.dimension": "Dimensão",
        "horizon.options.glyphs.auto": "Automático",
        "horizon.options.glyphs.xbox": "Xbox",
        "horizon.options.glyphs.playstation": "PlayStation",
        "horizon.options.glyphs.nintendo": "Nintendo",
        "horizon.options.menu_focus": "Foco",
        "horizon.options.menu_pointer": "Ponteiro",
        "horizon.options.keyboard.auto": "Automático",
        "horizon.options.keyboard.horizon": "Horizon",
        "horizon.options.keyboard.steam": "Steam",
        "horizon.options.unavailable": "Este recurso ainda não está disponível no Horizon.",
        "horizon.options.search": "Pesquisar configurações...",
        "horizon.pages.controller": "Configurações do controle",
        "horizon.pages.controller_binds": "Mapeamento dos botões do controle",
        "horizon.pages.controller.tooltip": "Controles: botões, analógicos, vibração e navegação pelos menus.",
        "horizon.pages.open.controller": "Configurações do controle...",
        "horizon.pages.open.controller_binds": "Mapeamento dos botões do controle...",
        "horizon.pages.touch": "Controles por toque",
        "horizon.touch.movement": "Movimento e sensibilidade da câmera",
        "horizon.touch.feedback": "Central de controles e resposta",
        "horizon.touch.hud": "Botões e layout do HUD",
        "horizon.touch.actions": "Joystick, ações e giroscópio",
        "horizon.touch.customize": "Personalizar controles de toque e GoyControl...",
        "horizon.touch.control_scheme": "Esquema de controle",
        "horizon.touch.gestures": "Gestos de toque",
        "horizon.touch.look_while_attacking": "Olhar ao atacar",
        "horizon.touch.horizontal_sensitivity": "Sensibilidade horizontal",
        "horizon.touch.vertical_sensitivity": "Sensibilidade vertical",
        "horizon.touch.control_hub_button": "Botão da central de controle",
        "horizon.touch.ui_vibration": "Vibração da interface",
        "horizon.touch.gameplay_vibration": "Vibração do jogo",
        "horizon.touch.auto_sprint": "Corrida automática",
        "horizon.touch.sensitivity": "Sensibilidade ao toque",
        "horizon.touch.analog_movement": "Movimento de 360 graus",
        "horizon.touch.circle_size": "Tamanho do círculo de toque",
        "horizon.touch.attack_indicator_side": "Lado do indicador de ataque",
        "horizon.touch.hud_margin_horizontal": "Margens do HUD: esquerda / direita",
        "horizon.touch.hud_margin_vertical": "Margens do HUD: superior / inferior",
        "horizon.touch.swap_hands": "Botão de trocar mãos",
        "horizon.touch.raise_shield_with": "Levantar escudo com",
        "horizon.touch.button_size": "Tamanho dos botões de controle",
        "horizon.touch.interact_button": "Botão de interação",
        "horizon.touch.left_handed": "Canhoto",
        "horizon.touch.sprint_button": "Botão de corrida",
        "horizon.touch.toggle_sprint_button": "Botão de alternar corrida",
        "horizon.touch.inventory_controls": "Controles no inventário",
        "horizon.touch.dynamic_joystick": "Joystick dinâmico",
        "horizon.touch.dynamic_joystick_width": "Largura do joystick dinâmico",
        "horizon.touch.dynamic_joystick_height": "Altura do joystick dinâmico",
        "horizon.touch.gyroscope_aiming": "Mira com giroscópio",
        "horizon.touch.gyroscope_sensitivity": "Sensibilidade do giroscópio",
        "horizon.touch.input_device": "Dispositivo de entrada",
        "horizon.touch.swap_jump_sneak": "Alternar pulo / agachar",
        "horizon.value.on": "ATIVADO",
        "horizon.value.off": "DESATIVADO",
        "horizon.touch.scheme.joystick_crosshair": "Joystick e mira",
    },
    "fr_fr": {
        "horizon.options.controller": "Manette",
        "horizon.options.vibration": "Vibration",
        "horizon.options.adaptive_triggers": "Gâchettes adaptatives",
        "horizon.options.lightbar": "Barre lumineuse",
        "horizon.options.look_sensitivity": "Sensibilité de la caméra",
        "horizon.options.invert_x": "Inverser la caméra horizontalement",
        "horizon.options.invert_y": "Inverser la caméra verticalement",
        "horizon.options.sneak_button": "Bouton s'accroupir",
        "horizon.options.move_deadzone": "Zone morte du déplacement",
        "horizon.options.look_deadzone": "Zone morte de la caméra",
        "horizon.options.button_glyphs": "Icônes des boutons",
        "horizon.options.menu_navigation": "Navigation dans les menus",
        "horizon.options.on_screen_keyboard": "Clavier à l'écran",
        "horizon.options.chat_delay": "Délai du chat",
        "horizon.options.lightbar.health": "Santé",
        "horizon.options.lightbar.dimension": "Dimension",
        "horizon.options.glyphs.auto": "Automatique",
        "horizon.options.glyphs.xbox": "Xbox",
        "horizon.options.glyphs.playstation": "PlayStation",
        "horizon.options.glyphs.nintendo": "Nintendo",
        "horizon.options.menu_focus": "Focus",
        "horizon.options.menu_pointer": "Pointeur",
        "horizon.options.keyboard.auto": "Automatique",
        "horizon.options.keyboard.horizon": "Horizon",
        "horizon.options.keyboard.steam": "Steam",
        "horizon.options.unavailable": "Cette fonctionnalité n'est pas encore disponible dans Horizon.",
        "horizon.options.search": "Rechercher dans les paramètres...",
        "horizon.pages.controller": "Paramètres de la manette",
        "horizon.pages.controller_binds": "Attribution des boutons de la manette",
        "horizon.pages.controller.tooltip": "Manettes : boutons, sticks, vibrations et navigation dans les menus.",
        "horizon.pages.open.controller": "Paramètres de la manette...",
        "horizon.pages.open.controller_binds": "Attribution des boutons de la manette...",
        "horizon.pages.touch": "Commandes tactiles",
        "horizon.touch.movement": "Déplacement et sensibilité de la caméra",
        "horizon.touch.feedback": "Centre de contrôle et retour haptique",
        "horizon.touch.hud": "Boutons et disposition du HUD",
        "horizon.touch.actions": "Joystick, actions et gyroscope",
        "horizon.touch.customize": "Personnaliser les commandes tactiles et GoyControl...",
        "horizon.touch.control_scheme": "Schéma de commande",
        "horizon.touch.gestures": "Gestes tactiles",
        "horizon.touch.look_while_attacking": "Regarder en attaquant",
        "horizon.touch.horizontal_sensitivity": "Sensibilité horizontale",
        "horizon.touch.vertical_sensitivity": "Sensibilité verticale",
        "horizon.touch.control_hub_button": "Bouton du centre de contrôle",
        "horizon.touch.ui_vibration": "Vibration de l’interface",
        "horizon.touch.gameplay_vibration": "Vibration du jeu",
        "horizon.touch.auto_sprint": "Course automatique",
        "horizon.touch.sensitivity": "Sensibilité tactile",
        "horizon.touch.analog_movement": "Déplacement à 360 degrés",
        "horizon.touch.circle_size": "Taille du cercle tactile",
        "horizon.touch.attack_indicator_side": "Côté de l’indicateur d’attaque",
        "horizon.touch.hud_margin_horizontal": "Marges du HUD : gauche / droite",
        "horizon.touch.hud_margin_vertical": "Marges du HUD : haut / bas",
        "horizon.touch.swap_hands": "Bouton pour changer de main",
        "horizon.touch.raise_shield_with": "Lever le bouclier avec",
        "horizon.touch.button_size": "Taille des boutons de commande",
        "horizon.touch.interact_button": "Bouton d’interaction",
        "horizon.touch.left_handed": "Gaucher",
        "horizon.touch.sprint_button": "Bouton de sprint",
        "horizon.touch.toggle_sprint_button": "Bouton de bascule du sprint",
        "horizon.touch.inventory_controls": "Commandes dans l’inventaire",
        "horizon.touch.dynamic_joystick": "Joystick dynamique",
        "horizon.touch.dynamic_joystick_width": "Largeur du joystick dynamique",
        "horizon.touch.dynamic_joystick_height": "Hauteur du joystick dynamique",
        "horizon.touch.gyroscope_aiming": "Visée gyroscopique",
        "horizon.touch.gyroscope_sensitivity": "Sensibilité du gyroscope",
        "horizon.touch.input_device": "Périphérique d’entrée",
        "horizon.touch.swap_jump_sneak": "Inverser saut / accroupissement",
        "horizon.value.on": "ACTIVÉ",
        "horizon.value.off": "DÉSACTIVÉ",
        "horizon.touch.scheme.joystick_crosshair": "Joystick et réticule de visée",
    },
    "it_it": {
        "horizon.options.controller": "Controller",
        "horizon.options.vibration": "Vibrazione",
        "horizon.options.adaptive_triggers": "Grilletti adattivi",
        "horizon.options.lightbar": "Barra luminosa",
        "horizon.options.look_sensitivity": "Sensibilità visuale",
        "horizon.options.invert_x": "Inverti visuale orizzontale",
        "horizon.options.invert_y": "Inverti visuale verticale",
        "horizon.options.sneak_button": "Pulsante furtività",
        "horizon.options.move_deadzone": "Zona morta movimento",
        "horizon.options.look_deadzone": "Zona morta visuale",
        "horizon.options.button_glyphs": "Icone dei pulsanti",
        "horizon.options.menu_navigation": "Navigazione nei menu",
        "horizon.options.on_screen_keyboard": "Tastiera su schermo",
        "horizon.options.chat_delay": "Ritardo chat",
        "horizon.options.lightbar.health": "Salute",
        "horizon.options.lightbar.dimension": "Dimensione",
        "horizon.options.glyphs.auto": "Automatico",
        "horizon.options.glyphs.xbox": "Xbox",
        "horizon.options.glyphs.playstation": "PlayStation",
        "horizon.options.glyphs.nintendo": "Nintendo",
        "horizon.options.menu_focus": "Focus",
        "horizon.options.menu_pointer": "Puntatore",
        "horizon.options.keyboard.auto": "Automatico",
        "horizon.options.keyboard.horizon": "Horizon",
        "horizon.options.keyboard.steam": "Steam",
        "horizon.options.unavailable": "Questa funzione non è ancora disponibile in Horizon.",
        "horizon.options.search": "Cerca nelle impostazioni...",
        "horizon.pages.controller": "Impostazioni controller",
        "horizon.pages.controller_binds": "Associazione pulsanti controller",
        "horizon.pages.controller.tooltip": "Controller: pulsanti, levette, vibrazione e navigazione nei menu.",
        "horizon.pages.open.controller": "Impostazioni controller...",
        "horizon.pages.open.controller_binds": "Associazione pulsanti controller...",
        "horizon.pages.touch": "Comandi touch",
        "horizon.touch.movement": "Movimento e sensibilità visuale",
        "horizon.touch.feedback": "Centro di controllo e feedback",
        "horizon.touch.hud": "Pulsanti e disposizione HUD",
        "horizon.touch.actions": "Joystick, azioni e giroscopio",
        "horizon.touch.customize": "Personalizza i comandi touch e GoyControl...",
        "horizon.touch.control_scheme": "Schema di controllo",
        "horizon.touch.gestures": "Gesti touch",
        "horizon.touch.look_while_attacking": "Visuale durante l'attacco",
        "horizon.touch.horizontal_sensitivity": "Sensibilità orizzontale",
        "horizon.touch.vertical_sensitivity": "Sensibilità verticale",
        "horizon.touch.control_hub_button": "Pulsante del centro di controllo",
        "horizon.touch.ui_vibration": "Vibrazione interfaccia",
        "horizon.touch.gameplay_vibration": "Vibrazione di gioco",
        "horizon.touch.auto_sprint": "Corsa automatica",
        "horizon.touch.sensitivity": "Sensibilità touch",
        "horizon.touch.analog_movement": "Movimento a 360 gradi",
        "horizon.touch.circle_size": "Dimensione cerchio touch",
        "horizon.touch.attack_indicator_side": "Lato indicatore attacco",
        "horizon.touch.hud_margin_horizontal": "Margini HUD: sinistra / destra",
        "horizon.touch.hud_margin_vertical": "Margini HUD: alto / basso",
        "horizon.touch.swap_hands": "Pulsante scambia mani",
        "horizon.touch.raise_shield_with": "Alza scudo con",
        "horizon.touch.button_size": "Dimensione pulsanti di controllo",
        "horizon.touch.interact_button": "Pulsante interazione",
        "horizon.touch.left_handed": "Mancino",
        "horizon.touch.sprint_button": "Pulsante corsa",
        "horizon.touch.toggle_sprint_button": "Pulsante attiva/disattiva corsa",
        "horizon.touch.inventory_controls": "Controlli nell'inventario",
        "horizon.touch.dynamic_joystick": "Joystick dinamico",
        "horizon.touch.dynamic_joystick_width": "Larghezza joystick dinamico",
        "horizon.touch.dynamic_joystick_height": "Altezza joystick dinamico",
        "horizon.touch.gyroscope_aiming": "Mira con giroscopio",
        "horizon.touch.gyroscope_sensitivity": "Sensibilità del giroscopio",
        "horizon.touch.input_device": "Dispositivo di input",
        "horizon.touch.swap_jump_sneak": "Inverti salto / furtività",
        "horizon.value.on": "ATTIVO",
        "horizon.value.off": "DISATTIVO",
        "horizon.touch.scheme.joystick_crosshair": "Joystick e mirino",
    },
    "de_de": {
        "horizon.options.controller": "Controller",
        "horizon.options.vibration": "Vibration",
        "horizon.options.adaptive_triggers": "Adaptive Trigger",
        "horizon.options.lightbar": "Leuchtleiste",
        "horizon.options.look_sensitivity": "Kameraempfindlichkeit",
        "horizon.options.invert_x": "Kamera horizontal umkehren",
        "horizon.options.invert_y": "Kamera vertikal umkehren",
        "horizon.options.sneak_button": "Schleichtaste",
        "horizon.options.move_deadzone": "Totzone der Bewegung",
        "horizon.options.look_deadzone": "Totzone der Kamera",
        "horizon.options.button_glyphs": "Tastensymbole",
        "horizon.options.menu_navigation": "Menünavigation",
        "horizon.options.on_screen_keyboard": "Bildschirmtastatur",
        "horizon.options.chat_delay": "Chatverzögerung",
        "horizon.options.lightbar.health": "Gesundheit",
        "horizon.options.lightbar.dimension": "Dimension",
        "horizon.options.glyphs.auto": "Automatisch",
        "horizon.options.glyphs.xbox": "Xbox",
        "horizon.options.glyphs.playstation": "PlayStation",
        "horizon.options.glyphs.nintendo": "Nintendo",
        "horizon.options.menu_focus": "Fokus",
        "horizon.options.menu_pointer": "Zeiger",
        "horizon.options.keyboard.auto": "Automatisch",
        "horizon.options.keyboard.horizon": "Horizon",
        "horizon.options.keyboard.steam": "Steam",
        "horizon.options.unavailable": "Diese Funktion ist in Horizon noch nicht verfügbar.",
        "horizon.options.search": "Einstellungen suchen...",
        "horizon.pages.controller": "Controller-Einstellungen",
        "horizon.pages.controller_binds": "Controller-Tastenbelegung",
        "horizon.pages.controller.tooltip": "Controller: Tasten, Sticks, Vibration und Menünavigation.",
        "horizon.pages.open.controller": "Controller-Einstellungen...",
        "horizon.pages.open.controller_binds": "Controller-Tastenbelegung...",
        "horizon.pages.touch": "Touch-Steuerung",
        "horizon.touch.movement": "Bewegung und Kameraempfindlichkeit",
        "horizon.touch.feedback": "Steuerzentrale und Rückmeldung",
        "horizon.touch.hud": "HUD-Tasten und Anordnung",
        "horizon.touch.actions": "Joystick, Aktionen und Gyroskop",
        "horizon.touch.customize": "Touch-Steuerung und GoyControl anpassen...",
        "horizon.touch.control_scheme": "Steuerungsschema",
        "horizon.touch.gestures": "Touch-Gesten",
        "horizon.touch.look_while_attacking": "Beim Angreifen umsehen",
        "horizon.touch.horizontal_sensitivity": "Horizontale Empfindlichkeit",
        "horizon.touch.vertical_sensitivity": "Vertikale Empfindlichkeit",
        "horizon.touch.control_hub_button": "Schaltfläche der Steuerzentrale",
        "horizon.touch.ui_vibration": "UI-Vibration",
        "horizon.touch.gameplay_vibration": "Spielvibration",
        "horizon.touch.auto_sprint": "Automatischer Sprint",
        "horizon.touch.sensitivity": "Touch-Empfindlichkeit",
        "horizon.touch.analog_movement": "360-Grad-Bewegung",
        "horizon.touch.circle_size": "Größe des Touch-Kreises",
        "horizon.touch.attack_indicator_side": "Seite der Angriffsanzeige",
        "horizon.touch.hud_margin_horizontal": "HUD-Ränder: links / rechts",
        "horizon.touch.hud_margin_vertical": "HUD-Ränder: oben / unten",
        "horizon.touch.swap_hands": "Taste zum Handwechsel",
        "horizon.touch.raise_shield_with": "Schild heben mit",
        "horizon.touch.button_size": "Größe der Steuertasten",
        "horizon.touch.interact_button": "Interaktionstaste",
        "horizon.touch.left_handed": "Linkshändig",
        "horizon.touch.sprint_button": "Sprint-Taste",
        "horizon.touch.toggle_sprint_button": "Sprint-Umschalttaste",
        "horizon.touch.inventory_controls": "Steuerung im Inventar",
        "horizon.touch.dynamic_joystick": "Dynamischer Joystick",
        "horizon.touch.dynamic_joystick_width": "Breite des dynamischen Joysticks",
        "horizon.touch.dynamic_joystick_height": "Höhe des dynamischen Joysticks",
        "horizon.touch.gyroscope_aiming": "Gyroskopisches Zielen",
        "horizon.touch.gyroscope_sensitivity": "Gyroskop-Empfindlichkeit",
        "horizon.touch.input_device": "Eingabegerät",
        "horizon.touch.swap_jump_sneak": "Springen / Schleichen tauschen",
        "horizon.value.on": "EIN",
        "horizon.value.off": "AUS",
        "horizon.touch.scheme.joystick_crosshair": "Joystick und Fadenkreuz",
    },
    "ja_jp": {
        "horizon.options.controller": "コントローラー",
        "horizon.options.vibration": "振動",
        "horizon.options.adaptive_triggers": "アダプティブトリガー",
        "horizon.options.lightbar": "ライトバー",
        "horizon.options.look_sensitivity": "視点感度",
        "horizon.options.invert_x": "水平方向の視点を反転",
        "horizon.options.invert_y": "垂直方向の視点を反転",
        "horizon.options.sneak_button": "スニークボタン",
        "horizon.options.move_deadzone": "移動デッドゾーン",
        "horizon.options.look_deadzone": "視点デッドゾーン",
        "horizon.options.button_glyphs": "ボタンアイコン",
        "horizon.options.menu_navigation": "メニュー操作",
        "horizon.options.on_screen_keyboard": "スクリーンキーボード",
        "horizon.options.chat_delay": "チャット遅延",
        "horizon.options.lightbar.health": "体力",
        "horizon.options.lightbar.dimension": "ディメンション",
        "horizon.options.glyphs.auto": "自動",
        "horizon.options.glyphs.xbox": "Xbox",
        "horizon.options.glyphs.playstation": "PlayStation",
        "horizon.options.glyphs.nintendo": "Nintendo",
        "horizon.options.menu_focus": "フォーカス",
        "horizon.options.menu_pointer": "ポインター",
        "horizon.options.keyboard.auto": "自動",
        "horizon.options.keyboard.horizon": "Horizon",
        "horizon.options.keyboard.steam": "Steam",
        "horizon.options.unavailable": "この機能はまだ Horizon で利用できません。",
        "horizon.options.search": "設定を検索...",
        "horizon.pages.controller": "コントローラー設定",
        "horizon.pages.controller_binds": "コントローラーボタン割り当て",
        "horizon.pages.controller.tooltip": "コントローラー：ボタン、スティック、振動、メニュー操作。",
        "horizon.pages.open.controller": "コントローラー設定...",
        "horizon.pages.open.controller_binds": "コントローラーボタン割り当て...",
        "horizon.pages.touch": "タッチ操作",
        "horizon.touch.movement": "移動と視点感度",
        "horizon.touch.feedback": "コントロールハブとフィードバック",
        "horizon.touch.hud": "HUDボタンとレイアウト",
        "horizon.touch.actions": "ジョイスティック、アクション、ジャイロスコープ",
        "horizon.touch.customize": "タッチ操作とGoyControlのレイアウトをカスタマイズ...",
        "horizon.touch.control_scheme": "操作方式",
        "horizon.touch.gestures": "タッチジェスチャー",
        "horizon.touch.look_while_attacking": "攻撃中に視点操作",
        "horizon.touch.horizontal_sensitivity": "水平方向の感度",
        "horizon.touch.vertical_sensitivity": "垂直方向の感度",
        "horizon.touch.control_hub_button": "コントロールハブボタン",
        "horizon.touch.ui_vibration": "UI振動",
        "horizon.touch.gameplay_vibration": "ゲーム振動",
        "horizon.touch.auto_sprint": "自動スプリント",
        "horizon.touch.sensitivity": "タッチ感度",
        "horizon.touch.analog_movement": "360度移動",
        "horizon.touch.circle_size": "タッチ円のサイズ",
        "horizon.touch.attack_indicator_side": "攻撃インジケーターの位置",
        "horizon.touch.hud_margin_horizontal": "HUD余白：左／右",
        "horizon.touch.hud_margin_vertical": "HUD余白：上／下",
        "horizon.touch.swap_hands": "利き手切り替えボタン",
        "horizon.touch.raise_shield_with": "盾を構える操作",
        "horizon.touch.button_size": "操作ボタンのサイズ",
        "horizon.touch.interact_button": "インタラクトボタン",
        "horizon.touch.left_handed": "左利き",
        "horizon.touch.sprint_button": "スプリントボタン",
        "horizon.touch.toggle_sprint_button": "スプリント切り替えボタン",
        "horizon.touch.inventory_controls": "インベントリ内の操作",
        "horizon.touch.dynamic_joystick": "ダイナミックジョイスティック",
        "horizon.touch.dynamic_joystick_width": "ダイナミックジョイスティックの幅",
        "horizon.touch.dynamic_joystick_height": "ダイナミックジョイスティックの高さ",
        "horizon.touch.gyroscope_aiming": "ジャイロ照準",
        "horizon.touch.gyroscope_sensitivity": "ジャイロ感度",
        "horizon.touch.input_device": "入力デバイス",
        "horizon.touch.swap_jump_sneak": "ジャンプ／スニークを入れ替え",
        "horizon.value.on": "オン",
        "horizon.value.off": "オフ",
        "horizon.touch.scheme.joystick_crosshair": "ジョイスティックと照準",
    },
    "zh_cn": {
        "horizon.options.controller": "控制器",
        "horizon.options.vibration": "振动",
        "horizon.options.adaptive_triggers": "自适应扳机",
        "horizon.options.lightbar": "灯条",
        "horizon.options.look_sensitivity": "视角灵敏度",
        "horizon.options.invert_x": "反转水平视角",
        "horizon.options.invert_y": "反转垂直视角",
        "horizon.options.sneak_button": "潜行按钮",
        "horizon.options.move_deadzone": "移动死区",
        "horizon.options.look_deadzone": "视角死区",
        "horizon.options.button_glyphs": "按键图标",
        "horizon.options.menu_navigation": "菜单导航",
        "horizon.options.on_screen_keyboard": "屏幕键盘",
        "horizon.options.chat_delay": "聊天延迟",
        "horizon.options.lightbar.health": "生命值",
        "horizon.options.lightbar.dimension": "维度",
        "horizon.options.glyphs.auto": "自动",
        "horizon.options.glyphs.xbox": "Xbox",
        "horizon.options.glyphs.playstation": "PlayStation",
        "horizon.options.glyphs.nintendo": "Nintendo",
        "horizon.options.menu_focus": "焦点",
        "horizon.options.menu_pointer": "指针",
        "horizon.options.keyboard.auto": "自动",
        "horizon.options.keyboard.horizon": "Horizon",
        "horizon.options.keyboard.steam": "Steam",
        "horizon.options.unavailable": "此功能目前尚未在 Horizon 中提供。",
        "horizon.options.search": "搜索设置...",
        "horizon.pages.controller": "控制器设置",
        "horizon.pages.controller_binds": "控制器按键映射",
        "horizon.pages.controller.tooltip": "控制器：按键、摇杆、振动和菜单导航。",
        "horizon.pages.open.controller": "控制器设置...",
        "horizon.pages.open.controller_binds": "控制器按键映射...",
        "horizon.pages.touch": "触控操作",
        "horizon.touch.movement": "移动与视角灵敏度",
        "horizon.touch.feedback": "控制中心与反馈",
        "horizon.touch.hud": "HUD 按钮与布局",
        "horizon.touch.actions": "摇杆、动作与陀螺仪",
        "horizon.touch.customize": "自定义触控与 GoyControl 布局...",
        "horizon.touch.control_scheme": "控制方案",
        "horizon.touch.gestures": "触控手势",
        "horizon.touch.look_while_attacking": "攻击时视角控制",
        "horizon.touch.horizontal_sensitivity": "水平灵敏度",
        "horizon.touch.vertical_sensitivity": "垂直灵敏度",
        "horizon.touch.control_hub_button": "控制中心按钮",
        "horizon.touch.ui_vibration": "界面振动",
        "horizon.touch.gameplay_vibration": "游戏振动",
        "horizon.touch.auto_sprint": "自动疾跑",
        "horizon.touch.sensitivity": "触控灵敏度",
        "horizon.touch.analog_movement": "360 度移动",
        "horizon.touch.circle_size": "触控圆大小",
        "horizon.touch.attack_indicator_side": "攻击指示器位置",
        "horizon.touch.hud_margin_horizontal": "HUD 边距：左 / 右",
        "horizon.touch.hud_margin_vertical": "HUD 边距：上 / 下",
        "horizon.touch.swap_hands": "切换副手按钮",
        "horizon.touch.raise_shield_with": "举盾方式",
        "horizon.touch.button_size": "控制按钮大小",
        "horizon.touch.interact_button": "交互按钮",
        "horizon.touch.left_handed": "左手模式",
        "horizon.touch.sprint_button": "疾跑按钮",
        "horizon.touch.toggle_sprint_button": "疾跑切换按钮",
        "horizon.touch.inventory_controls": "物品栏控制",
        "horizon.touch.dynamic_joystick": "动态摇杆",
        "horizon.touch.dynamic_joystick_width": "动态摇杆宽度",
        "horizon.touch.dynamic_joystick_height": "动态摇杆高度",
        "horizon.touch.gyroscope_aiming": "陀螺仪瞄准",
        "horizon.touch.gyroscope_sensitivity": "陀螺仪灵敏度",
        "horizon.touch.input_device": "输入设备",
        "horizon.touch.swap_jump_sneak": "交换跳跃 / 潜行",
        "horizon.value.on": "开启",
        "horizon.value.off": "关闭",
        "horizon.touch.scheme.joystick_crosshair": "摇杆与瞄准准星",
    }
}
    for locale, translations in control_translations.items():
        locale_file = stage / f"crates/horizon-client/assets/horizon/lang/{locale}.json"
        locale_data = json.loads(locale_file.read_text(encoding="utf-8"))
        locale_data.update(translations)
        locale_file.write_text(
            json.dumps(locale_data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    spanish_file = stage / "crates/horizon-client/assets/horizon/lang/es_es.json"
    spanish = json.loads(spanish_file.read_text(encoding="utf-8"))
    spanish.update({
        "horizon.pages.shader_options": "Opciones de shaders",
        "horizon.shader_options.profile": "Perfil",
        "horizon.shader_options.loading": "Leyendo las opciones del paquete de shaders...",
        "horizon.shader_options.open": "Opciones de shaders...",
    })
    spanish_file.write_text(
        json.dumps(spanish, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    shader_options = stage / "crates/horizon-client-render/src/shader_options.rs"
    shader_source = shader_options.read_text(encoding="utf-8")
    named_anchor = '        Text::legacy(self.lang.get(key).unwrap_or(or))\n'
    if shader_source.count(named_anchor) != 1:
        raise SystemExit("Could not locate shader-pack label fallback.")
    shader_source = shader_source.replace(
        named_anchor,
        '        let translated = self.lang.get(key).map(str::to_owned).unwrap_or_else(|| crate::lang::get_or(or, or));\n        Text::legacy(&translated)\n',
        1,
    )
    value_anchor = '''            let text = self
                .lang
                .get(&format!("value.{name}.{value}"))
                .unwrap_or(value);
'''
    if shader_source.count(value_anchor) != 1:
        raise SystemExit("Could not locate shader-pack option value fallback.")
    shader_source = shader_source.replace(
        value_anchor,
        '''            let text = self
                .lang
                .get(&format!("value.{name}.{value}"))
                .map(str::to_owned)
                .unwrap_or_else(|| crate::lang::get_or(value, value));
''',
        1,
    )
    shader_options.write_text(shader_source, encoding="utf-8")

    pages = stage / "crates/horizon-client/src/android/launcher_pages.rs"
    source = pages.read_text(encoding="utf-8")
    action_variant_anchor = "    Page(Page),\n"
    if source.count(action_variant_anchor) != 1:
        raise SystemExit("Could not uniquely locate the Page variant in the Android launcher Action enum.")
    source = source.replace(
        action_variant_anchor,
        "    CycleLanguage,\n" + action_variant_anchor,
        1,
    )
    action_enum_start = source.find("pub(super) enum Action {")
    action_page_variant = source.find("    Page(Page),", action_enum_start)
    if action_enum_start < 0 or action_page_variant < 0:
        raise SystemExit("Could not validate the Android launcher Action enum.")
    if "CycleLanguage," not in source[action_enum_start:action_page_variant]:
        raise SystemExit("CycleLanguage was not inserted into the Android launcher Action enum.")
    patches = [
        (
            "                let count = 12;\n",
            "                let count = 13;\n",
            "Android launcher settings row count",
        ),
        (
            "                let rows: [(&str, &str, SettingControl<'_>); 12] = [\n",
            "                let rows: [(&str, &str, SettingControl<'_>); 13] = [\n",
            "Android launcher settings row array",
        ),
        (
            '''                    (
                        "Open game & world folders",
                        "Manage saves, resource packs and mods in Android Files",
                        SettingControl::Button("Open Files", Action::GameFiles, false),
                    ),
                ];''',
            '''                    (
                        "Open game & world folders",
                        "Manage saves, resource packs and mods in Android Files",
                        SettingControl::Button("Open Files", Action::GameFiles, false),
                    ),
                    (
                        match c.language.as_str() {
                            "es_es" => "Idioma",
                            "pt_br" => "Idioma",
                            "fr_fr" => "Langue",
                            "it_it" => "Lingua",
                            "de_de" => "Sprache",
                            "ja_jp" => "言語",
                            "zh_cn" => "语言",
                            _ => "Language",
                        },
                        match c.language.as_str() {
                            "es_es" => "Cambia el idioma del launcher y del juego",
                            "pt_br" => "Altera o idioma do launcher e do jogo",
                            "fr_fr" => "Change la langue du launcher et du jeu",
                            "it_it" => "Cambia la lingua del launcher e del gioco",
                            "de_de" => "Sprache von Launcher und Spiel ändern",
                            "ja_jp" => "ランチャーとゲームの言語を変更",
                            "zh_cn" => "更改启动器和游戏语言",
                            _ => "Change the launcher and in-game language",
                        },
                        SettingControl::Button(
                            match c.language.as_str() {
                                "es_es" => "Español",
                                "pt_br" => "Português",
                                "fr_fr" => "Français",
                                "it_it" => "Italiano",
                                "de_de" => "Deutsch",
                                "ja_jp" => "日本語",
                                "zh_cn" => "简体中文",
                                _ => "English",
                            },
                            Action::CycleLanguage,
                            false,
                        ),
                    ),
                ];''',
            "Android launcher language selector row",
        ),
        (
            "            Some(Action::UiScale) => self.open_chooser(chooser::Kind::UiScale),\n",
            '''            Some(Action::CycleLanguage) => {
                const LANGUAGES: [&str; 8] = [
                    "en_us", "es_es", "pt_br", "fr_fr",
                    "it_it", "de_de", "ja_jp", "zh_cn",
                ];
                let current = self.catalog.config.language.as_str();
                let index = LANGUAGES.iter().position(|code| *code == current).unwrap_or(0);
                let next = LANGUAGES[(index + 1) % LANGUAGES.len()];
                self.catalog.config.language = next.into();
                self.catalog.config.language_auto = false;
                self.modify_game_settings(|settings| settings.language = next.into());
                self.catalog.config.save(&self.home)?;
                self.catalog.status = match next {
                    "es_es" => "Idioma cambiado. Reinicia el juego para aplicar el cambio.".into(),
                    "pt_br" => "Idioma alterado. Reinicie o jogo para aplicar.".into(),
                    "fr_fr" => "Langue modifiée. Redémarrez le jeu pour appliquer le changement.".into(),
                    "it_it" => "Lingua modificata. Riavvia il gioco per applicare la modifica.".into(),
                    "de_de" => "Sprache geändert. Starte das Spiel neu, um die Änderung anzuwenden.".into(),
                    "ja_jp" => "言語を変更しました。適用するにはゲームを再起動してください。".into(),
                    "zh_cn" => "语言已更改。请重新启动游戏以应用更改。".into(),
                    _ => "Language changed. Restart the game to apply it.".into(),
                };
            }
            Some(Action::UiScale) => self.open_chooser(chooser::Kind::UiScale),
''',
            "Android language selector action",
        ),
    ]
    for old, new, label in patches:
        count = source.count(old)
        if count != 1:
            raise SystemExit(f"Could not uniquely locate {label} (found {count}).")
        source = source.replace(old, new, 1)

    # Put the language selector first so it is visible without scrolling.
    language_row_start = source.find("                        match c.language.as_str() {")
    if language_row_start < 0:
        raise SystemExit("Could not find the injected launcher language row.")
    language_row_start = source.rfind("                    (", 0, language_row_start)
    language_row_end_marker = """                            Action::CycleLanguage,
                            false,
                        ),
                    ),"""
    language_row_end = source.find(language_row_end_marker, language_row_start)
    if language_row_start < 0 or language_row_end < 0:
        raise SystemExit("Could not find the complete launcher language row.")
    language_row_end += len(language_row_end_marker)
    language_row = source[language_row_start:language_row_end] + "\n"
    source = source[:language_row_start] + source[language_row_end:]
    rows_anchor = "                let rows: [(&str, &str, SettingControl<'_>); 13] = [" + "\n"
    if source.count(rows_anchor) != 1:
        raise SystemExit("Could not locate the launcher settings row array to place the language selector first.")
    source = source.replace(rows_anchor, rows_anchor + language_row, 1)
    pages.write_text(source, encoding="utf-8")

    ui_theme = stage / "crates/horizon-client/src/ui_theme.rs"
    source = ui_theme.read_text(encoding="utf-8")
    import_anchor = "use std::{cell::RefCell, collections::HashMap, path::Path};\n"
    if source.count(import_anchor) != 1:
        raise SystemExit("Could not locate Horizon UI theme imports.")
    source = source.replace(
        import_anchor,
        "use std::{cell::{Cell, RefCell}, collections::HashMap, path::Path};\n",
        1,
    )
    ui_anchor = "pub struct Ui<'a> {\n"
    language_ui = r"""
thread_local! {
    static PAVO_LAUNCHER_LANGUAGE: Cell<u8> = const { Cell::new(0) };
    static PAVO_CONTENT_LIBRARY_CONTEXT: Cell<bool> = const { Cell::new(false) };
}

pub fn set_content_library_context(enabled: bool) {
    PAVO_CONTENT_LIBRARY_CONTEXT.with(|current| current.set(enabled));
}

pub fn set_launcher_language(language: &str) {
    let index = match language {
        "es_es" => 1, "pt_br" => 2, "fr_fr" => 3, "it_it" => 4,
        "de_de" => 5, "ja_jp" => 6, "zh_cn" => 7, _ => 0,
    };
    let changed = PAVO_LAUNCHER_LANGUAGE.with(|current| {
        let previous = current.replace(index);
        previous != index
    });
    if changed {
        reset_atlas();
    }
}

fn pavo_content_library_text(lang: u8, text: &str) -> Option<String> {
    // English is the source locale. Return it explicitly through the same
    // content-library translation path instead of falling through to the
    // generic launcher text translator.
    if lang == 0 {
        return Some(text.to_owned());
    }
    let exact = match (lang, text) {
            (1, "Content Library") => Some("Biblioteca de contenido"),
            (1, "Profile File Manager") => Some("Administrador de archivos del perfil"),
            (1, "Library") => Some("Biblioteca"),
            (1, "File Manager") => Some("Administrador de archivos"),
            (1, "Search installed mods, packs & shaders...") => Some("Buscar mods, paquetes y shaders instalados..."),
            (1, "+ Import") => Some("+ Importar"),
            (1, "Packs") => Some("Paquetes"),
            (1, "Sort: Name") => Some("Ordenar: nombre"),
            (1, "Sort: Type") => Some("Ordenar: tipo"),
            (1, "Sort: Size") => Some("Ordenar: tamaño"),
            (1, "Sort: Status") => Some("Ordenar: estado"),
            (1, "No local add-ons installed yet") => Some("Todavía no hay complementos locales instalados"),
            (1, "No installed add-ons match your filter") => Some("Ningún complemento instalado coincide con el filtro"),
            (1, "Import .hmod/.jar mods, .zip resource packs, or shader packs — or browse files in File Manager.") => Some("Importa mods .hmod/.jar, paquetes de recursos .zip o shaders; también puedes explorar los archivos."),
            (1, "Import Mod") => Some("Importar mod"),
            (1, "Import Pack") => Some("Importar paquete"),
            (1, "ACTIVE") => Some("ACTIVO"),
            (1, "OFF") => Some("DESACTIVADO"),
            (1, "Export") => Some("Exportar"),
            (1, "Delete") => Some("Eliminar"),
            (1, "Import") => Some("Importar"),
            (1, "+ Folder") => Some("+ Carpeta"),
            (1, "Paste") => Some("Pegar"),
            (1, "Clear") => Some("Limpiar"),
            (1, "Copy") => Some("Copiar"),
            (1, "Cut") => Some("Cortar"),
            (1, "Rename") => Some("Renombrar"),
            (1, "This folder is empty") => Some("Esta carpeta está vacía"),
            (1, "Use Import to copy files from Android storage, + Folder to create a directory, or Paste from clipboard.") => Some("Usa Importar para copiar archivos del almacenamiento, + Carpeta para crear una carpeta o Pegar para insertar desde el portapapeles."),
            (1, "Details") => Some("Detalles"),
            (1, "Root") => Some("Raíz"),
            (1, "Worlds") => Some("Mundos"),
            (1, "Controls") => Some("Controles"),
            (1, "Shots") => Some("Capturas"),
            (1, "Reports") => Some("Informes"),
            (1, "Select one or more files or folders first.") => Some("Primero selecciona uno o más archivos o carpetas."),
            (1, "Delete selected item?") => Some("¿Eliminar el elemento seleccionado?"),
            (1, "This permanently deletes the selected file(s) from this profile and cannot be undone.") => Some("Esto eliminará definitivamente los archivos seleccionados de este perfil. Esta acción no se puede deshacer."),
            (1, "Cancel") => Some("Cancelar"),
            (1, "Confirm Delete") => Some("Confirmar eliminación"),
            (1, "Rename File or Folder") => Some("Renombrar archivo o carpeta"),
            (1, "NEW NAME") => Some("NOMBRE NUEVO"),
            (1, "Enter new filename") => Some("Escribe el nombre del archivo"),
            (1, "Save Name") => Some("Guardar nombre"),
            (1, "Create New Folder") => Some("Crear carpeta nueva"),
            (1, "Skins & Capes Studio") => Some("Estudio de aspectos y capas"),
            (1, "Preview 3D capes, manage local cape overrides, or activate cloud account capes.") => Some("Previsualiza capas 3D, administra capas locales o activa las capas de tu cuenta en la nube."),
            (1, "Inspect your 3D character model, switch arm styles, and manage local or cloud skins.") => Some("Examina tu personaje 3D, cambia el modelo de brazos y administra aspectos locales o en la nube."),
            (1, "Capes") => Some("Capas"),
            (1, "Cape Hidden") => Some("Capa oculta"),
            (1, "3D Cape View") => Some("Vista de capa 3D"),
            (1, "Slim (3px Arms)") => Some("Delgado (brazos de 3 px)"),
            (1, "Classic (4px Arms)") => Some("Clásico (brazos de 4 px)"),
            (1, "Loading default skin...") => Some("Cargando aspecto predeterminado..."),
            (1, "Default skin unavailable offline") => Some("Aspecto predeterminado no disponible sin conexión"),
            (1, "Cape Visibility: Hidden (Tap to Show)") => Some("Capa oculta (toca para mostrar)"),
            (1, "Cape Visibility: Shown (Tap to Hide)") => Some("Capa visible (toca para ocultar)"),
            (1, "Arm Model: Alex / Slim (3px)") => Some("Modelo de brazos: Alex / Delgado (3 px)"),
            (1, "Arm Model: Steve / Classic (4px)") => Some("Modelo de brazos: Steve / Clásico (4 px)"),
            (1, "Active Local Override") => Some("Modificación local activa"),
            (1, "Cape Hidden Locally") => Some("Capa oculta localmente"),
            (1, "Account Cloud Cape") => Some("Capa de la cuenta en la nube"),
            (1, "No Cape Equipped") => Some("Sin capa equipada"),
            (1, "Default Appearance (Steve / Classic)") => Some("Apariencia predeterminada (Steve / Clásico)"),
            (1, "Synchronizing with account service...") => Some("Sincronizando con el servicio de la cuenta..."),
            (1, "Waiting for Android file picker...") => Some("Esperando el selector de archivos de Android..."),
            (1, "Import a 64×32 PNG cape or select below") => Some("Importa una capa PNG de 64×32 o selecciona una de abajo"),
            (1, "Import a 64×64 PNG skin or select below") => Some("Importa un aspecto PNG de 64×64 o selecciona uno de abajo"),
            (1, "+ Import Cape PNG") => Some("+ Importar capa PNG"),
            (1, "+ Import Skin PNG") => Some("+ Importar aspecto PNG"),
            (1, "Active") => Some("Activo"),
            (1, "Apply") => Some("Aplicar"),
            (1, "Cloud Cape · Equipped on profile") => Some("Capa en la nube · Equipada en el perfil"),
            (1, "Cloud Cape · Tap to activate") => Some("Capa en la nube · Toca para activar"),
            (1, "Local Gallery · Currently applied") => Some("Galería local · Aplicado actualmente"),
            (1, "Local Cape PNG · Tap to equip") => Some("Capa PNG local · Toca para equipar"),
            (1, "Local Skin PNG · Tap to equip") => Some("Aspecto PNG local · Toca para equipar"),
            (1, "No custom capes in your gallery yet") => Some("Todavía no tienes capas personalizadas en la galería"),
            (1, "No custom skins in your gallery yet") => Some("Todavía no tienes aspectos personalizados en la galería"),
            (1, "Tap '+ Import Cape PNG' above to add a 64×32 cape texture from your device.") => Some("Toca «+ Importar capa PNG» para añadir una textura de capa 64×32 desde el dispositivo."),
            (1, "Tap '+ Import Skin PNG' above to add a 64×64 skin texture from your device.") => Some("Toca «+ Importar aspecto PNG» para añadir una textura de aspecto 64×64 desde el dispositivo."),
            (1, "Clear Local Cape Override") => Some("Quitar modificación de capa local"),
            (1, "Reset to Default Appearance Locally") => Some("Restablecer apariencia predeterminada local"),
            (1, "Use Cloud Appearance") => Some("Usar apariencia de la nube"),
            (1, "Syncing Cloud...") => Some("Sincronizando con la nube..."),
            (1, "Refresh Cloud Profile") => Some("Actualizar perfil de la nube"),
            (1, "Upload Selected Skin to Microsoft Profile") => Some("Subir el aspecto seleccionado al perfil de Microsoft"),
            (1, "Manage Ely.by Cloud Skin on Website") => Some("Administrar aspecto de Ely.by en el sitio web"),
            (1, "Applied locally. The account's cloud profile is unchanged.") => Some("Aplicado localmente. El perfil de la cuenta en la nube no se modificó."),
            (1, "Choose a PNG image in Android Files.") => Some("Selecciona una imagen PNG en Archivos de Android."),
            (1, "Using the account's cloud appearance. No cloud changes were made.") => Some("Usando la apariencia de la cuenta en la nube. No se realizaron cambios en la nube."),
            (1, "Local override cleared. Using the default appearance.") => Some("Se quitó la modificación local. Se usa la apariencia predeterminada."),
            (1, "Offline appearance is local to this installation.") => Some("La apariencia sin conexión es local de esta instalación."),
            (1, "Ely.by cloud skins are managed at ely.by. Custom capes can be applied locally.") => Some("Los aspectos en la nube de Ely.by se administran en ely.by. Las capas personalizadas pueden aplicarse localmente."),
            (1, "Select a local skin before uploading to your Microsoft profile.") => Some("Selecciona un aspecto local antes de subirlo a tu perfil de Microsoft."),
            (1, "Contacting account service...") => Some("Contactando con el servicio de la cuenta..."),
            (1, "Sign in before synchronizing your cloud appearance.") => Some("Inicia sesión antes de sincronizar tu apariencia en la nube."),
            (1, "The selected account changed. Open the gallery again.") => Some("La cuenta seleccionada cambió. Abre la galería de nuevo."),
            (1, "Select a skin first.") => Some("Primero selecciona un aspecto."),
            (2, "Content Library") => Some("Biblioteca de conteúdo"),
            (2, "Profile File Manager") => Some("Gerenciador de arquivos do perfil"),
            (2, "Library") => Some("Biblioteca"),
            (2, "File Manager") => Some("Gerenciador de arquivos"),
            (2, "Search installed mods, packs & shaders...") => Some("Pesquisar mods, pacotes e shaders instalados..."),
            (2, "+ Import") => Some("+ Importar"),
            (2, "Packs") => Some("Pacotes"),
            (2, "Sort: Name") => Some("Ordenar: nome"),
            (2, "Sort: Type") => Some("Ordenar: tipo"),
            (2, "Sort: Size") => Some("Ordenar: tamanho"),
            (2, "Sort: Status") => Some("Ordenar: status"),
            (2, "No local add-ons installed yet") => Some("Ainda não há complementos locais instalados"),
            (2, "No installed add-ons match your filter") => Some("Nenhum complemento instalado corresponde ao filtro"),
            (2, "Import .hmod/.jar mods, .zip resource packs, or shader packs — or browse files in File Manager.") => Some("Importe mods .hmod/.jar, pacotes de recursos .zip ou shaders; ou explore os arquivos."),
            (2, "Import Mod") => Some("Importar mod"),
            (2, "Import Pack") => Some("Importar pacote"),
            (2, "ACTIVE") => Some("ATIVO"),
            (2, "OFF") => Some("DESATIVADO"),
            (2, "Export") => Some("Exportar"),
            (2, "Delete") => Some("Excluir"),
            (2, "Import") => Some("Importar"),
            (2, "+ Folder") => Some("+ Pasta"),
            (2, "Paste") => Some("Colar"),
            (2, "Clear") => Some("Limpar"),
            (2, "Copy") => Some("Copiar"),
            (2, "Cut") => Some("Recortar"),
            (2, "Rename") => Some("Renomear"),
            (2, "This folder is empty") => Some("Esta pasta está vazia"),
            (2, "Use Import to copy files from Android storage, + Folder to create a directory, or Paste from clipboard.") => Some("Use Importar para copiar arquivos do armazenamento, + Pasta para criar uma pasta ou Colar para inserir da área de transferência."),
            (2, "Details") => Some("Detalhes"),
            (2, "Root") => Some("Raiz"),
            (2, "Worlds") => Some("Mundos"),
            (2, "Controls") => Some("Controles"),
            (2, "Shots") => Some("Capturas"),
            (2, "Reports") => Some("Relatórios"),
            (2, "Select one or more files or folders first.") => Some("Primeiro selecione um ou mais arquivos ou pastas."),
            (2, "Delete selected item?") => Some("Excluir o item selecionado?"),
            (2, "This permanently deletes the selected file(s) from this profile and cannot be undone.") => Some("Isso excluirá permanentemente os arquivos selecionados deste perfil. Esta ação não pode ser desfeita."),
            (2, "Cancel") => Some("Cancelar"),
            (2, "Confirm Delete") => Some("Confirmar exclusão"),
            (2, "Rename File or Folder") => Some("Renomear arquivo ou pasta"),
            (2, "NEW NAME") => Some("NOVO NOME"),
            (2, "Enter new filename") => Some("Digite o nome do arquivo"),
            (2, "Save Name") => Some("Salvar nome"),
            (2, "Create New Folder") => Some("Criar nova pasta"),
            (2, "Skins & Capes Studio") => Some("Estúdio de visuais e capas"),
            (2, "Preview 3D capes, manage local cape overrides, or activate cloud account capes.") => Some("Visualize capas 3D, gerencie substituições locais ou ative capas da conta na nuvem."),
            (2, "Inspect your 3D character model, switch arm styles, and manage local or cloud skins.") => Some("Examine seu personagem 3D, altere o modelo dos braços e gerencie visuais locais ou na nuvem."),
            (2, "Capes") => Some("Capas"),
            (2, "Cape Hidden") => Some("Capa oculta"),
            (2, "3D Cape View") => Some("Visualização de capa 3D"),
            (2, "Slim (3px Arms)") => Some("Fino (braços de 3 px)"),
            (2, "Classic (4px Arms)") => Some("Clássico (braços de 4 px)"),
            (2, "Loading default skin...") => Some("Carregando visual padrão..."),
            (2, "Default skin unavailable offline") => Some("Visual padrão indisponível offline"),
            (2, "Cape Visibility: Hidden (Tap to Show)") => Some("Capa oculta (toque para mostrar)"),
            (2, "Cape Visibility: Shown (Tap to Hide)") => Some("Capa visível (toque para ocultar)"),
            (2, "Arm Model: Alex / Slim (3px)") => Some("Modelo dos braços: Alex / Fino (3 px)"),
            (2, "Arm Model: Steve / Classic (4px)") => Some("Modelo dos braços: Steve / Clássico (4 px)"),
            (2, "Active Local Override") => Some("Substituição local ativa"),
            (2, "Cape Hidden Locally") => Some("Capa oculta localmente"),
            (2, "Account Cloud Cape") => Some("Capa da conta na nuvem"),
            (2, "No Cape Equipped") => Some("Nenhuma capa equipada"),
            (2, "Default Appearance (Steve / Classic)") => Some("Aparência padrão (Steve / Clássico)"),
            (2, "Synchronizing with account service...") => Some("Sincronizando com o serviço da conta..."),
            (2, "Waiting for Android file picker...") => Some("Aguardando o seletor de arquivos do Android..."),
            (2, "Import a 64×32 PNG cape or select below") => Some("Importe uma capa PNG 64×32 ou selecione abaixo"),
            (2, "Import a 64×64 PNG skin or select below") => Some("Importe um visual PNG 64×64 ou selecione abaixo"),
            (2, "+ Import Cape PNG") => Some("+ Importar capa PNG"),
            (2, "+ Import Skin PNG") => Some("+ Importar visual PNG"),
            (2, "Active") => Some("Ativo"),
            (2, "Apply") => Some("Aplicar"),
            (2, "Cloud Cape · Equipped on profile") => Some("Capa na nuvem · Equipada no perfil"),
            (2, "Cloud Cape · Tap to activate") => Some("Capa na nuvem · Toque para ativar"),
            (2, "Local Gallery · Currently applied") => Some("Galeria local · Aplicado atualmente"),
            (2, "Local Cape PNG · Tap to equip") => Some("Capa PNG local · Toque para equipar"),
            (2, "Local Skin PNG · Tap to equip") => Some("Visual PNG local · Toque para equipar"),
            (2, "No custom capes in your gallery yet") => Some("Você ainda não tem capas personalizadas na galeria"),
            (2, "No custom skins in your gallery yet") => Some("Você ainda não tem visuais personalizados na galeria"),
            (2, "Tap '+ Import Cape PNG' above to add a 64×32 cape texture from your device.") => Some("Toque em «+ Importar capa PNG» para adicionar uma textura de capa 64×32."),
            (2, "Tap '+ Import Skin PNG' above to add a 64×64 skin texture from your device.") => Some("Toque em «+ Importar visual PNG» para adicionar uma textura 64×64."),
            (2, "Clear Local Cape Override") => Some("Remover substituição local da capa"),
            (2, "Reset to Default Appearance Locally") => Some("Restaurar aparência padrão localmente"),
            (2, "Use Cloud Appearance") => Some("Usar aparência da nuvem"),
            (2, "Syncing Cloud...") => Some("Sincronizando com a nuvem..."),
            (2, "Refresh Cloud Profile") => Some("Atualizar perfil da nuvem"),
            (2, "Upload Selected Skin to Microsoft Profile") => Some("Enviar visual selecionado para o perfil Microsoft"),
            (2, "Manage Ely.by Cloud Skin on Website") => Some("Gerenciar visual da nuvem Ely.by no site"),
            (2, "Applied locally. The account's cloud profile is unchanged.") => Some("Aplicado localmente. O perfil da conta na nuvem não foi alterado."),
            (2, "Choose a PNG image in Android Files.") => Some("Escolha uma imagem PNG nos Arquivos do Android."),
            (2, "Using the account's cloud appearance. No cloud changes were made.") => Some("Usando a aparência da conta na nuvem. Nenhuma alteração foi feita."),
            (2, "Local override cleared. Using the default appearance.") => Some("Substituição local removida. Usando a aparência padrão."),
            (2, "Offline appearance is local to this installation.") => Some("A aparência offline é local desta instalação."),
            (2, "Ely.by cloud skins are managed at ely.by. Custom capes can be applied locally.") => Some("Os visuais da nuvem Ely.by são gerenciados em ely.by. Capas personalizadas podem ser aplicadas localmente."),
            (2, "Select a local skin before uploading to your Microsoft profile.") => Some("Selecione um visual local antes de enviá-lo ao perfil Microsoft."),
            (2, "Contacting account service...") => Some("Contatando o serviço da conta..."),
            (2, "Sign in before synchronizing your cloud appearance.") => Some("Entre na conta antes de sincronizar sua aparência na nuvem."),
            (2, "The selected account changed. Open the gallery again.") => Some("A conta selecionada mudou. Abra a galeria novamente."),
            (2, "Select a skin first.") => Some("Primeiro selecione um visual."),
            (3, "Content Library") => Some("Bibliothèque de contenu"),
            (3, "Profile File Manager") => Some("Gestionnaire de fichiers du profil"),
            (3, "Library") => Some("Bibliothèque"),
            (3, "File Manager") => Some("Gestionnaire de fichiers"),
            (3, "Search installed mods, packs & shaders...") => Some("Rechercher les mods, packs et shaders installés..."),
            (3, "+ Import") => Some("+ Importer"),
            (3, "Packs") => Some("Packs"),
            (3, "Sort: Name") => Some("Trier : nom"),
            (3, "Sort: Type") => Some("Trier : type"),
            (3, "Sort: Size") => Some("Trier : taille"),
            (3, "Sort: Status") => Some("Trier : statut"),
            (3, "No local add-ons installed yet") => Some("Aucun module local installé pour le moment"),
            (3, "No installed add-ons match your filter") => Some("Aucun contenu installé ne correspond au filtre"),
            (3, "Import .hmod/.jar mods, .zip resource packs, or shader packs — or browse files in File Manager.") => Some("Importez des mods .hmod/.jar, des packs de ressources .zip ou des shaders, ou parcourez les fichiers."),
            (3, "Import Mod") => Some("Importer un mod"),
            (3, "Import Pack") => Some("Importer un pack"),
            (3, "ACTIVE") => Some("ACTIF"),
            (3, "OFF") => Some("DÉSACTIVÉ"),
            (3, "Export") => Some("Exporter"),
            (3, "Delete") => Some("Supprimer"),
            (3, "Import") => Some("Importer"),
            (3, "+ Folder") => Some("+ Dossier"),
            (3, "Paste") => Some("Coller"),
            (3, "Clear") => Some("Effacer"),
            (3, "Copy") => Some("Copier"),
            (3, "Cut") => Some("Couper"),
            (3, "Rename") => Some("Renommer"),
            (3, "This folder is empty") => Some("Ce dossier est vide"),
            (3, "Use Import to copy files from Android storage, + Folder to create a directory, or Paste from clipboard.") => Some("Utilisez Importer pour copier des fichiers, + Dossier pour créer un dossier ou Coller depuis le presse-papiers."),
            (3, "Details") => Some("Détails"),
            (3, "Root") => Some("Racine"),
            (3, "Worlds") => Some("Mondes"),
            (3, "Controls") => Some("Commandes"),
            (3, "Shots") => Some("Captures"),
            (3, "Reports") => Some("Rapports"),
            (3, "Select one or more files or folders first.") => Some("Sélectionnez d’abord un ou plusieurs fichiers ou dossiers."),
            (3, "Delete selected item?") => Some("Supprimer l’élément sélectionné ?"),
            (3, "This permanently deletes the selected file(s) from this profile and cannot be undone.") => Some("Cette action supprime définitivement les fichiers sélectionnés de ce profil et ne peut pas être annulée."),
            (3, "Cancel") => Some("Annuler"),
            (3, "Confirm Delete") => Some("Confirmer la suppression"),
            (3, "Rename File or Folder") => Some("Renommer le fichier ou le dossier"),
            (3, "NEW NAME") => Some("NOUVEAU NOM"),
            (3, "Enter new filename") => Some("Saisissez le nom du fichier"),
            (3, "Save Name") => Some("Enregistrer le nom"),
            (3, "Create New Folder") => Some("Créer un dossier"),
            (3, "Skins & Capes Studio") => Some("Atelier des skins et capes"),
            (3, "Preview 3D capes, manage local cape overrides, or activate cloud account capes.") => Some("Prévisualisez les capes 3D, gérez les remplacements locaux ou activez les capes du compte cloud."),
            (3, "Inspect your 3D character model, switch arm styles, and manage local or cloud skins.") => Some("Examinez votre personnage 3D, changez le modèle des bras et gérez les skins locaux ou cloud."),
            (3, "Capes") => Some("Capes"),
            (3, "Cape Hidden") => Some("Cape masquée"),
            (3, "3D Cape View") => Some("Aperçu de cape 3D"),
            (3, "Slim (3px Arms)") => Some("Fin (bras de 3 px)"),
            (3, "Classic (4px Arms)") => Some("Classique (bras de 4 px)"),
            (3, "Loading default skin...") => Some("Chargement du skin par défaut..."),
            (3, "Default skin unavailable offline") => Some("Skin par défaut indisponible hors ligne"),
            (3, "Cape Visibility: Hidden (Tap to Show)") => Some("Cape masquée (touchez pour afficher)"),
            (3, "Cape Visibility: Shown (Tap to Hide)") => Some("Cape affichée (touchez pour masquer)"),
            (3, "Arm Model: Alex / Slim (3px)") => Some("Modèle des bras : Alex / Fin (3 px)"),
            (3, "Arm Model: Steve / Classic (4px)") => Some("Modèle des bras : Steve / Classique (4 px)"),
            (3, "Active Local Override") => Some("Remplacement local actif"),
            (3, "Cape Hidden Locally") => Some("Cape masquée localement"),
            (3, "Account Cloud Cape") => Some("Cape cloud du compte"),
            (3, "No Cape Equipped") => Some("Aucune cape équipée"),
            (3, "Default Appearance (Steve / Classic)") => Some("Apparence par défaut (Steve / Classique)"),
            (3, "Synchronizing with account service...") => Some("Synchronisation avec le service du compte..."),
            (3, "Waiting for Android file picker...") => Some("En attente du sélecteur de fichiers Android..."),
            (3, "Import a 64×32 PNG cape or select below") => Some("Importez une cape PNG 64×32 ou sélectionnez-en une ci-dessous"),
            (3, "Import a 64×64 PNG skin or select below") => Some("Importez un skin PNG 64×64 ou sélectionnez-en un ci-dessous"),
            (3, "+ Import Cape PNG") => Some("+ Importer une cape PNG"),
            (3, "+ Import Skin PNG") => Some("+ Importer un skin PNG"),
            (3, "Active") => Some("Actif"),
            (3, "Apply") => Some("Appliquer"),
            (3, "Cloud Cape · Equipped on profile") => Some("Cape cloud · Équipée sur le profil"),
            (3, "Cloud Cape · Tap to activate") => Some("Cape cloud · Touchez pour activer"),
            (3, "Local Gallery · Currently applied") => Some("Galerie locale · Actuellement appliqué"),
            (3, "Local Cape PNG · Tap to equip") => Some("Cape PNG locale · Touchez pour équiper"),
            (3, "Local Skin PNG · Tap to equip") => Some("Skin PNG local · Touchez pour équiper"),
            (3, "No custom capes in your gallery yet") => Some("Aucune cape personnalisée dans votre galerie"),
            (3, "No custom skins in your gallery yet") => Some("Aucun skin personnalisé dans votre galerie"),
            (3, "Tap '+ Import Cape PNG' above to add a 64×32 cape texture from your device.") => Some("Touchez « + Importer une cape PNG » pour ajouter une texture 64×32."),
            (3, "Tap '+ Import Skin PNG' above to add a 64×64 skin texture from your device.") => Some("Touchez « + Importer un skin PNG » pour ajouter une texture 64×64."),
            (3, "Clear Local Cape Override") => Some("Effacer le remplacement de cape local"),
            (3, "Reset to Default Appearance Locally") => Some("Rétablir l’apparence locale par défaut"),
            (3, "Use Cloud Appearance") => Some("Utiliser l’apparence cloud"),
            (3, "Syncing Cloud...") => Some("Synchronisation du cloud..."),
            (3, "Refresh Cloud Profile") => Some("Actualiser le profil cloud"),
            (3, "Upload Selected Skin to Microsoft Profile") => Some("Envoyer le skin sélectionné au profil Microsoft"),
            (3, "Manage Ely.by Cloud Skin on Website") => Some("Gérer le skin cloud Ely.by sur le site"),
            (3, "Applied locally. The account's cloud profile is unchanged.") => Some("Appliqué localement. Le profil cloud du compte n’a pas été modifié."),
            (3, "Choose a PNG image in Android Files.") => Some("Choisissez une image PNG dans les fichiers Android."),
            (3, "Using the account's cloud appearance. No cloud changes were made.") => Some("Utilisation de l’apparence cloud du compte. Aucun changement cloud effectué."),
            (3, "Local override cleared. Using the default appearance.") => Some("Remplacement local effacé. Utilisation de l’apparence par défaut."),
            (3, "Offline appearance is local to this installation.") => Some("L’apparence hors ligne est locale à cette installation."),
            (3, "Ely.by cloud skins are managed at ely.by. Custom capes can be applied locally.") => Some("Les skins cloud Ely.by se gèrent sur ely.by. Les capes personnalisées peuvent être appliquées localement."),
            (3, "Select a local skin before uploading to your Microsoft profile.") => Some("Sélectionnez un skin local avant de l’envoyer à votre profil Microsoft."),
            (3, "Contacting account service...") => Some("Connexion au service du compte..."),
            (3, "Sign in before synchronizing your cloud appearance.") => Some("Connectez-vous avant de synchroniser votre apparence cloud."),
            (3, "The selected account changed. Open the gallery again.") => Some("Le compte sélectionné a changé. Rouvrez la galerie."),
            (3, "Select a skin first.") => Some("Sélectionnez d’abord un skin."),
            (4, "Content Library") => Some("Libreria dei contenuti"),
            (4, "Profile File Manager") => Some("Gestore file del profilo"),
            (4, "Library") => Some("Libreria"),
            (4, "File Manager") => Some("Gestore file"),
            (4, "Search installed mods, packs & shaders...") => Some("Cerca mod, pacchetti e shader installati..."),
            (4, "+ Import") => Some("+ Importa"),
            (4, "Packs") => Some("Pacchetti"),
            (4, "Sort: Name") => Some("Ordina: nome"),
            (4, "Sort: Type") => Some("Ordina: tipo"),
            (4, "Sort: Size") => Some("Ordina: dimensione"),
            (4, "Sort: Status") => Some("Ordina: stato"),
            (4, "No local add-ons installed yet") => Some("Nessun componente locale installato"),
            (4, "No installed add-ons match your filter") => Some("Nessun contenuto installato corrisponde al filtro"),
            (4, "Import .hmod/.jar mods, .zip resource packs, or shader packs — or browse files in File Manager.") => Some("Importa mod .hmod/.jar, pacchetti risorse .zip o shader, oppure esplora i file."),
            (4, "Import Mod") => Some("Importa mod"),
            (4, "Import Pack") => Some("Importa pacchetto"),
            (4, "ACTIVE") => Some("ATTIVO"),
            (4, "OFF") => Some("DISATTIVATO"),
            (4, "Export") => Some("Esporta"),
            (4, "Delete") => Some("Elimina"),
            (4, "Import") => Some("Importa"),
            (4, "+ Folder") => Some("+ Cartella"),
            (4, "Paste") => Some("Incolla"),
            (4, "Clear") => Some("Pulisci"),
            (4, "Copy") => Some("Copia"),
            (4, "Cut") => Some("Taglia"),
            (4, "Rename") => Some("Rinomina"),
            (4, "This folder is empty") => Some("Questa cartella è vuota"),
            (4, "Use Import to copy files from Android storage, + Folder to create a directory, or Paste from clipboard.") => Some("Usa Importa per copiare file, + Cartella per creare una directory o Incolla dagli appunti."),
            (4, "Details") => Some("Dettagli"),
            (4, "Root") => Some("Radice"),
            (4, "Worlds") => Some("Mondi"),
            (4, "Controls") => Some("Controlli"),
            (4, "Shots") => Some("Screenshot"),
            (4, "Reports") => Some("Rapporti"),
            (4, "Select one or more files or folders first.") => Some("Seleziona prima uno o più file o cartelle."),
            (4, "Delete selected item?") => Some("Eliminare l'elemento selezionato?"),
            (4, "This permanently deletes the selected file(s) from this profile and cannot be undone.") => Some("I file selezionati verranno eliminati definitivamente da questo profilo. L'operazione non può essere annullata."),
            (4, "Cancel") => Some("Annulla"),
            (4, "Confirm Delete") => Some("Conferma eliminazione"),
            (4, "Rename File or Folder") => Some("Rinomina file o cartella"),
            (4, "NEW NAME") => Some("NUOVO NOME"),
            (4, "Enter new filename") => Some("Inserisci il nome del file"),
            (4, "Save Name") => Some("Salva nome"),
            (4, "Create New Folder") => Some("Crea nuova cartella"),
            (4, "Skins & Capes Studio") => Some("Studio skin e mantelli"),
            (4, "Preview 3D capes, manage local cape overrides, or activate cloud account capes.") => Some("Visualizza mantelli 3D, gestisci sostituzioni locali o attiva i mantelli cloud dell'account."),
            (4, "Inspect your 3D character model, switch arm styles, and manage local or cloud skins.") => Some("Esamina il personaggio 3D, cambia il modello delle braccia e gestisci skin locali o cloud."),
            (4, "Capes") => Some("Mantelli"),
            (4, "Cape Hidden") => Some("Mantello nascosto"),
            (4, "3D Cape View") => Some("Vista mantello 3D"),
            (4, "Slim (3px Arms)") => Some("Snello (braccia da 3 px)"),
            (4, "Classic (4px Arms)") => Some("Classico (braccia da 4 px)"),
            (4, "Loading default skin...") => Some("Caricamento skin predefinita..."),
            (4, "Default skin unavailable offline") => Some("Skin predefinita non disponibile offline"),
            (4, "Cape Visibility: Hidden (Tap to Show)") => Some("Mantello nascosto (tocca per mostrare)"),
            (4, "Cape Visibility: Shown (Tap to Hide)") => Some("Mantello visibile (tocca per nascondere)"),
            (4, "Arm Model: Alex / Slim (3px)") => Some("Modello braccia: Alex / Snello (3 px)"),
            (4, "Arm Model: Steve / Classic (4px)") => Some("Modello braccia: Steve / Classico (4 px)"),
            (4, "Active Local Override") => Some("Sostituzione locale attiva"),
            (4, "Cape Hidden Locally") => Some("Mantello nascosto localmente"),
            (4, "Account Cloud Cape") => Some("Mantello cloud dell'account"),
            (4, "No Cape Equipped") => Some("Nessun mantello equipaggiato"),
            (4, "Default Appearance (Steve / Classic)") => Some("Aspetto predefinito (Steve / Classico)"),
            (4, "Synchronizing with account service...") => Some("Sincronizzazione con il servizio account..."),
            (4, "Waiting for Android file picker...") => Some("In attesa del selettore file Android..."),
            (4, "Import a 64×32 PNG cape or select below") => Some("Importa un mantello PNG 64×32 o selezionalo qui sotto"),
            (4, "Import a 64×64 PNG skin or select below") => Some("Importa una skin PNG 64×64 o selezionala qui sotto"),
            (4, "+ Import Cape PNG") => Some("+ Importa mantello PNG"),
            (4, "+ Import Skin PNG") => Some("+ Importa skin PNG"),
            (4, "Active") => Some("Attivo"),
            (4, "Apply") => Some("Applica"),
            (4, "Cloud Cape · Equipped on profile") => Some("Mantello cloud · Equipaggiato sul profilo"),
            (4, "Cloud Cape · Tap to activate") => Some("Mantello cloud · Tocca per attivare"),
            (4, "Local Gallery · Currently applied") => Some("Galleria locale · Attualmente applicato"),
            (4, "Local Cape PNG · Tap to equip") => Some("Mantello PNG locale · Tocca per equipaggiare"),
            (4, "Local Skin PNG · Tap to equip") => Some("Skin PNG locale · Tocca per equipaggiare"),
            (4, "No custom capes in your gallery yet") => Some("Non ci sono ancora mantelli personalizzati nella galleria"),
            (4, "No custom skins in your gallery yet") => Some("Non ci sono ancora skin personalizzate nella galleria"),
            (4, "Tap '+ Import Cape PNG' above to add a 64×32 cape texture from your device.") => Some("Tocca «+ Importa mantello PNG» per aggiungere una texture 64×32."),
            (4, "Tap '+ Import Skin PNG' above to add a 64×64 skin texture from your device.") => Some("Tocca «+ Importa skin PNG» per aggiungere una texture 64×64."),
            (4, "Clear Local Cape Override") => Some("Rimuovi sostituzione mantello locale"),
            (4, "Reset to Default Appearance Locally") => Some("Ripristina aspetto predefinito locale"),
            (4, "Use Cloud Appearance") => Some("Usa aspetto cloud"),
            (4, "Syncing Cloud...") => Some("Sincronizzazione cloud..."),
            (4, "Refresh Cloud Profile") => Some("Aggiorna profilo cloud"),
            (4, "Upload Selected Skin to Microsoft Profile") => Some("Carica la skin selezionata sul profilo Microsoft"),
            (4, "Manage Ely.by Cloud Skin on Website") => Some("Gestisci skin cloud Ely.by sul sito"),
            (4, "Applied locally. The account's cloud profile is unchanged.") => Some("Applicato localmente. Il profilo cloud dell'account non è stato modificato."),
            (4, "Choose a PNG image in Android Files.") => Some("Scegli un'immagine PNG nei File Android."),
            (4, "Using the account's cloud appearance. No cloud changes were made.") => Some("Uso dell'aspetto cloud dell'account. Nessuna modifica cloud effettuata."),
            (4, "Local override cleared. Using the default appearance.") => Some("Sostituzione locale rimossa. Uso dell'aspetto predefinito."),
            (4, "Offline appearance is local to this installation.") => Some("L'aspetto offline è locale a questa installazione."),
            (4, "Ely.by cloud skins are managed at ely.by. Custom capes can be applied locally.") => Some("Le skin cloud Ely.by si gestiscono su ely.by. I mantelli personalizzati possono essere applicati localmente."),
            (4, "Select a local skin before uploading to your Microsoft profile.") => Some("Seleziona una skin locale prima di caricarla sul profilo Microsoft."),
            (4, "Contacting account service...") => Some("Contatto del servizio account..."),
            (4, "Sign in before synchronizing your cloud appearance.") => Some("Accedi prima di sincronizzare il tuo aspetto cloud."),
            (4, "The selected account changed. Open the gallery again.") => Some("L'account selezionato è cambiato. Riapri la galleria."),
            (4, "Select a skin first.") => Some("Seleziona prima una skin."),
            (5, "Content Library") => Some("Inhaltsbibliothek"),
            (5, "Profile File Manager") => Some("Profil-Dateimanager"),
            (5, "Library") => Some("Bibliothek"),
            (5, "File Manager") => Some("Dateimanager"),
            (5, "Search installed mods, packs & shaders...") => Some("Installierte Mods, Pakete und Shader suchen..."),
            (5, "+ Import") => Some("+ Importieren"),
            (5, "Packs") => Some("Pakete"),
            (5, "Sort: Name") => Some("Sortieren: Name"),
            (5, "Sort: Type") => Some("Sortieren: Typ"),
            (5, "Sort: Size") => Some("Sortieren: Größe"),
            (5, "Sort: Status") => Some("Sortieren: Status"),
            (5, "No local add-ons installed yet") => Some("Noch keine lokalen Erweiterungen installiert"),
            (5, "No installed add-ons match your filter") => Some("Keine installierten Inhalte entsprechen dem Filter"),
            (5, "Import .hmod/.jar mods, .zip resource packs, or shader packs — or browse files in File Manager.") => Some("Importiere .hmod/.jar-Mods, .zip-Ressourcenpakete oder Shaderpakete oder durchsuche Dateien."),
            (5, "Import Mod") => Some("Mod importieren"),
            (5, "Import Pack") => Some("Paket importieren"),
            (5, "ACTIVE") => Some("AKTIV"),
            (5, "OFF") => Some("AUS"),
            (5, "Export") => Some("Exportieren"),
            (5, "Delete") => Some("Löschen"),
            (5, "Import") => Some("Importieren"),
            (5, "+ Folder") => Some("+ Ordner"),
            (5, "Paste") => Some("Einfügen"),
            (5, "Clear") => Some("Leeren"),
            (5, "Copy") => Some("Kopieren"),
            (5, "Cut") => Some("Ausschneiden"),
            (5, "Rename") => Some("Umbenennen"),
            (5, "This folder is empty") => Some("Dieser Ordner ist leer"),
            (5, "Use Import to copy files from Android storage, + Folder to create a directory, or Paste from clipboard.") => Some("Mit Importieren Dateien kopieren, mit + Ordner einen Ordner erstellen oder Inhalte aus der Zwischenablage einfügen."),
            (5, "Details") => Some("Details"),
            (5, "Root") => Some("Stamm"),
            (5, "Worlds") => Some("Welten"),
            (5, "Controls") => Some("Steuerung"),
            (5, "Shots") => Some("Screenshots"),
            (5, "Reports") => Some("Berichte"),
            (5, "Select one or more files or folders first.") => Some("Wähle zuerst eine oder mehrere Dateien oder Ordner aus."),
            (5, "Delete selected item?") => Some("Ausgewähltes Element löschen?"),
            (5, "This permanently deletes the selected file(s) from this profile and cannot be undone.") => Some("Die ausgewählten Dateien werden dauerhaft aus diesem Profil gelöscht. Dies kann nicht rückgängig gemacht werden."),
            (5, "Cancel") => Some("Abbrechen"),
            (5, "Confirm Delete") => Some("Löschen bestätigen"),
            (5, "Rename File or Folder") => Some("Datei oder Ordner umbenennen"),
            (5, "NEW NAME") => Some("NEUER NAME"),
            (5, "Enter new filename") => Some("Dateinamen eingeben"),
            (5, "Save Name") => Some("Namen speichern"),
            (5, "Create New Folder") => Some("Neuen Ordner erstellen"),
            (5, "Skins & Capes Studio") => Some("Skin- und Umhangstudio"),
            (5, "Preview 3D capes, manage local cape overrides, or activate cloud account capes.") => Some("Zeige 3D-Umhänge an, verwalte lokale Umhang-Überschreibungen oder aktiviere Cloud-Umhänge."),
            (5, "Inspect your 3D character model, switch arm styles, and manage local or cloud skins.") => Some("Untersuche dein 3D-Charaktermodell, ändere die Armform und verwalte lokale oder Cloud-Skins."),
            (5, "Capes") => Some("Umhänge"),
            (5, "Cape Hidden") => Some("Umhang verborgen"),
            (5, "3D Cape View") => Some("3D-Umhangansicht"),
            (5, "Slim (3px Arms)") => Some("Schmal (3-px-Arme)"),
            (5, "Classic (4px Arms)") => Some("Klassisch (4-px-Arme)"),
            (5, "Loading default skin...") => Some("Standardskin wird geladen..."),
            (5, "Default skin unavailable offline") => Some("Standardskin offline nicht verfügbar"),
            (5, "Cape Visibility: Hidden (Tap to Show)") => Some("Umhang verborgen (tippen zum Anzeigen)"),
            (5, "Cape Visibility: Shown (Tap to Hide)") => Some("Umhang sichtbar (tippen zum Ausblenden)"),
            (5, "Arm Model: Alex / Slim (3px)") => Some("Arm-Modell: Alex / Schmal (3 px)"),
            (5, "Arm Model: Steve / Classic (4px)") => Some("Arm-Modell: Steve / Klassisch (4 px)"),
            (5, "Active Local Override") => Some("Lokale Überschreibung aktiv"),
            (5, "Cape Hidden Locally") => Some("Umhang lokal verborgen"),
            (5, "Account Cloud Cape") => Some("Cloud-Umhang des Kontos"),
            (5, "No Cape Equipped") => Some("Kein Umhang ausgerüstet"),
            (5, "Default Appearance (Steve / Classic)") => Some("Standardaussehen (Steve / Klassisch)"),
            (5, "Synchronizing with account service...") => Some("Kontodienst wird synchronisiert..."),
            (5, "Waiting for Android file picker...") => Some("Warten auf Android-Dateiauswahl..."),
            (5, "Import a 64×32 PNG cape or select below") => Some("64×32-PNG-Umhang importieren oder unten auswählen"),
            (5, "Import a 64×64 PNG skin or select below") => Some("64×64-PNG-Skin importieren oder unten auswählen"),
            (5, "+ Import Cape PNG") => Some("+ PNG-Umhang importieren"),
            (5, "+ Import Skin PNG") => Some("+ PNG-Skin importieren"),
            (5, "Active") => Some("Aktiv"),
            (5, "Apply") => Some("Anwenden"),
            (5, "Cloud Cape · Equipped on profile") => Some("Cloud-Umhang · Im Profil ausgerüstet"),
            (5, "Cloud Cape · Tap to activate") => Some("Cloud-Umhang · Zum Aktivieren tippen"),
            (5, "Local Gallery · Currently applied") => Some("Lokale Galerie · Derzeit angewendet"),
            (5, "Local Cape PNG · Tap to equip") => Some("Lokaler PNG-Umhang · Zum Ausrüsten tippen"),
            (5, "Local Skin PNG · Tap to equip") => Some("Lokaler PNG-Skin · Zum Ausrüsten tippen"),
            (5, "No custom capes in your gallery yet") => Some("Noch keine eigenen Umhänge in deiner Galerie"),
            (5, "No custom skins in your gallery yet") => Some("Noch keine eigenen Skins in deiner Galerie"),
            (5, "Tap '+ Import Cape PNG' above to add a 64×32 cape texture from your device.") => Some("Tippe auf „+ PNG-Umhang importieren“, um eine 64×32-Textur hinzuzufügen."),
            (5, "Tap '+ Import Skin PNG' above to add a 64×64 skin texture from your device.") => Some("Tippe auf „+ PNG-Skin importieren“, um eine 64×64-Textur hinzuzufügen."),
            (5, "Clear Local Cape Override") => Some("Lokale Umhang-Überschreibung entfernen"),
            (5, "Reset to Default Appearance Locally") => Some("Lokal auf Standardaussehen zurücksetzen"),
            (5, "Use Cloud Appearance") => Some("Cloud-Aussehen verwenden"),
            (5, "Syncing Cloud...") => Some("Cloud wird synchronisiert..."),
            (5, "Refresh Cloud Profile") => Some("Cloud-Profil aktualisieren"),
            (5, "Upload Selected Skin to Microsoft Profile") => Some("Ausgewählten Skin ins Microsoft-Profil hochladen"),
            (5, "Manage Ely.by Cloud Skin on Website") => Some("Ely.by-Cloud-Skin auf der Website verwalten"),
            (5, "Applied locally. The account's cloud profile is unchanged.") => Some("Lokal angewendet. Das Cloud-Profil des Kontos bleibt unverändert."),
            (5, "Choose a PNG image in Android Files.") => Some("Wähle eine PNG-Datei in Android-Dateien aus."),
            (5, "Using the account's cloud appearance. No cloud changes were made.") => Some("Das Cloud-Aussehen des Kontos wird verwendet. Es wurden keine Cloud-Änderungen vorgenommen."),
            (5, "Local override cleared. Using the default appearance.") => Some("Lokale Überschreibung entfernt. Standardsaussehen wird verwendet."),
            (5, "Offline appearance is local to this installation.") => Some("Das Offline-Aussehen gilt nur für diese Installation."),
            (5, "Ely.by cloud skins are managed at ely.by. Custom capes can be applied locally.") => Some("Ely.by-Cloud-Skins werden auf ely.by verwaltet. Eigene Umhänge können lokal angewendet werden."),
            (5, "Select a local skin before uploading to your Microsoft profile.") => Some("Wähle vor dem Hochladen in dein Microsoft-Profil einen lokalen Skin aus."),
            (5, "Contacting account service...") => Some("Kontodienst wird kontaktiert..."),
            (5, "Sign in before synchronizing your cloud appearance.") => Some("Melde dich an, bevor du dein Cloud-Aussehen synchronisierst."),
            (5, "The selected account changed. Open the gallery again.") => Some("Das ausgewählte Konto wurde geändert. Öffne die Galerie erneut."),
            (5, "Select a skin first.") => Some("Wähle zuerst einen Skin aus."),
            (6, "Content Library") => Some("コンテンツライブラリ"),
            (6, "Profile File Manager") => Some("プロファイルファイルマネージャー"),
            (6, "Library") => Some("ライブラリ"),
            (6, "File Manager") => Some("ファイルマネージャー"),
            (6, "Search installed mods, packs & shaders...") => Some("インストール済みのMOD・パック・シェーダーを検索..."),
            (6, "+ Import") => Some("+ インポート"),
            (6, "Packs") => Some("パック"),
            (6, "Sort: Name") => Some("並べ替え：名前"),
            (6, "Sort: Type") => Some("並べ替え：種類"),
            (6, "Sort: Size") => Some("並べ替え：サイズ"),
            (6, "Sort: Status") => Some("並べ替え：状態"),
            (6, "No local add-ons installed yet") => Some("ローカルの追加コンテンツはまだありません"),
            (6, "No installed add-ons match your filter") => Some("条件に一致するインストール済みコンテンツはありません"),
            (6, "Import .hmod/.jar mods, .zip resource packs, or shader packs — or browse files in File Manager.") => Some(".hmod/.jar MOD、.zip リソースパック、シェーダーパックをインポートするか、ファイルマネージャーで参照してください。"),
            (6, "Import Mod") => Some("MODをインポート"),
            (6, "Import Pack") => Some("パックをインポート"),
            (6, "ACTIVE") => Some("有効"),
            (6, "OFF") => Some("無効"),
            (6, "Export") => Some("エクスポート"),
            (6, "Delete") => Some("削除"),
            (6, "Import") => Some("インポート"),
            (6, "+ Folder") => Some("+ フォルダー"),
            (6, "Paste") => Some("貼り付け"),
            (6, "Clear") => Some("クリア"),
            (6, "Copy") => Some("コピー"),
            (6, "Cut") => Some("切り取り"),
            (6, "Rename") => Some("名前を変更"),
            (6, "This folder is empty") => Some("このフォルダーは空です"),
            (6, "Use Import to copy files from Android storage, + Folder to create a directory, or Paste from clipboard.") => Some("インポートでファイルをコピーし、+ フォルダーで作成、貼り付けでクリップボードから追加します。"),
            (6, "Details") => Some("詳細"),
            (6, "Root") => Some("ルート"),
            (6, "Worlds") => Some("ワールド"),
            (6, "Controls") => Some("コントロール"),
            (6, "Shots") => Some("スクリーンショット"),
            (6, "Reports") => Some("レポート"),
            (6, "Select one or more files or folders first.") => Some("先にファイルまたはフォルダーを選択してください。"),
            (6, "Delete selected item?") => Some("選択した項目を削除しますか？"),
            (6, "This permanently deletes the selected file(s) from this profile and cannot be undone.") => Some("選択したファイルはこのプロファイルから完全に削除され、元に戻せません。"),
            (6, "Cancel") => Some("キャンセル"),
            (6, "Confirm Delete") => Some("削除を確認"),
            (6, "Rename File or Folder") => Some("ファイルまたはフォルダー名を変更"),
            (6, "NEW NAME") => Some("新しい名前"),
            (6, "Enter new filename") => Some("ファイル名を入力"),
            (6, "Save Name") => Some("名前を保存"),
            (6, "Create New Folder") => Some("新しいフォルダーを作成"),
            (6, "Skins & Capes Studio") => Some("スキン＆マントスタジオ"),
            (6, "Preview 3D capes, manage local cape overrides, or activate cloud account capes.") => Some("3Dマントをプレビューし、ローカル設定を管理するか、アカウントのクラウドマントを有効にします。"),
            (6, "Inspect your 3D character model, switch arm styles, and manage local or cloud skins.") => Some("3Dキャラクターを確認し、腕のモデルを切り替え、ローカルまたはクラウドのスキンを管理します。"),
            (6, "Capes") => Some("マント"),
            (6, "Cape Hidden") => Some("マント非表示"),
            (6, "3D Cape View") => Some("3Dマント表示"),
            (6, "Slim (3px Arms)") => Some("スリム（腕3px）"),
            (6, "Classic (4px Arms)") => Some("クラシック（腕4px）"),
            (6, "Loading default skin...") => Some("デフォルトスキンを読み込み中..."),
            (6, "Default skin unavailable offline") => Some("オフラインではデフォルトスキンを利用できません"),
            (6, "Cape Visibility: Hidden (Tap to Show)") => Some("マント非表示（タップで表示）"),
            (6, "Cape Visibility: Shown (Tap to Hide)") => Some("マント表示（タップで非表示）"),
            (6, "Arm Model: Alex / Slim (3px)") => Some("腕モデル：Alex / スリム（3px）"),
            (6, "Arm Model: Steve / Classic (4px)") => Some("腕モデル：Steve / クラシック（4px）"),
            (6, "Active Local Override") => Some("ローカル上書きが有効"),
            (6, "Cape Hidden Locally") => Some("ローカルでマントを非表示"),
            (6, "Account Cloud Cape") => Some("アカウントのクラウドマント"),
            (6, "No Cape Equipped") => Some("マント未装備"),
            (6, "Default Appearance (Steve / Classic)") => Some("デフォルト外観（Steve / クラシック）"),
            (6, "Synchronizing with account service...") => Some("アカウントサービスと同期中..."),
            (6, "Waiting for Android file picker...") => Some("Androidファイル選択を待機中..."),
            (6, "Import a 64×32 PNG cape or select below") => Some("64×32 PNGマントをインポートするか、下から選択"),
            (6, "Import a 64×64 PNG skin or select below") => Some("64×64 PNGスキンをインポートするか、下から選択"),
            (6, "+ Import Cape PNG") => Some("+ PNGマントをインポート"),
            (6, "+ Import Skin PNG") => Some("+ PNGスキンをインポート"),
            (6, "Active") => Some("有効"),
            (6, "Apply") => Some("適用"),
            (6, "Cloud Cape · Equipped on profile") => Some("クラウドマント · プロフィールに装備中"),
            (6, "Cloud Cape · Tap to activate") => Some("クラウドマント · タップして有効化"),
            (6, "Local Gallery · Currently applied") => Some("ローカルギャラリー · 適用中"),
            (6, "Local Cape PNG · Tap to equip") => Some("ローカルPNGマント · タップして装備"),
            (6, "Local Skin PNG · Tap to equip") => Some("ローカルPNGスキン · タップして適用"),
            (6, "No custom capes in your gallery yet") => Some("ギャラリーにカスタムマントはありません"),
            (6, "No custom skins in your gallery yet") => Some("ギャラリーにカスタムスキンはありません"),
            (6, "Tap '+ Import Cape PNG' above to add a 64×32 cape texture from your device.") => Some("上の「+ PNGマントをインポート」をタップして64×32テクスチャを追加します。"),
            (6, "Tap '+ Import Skin PNG' above to add a 64×64 skin texture from your device.") => Some("上の「+ PNGスキンをインポート」をタップして64×64テクスチャを追加します。"),
            (6, "Clear Local Cape Override") => Some("ローカルマント設定を解除"),
            (6, "Reset to Default Appearance Locally") => Some("ローカル表示をデフォルトに戻す"),
            (6, "Use Cloud Appearance") => Some("クラウドの外観を使用"),
            (6, "Syncing Cloud...") => Some("クラウドを同期中..."),
            (6, "Refresh Cloud Profile") => Some("クラウドプロフィールを更新"),
            (6, "Upload Selected Skin to Microsoft Profile") => Some("選択したスキンをMicrosoftプロフィールにアップロード"),
            (6, "Manage Ely.by Cloud Skin on Website") => Some("ウェブサイトでEly.byクラウドスキンを管理"),
            (6, "Applied locally. The account's cloud profile is unchanged.") => Some("ローカルに適用しました。アカウントのクラウドプロフィールは変更されていません。"),
            (6, "Choose a PNG image in Android Files.") => Some("AndroidのファイルからPNG画像を選択してください。"),
            (6, "Using the account's cloud appearance. No cloud changes were made.") => Some("アカウントのクラウド外観を使用しています。クラウドへの変更はありません。"),
            (6, "Local override cleared. Using the default appearance.") => Some("ローカル設定を解除しました。デフォルトの外観を使用します。"),
            (6, "Offline appearance is local to this installation.") => Some("オフラインの外観はこのインストール内のみで有効です。"),
            (6, "Ely.by cloud skins are managed at ely.by. Custom capes can be applied locally.") => Some("Ely.byのクラウドスキンはely.byで管理します。カスタムマントはローカルで適用できます。"),
            (6, "Select a local skin before uploading to your Microsoft profile.") => Some("Microsoftプロフィールにアップロードする前にローカルスキンを選択してください。"),
            (6, "Contacting account service...") => Some("アカウントサービスに接続中..."),
            (6, "Sign in before synchronizing your cloud appearance.") => Some("クラウド外観を同期するにはサインインしてください。"),
            (6, "The selected account changed. Open the gallery again.") => Some("選択したアカウントが変更されました。ギャラリーを再度開いてください。"),
            (6, "Select a skin first.") => Some("先にスキンを選択してください。"),
            (7, "Content Library") => Some("内容库"),
            (7, "Profile File Manager") => Some("配置文件管理器"),
            (7, "Library") => Some("库"),
            (7, "File Manager") => Some("文件管理器"),
            (7, "Search installed mods, packs & shaders...") => Some("搜索已安装的模组、资源包和光影..."),
            (7, "+ Import") => Some("+ 导入"),
            (7, "Packs") => Some("资源包"),
            (7, "Sort: Name") => Some("排序：名称"),
            (7, "Sort: Type") => Some("排序：类型"),
            (7, "Sort: Size") => Some("排序：大小"),
            (7, "Sort: Status") => Some("排序：状态"),
            (7, "No local add-ons installed yet") => Some("尚未安装本地附加内容"),
            (7, "No installed add-ons match your filter") => Some("没有符合筛选条件的已安装内容"),
            (7, "Import .hmod/.jar mods, .zip resource packs, or shader packs — or browse files in File Manager.") => Some("导入 .hmod/.jar 模组、.zip 资源包或光影包，也可以在文件管理器中浏览文件。"),
            (7, "Import Mod") => Some("导入模组"),
            (7, "Import Pack") => Some("导入资源包"),
            (7, "ACTIVE") => Some("已启用"),
            (7, "OFF") => Some("已关闭"),
            (7, "Export") => Some("导出"),
            (7, "Delete") => Some("删除"),
            (7, "Import") => Some("导入"),
            (7, "+ Folder") => Some("+ 文件夹"),
            (7, "Paste") => Some("粘贴"),
            (7, "Clear") => Some("清除"),
            (7, "Copy") => Some("复制"),
            (7, "Cut") => Some("剪切"),
            (7, "Rename") => Some("重命名"),
            (7, "This folder is empty") => Some("此文件夹为空"),
            (7, "Use Import to copy files from Android storage, + Folder to create a directory, or Paste from clipboard.") => Some("使用“导入”复制文件，使用“+ 文件夹”创建目录，或从剪贴板粘贴。"),
            (7, "Details") => Some("详情"),
            (7, "Root") => Some("根目录"),
            (7, "Worlds") => Some("世界"),
            (7, "Controls") => Some("控制"),
            (7, "Shots") => Some("截图"),
            (7, "Reports") => Some("报告"),
            (7, "Select one or more files or folders first.") => Some("请先选择一个或多个文件或文件夹。"),
            (7, "Delete selected item?") => Some("确定删除所选项目吗？"),
            (7, "This permanently deletes the selected file(s) from this profile and cannot be undone.") => Some("这将从此配置文件中永久删除所选文件，且无法撤销。"),
            (7, "Cancel") => Some("取消"),
            (7, "Confirm Delete") => Some("确认删除"),
            (7, "Rename File or Folder") => Some("重命名文件或文件夹"),
            (7, "NEW NAME") => Some("新名称"),
            (7, "Enter new filename") => Some("输入文件名"),
            (7, "Save Name") => Some("保存名称"),
            (7, "Create New Folder") => Some("新建文件夹"),
            (7, "Skins & Capes Studio") => Some("皮肤与披风工作室"),
            (7, "Preview 3D capes, manage local cape overrides, or activate cloud account capes.") => Some("预览3D披风、管理本地披风覆盖，或启用账户云端披风。"),
            (7, "Inspect your 3D character model, switch arm styles, and manage local or cloud skins.") => Some("查看3D角色模型、切换手臂样式，并管理本地或云端皮肤。"),
            (7, "Capes") => Some("披风"),
            (7, "Cape Hidden") => Some("披风已隐藏"),
            (7, "3D Cape View") => Some("3D披风视图"),
            (7, "Slim (3px Arms)") => Some("纤细型（3像素手臂）"),
            (7, "Classic (4px Arms)") => Some("经典型（4像素手臂）"),
            (7, "Loading default skin...") => Some("正在加载默认皮肤..."),
            (7, "Default skin unavailable offline") => Some("离线时无法使用默认皮肤"),
            (7, "Cape Visibility: Hidden (Tap to Show)") => Some("披风已隐藏（点击显示）"),
            (7, "Cape Visibility: Shown (Tap to Hide)") => Some("披风已显示（点击隐藏）"),
            (7, "Arm Model: Alex / Slim (3px)") => Some("手臂模型：Alex / 纤细型（3像素）"),
            (7, "Arm Model: Steve / Classic (4px)") => Some("手臂模型：Steve / 经典型（4像素）"),
            (7, "Active Local Override") => Some("本地覆盖已启用"),
            (7, "Cape Hidden Locally") => Some("本地已隐藏披风"),
            (7, "Account Cloud Cape") => Some("账户云端披风"),
            (7, "No Cape Equipped") => Some("未装备披风"),
            (7, "Default Appearance (Steve / Classic)") => Some("默认外观（Steve / 经典型）"),
            (7, "Synchronizing with account service...") => Some("正在与账户服务同步..."),
            (7, "Waiting for Android file picker...") => Some("正在等待 Android 文件选择器..."),
            (7, "Import a 64×32 PNG cape or select below") => Some("导入64×32 PNG披风，或在下方选择"),
            (7, "Import a 64×64 PNG skin or select below") => Some("导入64×64 PNG皮肤，或在下方选择"),
            (7, "+ Import Cape PNG") => Some("+ 导入PNG披风"),
            (7, "+ Import Skin PNG") => Some("+ 导入PNG皮肤"),
            (7, "Active") => Some("已启用"),
            (7, "Apply") => Some("应用"),
            (7, "Cloud Cape · Equipped on profile") => Some("云端披风 · 已装备到个人资料"),
            (7, "Cloud Cape · Tap to activate") => Some("云端披风 · 点击启用"),
            (7, "Local Gallery · Currently applied") => Some("本地图库 · 当前已应用"),
            (7, "Local Cape PNG · Tap to equip") => Some("本地PNG披风 · 点击装备"),
            (7, "Local Skin PNG · Tap to equip") => Some("本地PNG皮肤 · 点击应用"),
            (7, "No custom capes in your gallery yet") => Some("图库中尚无自定义披风"),
            (7, "No custom skins in your gallery yet") => Some("图库中尚无自定义皮肤"),
            (7, "Tap '+ Import Cape PNG' above to add a 64×32 cape texture from your device.") => Some("点击上方“+ 导入PNG披风”，从设备添加64×32纹理。"),
            (7, "Tap '+ Import Skin PNG' above to add a 64×64 skin texture from your device.") => Some("点击上方“+ 导入PNG皮肤”，从设备添加64×64纹理。"),
            (7, "Clear Local Cape Override") => Some("清除本地披风覆盖"),
            (7, "Reset to Default Appearance Locally") => Some("在本地恢复默认外观"),
            (7, "Use Cloud Appearance") => Some("使用云端外观"),
            (7, "Syncing Cloud...") => Some("正在同步云端..."),
            (7, "Refresh Cloud Profile") => Some("刷新云端个人资料"),
            (7, "Upload Selected Skin to Microsoft Profile") => Some("将所选皮肤上传到 Microsoft 个人资料"),
            (7, "Manage Ely.by Cloud Skin on Website") => Some("在网站管理 Ely.by 云端皮肤"),
            (7, "Applied locally. The account's cloud profile is unchanged.") => Some("已在本地应用。账户云端资料未更改。"),
            (7, "Choose a PNG image in Android Files.") => Some("请在 Android 文件中选择 PNG 图片。"),
            (7, "Using the account's cloud appearance. No cloud changes were made.") => Some("正在使用账户云端外观。未更改云端数据。"),
            (7, "Local override cleared. Using the default appearance.") => Some("已清除本地覆盖。正在使用默认外观。"),
            (7, "Offline appearance is local to this installation.") => Some("离线外观仅适用于此安装。"),
            (7, "Ely.by cloud skins are managed at ely.by. Custom capes can be applied locally.") => Some("Ely.by 云端皮肤在 ely.by 管理。自定义披风可在本地应用。"),
            (7, "Select a local skin before uploading to your Microsoft profile.") => Some("上传到 Microsoft 个人资料前，请先选择本地皮肤。"),
            (7, "Contacting account service...") => Some("正在联系账户服务..."),
            (7, "Sign in before synchronizing your cloud appearance.") => Some("请先登录，再同步云端外观。"),
            (7, "The selected account changed. Open the gallery again.") => Some("所选账户已更改。请重新打开图库。"),
            (7, "Select a skin first.") => Some("请先选择皮肤。"),
            (1, "All") => Some("Todos"),
            (1, "Mods") => Some("Mods"),
            (1, "Shaders") => Some("Shaders"),
            (1, "Resource Packs") => Some("Paquetes de recursos"),
            (1, "Skins") => Some("Aspectos"),
            (1, "Active Local") => Some("Local activo"),
            (1, "Active Cloud Cape") => Some("Capa de la nube activa"),
            (1, "Cloud Profile") => Some("Perfil de la nube"),
            (1, "Folder") => Some("Carpeta"),
            (1, "Tap to open") => Some("Toca para abrir"),
            (1, "Delete selected items") => Some("Eliminar elementos seleccionados"),
            (2, "All") => Some("Todos"),
            (2, "Mods") => Some("Mods"),
            (2, "Shaders") => Some("Shaders"),
            (2, "Resource Packs") => Some("Pacotes de recursos"),
            (2, "Skins") => Some("Visuais"),
            (2, "Active Local") => Some("Local ativo"),
            (2, "Active Cloud Cape") => Some("Capa da nuvem ativa"),
            (2, "Cloud Profile") => Some("Perfil da nuvem"),
            (2, "Folder") => Some("Pasta"),
            (2, "Tap to open") => Some("Toque para abrir"),
            (2, "Delete selected items") => Some("Excluir itens selecionados"),
            (3, "All") => Some("Tout"),
            (3, "Mods") => Some("Mods"),
            (3, "Shaders") => Some("Shaders"),
            (3, "Resource Packs") => Some("Packs de ressources"),
            (3, "Skins") => Some("Skins"),
            (3, "Active Local") => Some("Local actif"),
            (3, "Active Cloud Cape") => Some("Cape cloud active"),
            (3, "Cloud Profile") => Some("Profil cloud"),
            (3, "Folder") => Some("Dossier"),
            (3, "Tap to open") => Some("Touchez pour ouvrir"),
            (3, "Delete selected items") => Some("Supprimer les éléments sélectionnés"),
            (4, "All") => Some("Tutti"),
            (4, "Mods") => Some("Mod"),
            (4, "Shaders") => Some("Shader"),
            (4, "Resource Packs") => Some("Pacchetti risorse"),
            (4, "Skins") => Some("Skin"),
            (4, "Active Local") => Some("Locale attivo"),
            (4, "Active Cloud Cape") => Some("Mantello cloud attivo"),
            (4, "Cloud Profile") => Some("Profilo cloud"),
            (4, "Folder") => Some("Cartella"),
            (4, "Tap to open") => Some("Tocca per aprire"),
            (4, "Delete selected items") => Some("Elimina elementi selezionati"),
            (5, "All") => Some("Alle"),
            (5, "Mods") => Some("Mods"),
            (5, "Shaders") => Some("Shader"),
            (5, "Resource Packs") => Some("Ressourcenpakete"),
            (5, "Skins") => Some("Skins"),
            (5, "Active Local") => Some("Lokal aktiv"),
            (5, "Active Cloud Cape") => Some("Cloud-Umhang aktiv"),
            (5, "Cloud Profile") => Some("Cloud-Profil"),
            (5, "Folder") => Some("Ordner"),
            (5, "Tap to open") => Some("Zum Öffnen tippen"),
            (5, "Delete selected items") => Some("Ausgewählte Elemente löschen"),
            (6, "All") => Some("すべて"),
            (6, "Mods") => Some("MOD"),
            (6, "Shaders") => Some("シェーダー"),
            (6, "Resource Packs") => Some("リソースパック"),
            (6, "Skins") => Some("スキン"),
            (6, "Active Local") => Some("ローカル有効"),
            (6, "Active Cloud Cape") => Some("有効なクラウドマント"),
            (6, "Cloud Profile") => Some("クラウドプロフィール"),
            (6, "Folder") => Some("フォルダー"),
            (6, "Tap to open") => Some("タップして開く"),
            (6, "Delete selected items") => Some("選択した項目を削除"),
            (7, "All") => Some("全部"),
            (7, "Mods") => Some("模组"),
            (7, "Shaders") => Some("光影"),
            (7, "Resource Packs") => Some("资源包"),
            (7, "Skins") => Some("皮肤"),
            (7, "Active Local") => Some("本地已启用"),
            (7, "Active Cloud Cape") => Some("已启用云端披风"),
            (7, "Cloud Profile") => Some("云端个人资料"),
            (7, "Folder") => Some("文件夹"),
            (7, "Tap to open") => Some("点击打开"),
            (7, "Delete selected items") => Some("删除所选项目"),
            (1, "MOD") => Some("MOD"),
            (1, "PACK") => Some("PAQUETE"),
            (1, "SHADER") => Some("SHADER"),
            (1, "item(s)") => Some("elementos"),
            (2, "MOD") => Some("MOD"),
            (2, "PACK") => Some("PACOTE"),
            (2, "SHADER") => Some("SHADER"),
            (2, "item(s)") => Some("itens"),
            (3, "MOD") => Some("MOD"),
            (3, "PACK") => Some("PACK"),
            (3, "SHADER") => Some("SHADER"),
            (3, "item(s)") => Some("éléments"),
            (4, "MOD") => Some("MOD"),
            (4, "PACK") => Some("PACCHETTO"),
            (4, "SHADER") => Some("SHADER"),
            (4, "item(s)") => Some("elementi"),
            (5, "MOD") => Some("MOD"),
            (5, "PACK") => Some("PAKET"),
            (5, "SHADER") => Some("SHADER"),
            (5, "item(s)") => Some("Elemente"),
            (6, "MOD") => Some("MOD"),
            (6, "PACK") => Some("パック"),
            (6, "SHADER") => Some("シェーダー"),
            (6, "item(s)") => Some("項目"),
            (7, "MOD") => Some("模组"),
            (7, "PACK") => Some("资源包"),
            (7, "SHADER") => Some("光影"),
            (7, "item(s)") => Some("个项目"),
            (1, "FOLDER NAME") => Some("NOMBRE DE CARPETA"),
            (1, "Enter folder name") => Some("Escribe el nombre de la carpeta"),
            (1, "Create Folder") => Some("Crear carpeta"),
            (1, "Location") => Some("Ubicación"),
            (1, "Path") => Some("Ruta"),
            (1, "Kind") => Some("Tipo"),
            (1, "Size") => Some("Tamaño"),
            (1, "bytes") => Some("bytes"),
            (1, "Modified") => Some("Modificado"),
            (1, "Done") => Some("Listo"),
            (1, "Close") => Some("Cerrar"),
            (1, "Target") => Some("Destino"),
            (1, "Slashes and '..' are rejected") => Some("No se permiten barras ni '..'"),
            (2, "FOLDER NAME") => Some("NOME DA PASTA"),
            (2, "Enter folder name") => Some("Digite o nome da pasta"),
            (2, "Create Folder") => Some("Criar pasta"),
            (2, "Location") => Some("Localização"),
            (2, "Path") => Some("Caminho"),
            (2, "Kind") => Some("Tipo"),
            (2, "Size") => Some("Tamanho"),
            (2, "bytes") => Some("bytes"),
            (2, "Modified") => Some("Modificado"),
            (2, "Done") => Some("Concluído"),
            (2, "Close") => Some("Fechar"),
            (2, "Target") => Some("Destino"),
            (2, "Slashes and '..' are rejected") => Some("Barras e '..' não são permitidos"),
            (3, "FOLDER NAME") => Some("NOM DU DOSSIER"),
            (3, "Enter folder name") => Some("Saisissez le nom du dossier"),
            (3, "Create Folder") => Some("Créer le dossier"),
            (3, "Location") => Some("Emplacement"),
            (3, "Path") => Some("Chemin"),
            (3, "Kind") => Some("Type"),
            (3, "Size") => Some("Taille"),
            (3, "bytes") => Some("octets"),
            (3, "Modified") => Some("Modifié"),
            (3, "Done") => Some("Terminé"),
            (3, "Close") => Some("Fermer"),
            (3, "Target") => Some("Cible"),
            (3, "Slashes and '..' are rejected") => Some("Les barres et '..' sont interdits"),
            (4, "FOLDER NAME") => Some("NOME CARTELLA"),
            (4, "Enter folder name") => Some("Inserisci il nome della cartella"),
            (4, "Create Folder") => Some("Crea cartella"),
            (4, "Location") => Some("Posizione"),
            (4, "Path") => Some("Percorso"),
            (4, "Kind") => Some("Tipo"),
            (4, "Size") => Some("Dimensione"),
            (4, "bytes") => Some("byte"),
            (4, "Modified") => Some("Modificato"),
            (4, "Done") => Some("Fatto"),
            (4, "Close") => Some("Chiudi"),
            (4, "Target") => Some("Destinazione"),
            (4, "Slashes and '..' are rejected") => Some("Le barre e '..' non sono consentiti"),
            (5, "FOLDER NAME") => Some("ORDNERNAME"),
            (5, "Enter folder name") => Some("Ordnernamen eingeben"),
            (5, "Create Folder") => Some("Ordner erstellen"),
            (5, "Location") => Some("Speicherort"),
            (5, "Path") => Some("Pfad"),
            (5, "Kind") => Some("Typ"),
            (5, "Size") => Some("Größe"),
            (5, "bytes") => Some("Bytes"),
            (5, "Modified") => Some("Geändert"),
            (5, "Done") => Some("Fertig"),
            (5, "Close") => Some("Schließen"),
            (5, "Target") => Some("Ziel"),
            (5, "Slashes and '..' are rejected") => Some("Schrägstriche und '..' sind nicht erlaubt"),
            (6, "FOLDER NAME") => Some("フォルダー名"),
            (6, "Enter folder name") => Some("フォルダー名を入力"),
            (6, "Create Folder") => Some("フォルダーを作成"),
            (6, "Location") => Some("場所"),
            (6, "Path") => Some("パス"),
            (6, "Kind") => Some("種類"),
            (6, "Size") => Some("サイズ"),
            (6, "bytes") => Some("バイト"),
            (6, "Modified") => Some("更新日時"),
            (6, "Done") => Some("完了"),
            (6, "Close") => Some("閉じる"),
            (6, "Target") => Some("対象"),
            (6, "Slashes and '..' are rejected") => Some("スラッシュと '..' は使用できません"),
            (7, "FOLDER NAME") => Some("文件夹名称"),
            (7, "Enter folder name") => Some("输入文件夹名称"),
            (7, "Create Folder") => Some("创建文件夹"),
            (7, "Location") => Some("位置"),
            (7, "Path") => Some("路径"),
            (7, "Kind") => Some("类型"),
            (7, "Size") => Some("大小"),
            (7, "bytes") => Some("字节"),
            (7, "Modified") => Some("修改时间"),
            (7, "Done") => Some("完成"),
            (7, "Close") => Some("关闭"),
            (7, "Target") => Some("目标"),
            (7, "Slashes and '..' are rejected") => Some("不允许使用斜杠和 '..'"),
            (1, "Clipboard is empty.") => Some("El portapapeles está vacío."),
            (1, "Searching... You can switch tabs while results load.") => Some("Buscando... Puedes cambiar de pestaña mientras se cargan los resultados."),
            (1, "No Horizon shader packs match this search. Try another query or import a .hshader.") => Some("No hay paquetes de shaders de Horizon que coincidan. Prueba otra búsqueda o importa un .hshader."),
            (1, "Download cancelled") => Some("Descarga cancelada"),
            (1, "Unsupported download source") => Some("Fuente de descarga no compatible"),
            (1, "Native .hnmod mods are temporarily unsupported on Android. Built-in mods remain available.") => Some("Los mods .hnmod nativos no son compatibles temporalmente con Android. Los mods integrados siguen disponibles."),
            (1, "Selection saved for the next game launch") => Some("Selección guardada para el próximo inicio del juego."),
            (1, "Refusing a redirected content path") => Some("Se rechazó una ruta de contenido redirigida."),
            (1, "Invalid content filename") => Some("El nombre del archivo de contenido no es válido."),
            (1, "Refusing a redirected content directory") => Some("Se rechazó un directorio de contenido redirigido."),
            (1, "Only an explicitly selected regular add-on file can be removed") => Some("Solo se puede eliminar un archivo de complemento normal seleccionado explícitamente."),
            (1, "Copied") => Some("Copiado"),
            (1, "Moved") => Some("Movido"),
            (1, "Pasted") => Some("Pegado"),
            (1, "Installed {count} item(s). Open Play to load this profile.") => Some("Se instalaron {count} elementos. Abre Jugar para cargar este perfil."),
            (1, "Installed {}. Enable it in Installed after reviewing its capabilities in game Mods.") => Some("Se instaló {}. Actívalo en Instalados después de revisar sus capacidades en Mods del juego."),
            (2, "Clipboard is empty.") => Some("A área de transferência está vazia."),
            (2, "Searching... You can switch tabs while results load.") => Some("Pesquisando... Você pode trocar de aba enquanto os resultados carregam."),
            (2, "No Horizon shader packs match this search. Try another query or import a .hshader.") => Some("Nenhum pacote de shaders Horizon corresponde à busca. Tente outra consulta ou importe um .hshader."),
            (2, "Download cancelled") => Some("Download cancelado"),
            (2, "Unsupported download source") => Some("Fonte de download não compatível"),
            (2, "Native .hnmod mods are temporarily unsupported on Android. Built-in mods remain available.") => Some("Mods .hnmod nativos estão temporariamente indisponíveis no Android. Os mods integrados continuam disponíveis."),
            (2, "Selection saved for the next game launch") => Some("Seleção salva para a próxima inicialização do jogo."),
            (2, "Refusing a redirected content path") => Some("Caminho de conteúdo redirecionado recusado."),
            (2, "Invalid content filename") => Some("Nome de arquivo de conteúdo inválido."),
            (2, "Refusing a redirected content directory") => Some("Diretório de conteúdo redirecionado recusado."),
            (2, "Only an explicitly selected regular add-on file can be removed") => Some("Somente um arquivo de complemento comum selecionado explicitamente pode ser removido."),
            (2, "Copied") => Some("Copiado"),
            (2, "Moved") => Some("Movido"),
            (2, "Pasted") => Some("Colado"),
            (2, "Installed {count} item(s). Open Play to load this profile.") => Some("{count} itens instalados. Abra Jogar para carregar este perfil."),
            (2, "Installed {}. Enable it in Installed after reviewing its capabilities in game Mods.") => Some("{} instalado. Ative em Instalados após revisar seus recursos nos Mods do jogo."),
            (3, "Clipboard is empty.") => Some("Le presse-papiers est vide."),
            (3, "Searching... You can switch tabs while results load.") => Some("Recherche... Vous pouvez changer d’onglet pendant le chargement."),
            (3, "No Horizon shader packs match this search. Try another query or import a .hshader.") => Some("Aucun pack de shaders Horizon ne correspond. Essayez une autre recherche ou importez un .hshader."),
            (3, "Download cancelled") => Some("Téléchargement annulé"),
            (3, "Unsupported download source") => Some("Source de téléchargement non prise en charge"),
            (3, "Native .hnmod mods are temporarily unsupported on Android. Built-in mods remain available.") => Some("Les mods .hnmod natifs sont temporairement indisponibles sur Android. Les mods intégrés restent disponibles."),
            (3, "Selection saved for the next game launch") => Some("Sélection enregistrée pour le prochain lancement du jeu."),
            (3, "Refusing a redirected content path") => Some("Chemin de contenu redirigé refusé."),
            (3, "Invalid content filename") => Some("Nom de fichier de contenu invalide."),
            (3, "Refusing a redirected content directory") => Some("Dossier de contenu redirigé refusé."),
            (3, "Only an explicitly selected regular add-on file can be removed") => Some("Seul un fichier d’extension standard explicitement sélectionné peut être supprimé."),
            (3, "Copied") => Some("Copié"),
            (3, "Moved") => Some("Déplacé"),
            (3, "Pasted") => Some("Collé"),
            (3, "Installed {count} item(s). Open Play to load this profile.") => Some("{count} éléments installés. Ouvrez Jouer pour charger ce profil."),
            (3, "Installed {}. Enable it in Installed after reviewing its capabilities in game Mods.") => Some("{} installé. Activez-le dans Installés après avoir vérifié ses capacités dans les mods du jeu."),
            (4, "Clipboard is empty.") => Some("Gli appunti sono vuoti."),
            (4, "Searching... You can switch tabs while results load.") => Some("Ricerca... Puoi cambiare scheda mentre i risultati vengono caricati."),
            (4, "No Horizon shader packs match this search. Try another query or import a .hshader.") => Some("Nessun pacchetto shader Horizon corrisponde. Prova un'altra ricerca o importa un .hshader."),
            (4, "Download cancelled") => Some("Download annullato"),
            (4, "Unsupported download source") => Some("Fonte di download non supportata"),
            (4, "Native .hnmod mods are temporarily unsupported on Android. Built-in mods remain available.") => Some("I mod .hnmod nativi non sono temporaneamente supportati su Android. I mod integrati restano disponibili."),
            (4, "Selection saved for the next game launch") => Some("Selezione salvata per il prossimo avvio del gioco."),
            (4, "Refusing a redirected content path") => Some("Percorso del contenuto reindirizzato rifiutato."),
            (4, "Invalid content filename") => Some("Nome file del contenuto non valido."),
            (4, "Refusing a redirected content directory") => Some("Cartella del contenuto reindirizzata rifiutata."),
            (4, "Only an explicitly selected regular add-on file can be removed") => Some("È possibile rimuovere solo un file aggiuntivo normale selezionato esplicitamente."),
            (4, "Copied") => Some("Copiato"),
            (4, "Moved") => Some("Spostato"),
            (4, "Pasted") => Some("Incollato"),
            (4, "Installed {count} item(s). Open Play to load this profile.") => Some("Installati {count} elementi. Apri Gioca per caricare questo profilo."),
            (4, "Installed {}. Enable it in Installed after reviewing its capabilities in game Mods.") => Some("{} installato. Attivalo in Installati dopo averne verificato le funzionalità nei mod del gioco."),
            (5, "Clipboard is empty.") => Some("Die Zwischenablage ist leer."),
            (5, "Searching... You can switch tabs while results load.") => Some("Suche... Du kannst während des Ladens die Tabs wechseln."),
            (5, "No Horizon shader packs match this search. Try another query or import a .hshader.") => Some("Keine Horizon-Shaderpakete entsprechen der Suche. Versuche eine andere Suche oder importiere ein .hshader."),
            (5, "Download cancelled") => Some("Download abgebrochen"),
            (5, "Unsupported download source") => Some("Nicht unterstützte Downloadquelle"),
            (5, "Native .hnmod mods are temporarily unsupported on Android. Built-in mods remain available.") => Some("Native .hnmod-Mods werden vorübergehend nicht auf Android unterstützt. Integrierte Mods bleiben verfügbar."),
            (5, "Selection saved for the next game launch") => Some("Auswahl für den nächsten Spielstart gespeichert."),
            (5, "Refusing a redirected content path") => Some("Umgeleiteter Inhaltspfad wurde abgelehnt."),
            (5, "Invalid content filename") => Some("Ungültiger Inhaltsdateiname."),
            (5, "Refusing a redirected content directory") => Some("Umgeleitetes Inhaltsverzeichnis wurde abgelehnt."),
            (5, "Only an explicitly selected regular add-on file can be removed") => Some("Nur eine ausdrücklich ausgewählte reguläre Erweiterungsdatei kann entfernt werden."),
            (5, "Copied") => Some("Kopiert"),
            (5, "Moved") => Some("Verschoben"),
            (5, "Pasted") => Some("Eingefügt"),
            (5, "Installed {count} item(s). Open Play to load this profile.") => Some("{count} Elemente installiert. Öffne Spielen, um dieses Profil zu laden."),
            (5, "Installed {}. Enable it in Installed after reviewing its capabilities in game Mods.") => Some("{} installiert. Aktiviere es unter Installiert, nachdem du die Funktionen in den Spiel-Mods geprüft hast."),
            (6, "Clipboard is empty.") => Some("クリップボードは空です。"),
            (6, "Searching... You can switch tabs while results load.") => Some("検索中... 読み込み中もタブを切り替えられます。"),
            (6, "No Horizon shader packs match this search. Try another query or import a .hshader.") => Some("一致するHorizonシェーダーパックはありません。別の検索を試すか、.hshaderをインポートしてください。"),
            (6, "Download cancelled") => Some("ダウンロードをキャンセルしました"),
            (6, "Unsupported download source") => Some("サポートされていないダウンロード元"),
            (6, "Native .hnmod mods are temporarily unsupported on Android. Built-in mods remain available.") => Some("ネイティブ .hnmod MODは現在Androidで一時的にサポートされていません。内蔵MODは引き続き利用できます。"),
            (6, "Selection saved for the next game launch") => Some("選択内容を次回起動用に保存しました。"),
            (6, "Refusing a redirected content path") => Some("リダイレクトされたコンテンツパスを拒否しました。"),
            (6, "Invalid content filename") => Some("無効なコンテンツファイル名です。"),
            (6, "Refusing a redirected content directory") => Some("リダイレクトされたコンテンツディレクトリを拒否しました。"),
            (6, "Only an explicitly selected regular add-on file can be removed") => Some("明示的に選択された通常のアドオンファイルのみ削除できます。"),
            (6, "Copied") => Some("コピーしました"),
            (6, "Moved") => Some("移動しました"),
            (6, "Pasted") => Some("貼り付けました"),
            (6, "Installed {count} item(s). Open Play to load this profile.") => Some("{count}件をインストールしました。プロフィールを読み込むにはプレイを開いてください。"),
            (6, "Installed {}. Enable it in Installed after reviewing its capabilities in game Mods.") => Some("{}をインストールしました。ゲーム内MODで機能を確認してからインストール済みで有効にしてください。"),
            (7, "Clipboard is empty.") => Some("剪贴板为空。"),
            (7, "Searching... You can switch tabs while results load.") => Some("正在搜索... 加载结果时可以切换标签页。"),
            (7, "No Horizon shader packs match this search. Try another query or import a .hshader.") => Some("没有匹配的 Horizon 光影包。请尝试其他搜索，或导入 .hshader。"),
            (7, "Download cancelled") => Some("下载已取消"),
            (7, "Unsupported download source") => Some("不支持的下载来源"),
            (7, "Native .hnmod mods are temporarily unsupported on Android. Built-in mods remain available.") => Some("Android 暂时不支持原生 .hnmod 模组。内置模组仍可使用。"),
            (7, "Selection saved for the next game launch") => Some("已保存选择，将在下次启动游戏时生效。"),
            (7, "Refusing a redirected content path") => Some("已拒绝重定向的内容路径。"),
            (7, "Invalid content filename") => Some("内容文件名无效。"),
            (7, "Refusing a redirected content directory") => Some("已拒绝重定向的内容目录。"),
            (7, "Only an explicitly selected regular add-on file can be removed") => Some("只能删除明确选中的普通附加内容文件。"),
            (7, "Copied") => Some("已复制"),
            (7, "Moved") => Some("已移动"),
            (7, "Pasted") => Some("已粘贴"),
            (7, "Installed {count} item(s). Open Play to load this profile.") => Some("已安装 {count} 个项目。打开“开始游戏”以加载此配置。"),
            (7, "Installed {}. Enable it in Installed after reviewing its capabilities in game Mods.") => Some("已安装 {}。请在游戏内模组中检查其功能后，在“已安装”中启用。"),
            (1, "Cloud profile synchronized. Local overrides are kept separate.") => Some("Perfil de la nube sincronizado. Las modificaciones locales se mantienen separadas."),
            (1, "Official default skin checksum mismatch") => Some("La suma de verificación del aspecto oficial no coincide."),
            (2, "Cloud profile synchronized. Local overrides are kept separate.") => Some("Perfil da nuvem sincronizado. As substituições locais permanecem separadas."),
            (2, "Official default skin checksum mismatch") => Some("A soma de verificação do visual oficial não corresponde."),
            (3, "Cloud profile synchronized. Local overrides are kept separate.") => Some("Profil cloud synchronisé. Les remplacements locaux restent séparés."),
            (3, "Official default skin checksum mismatch") => Some("La somme de contrôle du skin officiel ne correspond pas."),
            (4, "Cloud profile synchronized. Local overrides are kept separate.") => Some("Profilo cloud sincronizzato. Le sostituzioni locali restano separate."),
            (4, "Official default skin checksum mismatch") => Some("Il checksum della skin ufficiale non corrisponde."),
            (5, "Cloud profile synchronized. Local overrides are kept separate.") => Some("Cloud-Profil synchronisiert. Lokale Überschreibungen bleiben getrennt."),
            (5, "Official default skin checksum mismatch") => Some("Die Prüfsumme des offiziellen Skins stimmt nicht überein."),
            (6, "Cloud profile synchronized. Local overrides are kept separate.") => Some("クラウドプロフィールを同期しました。ローカル設定は別に保持されます。"),
            (6, "Official default skin checksum mismatch") => Some("公式スキンのチェックサムが一致しません。"),
            (7, "Cloud profile synchronized. Local overrides are kept separate.") => Some("云端个人资料已同步。本地覆盖内容保持独立。"),
            (7, "Official default skin checksum mismatch") => Some("官方皮肤校验和不匹配。"),
        _ => None,
    };
    if let Some(value) = exact {
        return Some(value.to_owned());
    }
    if let Some((prefix, suffix)) = text.split_once(" (") {
        if suffix.ends_with(')') && suffix[..suffix.len() - 1].chars().all(|c| c.is_ascii_digit()) {
            if let Some(label) = pavo_content_library_text(lang, prefix) {
                return Some(format!("{label} ({suffix}"));
            }
        }
    }
    if let Some(error) = text.strip_prefix("Default skin unavailable: ") {
        if let Some(label) = pavo_content_library_text(lang, "Default skin unavailable offline") {
            return Some(format!("{label}: {error}"));
        }
    }
    if let Some(value) = text.strip_prefix("Active Local: ") {
        if let Some(label) = pavo_content_library_text(lang, "Active Local") {
            return Some(format!("{label}: {value}"));
        }
    }
    if let Some(value) = text.strip_prefix("Active Cloud Cape: ") {
        if let Some(label) = pavo_content_library_text(lang, "Active Cloud Cape") {
            return Some(format!("{label}: {value}"));
        }
    }
    if let Some(value) = text.strip_prefix("Cloud Profile (") {
        if let Some(label) = pavo_content_library_text(lang, "Cloud Profile") {
            return Some(format!("{label} ({value}"));
        }
    }
    if let Some(value) = text.strip_prefix("Paste (") {
        if let Some(label) = pavo_content_library_text(lang, "Paste") {
            return Some(format!("{label} ({value}"));
        }
    }
    if let Some(value) = text.strip_prefix("Delete (") {
        if let Some(label) = pavo_content_library_text(lang, "Delete") {
            return Some(format!("{label} ({value}"));
        }
    }
    if let Some(value) = text.strip_prefix("Delete ") {
        if let Some(count) = value.strip_suffix(" selected items?") {
            if count.chars().all(|c| c.is_ascii_digit()) {
                let message = match lang {
                    1 => format!("¿Eliminar {count} elementos seleccionados?"),
                    2 => format!("Excluir {count} itens selecionados?"),
                    3 => format!("Supprimer les {count} éléments sélectionnés ?"),
                    4 => format!("Eliminare {count} elementi selezionati?"),
                    5 => format!("{count} ausgewählte Elemente löschen?"),
                    6 => format!("選択した{count}件の項目を削除しますか？"),
                    7 => format!("确定删除所选的 {count} 个项目吗？"),
                    _ => format!("Delete {count} selected items?"),
                };
                return Some(message);
            }
        }
    }
    if let Some(value) = text.strip_prefix("Installed ") {
        if let Some(count) = value.strip_suffix(" item(s). Open Play to load this profile.") {
            if count.chars().all(|c| c.is_ascii_digit()) {
                let message = match lang {
                    1 => "elementos instalados. Abre Jugar para cargar este perfil.",
                    2 => "itens instalados. Abra Jogar para carregar este perfil.",
                    3 => "éléments installés. Ouvrez Jouer pour charger ce profil.",
                    4 => "elementi installati. Apri Gioca per caricare questo profilo.",
                    5 => "Elemente installiert. Öffne Spielen, um dieses Profil zu laden.",
                    6 => "件をインストールしました。プロフィールを読み込むにはプレイを開いてください。",
                    7 => "个项目已安装。打开“开始游戏”以加载此配置。",
                    _ => "items installed. Open Play to load this profile.",
                };
                return Some(format!("{count} {message}"));
            }
        }
        if let Some(name) = value.strip_suffix(". Enable it in Installed after reviewing its capabilities in game Mods.") {
            let message = match lang {
                1 => "Se instaló {name}. Actívalo en Instalados después de revisar sus capacidades en Mods del juego.",
                2 => "{name} instalado. Ative em Instalados após revisar seus recursos nos Mods do jogo.",
                3 => "{name} installé. Activez-le dans Installés après avoir vérifié ses capacités dans les mods du jeu.",
                4 => "{name} installato. Attivalo in Installati dopo averne verificato le funzionalità nei mod del gioco.",
                5 => "{name} installiert. Aktiviere es unter Installiert, nachdem du die Funktionen in den Spiel-Mods geprüft hast.",
                6 => "{name}をインストールしました。ゲーム内MODで機能を確認してからインストール済みで有効にしてください。",
                7 => "已安装 {name}。请在游戏内模组中检查其功能后，在“已安装”中启用。",
                _ => "Installed {name}. Enable it in Installed after reviewing its capabilities in game Mods.",
            };
            return Some(message.replace("{name}", name));
        }
    }
    if let Some(value) = text.strip_prefix("Folder  •  ") {
        if let Some((count, _)) = value.split_once(" item(s)  •  Tap to open") {
            if let Some(label) = pavo_content_library_text(lang, "Folder") {
                if let Some(tap) = pavo_content_library_text(lang, "Tap to open") {
                    if let Some(unit) = pavo_content_library_text(lang, "item(s)") {
                        return Some(format!("{label}  •  {count} {unit}  •  {tap}"));
                    }
                }
            }
        }
    }
    let mut localized = text.to_owned();
    for label in ["Location", "Path", "Kind", "Size", "bytes", "Modified", "Target"] {
        if let Some(value) = pavo_content_library_text(lang, label) {
            localized = localized.replace(&format!("{label}:"), &format!("{value}:"));
        }
    }
    if let Some(value) = pavo_content_library_text(lang, "Slashes and '..' are rejected") {
        localized = localized.replace("(Slashes and '..' are rejected)", &format!("({value})"));
    }
    if let Some(value) = pavo_content_library_text(lang, "bytes") {
        localized = localized.replace(" bytes)", &format!(" {value})"));
    }
    if localized != text {
        return Some(localized);
    }
    None
}

fn pavo_profile_touch_text(lang: u8, text: &str) -> Option<String> {
    let translations: Option<[&str; 8]> = match text {
        "Choose profile" => Some(["Choose profile", "Elegir perfil", "Escolher perfil", "Choisir un profil", "Scegli profilo", "Profil auswählen", "プロフィールを選択", "选择配置文件"]),
        "Each profile keeps its own game settings and saves." => Some(["Each profile keeps its own game settings and saves.", "Cada perfil conserva sus propios ajustes y partidas.", "Cada perfil mantém suas próprias configurações e mundos.", "Chaque profil conserve ses propres paramètres et sauvegardes.", "Ogni profilo mantiene le proprie impostazioni e i propri salvataggi.", "Jedes Profil hat eigene Spieleinstellungen und Spielstände.", "各プロフィールでゲーム設定とセーブデータが個別に保存されます。", "每个配置文件都有独立的游戏设置和存档。"]),
        "Default profile" => Some(["Default profile", "Perfil predeterminado", "Perfil padrão", "Profil par défaut", "Profilo predefinito", "Standardprofil", "デフォルトプロフィール", "默认配置文件"]),
        "Separate saves, mods and packs" => Some(["Separate saves, mods and packs", "Partidas, mods y paquetes separados", "Mundos, mods e pacotes separados", "Sauvegardes, mods et packs séparés", "Salvataggi, mod e pacchetti separati", "Eigene Spielstände, Mods und Pakete", "セーブデータ、MOD、パックを個別に管理", "独立的存档、模组和资源包"]),
        "Create profile" => Some(["Create profile", "Crear perfil", "Criar perfil", "Créer un profil", "Crea profilo", "Profil erstellen", "プロフィールを作成", "创建配置文件"]),
        "Cancel" => Some(["Cancel", "Cancelar", "Cancelar", "Annuler", "Annulla", "Abbrechen", "キャンセル", "取消"]),
        "Horizon Control Hub" => Some(["Horizon Control Hub", "Centro de control Horizon", "Central de Controle Horizon", "Centre de contrôle Horizon", "Centro di controllo Horizon", "Horizon-Steuerzentrale", "Horizon コントロールハブ", "Horizon 控制中心"]),
        "Configure touch controls, virtual mouse & feedback" => Some(["Configure touch controls, virtual mouse & feedback", "Configura los controles táctiles, el ratón virtual y la respuesta háptica.", "Configure os controles por toque, o mouse virtual e o feedback.", "Configurez les commandes tactiles, la souris virtuelle et le retour haptique.", "Configura i controlli touch, il mouse virtuale e il feedback.", "Touch-Steuerung, virtuelle Maus und Feedback konfigurieren", "タッチ操作、仮想マウス、フィードバックを設定", "配置触控、虚拟鼠标和反馈"]),
        "MCPE Controls" => Some(["MCPE Controls", "Controles MCPE", "Controles MCPE", "Commandes MCPE", "Controlli MCPE", "MCPE-Steuerung", "MCPE 操作", "MCPE 控制"]),
        "GoyControl HUD" => Some(["GoyControl HUD", "HUD de GoyControl", "HUD do GoyControl", "HUD GoyControl", "HUD GoyControl", "GoyControl-HUD", "GoyControl HUD", "GoyControl HUD"]),
        "Done" => Some(["Done", "Hecho", "Concluído", "Terminé", "Fatto", "Fertig", "完了", "完成"]),
        "Recommended" => Some(["Recommended", "Recomendado", "Recomendado", "Recommandé", "Consigliato", "Empfohlen", "おすすめ", "推荐"]),
        "Controls" => Some(["Controls", "Controles", "Controles", "Commandes", "Controlli", "Steuerung", "操作", "控制"]),
        "Aiming" => Some(["Aiming", "Apuntado", "Mira", "Visée", "Mira", "Zielen", "照準", "瞄准"]),
        "Buttons" => Some(["Buttons", "Botones", "Botões", "Boutons", "Pulsanti", "Schaltflächen", "ボタン", "按钮"]),
        "Advanced" => Some(["Advanced", "Avanzado", "Avançado", "Avancé", "Avanzate", "Erweitert", "詳細設定", "高级"]),
        "REAL-TIME 3D RESOLUTION & PERFORMANCE" => Some(["REAL-TIME 3D RESOLUTION & PERFORMANCE", "RESOLUCIÓN 3D EN TIEMPO REAL Y RENDIMIENTO", "RESOLUÇÃO 3D EM TEMPO REAL E DESEMPENHO", "RÉSOLUTION 3D EN TEMPS RÉEL ET PERFORMANCES", "RISOLUZIONE 3D IN TEMPO REALE E PRESTAZIONI", "3D-AUFLÖSUNG IN ECHTZEIT UND LEISTUNG", "リアルタイム3D解像度とパフォーマンス", "实时 3D 分辨率与性能"]),
        "Real-Time 3D Resolution Scale (Zero-Lag)" => Some(["Real-Time 3D Resolution Scale (Zero-Lag)", "Escala de resolución 3D en tiempo real (sin retraso)", "Escala de resolução 3D em tempo real (sem atraso)", "Échelle de résolution 3D en temps réel (sans latence)", "Scala di risoluzione 3D in tempo reale (senza ritardo)", "3D-Auflösung in Echtzeit (ohne Verzögerung)", "リアルタイム3D解像度スケール（遅延なし）", "实时 3D 分辨率缩放（零延迟）"]),
        "FAST AIM, VIRTUAL MOUSE & CONTROLS" => Some(["FAST AIM, VIRTUAL MOUSE & CONTROLS", "PUNTERÍA RÁPIDA, RATÓN VIRTUAL Y CONTROLES", "MIRA RÁPIDA, MOUSE VIRTUAL E CONTROLES", "VISÉE RAPIDE, SOURIS VIRTUELLE ET COMMANDES", "MIRA RAPIDA, MOUSE VIRTUALE E CONTROLLI", "SCHNELLES ZIELEN, VIRTUELLE MAUS UND STEUERUNG", "高速照準、仮想マウス、操作", "快速瞄准、虚拟鼠标与控制"]),
        "Touch Look Sensitivity" => Some(["Touch Look Sensitivity", "Sensibilidad de cámara táctil", "Sensibilidade da câmera por toque", "Sensibilité de la caméra tactile", "Sensibilità visuale touch", "Touch-Kameraempfindlichkeit", "タッチ視点感度", "触控视角灵敏度"]),
        "Virtual Mouse Pointer" => Some(["Virtual Mouse Pointer", "Puntero del ratón virtual", "Ponteiro do mouse virtual", "Pointeur de souris virtuelle", "Puntatore del mouse virtuale", "Virtueller Mauszeiger", "仮想マウスポインター", "虚拟鼠标指针"]),
        "Off by default; enable for desktop pointer in menus & inventory" => Some(["Off by default; enable for desktop pointer in menus & inventory", "Desactivado por defecto; actívalo para usar un puntero de escritorio en los menús y el inventario", "Desativado por padrão; ative para usar o ponteiro nos menus e no inventário", "Désactivé par défaut ; activez-le pour utiliser le pointeur dans les menus et l’inventaire", "Disattivato per impostazione predefinita; attivalo per usare il puntatore nei menu e nell'inventario", "Standardmäßig aus; für einen Desktop-Zeiger in Menüs und Inventar aktivieren", "デフォルトはオフ。メニューやインベントリでデスクトップ用ポインターを使う場合に有効化", "默认关闭；启用后可在菜单和物品栏中使用桌面指针"]),
        "Virtual Mouse Speed" => Some(["Virtual Mouse Speed", "Velocidad del ratón virtual", "Velocidade do mouse virtual", "Vitesse de la souris virtuelle", "Velocità del mouse virtuale", "Geschwindigkeit der virtuellen Maus", "仮想マウス速度", "虚拟鼠标速度"]),
        "Switch Control System" => Some(["Switch Control System", "Cambiar sistema de controles", "Alternar sistema de controle", "Changer de système de commandes", "Cambia sistema di controllo", "Steuerungssystem wechseln", "操作システムを切り替え", "切换控制系统"]),
        "Customize Controls" => Some(["Customize Controls", "Personalizar controles", "Personalizar controles", "Personnaliser les commandes", "Personalizza controlli", "Steuerung anpassen", "操作をカスタマイズ", "自定义控制"]),
        "Open layout & property studio" => Some(["Open layout & property studio", "Abrir el editor de diseño y propiedades", "Abrir o editor de layout e propriedades", "Ouvrir l’éditeur de disposition et de propriétés", "Apri l'editor di layout e proprietà", "Layout- und Eigenschafteneditor öffnen", "レイアウトとプロパティの編集画面を開く", "打开布局和属性编辑器"]),
        "In-Game Animations" => Some(["In-Game Animations", "Animaciones del juego", "Animações do jogo", "Animations en jeu", "Animazioni di gioco", "Spielanimationen", "ゲーム内アニメーション", "游戏内动画"]),
        "Animated block textures, view bobbing, FOV transitions & menu motion" => Some(["Animated block textures, view bobbing, FOV transitions & menu motion", "Texturas animadas, balanceo de cámara, transiciones del campo de visión y movimiento de menús", "Texturas animadas, balanço da câmera, transições de FOV e movimento dos menus", "Textures animées, oscillation de la vue, transitions du champ de vision et animations des menus", "Texture animate, oscillazione visuale, transizioni FOV e animazioni dei menu", "Animierte Blocktexturen, Sichtbewegung, FOV-Übergänge und Menüanimationen", "ブロックのアニメーション、視点の揺れ、FOV遷移、メニューの動き", "方块动画纹理、视角晃动、视野变化和菜单动画"]),
        "CONTROL MODE" => Some(["CONTROL MODE", "MODO DE CONTROL", "MODO DE CONTROLE", "MODE DE COMMANDE", "MODALITÀ DI CONTROLLO", "STEUERUNGSMODUS", "操作モード", "控制模式"]),
        "MCPE (Default)" => Some(["MCPE (Default)", "MCPE (predeterminado)", "MCPE (padrão)", "MCPE (par défaut)", "MCPE (predefinito)", "MCPE (Standard)", "MCPE（デフォルト）", "MCPE（默认）"]),
        "Vanilla touch controls" => Some(["Vanilla touch controls", "Controles táctiles originales", "Controles de toque padrão", "Commandes tactiles d’origine", "Controlli touch predefiniti", "Standard-Touchsteuerung", "標準タッチ操作", "原版触控"]),
        "GoyControl" => Some(["GoyControl", "GoyControl", "GoyControl", "GoyControl", "GoyControl", "GoyControl", "GoyControl", "GoyControl"]),
        "Custom layout & keybinds" => Some(["Custom layout & keybinds", "Diseño y asignaciones personalizados", "Layout e teclas personalizados", "Disposition et raccourcis personnalisés", "Layout e tasti personalizzati", "Eigenes Layout und Tastenbelegung", "カスタムレイアウトとキー割り当て", "自定义布局和按键绑定"]),
        "POINTER, CAMERA & AIM" => Some(["POINTER, CAMERA & AIM", "PUNTERO, CÁMARA Y PUNTERÍA", "PONTEIRO, CÂMERA E MIRA", "POINTEUR, CAMÉRA ET VISÉE", "PUNTATORE, CAMERA E MIRA", "ZEIGER, KAMERA UND ZIELEN", "ポインター、カメラ、照準", "指针、视角与瞄准"]),
        "Invert Y-Axis" => Some(["Invert Y-Axis", "Invertir eje Y", "Inverter eixo Y", "Inverser l’axe Y", "Inverti asse Y", "Y-Achse umkehren", "Y軸を反転", "反转 Y 轴"]),
        "Reverse vertical camera look direction" => Some(["Reverse vertical camera look direction", "Invierte la dirección vertical de la cámara", "Inverte a direção vertical da câmera", "Inverse le sens vertical de la caméra", "Inverte la direzione verticale della visuale", "Kehrt die vertikale Kamerarichtung um", "カメラの上下操作を反転", "反转垂直视角方向"]),
        "Split Touch (Aim & Look)" => Some(["Split Touch (Aim & Look)", "Separar toque (apuntar y mirar)", "Separar toque (mirar e mirar ao redor)", "Séparer le toucher (viser et regarder)", "Tocco separato (mira e visuale)", "Getrennte Touch-Steuerung (Zielen und Umschauen)", "タッチを分離（照準と視点）", "分离触控（瞄准与视角）"]),
        "Use center crosshair instead of tap-anywhere interaction" => Some(["Use center crosshair instead of tap-anywhere interaction", "Usa la mira central en lugar de interactuar tocando cualquier parte", "Use a mira central em vez de tocar em qualquer lugar para interagir", "Utilise le réticule central au lieu d’interagir en touchant n’importe où", "Usa il mirino centrale invece di toccare ovunque per interagire", "Verwendet das Fadenkreuz statt Interaktionen durch Tippen an beliebiger Stelle", "どこでもタップする代わりに中央の照準を使用", "使用屏幕中央准星，而不是点击任意位置进行交互"]),
        "AIMING, VIRTUAL MOUSE & GYROSCOPE" => Some(["AIMING, VIRTUAL MOUSE & GYROSCOPE", "PUNTERÍA, RATÓN VIRTUAL Y GIROSCOPIO", "MIRA, MOUSE VIRTUAL E GIROSCÓPIO", "VISÉE, SOURIS VIRTUELLE ET GYROSCOPE", "MIRA, MOUSE VIRTUALE E GIROSCOPIO", "ZIELEN, VIRTUELLE MAUS UND GYROSKOP", "照準、仮想マウス、ジャイロ", "瞄准、虚拟鼠标与陀螺仪"]),
        "Movement & Aim Mode" => Some(["Movement & Aim Mode", "Modo de movimiento y apuntado", "Modo de movimento e mira", "Mode de déplacement et de visée", "Modalità movimento e mira", "Bewegungs- und Zielmodus", "移動・照準モード", "移动与瞄准模式"]),
        "Joystick Active Zone" => Some(["Joystick Active Zone", "Zona activa del joystick", "Zona ativa do joystick", "Zone active du joystick", "Zona attiva del joystick", "Aktiver Joystick-Bereich", "ジョイスティック有効範囲", "摇杆活动区域"]),
        "Pointer Size" => Some(["Pointer Size", "Tamaño del puntero", "Tamanho do ponteiro", "Taille du pointeur", "Dimensione puntatore", "Zeigergröße", "ポインターサイズ", "指针大小"]),
        "Gyroscope Aiming" => Some(["Gyroscope Aiming", "Apuntado con giroscopio", "Mira com giroscópio", "Visée gyroscopique", "Mira con giroscopio", "Gyroskopisches Zielen", "ジャイロ照準", "陀螺仪瞄准"]),
        "Tilt device for fine camera and bow aiming" => Some(["Tilt device for fine camera and bow aiming", "Inclina el dispositivo para ajustar la cámara y apuntar con el arco", "Incline o dispositivo para ajustar a câmera e mirar com o arco", "Inclinez l’appareil pour ajuster la caméra et viser à l’arc", "Inclina il dispositivo per regolare la visuale e mirare con l'arco", "Gerät neigen, um Kamera und Bogen präzise auszurichten", "端末を傾けてカメラや弓の照準を微調整", "倾斜设备以微调视角和弓箭瞄准"]),
        "Gyroscope Sensitivity" => Some(["Gyroscope Sensitivity", "Sensibilidad del giroscopio", "Sensibilidade do giroscópio", "Sensibilité du gyroscope", "Sensibilità del giroscopio", "Gyroskop-Empfindlichkeit", "ジャイロ感度", "陀螺仪灵敏度"]),
        "BUTTON SIZING, HANDEDNESS & BEHAVIOR" => Some(["BUTTON SIZING, HANDEDNESS & BEHAVIOR", "TAMAÑO, LATERALIDAD Y COMPORTAMIENTO DE LOS BOTONES", "TAMANHO, LATERALIDADE E COMPORTAMENTO DOS BOTÕES", "TAILLE, LATÉRALITÉ ET COMPORTEMENT DES BOUTONS", "DIMENSIONI, LATERALITÀ E COMPORTAMENTO DEI PULSANTI", "TASTENGRÖSSE, HÄNDIGKEIT UND VERHALTEN", "ボタンのサイズ、利き手、動作", "按钮大小、左右手与行为"]),
        "Global Button Scale" => Some(["Global Button Scale", "Escala global de botones", "Escala global dos botões", "Échelle globale des boutons", "Scala globale dei pulsanti", "Globale Tastenskalierung", "ボタン全体の倍率", "全局按钮缩放"]),
        "Left-Handed Layout" => Some(["Left-Handed Layout", "Diseño para zurdos", "Layout para canhotos", "Disposition pour gauchers", "Layout per mancini", "Linkshänder-Layout", "左利き用レイアウト", "左手布局"]),
        "Mirror movement and action buttons horizontally" => Some(["Mirror movement and action buttons horizontally", "Invierte horizontalmente los botones de movimiento y acción", "Espelha horizontalmente os botões de movimento e ação", "Inverse horizontalement les boutons de déplacement et d’action", "Specchia orizzontalmente i pulsanti di movimento e azione", "Spiegelt Bewegungs- und Aktionstasten horizontal", "移動ボタンとアクションボタンを左右反転", "水平镜像移动和操作按钮"]),
        "Toggle Sprint" => Some(["Toggle Sprint", "Alternar carrera", "Alternar corrida", "Basculer la course", "Attiva/disattiva la corsa", "Sprint umschalten", "スプリント切り替え", "切换疾跑"]),
        "Latch sprint on tap instead of holding" => Some(["Latch sprint on tap instead of holding", "Activa la carrera con un toque en lugar de mantener pulsado", "Ative a corrida com um toque em vez de segurar", "Active la course par pression au lieu de maintenir", "Attiva la corsa con un tocco invece di tenere premuto", "Sprint per Tippen statt Gedrückthalten aktivieren", "長押しせずタップでスプリントを切り替え", "点击切换疾跑，而非长按"]),
        "Inventory Walk Controls" => Some(["Inventory Walk Controls", "Controles de movimiento en el inventario", "Controles de movimento no inventário", "Commandes de déplacement dans l’inventaire", "Controlli di movimento nell'inventario", "Bewegungssteuerung im Inventar", "インベントリ内の移動操作", "物品栏中的移动控制"]),
        "Keep movement controls active while inventory is open" => Some(["Keep movement controls active while inventory is open", "Mantiene activos los controles de movimiento al abrir el inventario", "Mantém os controles de movimento ativos com o inventário aberto", "Garde les commandes de déplacement actives lorsque l’inventaire est ouvert", "Mantiene attivi i controlli di movimento con l'inventario aperto", "Bewegungssteuerung bei geöffnetem Inventar aktiv halten", "インベントリを開いている間も移動操作を有効にする", "打开物品栏时保持移动控制有效"]),
        "FEEDBACK, GAMEPLAY & SHORTCUTS" => Some(["FEEDBACK, GAMEPLAY & SHORTCUTS", "RESPUESTA, JUGABILIDAD Y ATAJOS", "FEEDBACK, JOGABILIDADE E ATALHOS", "RETOUR, JEU ET RACCOURCIS", "FEEDBACK, GIOCO E SCORCIATOIE", "FEEDBACK, GAMEPLAY UND KURZBEFEHLE", "フィードバック、ゲームプレイ、ショートカット", "反馈、玩法与快捷操作"]),
        "UI vibration: ON" => Some(["UI vibration: ON", "Vibración de interfaz: ACTIVADA", "Vibração da interface: ATIVADA", "Vibration de l’interface : ACTIVÉE", "Vibrazione interfaccia: ATTIVA", "UI-Vibration: EIN", "UI振動：オン", "界面振动：开启"]),
        "UI vibration: OFF" => Some(["UI vibration: OFF", "Vibración de interfaz: DESACTIVADA", "Vibração da interface: DESATIVADA", "Vibration de l’interface : DÉSACTIVÉE", "Vibrazione interfaccia: DISATTIVA", "UI-Vibration: AUS", "UI振動：オフ", "界面振动：关闭"]),
        "Gameplay vibration: ON" => Some(["Gameplay vibration: ON", "Vibración del juego: ACTIVADA", "Vibração do jogo: ATIVADA", "Vibration du jeu : ACTIVÉE", "Vibrazione di gioco: ATTIVA", "Spielvibration: EIN", "ゲーム振動：オン", "游戏振动：开启"]),
        "Gameplay vibration: OFF" => Some(["Gameplay vibration: OFF", "Vibración del juego: DESACTIVADA", "Vibração do jogo: DESATIVADA", "Vibration du jeu : DÉSACTIVÉE", "Vibrazione di gioco: DISATTIVA", "Spielvibration: AUS", "ゲーム振動：オフ", "游戏振动：关闭"]),
        "Auto-Jump" => Some(["Auto-Jump", "Salto automático", "Pulo automático", "Saut automatique", "Salto automatico", "Automatischer Sprung", "自動ジャンプ", "自动跳跃"]),
        "Automatically jump when walking into 1-block ledges" => Some(["Automatically jump when walking into 1-block ledges", "Salta automáticamente al caminar hacia desniveles de un bloque", "Pula automaticamente ao caminhar contra desníveis de um bloco", "Saute automatiquement en avançant vers une marche d’un bloc", "Salta automaticamente quando si cammina contro un gradino di un blocco", "Springt automatisch beim Gehen gegen einstufige Kanten", "1ブロックの段差に向かって歩くと自動でジャンプ", "走向一格高的台阶时自动跳跃"]),
        "Apply Standard Menu Visibility" => Some(["Apply Standard Menu Visibility", "Aplicar visibilidad estándar de los menús", "Aplicar visibilidade padrão dos menus", "Appliquer la visibilité standard des menus", "Applica visibilità standard dei menu", "Standard-Menüsichtbarkeit anwenden", "標準メニュー表示設定を適用", "应用标准菜单可见性"]),
        "Reset in-game vs in-menu visibility flags for active system" => Some(["Reset in-game vs in-menu visibility flags for active system", "Restablece la visibilidad dentro y fuera del juego para el sistema activo", "Redefine a visibilidade dentro e fora do jogo para o sistema ativo", "Réinitialise la visibilité en jeu et dans les menus pour le système actif", "Ripristina la visibilità nel gioco e nei menu per il sistema attivo", "Sichtbarkeit im Spiel und in Menüs für das aktive System zurücksetzen", "アクティブな操作システムのゲーム内・メニュー表示を初期化", "重置当前控制系统的游戏内和菜单可见性"]),
        "QUICK DESKTOP KEYS & CUSTOM INPUT" => Some(["QUICK DESKTOP KEYS & CUSTOM INPUT", "TECLAS RÁPIDAS DE ESCRITORIO Y ENTRADA PERSONALIZADA", "TECLAS RÁPIDAS DE DESKTOP E ENTRADA PERSONALIZADA", "RACCOURCIS BUREAU ET SAISIE PERSONNALISÉE", "TASTI RAPIDI DESKTOP E INPUT PERSONALIZZATO", "DESKTOP-TASTEN UND BENUTZEREINGABE", "デスクトップキーとカスタム入力", "桌面快捷键与自定义输入"]),
        "Send Custom Input (Keyboard / Mouse / Action)" => Some(["Send Custom Input (Keyboard / Mouse / Action)", "Enviar entrada personalizada (teclado / ratón / acción)", "Enviar entrada personalizada (teclado / mouse / ação)", "Envoyer une entrée personnalisée (clavier / souris / action)", "Invia input personalizzato (tastiera / mouse / azione)", "Benutzereingabe senden (Tastatur / Maus / Aktion)", "カスタム入力を送信（キーボード／マウス／操作）", "发送自定义输入（键盘 / 鼠标 / 操作）"]),
        "Open 104-key PC keyboard, mouse buttons, scroll wheel & actions" => Some(["Open 104-key PC keyboard, mouse buttons, scroll wheel & actions", "Abre el teclado de PC de 104 teclas, botones del ratón, rueda y acciones", "Abre o teclado de PC de 104 teclas, botões do mouse, roda e ações", "Ouvre le clavier PC de 104 touches, les boutons de souris, la molette et les actions", "Apri la tastiera PC a 104 tasti, i pulsanti del mouse, la rotella e le azioni", "Öffnet 104-Tasten-PC-Tastatur, Maustasten, Mausrad und Aktionen", "104キーPCキーボード、マウスボタン、ホイール、操作を開く", "打开 104 键电脑键盘、鼠标按键、滚轮和操作"]),
        "Force Kill" => Some(["Force Kill", "Forzar cierre", "Forçar encerramento", "Forcer l’arrêt", "Termina forzatamente", "Beenden erzwingen", "強制終了", "强制结束"]),
        "Open Logs" => Some(["Open Logs", "Abrir registros", "Abrir logs", "Ouvrir les journaux", "Apri log", "Protokolle öffnen", "ログを開く", "打开日志"]),
        "MCPE Control Presets" => Some(["MCPE Control Presets", "Preajustes de controles MCPE", "Predefinições de controles MCPE", "Préréglages des commandes MCPE", "Preset controlli MCPE", "MCPE-Steuerungsprofile", "MCPE 操作プリセット", "MCPE 控制预设"]),
        "GoyControl Control Presets" => Some(["GoyControl Control Presets", "Preajustes de controles GoyControl", "Predefinições de controles GoyControl", "Préréglages des commandes GoyControl", "Preset controlli GoyControl", "GoyControl-Steuerungsprofile", "GoyControl 操作プリセット", "GoyControl 控制预设"]),
        "Independent MCPE presets stored in controls/mcpe/. Default is protected." => Some(["Independent MCPE presets stored in controls/mcpe/. Default is protected.", "Preajustes MCPE independientes en controls/mcpe/. El predeterminado está protegido.", "Predefinições MCPE independentes em controls/mcpe/. O padrão é protegido.", "Préréglages MCPE indépendants dans controls/mcpe/. Le préréglage par défaut est protégé.", "Preset MCPE indipendenti in controls/mcpe/. Il predefinito è protetto.", "Unabhängige MCPE-Profile in controls/mcpe/. Standard ist geschützt.", "controls/mcpe/ に保存される独立した MCPE プリセット。標準設定は保護されています。", "独立的 MCPE 预设存储在 controls/mcpe/。默认预设受保护。"]),
        "Independent GoyControl presets stored in controls/goycontrol/. Default is protected." => Some(["Independent GoyControl presets stored in controls/goycontrol/. Default is protected.", "Preajustes GoyControl independientes en controls/goycontrol/. El predeterminado está protegido.", "Predefinições GoyControl independentes em controls/goycontrol/. O padrão é protegido.", "Préréglages GoyControl indépendants dans controls/goycontrol/. Le préréglage par défaut est protégé.", "Preset GoyControl indipendenti in controls/goycontrol/. Il predefinito è protetto.", "Unabhängige GoyControl-Profile in controls/goycontrol/. Standard ist geschützt.", "controls/goycontrol/ に保存される独立した GoyControl プリセット。標準設定は保護されています。", "独立的 GoyControl 预设存储在 controls/goycontrol/。默认预设受保护。"]),
        "PROFILES, WORKER THREADS & STORAGE" => Some(["PROFILES, WORKER THREADS & STORAGE", "PERFILES, HILOS DE TRABAJO Y ALMACENAMIENTO", "PERFIS, THREADS DE TRABALHO E ARMAZENAMENTO", "PROFILS, THREADS DE TRAVAIL ET STOCKAGE", "PROFILI, THREAD DI LAVORO E ARCHIVIAZIONE", "PROFILE, WORKER-THREADS UND SPEICHER", "プロフィール、ワーカースレッド、ストレージ", "配置文件、工作线程与存储"]),
        "Isolated game profiles, CPU worker threads, RAM cache & direct server launch" => Some(["Isolated game profiles, CPU worker threads, RAM cache & direct server launch", "Perfiles de juego independientes, hilos de CPU, caché RAM e inicio directo de servidores", "Perfis de jogo isolados, threads da CPU, cache RAM e conexão direta a servidores", "Profils de jeu isolés, threads CPU, cache RAM et connexion directe aux serveurs", "Profili di gioco isolati, thread CPU, cache RAM e accesso diretto ai server", "Getrennte Spielprofile, CPU-Threads, RAM-Cache und direkter Serverstart", "独立したゲームプロフィール、CPUワーカースレッド、RAMキャッシュ、サーバーへの直接接続", "独立游戏配置、CPU 工作线程、内存缓存和直连服务器"]),
        "Active game profile" => Some(["Active game profile", "Perfil de juego activo", "Perfil de jogo ativo", "Profil de jeu actif", "Profilo di gioco attivo", "Aktives Spielprofil", "アクティブなゲームプロフィール", "当前游戏配置文件"]),
        "Each profile isolates its own worlds, mods and options" => Some(["Each profile isolates its own worlds, mods and options", "Cada perfil mantiene separados sus mundos, mods y opciones", "Cada perfil mantém seus mundos, mods e opções separados", "Chaque profil conserve ses propres mondes, mods et options", "Ogni profilo mantiene separati mondi, mod e opzioni", "Jedes Profil hat eigene Welten, Mods und Optionen", "各プロフィールでワールド、MOD、設定を個別に管理", "每个配置文件独立保存世界、模组和选项"]),
        "Input host mode" => Some(["Input host mode", "Modo de entrada", "Modo de entrada", "Mode de saisie", "Modalità di input", "Eingabemodus", "入力方式", "输入模式"]),
        "Chunk worker thread ceiling" => Some(["Chunk worker thread ceiling", "Límite de hilos de chunks", "Limite de threads de chunks", "Limite de threads de chunks", "Limite thread chunk", "Limit für Chunk-Worker-Threads", "チャンク処理スレッド上限", "区块工作线程上限"]),
        "Background worldgen and chunk meshing worker limit" => Some(["Background worldgen and chunk meshing worker limit", "Límite de trabajadores de generación de mundo y mallado de chunks", "Limite de workers de geração de mundo e malha de chunks", "Limite des threads de génération du monde et de maillage des chunks", "Limite dei thread per generazione mondo e mesh chunk", "Limit für Weltgenerierung und Chunk-Meshing im Hintergrund", "ワールド生成とチャンクメッシュ処理のワーカー上限", "后台世界生成和区块网格工作线程上限"]),
        "Reusable RAM cache budget" => Some(["Reusable RAM cache budget", "Presupuesto de caché RAM reutilizable", "Orçamento de cache RAM reutilizável", "Budget du cache RAM réutilisable", "Budget cache RAM riutilizzabile", "Budget für wiederverwendbaren RAM-Cache", "再利用RAMキャッシュ容量", "可复用内存缓存预算"]),
        "Pooled audio & mesh buffer cache ceiling" => Some(["Pooled audio & mesh buffer cache ceiling", "Límite de caché compartida de audio y búferes de malla", "Limite do cache compartilhado de áudio e buffers de malha", "Limite du cache partagé audio et buffers de maillage", "Limite cache condivisa audio e buffer mesh", "Limit für Audio- und Mesh-Puffer-Cache", "音声とメッシュバッファの共有キャッシュ上限", "音频和网格缓冲区共享缓存上限"]),
        "LAYOUT EDITOR & PRESET PROFILES" => Some(["LAYOUT EDITOR & PRESET PROFILES", "EDITOR DE DISEÑO Y PERFILES PREDEFINIDOS", "EDITOR DE LAYOUT E PERFIS PREDEFINIDOS", "ÉDITEUR DE DISPOSITION ET PROFILS PRÉDÉFINIS", "EDITOR LAYOUT E PROFILI PREIMPOSTATI", "LAYOUT-EDITOR UND PROFILE", "レイアウトエディターとプリセットプロフィール", "布局编辑器与预设配置"]),
        "Visual HUD canvas editor, multi-profile switcher, duplication & JSON export" => Some(["Visual HUD canvas editor, multi-profile switcher, duplication & JSON export", "Editor visual del HUD, selector de perfiles, duplicación y exportación JSON", "Editor visual do HUD, seletor de perfis, duplicação e exportação JSON", "Éditeur visuel du HUD, sélecteur de profils, duplication et export JSON", "Editor visuale HUD, selettore profili, duplicazione ed esportazione JSON", "Visueller HUD-Editor, Profilwechsel, Duplizieren und JSON-Export", "HUDキャンバス編集、プロフィール切り替え、複製、JSONエクスポート", "HUD 画布编辑、多配置切换、复制和 JSON 导出"]),
        "Duplicate selected layout into a new independent preset with custom name & description" => Some(["Duplicate selected layout into a new independent preset with custom name & description", "Duplica el diseño seleccionado como un preajuste independiente con nombre y descripción propios", "Duplica o layout selecionado como uma predefinição independente com nome e descrição próprios", "Duplique la disposition sélectionnée en un préréglage indépendant avec nom et description personnalisés", "Duplica il layout selezionato in un preset indipendente con nome e descrizione personalizzati", "Ausgewähltes Layout als unabhängiges Profil mit eigenem Namen und Beschreibung duplizieren", "選択したレイアウトを名前と説明付きの独立したプリセットとして複製", "将所选布局复制为具有自定义名称和描述的独立预设"]),
        "Export Active Control Preset" => Some(["Export Active Control Preset", "Exportar preajuste de controles activo", "Exportar predefinição de controles ativa", "Exporter le préréglage de commandes actif", "Esporta preset di controllo attivo", "Aktives Steuerungsprofil exportieren", "現在の操作プリセットをエクスポート", "导出当前控制预设"]),
        "Export current layout JSON to Horizon Reports & controls folder" => Some(["Export current layout JSON to Horizon Reports & controls folder", "Exporta el JSON del diseño actual a las carpetas Reports y controls de Horizon", "Exporta o JSON do layout atual para as pastas Reports e controls do Horizon", "Exporte le JSON de la disposition actuelle vers les dossiers Reports et controls de Horizon", "Esporta il JSON del layout corrente nelle cartelle Reports e controls di Horizon", "Aktuelles Layout-JSON in die Horizon-Ordner Reports und controls exportieren", "現在のレイアウトJSONをHorizonのReportsおよびcontrolsフォルダーにエクスポート", "将当前布局 JSON 导出到 Horizon 的 Reports 和 controls 文件夹"]),
        "CAMERA LOOK & AIMING SENSITIVITY" => Some(["CAMERA LOOK & AIMING SENSITIVITY", "SENSIBILIDAD DE CÁMARA Y PUNTERÍA", "SENSIBILIDADE DA CÂMERA E MIRA", "SENSIBILITÉ DE LA CAMÉRA ET DE LA VISÉE", "SENSIBILITÀ CAMERA E MIRA", "KAMERA- UND ZIELEMPFINDLICHKEIT", "カメラ視点と照準の感度", "视角与瞄准灵敏度"]),
        "Sensitivity (Touch Look Speed)" => Some(["Sensitivity (Touch Look Speed)", "Sensibilidad (velocidad de cámara táctil)", "Sensibilidade (velocidade da câmera por toque)", "Sensibilité (vitesse de caméra tactile)", "Sensibilità (velocità visuale touch)", "Empfindlichkeit (Touch-Kamerageschwindigkeit)", "感度（タッチ視点速度）", "灵敏度（触控视角速度）"]),
        "Direct finger drag camera rotation speed multiplier" => Some(["Direct finger drag camera rotation speed multiplier", "Multiplicador de velocidad de rotación de cámara al arrastrar el dedo", "Multiplicador da velocidade de rotação da câmera ao arrastar o dedo", "Multiplicateur de vitesse de rotation de la caméra lors du glissement du doigt", "Moltiplicatore della velocità di rotazione della visuale trascinando il dito", "Multiplikator für Kameradrehung beim Ziehen mit dem Finger", "指でドラッグしたときのカメラ回転速度倍率", "手指拖动时的视角旋转速度倍率"]),
        "Control Mode set to {} (Active preset: '{}')." => Some(["Control Mode set to {} (Active preset: '{}').", "Modo de control establecido en {} (preajuste activo: '{}').", "Modo de controle definido como {} (predefinição ativa: '{}').", "Mode de commande défini sur {} (préréglage actif : '{}').", "Modalità di controllo impostata su {} (preset attivo: '{}').", "Steuerungsmodus auf {} gesetzt (aktives Profil: '{}').", "操作モードを {} に設定しました（有効なプリセット: '{}'）。", "控制模式已设置为 {}（当前预设：'{}'）。"]),
        "Windows 11 pointer; auto-shows when MCPE controls are hidden" => Some(["Windows 11 pointer; auto-shows when MCPE controls are hidden", "Puntero de Windows 11; aparece automáticamente al ocultar los controles MCPE", "Ponteiro do Windows 11; aparece automaticamente quando os controles MCPE são ocultados", "Pointeur Windows 11 ; apparaît automatiquement lorsque les commandes MCPE sont masquées", "Puntatore Windows 11; appare automaticamente quando i controlli MCPE sono nascosti", "Windows-11-Zeiger; wird automatisch angezeigt, wenn MCPE-Steuerung ausgeblendet ist", "Windows 11 ポインター。MCPE 操作を非表示にすると自動表示", "Windows 11 指针；隐藏 MCPE 控制时自动显示"]),
        "Authoritative toggle for MCPE and GoyControl menus" => Some(["Authoritative toggle for MCPE and GoyControl menus", "Control principal para los menús MCPE y GoyControl", "Alternância principal dos menus MCPE e GoyControl", "Commande principale des menus MCPE et GoyControl", "Interruttore principale per i menu MCPE e GoyControl", "Maßgeblicher Schalter für MCPE- und GoyControl-Menüs", "MCPE と GoyControl メニューの共通切り替え", "MCPE 和 GoyControl 菜单的统一开关"]),
        "Open layout editor" => Some(["Open layout editor", "Abrir editor de diseño", "Abrir editor de layout", "Ouvrir l’éditeur de disposition", "Apri editor layout", "Layout-Editor öffnen", "レイアウトエディターを開く", "打开布局编辑器"]),
        "Control Presets" => Some(["Control Presets", "Preajustes de controles", "Predefinições de controles", "Préréglages de commandes", "Preset di controllo", "Steuerungsprofile", "操作プリセット", "控制预设"]),
        "Joystick + Crosshair" => Some(["Joystick + Crosshair", "Joystick y mira", "Joystick e mira", "Joystick et réticule", "Joystick e mirino", "Joystick und Fadenkreuz", "ジョイスティックと照準", "摇杆与准星"]),
        "Joystick + Tap to Interact" => Some(["Joystick + Tap to Interact", "Joystick y toque para interactuar", "Joystick e toque para interagir", "Joystick et toucher pour interagir", "Joystick e tocco per interagire", "Joystick und Tippen zum Interagieren", "ジョイスティック＋タップで操作", "摇杆 + 点击交互"]),
        "D-Pad + Crosshair/Touch" => Some(["D-Pad + Crosshair/Touch", "Cruceta y mira/toque", "Direcional e mira/toque", "Croix directionnelle et réticule/toucher", "D-pad e mirino/tocco", "Steuerkreuz und Fadenkreuz/Touch", "十字キー＋照準／タッチ", "方向键 + 准星/触控"]),
        "Follow Finger (Floating)" => Some(["Follow Finger (Floating)", "Seguir el dedo (flotante)", "Seguir o dedo (flutuante)", "Suivre le doigt (flottant)", "Segui il dito (fluttuante)", "Finger folgen (schwebend)", "指に追従（フローティング）", "跟随手指（浮动）"]),
        _ => None,
    };
    translations.map(|values| values[lang.min(7) as usize].to_owned())
}

fn pavo_launcher_text(text: &str) -> String {
    PAVO_LAUNCHER_LANGUAGE.with(|current| {
        let lang = current.get();
        if let Some((title, reason)) = text.split_once(" doesn't run in Horizon: ") {
            let phrase = match lang {
                1 => "no es compatible con Horizon",
                2 => "não é compatível com o Horizon",
                3 => "n’est pas compatible avec Horizon",
                4 => "non è compatibile con Horizon",
                5 => "ist nicht mit Horizon kompatibel",
                6 => "Horizon と互換性がありません",
                7 => "与 Horizon 不兼容",
                _ => "doesn't run in Horizon",
            };
            let explanation = match lang {
                1 => "El análisis del archivo indica que no se puede portar.",
                2 => "A análise do arquivo indica que ele não pode ser portado.",
                3 => "L’analyse du fichier indique qu’il ne peut pas être porté.",
                4 => "L’analisi del file indica che non può essere convertito.",
                5 => "Die Dateiprüfung zeigt, dass es nicht portiert werden kann.",
                6 => "ファイルの解析結果、この mod は移植できません。",
                7 => "文件分析结果表明该模组无法移植。",
                _ => reason,
            };
            return format!("{title} {phrase}: {explanation}");
        }
        if let Some(translated) = pavo_profile_touch_text(lang, text) { return translated; }
        if let Some(id) = text.strip_prefix("Profile ") {
            if !id.is_empty() && id.chars().all(|c| c.is_ascii_digit()) {
                let label = match lang {
                    1 => "Perfil", 2 => "Perfil", 3 => "Profil", 4 => "Profilo",
                    5 => "Profil", 6 => "プロフィール", 7 => "配置文件", _ => "Profile",
                };
                return format!("{label} {id}");
            }
        }
        if let Some(id) = text.strip_prefix("Create Profile ") {
            if !id.is_empty() && id.chars().all(|c| c.is_ascii_digit()) {
                let label = match lang {
                    1 => "Crear perfil", 2 => "Criar perfil", 3 => "Créer le profil",
                    4 => "Crea profilo", 5 => "Profil erstellen",
                    6 => "プロフィールを作成", 7 => "创建配置文件", _ => "Create Profile",
                };
                return format!("{label} {id}");
            }
        }
        let profile_label = match (lang, text) {
            (1, "Profile") => Some("Perfil"),
            (1, "Profiles") => Some("Perfiles"),
            (2, "Profile") => Some("Perfil"),
            (2, "Profiles") => Some("Perfis"),
            (3, "Profile") => Some("Profil"),
            (3, "Profiles") => Some("Profils"),
            (4, "Profile") => Some("Profilo"),
            (4, "Profiles") => Some("Profili"),
            (5, "Profile") => Some("Profil"),
            (5, "Profiles") => Some("Profile"),
            (6, "Profile") => Some("プロフィール"),
            (6, "Profiles") => Some("プロフィール"),
            (7, "Profile") => Some("配置文件"),
            (7, "Profiles") => Some("配置文件"),
            _ => None,
        };
        if let Some(label) = profile_label {
            return label.to_owned();
        }

        // Keep the Skins navigation label translated on every launcher page.
        // The content-library translator is intentionally scoped to Installed/Skins,
        // but the navigation rail remains visible while other pages are selected.
        let skin_label = match (lang, text) {
            (1, "Skin") => Some("Aspecto"),
            (1, "Skins") => Some("Aspectos"),
            (2, "Skin") => Some("Visual"),
            (2, "Skins") => Some("Visuais"),
            (3, "Skin") => Some("Skin"),
            (3, "Skins") => Some("Skins"),
            (4, "Skin") => Some("Skin"),
            (4, "Skins") => Some("Skin"),
            (5, "Skin") => Some("Skin"),
            (5, "Skins") => Some("Skins"),
            (6, "Skin") => Some("スキン"),
            (6, "Skins") => Some("スキン"),
            (7, "Skin") => Some("皮肤"),
            (7, "Skins") => Some("皮肤"),
            _ => None,
        };
        if let Some(label) = skin_label {
            return label.to_owned();
        }

        if PAVO_CONTENT_LIBRARY_CONTEXT.with(|active| active.get()) {
            if let Some(translated) = pavo_content_library_text(lang, text) {
                return translated;
            }
        }

        if let Some(area) = text.strip_prefix("Active Zone: ") {
            let prefix = match lang {
                1 => "Zona activa: ", 2 => "Zona ativa: ", 3 => "Zone active : ",
                4 => "Zona attiva: ", 5 => "Aktive Zone: ", 6 => "有効範囲：",
                7 => "活动区域：", _ => "Active Zone: ",
            };
            return format!("{prefix}{area}");
        }
        if let Some(value) = text.strip_prefix("Preset: ") {
            let prefix = match lang {
                1 => "Preajuste: ", 2 => "Predefinição: ", 3 => "Préréglage : ",
                4 => "Preset: ", 5 => "Profil: ", 6 => "プリセット：",
                7 => "预设：", _ => "Preset: ",
            };
            return format!("{prefix}{value}");
        }
        if let Some(value) = text.strip_prefix("Active: ") {
            let prefix = match lang {
                1 => "Activo: ", 2 => "Ativo: ", 3 => "Actif : ",
                4 => "Attivo: ", 5 => "Aktiv: ", 6 => "有効：",
                7 => "已启用：", _ => "Active: ",
            };
            return format!("{prefix}{value}");
        }
        if let Some(value) = text.strip_prefix("EVENT SLOT #") {
            let prefix = match lang {
                1 => "ESPACIO DE EVENTO N.º ", 2 => "SLOT DE EVENTO Nº ", 3 => "EMPLACEMENT D’ÉVÉNEMENT N° ",
                4 => "SLOT EVENTO N. ", 5 => "EREIGNISPLATZ NR. ", 6 => "イベントスロット #",
                7 => "事件槽位 #", _ => "EVENT SLOT #",
            };
            return format!("{prefix}{value}");
        }
        if let Some(value) = text.strip_prefix("Button: ") {
            let prefix = match lang {
                1 => "Botón: ", 2 => "Botão: ", 3 => "Bouton : ",
                4 => "Pulsante: ", 5 => "Schaltfläche: ", 6 => "ボタン：",
                7 => "按钮：", _ => "Button: ",
            };
            return format!("{prefix}{value}");
        }
        if let Some((style, preset)) = text.split_once(" Editor — Preset: ") {
            let suffix = match lang {
                1 => " Editor — Preajuste: ", 2 => " Editor — Predefinição: ", 3 => " Éditeur — Préréglage : ",
                4 => " Editor — Preimpostazione: ", 5 => " Editor — Preset: ", 6 => " エディター — プリセット：",
                7 => " 编辑器 — 预设：", _ => " Editor — Preset: ",
            };
            return format!("{style}{suffix}{preset}");
        }
        if let Some(value) = text.strip_prefix("Save ") {
            if let Some((style, preset)) = value.split_once(" Layout — ") {
                let prefix = match lang {
                    1 => "Guardar diseño ", 2 => "Salvar layout ", 3 => "Enregistrer la disposition ",
                    4 => "Salva layout ", 5 => "Layout speichern ", 6 => "レイアウトを保存 ",
                    7 => "保存布局 ", _ => "Save ",
                };
                let separator = match lang {
                    1 => " — ", 2 => " — ", 3 => " — ", 4 => " — ", 5 => " — ", 6 => " — ", 7 => " — ", _ => " Layout — ",
                };
                let tail = match lang {
                    1 => "", 2 => "", 3 => "", 4 => "", 5 => "", 6 => "", 7 => "", _ => " Layout",
                };
                return format!("{prefix}{style}{separator}{preset}{tail}");
            }
        }
        if let Some(area) = text.strip_prefix("Joystick Active Zone: ") {
            let area = match (lang, area) {
                (1, "Follow Finger (Floating)") => "Seguir el dedo (flotante)",
                (2, "Follow Finger (Floating)") => "Seguir o dedo (flutuante)",
                (3, "Follow Finger (Floating)") => "Suivre le doigt (flottante)",
                (4, "Follow Finger (Floating)") => "Segui il dito (flottante)",
                (5, "Follow Finger (Floating)") => "Finger folgen (schwebend)",
                (6, "Follow Finger (Floating)") => "指に追従（フローティング）",
                (7, "Follow Finger (Floating)") => "跟随手指（浮动）",
                _ => area,
            };
            let prefix = match lang {
                1 => "Zona activa del joystick: ",
                2 => "Zona ativa do joystick: ",
                3 => "Zone active du joystick : ",
                4 => "Zona attiva del joystick: ",
                5 => "Aktive Joystick-Zone: ",
                6 => "ジョイスティック有効範囲：",
                7 => "摇杆活动区域：",
                _ => "Joystick Active Zone: ",
            };
            return format!("{prefix}{area}");
        }
        if let Some((name, _)) = text.split_once(" (Drag corners/edges to resize)") {
            let name = match (lang, name) {
                (1, "Movement") => "Movimiento",
                (2, "Movement") => "Movimento",
                (3, "Movement") => "Déplacement",
                (4, "Movement") => "Movimento",
                (5, "Movement") => "Bewegung",
                (6, "Movement") => "移動",
                (7, "Movement") => "移动",
                _ => name,
            };
            let suffix = match lang {
                1 => " (Arrastra las esquinas o los bordes para cambiar el tamaño)",
                2 => " (Arraste os cantos ou as bordas para redimensionar)",
                3 => " (Faites glisser les coins ou les bords pour redimensionner)",
                4 => " (Trascina gli angoli o i bordi per ridimensionare)",
                5 => " (Ecken oder Kanten zum Ändern der Größe ziehen)",
                6 => "（角や端をドラッグしてサイズ変更）",
                7 => "（拖动角或边缘以调整大小）",
                _ => " (Drag corners/edges to resize)",
            };
            return format!("{name}{suffix}");
        }
        if let Some((_, link)) = text.strip_prefix("Open ").and_then(|rest| rest.split_once(" in your browser and enter this code:")) {
            let prefix = match lang {
                1 => "Abre ", 2 => "Abra ", 3 => "Ouvrez ", 4 => "Apri ", 5 => "Öffne ", 6 => "次のリンクを開いてください：", 7 => "请打开 ",
                _ => "Open ",
            };
            let suffix = match lang {
                1 => " en tu navegador e introduce este código:", 2 => " no navegador e digite este código:", 3 => " dans votre navigateur et saisissez ce code :", 4 => " nel browser e inserisci questo codice:", 5 => " im Browser und gib diesen Code ein:", 6 => " をブラウザーで開き、このコードを入力してください：", 7 => "，在浏览器中输入此代码：",
                _ => " in your browser and enter this code:",
            };
            return format!("{prefix}{link}{suffix}");
        }
        if let Some(detail) = text.strip_suffix(" · Current") {
            let current = match lang {
                1 => "Actual", 2 => "Atual", 3 => "Actuel", 4 => "Attuale",
                5 => "Aktuell", 6 => "現在", 7 => "当前", _ => "Current",
            };
            return format!("{} · {current}", pavo_launcher_text(detail));
        }
        if let Some(rest) = text.strip_prefix("Signed in as ") {
            if let Some((name, provider)) = rest.split_once(" with ") {
                let (prefix, connector) = match lang {
                    1 => ("Sesión iniciada como ", " con "),
                    2 => ("Conectado como ", " com "),
                    3 => ("Connecté en tant que ", " avec "),
                    4 => ("Accesso effettuato come ", " con "),
                    5 => ("Angemeldet als ", " mit "),
                    6 => ("サインイン中：", "（"),
                    7 => ("已登录为 ", "，使用 "),
                    _ => ("Signed in as ", " with "),
                };
                let suffix = if lang == 6 { "）" } else { "" };
                return format!("{prefix}{name}{connector}{provider}{suffix}");
            }
            let prefix = match lang {
                1 => "Sesión iniciada como ", 2 => "Conectado como ", 3 => "Connecté en tant que ",
                4 => "Accesso effettuato come ", 5 => "Angemeldet als ", 6 => "サインイン中：",
                7 => "已登录为 ", _ => "Signed in as ",
            };
            return format!("{prefix}{rest}");
        }
        if let Some(name) = text.strip_prefix("Already signed in as ") {
            let prefix = match lang {
                1 => "Ya has iniciado sesión como ", 2 => "Já conectado como ",
                3 => "Déjà connecté en tant que ", 4 => "Già connesso come ",
                5 => "Bereits angemeldet als ", 6 => "次のアカウントでサインイン済み：",
                7 => "已登录为 ", _ => "Already signed in as ",
            };
            return format!("{prefix}{name}");
        }
        if let Some(name) = text.strip_prefix("No offline name ") {
            let prefix = match lang {
                1 => "No existe el nombre sin conexión ", 2 => "O nome offline não existe ",
                3 => "Le nom hors ligne n’existe pas : ", 4 => "Il nome offline non esiste ",
                5 => "Der Offline-Name existiert nicht: ", 6 => "オフライン名が見つかりません：",
                7 => "离线名称不存在：", _ => "No offline name ",
            };
            return format!("{prefix}{}", name.trim_end_matches('.'));
        }
        if let Some(name) = text.strip_suffix(": an offline name is 3 to 16 letters, digits or _") {
            let suffix = match lang {
                1 => ": el nombre debe tener entre 3 y 16 caracteres (letras, números o _)",
                2 => ": o nome deve ter de 3 a 16 caracteres (letras, números ou _)",
                3 => " : le nom doit comporter de 3 à 16 caractères (lettres, chiffres ou _)",
                4 => ": il nome deve contenere da 3 a 16 caratteri (lettere, numeri o _)",
                5 => ": der Name muss 3 bis 16 Zeichen enthalten (Buchstaben, Zahlen oder _)",
                6 => "：名前は英字・数字・_ の3～16文字にしてください",
                7 => "：名称必须为 3 到 16 个字符（字母、数字或 _）", _ => ": an offline name is 3 to 16 letters, digits or _",
            };
            return format!("{name}{suffix}");
        }
        if let Some(name) = text.strip_prefix("Sign-in required for ") {
            let prefix = match lang {
                1 => "Se requiere iniciar sesión para ", 2 => "É necessário entrar para ",
                3 => "Connexion requise pour ", 4 => "Accesso richiesto per ",
                5 => "Anmeldung erforderlich für ", 6 => "サインインが必要：",
                7 => "需要登录才能使用 ", _ => "Sign-in required for ",
            };
            return format!("{prefix}{name}");
        }
        if let Some(name) = text.strip_prefix("Sign in required for ") {
            let prefix = match lang {
                1 => "Se necesita iniciar sesión para ", 2 => "É necessário entrar para ",
                3 => "Connexion requise pour ", 4 => "Accesso richiesto per ",
                5 => "Anmeldung erforderlich für ", 6 => "サインインが必要：",
                7 => "需要登录才能使用 ", _ => "Sign in required for ",
            };
            return format!("{prefix}{name}");
        }
        if let Some(name) = text.strip_prefix("Sign in to use ") {
            let prefix = match lang {
                1 => "Inicia sesión para usar ", 2 => "Entre para usar ",
                3 => "Connectez-vous pour utiliser ", 4 => "Accedi per usare ",
                5 => "Melde dich an, um ", 6 => "次を使用するにはサインイン：",
                7 => "登录以使用 ", _ => "Sign in to use ",
            };
            return format!("{prefix}{name}");
        }
        if let Some(name) = text.strip_prefix("Offline: ") {
            let prefix = match lang {
                1 => "Sin conexión: ", 2 => "Offline: ", 3 => "Hors ligne : ",
                4 => "Offline: ", 5 => "Offline: ", 6 => "オフライン：",
                7 => "离线：", _ => "Offline: ",
            };
            return format!("{prefix}{name}");
        }
        if let Some(count) = text.strip_suffix("/16 characters") {
            let suffix = match lang {
                1 => "/16 caracteres", 2 => "/16 caracteres", 3 => "/16 caractères",
                4 => "/16 caratteri", 5 => "/16 Zeichen", 6 => "/16文字",
                7 => "/16 个字符", _ => "/16 characters",
            };
            return format!("{count}{suffix}");
        }














        let translated = match (lang, text) {
            (1, "Ely.by returned no game session.") => "Ely.by no devolvió una sesión de juego.",
            (2, "Ely.by returned no game session.") => "O Ely.by não retornou uma sessão de jogo.",
            (3, "Ely.by returned no game session.") => "Ely.by n’a renvoyé aucune session de jeu.",
            (4, "Ely.by returned no game session.") => "Ely.by non ha restituito una sessione di gioco.",
            (5, "Ely.by returned no game session.") => "Ely.by hat keine Spielsitzung zurückgegeben.",
            (6, "Ely.by returned no game session.") => "Ely.by がゲームセッションを返しませんでした。",
            (7, "Ely.by returned no game session.") => "Ely.by 未返回游戏会话。",
            (1, "Offline names need a Microsoft account that owns Minecraft: Java Edition in the launcher.") => "Los nombres sin conexión requieren una cuenta Microsoft que tenga Minecraft: Java Edition en el launcher.",
            (2, "Offline names need a Microsoft account that owns Minecraft: Java Edition in the launcher.") => "Nomes offline exigem uma conta Microsoft que possua Minecraft: Java Edition no launcher.",
            (3, "Offline names need a Microsoft account that owns Minecraft: Java Edition in the launcher.") => "Les noms hors ligne nécessitent un compte Microsoft possédant Minecraft: Java Edition dans le launcher.",
            (4, "Offline names need a Microsoft account that owns Minecraft: Java Edition in the launcher.") => "I nomi offline richiedono un account Microsoft che possieda Minecraft: Java Edition nel launcher.",
            (5, "Offline names need a Microsoft account that owns Minecraft: Java Edition in the launcher.") => "Offline-Namen benötigen ein Microsoft-Konto mit Minecraft: Java Edition im Launcher.",
            (6, "Offline names need a Microsoft account that owns Minecraft: Java Edition in the launcher.") => "オフライン名を使用するには、ランチャーに Minecraft: Java Edition を所有する Microsoft アカウントが必要です。",
            (7, "Offline names need a Microsoft account that owns Minecraft: Java Edition in the launcher.") => "离线名称需要启动器中有一个拥有 Minecraft: Java Edition 的 Microsoft 账户。",
            (1, "Sign-in required for ") => "Se requiere iniciar sesión para ",
            (2, "Sign-in required for ") => "É necessário entrar para ",
            (3, "Sign-in required for ") => "Connexion requise pour ",
            (4, "Sign-in required for ") => "Accesso richiesto per ",
            (5, "Sign-in required for ") => "Anmeldung erforderlich für ",
            (6, "Sign-in required for ") => "サインインが必要：",
            (7, "Sign-in required for ") => "需要登录才能使用 ",
            (1, "Could not copy the code. Try again.") => "No se pudo copiar el código. Inténtalo de nuevo.",
            (2, "Could not copy the code. Try again.") => "Não foi possível copiar o código. Tente novamente.",
            (3, "Could not copy the code. Try again.") => "Impossible de copier le code. Réessayez.",
            (4, "Could not copy the code. Try again.") => "Impossibile copiare il codice. Riprova.",
            (5, "Could not copy the code. Try again.") => "Code konnte nicht kopiert werden. Versuche es erneut.",
            (6, "Could not copy the code. Try again.") => "コードをコピーできませんでした。もう一度お試しください。",
            (7, "Could not copy the code. Try again.") => "无法复制代码。请重试。",
            (1, "Sign-in cancelled.") => "Inicio de sesión cancelado.",
            (2, "Sign-in cancelled.") => "Login cancelado.",
            (3, "Sign-in cancelled.") => "Connexion annulée.",
            (4, "Sign-in cancelled.") => "Accesso annullato.",
            (5, "Sign-in cancelled.") => "Anmeldung abgebrochen.",
            (6, "Sign-in cancelled.") => "サインインをキャンセルしました。",
            (7, "Sign-in cancelled.") => "登录已取消。",
            (1, "Could not read the Minecraft profile.") => "No se pudo leer el perfil de Minecraft.",
            (2, "Could not read the Minecraft profile.") => "Não foi possível ler o perfil do Minecraft.",
            (3, "Could not read the Minecraft profile.") => "Impossible de lire le profil Minecraft.",
            (4, "Could not read the Minecraft profile.") => "Impossibile leggere il profilo Minecraft.",
            (5, "Could not read the Minecraft profile.") => "Minecraft-Profil konnte nicht gelesen werden.",
            (6, "Could not read the Minecraft profile.") => "Minecraft プロフィールを読み取れませんでした。",
            (7, "Could not read the Minecraft profile.") => "无法读取 Minecraft 资料。",
            (1, "Too many sign-ins in a short time. Wait a minute and try again.") => "Se realizaron demasiados inicios de sesión en poco tiempo. Espera un minuto e inténtalo de nuevo.",
            (2, "Too many sign-ins in a short time. Wait a minute and try again.") => "Muitos logins em pouco tempo. Aguarde um minuto e tente novamente.",
            (3, "Too many sign-ins in a short time. Wait a minute and try again.") => "Trop de connexions en peu de temps. Attendez une minute et réessayez.",
            (4, "Too many sign-ins in a short time. Wait a minute and try again.") => "Troppi accessi in poco tempo. Attendi un minuto e riprova.",
            (5, "Too many sign-ins in a short time. Wait a minute and try again.") => "Zu viele Anmeldungen in kurzer Zeit. Warte eine Minute und versuche es erneut.",
            (6, "Too many sign-ins in a short time. Wait a minute and try again.") => "短時間にサインインしすぎました。1分待ってから再試行してください。",
            (7, "Too many sign-ins in a short time. Wait a minute and try again.") => "短时间内登录次数过多。请等待一分钟后重试。",
            (1, "The Minecraft services refused the sign-in.") => "Los servicios de Minecraft rechazaron el inicio de sesión.",
            (2, "The Minecraft services refused the sign-in.") => "Os serviços do Minecraft recusaram o login.",
            (3, "The Minecraft services refused the sign-in.") => "Les services Minecraft ont refusé la connexion.",
            (4, "The Minecraft services refused the sign-in.") => "I servizi Minecraft hanno rifiutato l'accesso.",
            (5, "The Minecraft services refused the sign-in.") => "Die Minecraft-Dienste haben die Anmeldung abgelehnt.",
            (6, "The Minecraft services refused the sign-in.") => "Minecraft サービスによってサインインが拒否されました。",
            (7, "The Minecraft services refused the sign-in.") => "Minecraft 服务拒绝了登录。",
            (1, "Xbox Live refused the sign-in.") => "Xbox Live rechazó el inicio de sesión.",
            (2, "Xbox Live refused the sign-in.") => "O Xbox Live recusou o login.",
            (3, "Xbox Live refused the sign-in.") => "Xbox Live a refusé la connexion.",
            (4, "Xbox Live refused the sign-in.") => "Xbox Live ha rifiutato l'accesso.",
            (5, "Xbox Live refused the sign-in.") => "Xbox Live hat die Anmeldung abgelehnt.",
            (6, "Xbox Live refused the sign-in.") => "Xbox Live によってサインインが拒否されました。",
            (7, "Xbox Live refused the sign-in.") => "Xbox Live 拒绝了登录。",
            (1, "Could not check which games this account owns.") => "No se pudo comprobar qué juegos posee esta cuenta.",
            (2, "Could not check which games this account owns.") => "Não foi possível verificar quais jogos esta conta possui.",
            (3, "Could not check which games this account owns.") => "Impossible de vérifier les jeux que possède ce compte.",
            (4, "Could not check which games this account owns.") => "Impossibile verificare quali giochi possiede questo account.",
            (5, "Could not check which games this account owns.") => "Die Spiele dieses Kontos konnten nicht überprüft werden.",
            (6, "Could not check which games this account owns.") => "このアカウントが所有するゲームを確認できませんでした。",
            (7, "Could not check which games this account owns.") => "无法检查此账户拥有的游戏。",
            (1, "Account and session providers do not match.") => "El proveedor de la cuenta no coincide con el de la sesión.",
            (2, "Account and session providers do not match.") => "O provedor da conta não corresponde ao da sessão.",
            (3, "Account and session providers do not match.") => "Le fournisseur du compte ne correspond pas à celui de la session.",
            (4, "Account and session providers do not match.") => "Il provider dell'account non corrisponde a quello della sessione.",
            (5, "Account and session providers do not match.") => "Kontoanbieter und Sitzung stimmen nicht überein.",
            (6, "Account and session providers do not match.") => "アカウントとセッションのプロバイダーが一致しません。",
            (7, "Account and session providers do not match.") => "账户提供方与会话不匹配。",
            (1, "That account isn't signed in.") => "Esa cuenta no ha iniciado sesión.",
            (2, "That account isn't signed in.") => "Essa conta não está conectada.",
            (3, "That account isn't signed in.") => "Ce compte n’est pas connecté.",
            (4, "That account isn't signed in.") => "Questo account non ha effettuato l'accesso.",
            (5, "That account isn't signed in.") => "Dieses Konto ist nicht angemeldet.",
            (6, "That account isn't signed in.") => "このアカウントはサインインしていません。",
            (7, "That account isn't signed in.") => "该账户尚未登录。",
            (1, "That account was signed out while sign-in was in progress. Add it again to continue.") => "Se cerró la sesión de esa cuenta mientras se iniciaba sesión. Vuelve a añadirla para continuar.",
            (2, "That account was signed out while sign-in was in progress. Add it again to continue.") => "Essa conta saiu durante o login. Adicione-a novamente para continuar.",
            (3, "That account was signed out while sign-in was in progress. Add it again to continue.") => "Ce compte a été déconnecté pendant la connexion. Ajoutez-le à nouveau pour continuer.",
            (4, "That account was signed out while sign-in was in progress. Add it again to continue.") => "L'account è stato disconnesso durante l'accesso. Aggiungilo di nuovo per continuare.",
            (5, "That account was signed out while sign-in was in progress. Add it again to continue.") => "Dieses Konto wurde während der Anmeldung abgemeldet. Füge es erneut hinzu, um fortzufahren.",
            (6, "That account was signed out while sign-in was in progress. Add it again to continue.") => "サインイン中にこのアカウントからサインアウトしました。続行するには再度追加してください。",
            (7, "That account was signed out while sign-in was in progress. Add it again to continue.") => "登录过程中该账户已退出。请重新添加以继续。",
            (1, "The two-factor code must contain six digits.") => "El código de autenticación en dos pasos debe contener seis dígitos.",
            (2, "The two-factor code must contain six digits.") => "O código de autenticação em duas etapas deve conter seis dígitos.",
            (3, "The two-factor code must contain six digits.") => "Le code à deux facteurs doit contenir six chiffres.",
            (4, "The two-factor code must contain six digits.") => "Il codice a due fattori deve contenere sei cifre.",
            (5, "The two-factor code must contain six digits.") => "Der Zwei-Faktor-Code muss aus sechs Ziffern bestehen.",
            (6, "The two-factor code must contain six digits.") => "2段階認証コードは6桁である必要があります。",
            (7, "The two-factor code must contain six digits.") => "双重验证码必须为六位数字。",
            (1, "Ely.by returned an invalid Minecraft profile.") => "Ely.by devolvió un perfil de Minecraft no válido.",
            (2, "Ely.by returned an invalid Minecraft profile.") => "O Ely.by retornou um perfil do Minecraft inválido.",
            (3, "Ely.by returned an invalid Minecraft profile.") => "Ely.by a renvoyé un profil Minecraft invalide.",
            (4, "Ely.by returned an invalid Minecraft profile.") => "Ely.by ha restituito un profilo Minecraft non valido.",
            (5, "Ely.by returned an invalid Minecraft profile.") => "Ely.by hat ein ungültiges Minecraft-Profil zurückgegeben.",
            (6, "Ely.by returned an invalid Minecraft profile.") => "Ely.by が無効な Minecraft プロフィールを返しました。",
            (7, "Ely.by returned an invalid Minecraft profile.") => "Ely.by 返回了无效的 Minecraft 资料。",
            (1, "Ely.by returned a different launcher identity.") => "Ely.by devolvió una identidad de launcher diferente.",
            (2, "Ely.by returned a different launcher identity.") => "O Ely.by retornou uma identidade de launcher diferente.",
            (3, "Ely.by returned a different launcher identity.") => "Ely.by a renvoyé une identité de launcher différente.",
            (4, "Ely.by returned a different launcher identity.") => "Ely.by ha restituito un'identità launcher diversa.",
            (5, "Ely.by returned a different launcher identity.") => "Ely.by hat eine andere Launcher-Identität zurückgegeben.",
            (6, "Ely.by returned a different launcher identity.") => "Ely.by が別のランチャーIDを返しました。",
            (7, "Ely.by returned a different launcher identity.") => "Ely.by 返回了不同的启动器身份。",
            (1, "Microsoft returned an unreadable sign-in response. Try again.") => "Microsoft devolvió una respuesta de inicio de sesión ilegible. Inténtalo de nuevo.",
            (2, "Microsoft returned an unreadable sign-in response. Try again.") => "A Microsoft retornou uma resposta de login ilegível. Tente novamente.",
            (3, "Microsoft returned an unreadable sign-in response. Try again.") => "Microsoft a renvoyé une réponse de connexion illisible. Réessayez.",
            (4, "Microsoft returned an unreadable sign-in response. Try again.") => "Microsoft ha restituito una risposta di accesso illeggibile. Riprova.",
            (5, "Microsoft returned an unreadable sign-in response. Try again.") => "Microsoft hat eine unlesbare Anmeldeantwort zurückgegeben. Versuche es erneut.",
            (6, "Microsoft returned an unreadable sign-in response. Try again.") => "Microsoft から読み取れないサインイン応答が返されました。再試行してください。",
            (7, "Microsoft returned an unreadable sign-in response. Try again.") => "Microsoft 返回了无法读取的登录响应。请重试。",
            (1, "Another account operation is running. Try again in a moment.") => "Hay otra operación de cuenta en curso. Inténtalo de nuevo en un momento.",
            (2, "Another account operation is running. Try again in a moment.") => "Outra operação de conta está em andamento. Tente novamente em instantes.",
            (3, "Another account operation is running. Try again in a moment.") => "Une autre opération de compte est en cours. Réessayez dans un instant.",
            (4, "Another account operation is running. Try again in a moment.") => "È in corso un'altra operazione dell'account. Riprova tra poco.",
            (5, "Another account operation is running. Try again in a moment.") => "Ein anderer Kontovorgang läuft. Versuche es gleich erneut.",
            (6, "Another account operation is running. Try again in a moment.") => "別のアカウント操作が実行中です。少し待ってから再試行してください。",
            (7, "Another account operation is running. Try again in a moment.") => "另一个账户操作正在进行。请稍后重试。",
            (1, "The selected account changed. Try again.") => "La cuenta seleccionada cambió. Inténtalo de nuevo.",
            (2, "The selected account changed. Try again.") => "A conta selecionada mudou. Tente novamente.",
            (3, "The selected account changed. Try again.") => "Le compte sélectionné a changé. Réessayez.",
            (4, "The selected account changed. Try again.") => "L'account selezionato è cambiato. Riprova.",
            (5, "The selected account changed. Try again.") => "Das ausgewählte Konto wurde geändert. Versuche es erneut.",
            (6, "The selected account changed. Try again.") => "選択したアカウントが変更されました。再試行してください。",
            (7, "The selected account changed. Try again.") => "所选账户已更改。请重试。",
            (1, "Close") => "Cerrar",
            (2, "Close") => "Fechar",
            (3, "Close") => "Fermer",
            (4, "Close") => "Chiudi",
            (5, "Close") => "Schließen",
            (6, "Close") => "閉じる",
            (7, "Close") => "关闭",
            (1, "Back") => "Volver",
            (2, "Back") => "Voltar",
            (3, "Back") => "Retour",
            (4, "Back") => "Indietro",
            (5, "Back") => "Zurück",
            (6, "Back") => "戻る",
            (7, "Back") => "返回",
            (1, "Cancel") => "Cancelar",
            (2, "Cancel") => "Cancelar",
            (3, "Cancel") => "Annuler",
            (4, "Cancel") => "Annulla",
            (5, "Cancel") => "Abbrechen",
            (6, "Cancel") => "キャンセル",
            (7, "Cancel") => "取消",
            (1, "Done") => "Listo",
            (2, "Done") => "Concluído",
            (3, "Done") => "Terminé",
            (4, "Done") => "Fatto",
            (5, "Done") => "Fertig",
            (6, "Done") => "完了",
            (7, "Done") => "完成",
            (1, "Offline") => "Sin conexión",
            (2, "Offline") => "Offline",
            (3, "Offline") => "Hors ligne",
            (4, "Offline") => "Offline",
            (5, "Offline") => "Offline",
            (6, "Offline") => "オフライン",
            (7, "Offline") => "离线",
            (1, "Accounts") => "Cuentas",
            (2, "Accounts") => "Contas",
            (3, "Accounts") => "Comptes",
            (4, "Accounts") => "Account",
            (5, "Accounts") => "Konten",
            (6, "Accounts") => "アカウント",
            (7, "Accounts") => "账户",
            (1, "Choose how you want to play") => "Elige cómo quieres jugar",
            (2, "Choose how you want to play") => "Escolha como deseja jogar",
            (3, "Choose how you want to play") => "Choisissez comment jouer",
            (4, "Choose how you want to play") => "Scegli come vuoi giocare",
            (5, "Choose how you want to play") => "Wähle, wie du spielen möchtest",
            (6, "Choose how you want to play") => "プレイ方法を選択",
            (7, "Choose how you want to play") => "选择游玩方式",
            (1, "Your accounts") => "Tus cuentas",
            (2, "Your accounts") => "Suas contas",
            (3, "Your accounts") => "Vos comptes",
            (4, "Your accounts") => "I tuoi account",
            (5, "Your accounts") => "Deine Konten",
            (6, "Your accounts") => "アカウント一覧",
            (7, "Your accounts") => "你的账户",
            (1, "Choose an account or play offline") => "Elige una cuenta o juega sin conexión",
            (2, "Choose an account or play offline") => "Escolha uma conta ou jogue offline",
            (3, "Choose an account or play offline") => "Choisissez un compte ou jouez hors ligne",
            (4, "Choose an account or play offline") => "Scegli un account o gioca offline",
            (5, "Choose an account or play offline") => "Wähle ein Konto oder spiele offline",
            (6, "Choose an account or play offline") => "アカウントを選択するかオフラインでプレイ",
            (7, "Choose an account or play offline") => "选择账户或离线游玩",
            (1, "Ely.by account") => "Cuenta de Ely.by",
            (2, "Ely.by account") => "Conta Ely.by",
            (3, "Ely.by account") => "Compte Ely.by",
            (4, "Ely.by account") => "Account Ely.by",
            (5, "Ely.by account") => "Ely.by-Konto",
            (6, "Ely.by account") => "Ely.by アカウント",
            (7, "Ely.by account") => "Ely.by 账户",
            (1, "Credentials go only to authserver.ely.by") => "Tus credenciales solo se envían a authserver.ely.by",
            (2, "Credentials go only to authserver.ely.by") => "Suas credenciais são enviadas apenas para authserver.ely.by",
            (3, "Credentials go only to authserver.ely.by") => "Vos identifiants sont envoyés uniquement à authserver.ely.by",
            (4, "Credentials go only to authserver.ely.by") => "Le credenziali vengono inviate solo a authserver.ely.by",
            (5, "Credentials go only to authserver.ely.by") => "Deine Zugangsdaten werden nur an authserver.ely.by gesendet",
            (6, "Credentials go only to authserver.ely.by") => "認証情報は authserver.ely.by にのみ送信されます",
            (7, "Credentials go only to authserver.ely.by") => "凭据仅发送至 authserver.ely.by",
            (1, "Offline profile") => "Perfil sin conexión",
            (2, "Offline profile") => "Perfil offline",
            (3, "Offline profile") => "Profil hors ligne",
            (4, "Offline profile") => "Profilo offline",
            (5, "Offline profile") => "Offline-Profil",
            (6, "Offline profile") => "オフラインプロフィール",
            (7, "Offline profile") => "离线资料",
            (1, "A local name for single-player and LAN") => "Un nombre local para jugar en solitario y por LAN",
            (2, "A local name for single-player and LAN") => "Um nome local para jogar sozinho e pela LAN",
            (3, "A local name for single-player and LAN") => "Un nom local pour le solo et le réseau local",
            (4, "A local name for single-player and LAN") => "Un nome locale per giocatore singolo e LAN",
            (5, "A local name for single-player and LAN") => "Ein lokaler Name für Einzelspieler und LAN",
            (6, "A local name for single-player and LAN") => "シングルプレイとLAN用のローカル名",
            (7, "A local name for single-player and LAN") => "用于单人游戏和局域网的本地名称",
            (1, "Xbox and Minecraft profile") => "Perfil de Xbox y Minecraft",
            (2, "Xbox and Minecraft profile") => "Perfil do Xbox e Minecraft",
            (3, "Xbox and Minecraft profile") => "Profil Xbox et Minecraft",
            (4, "Xbox and Minecraft profile") => "Profilo Xbox e Minecraft",
            (5, "Xbox and Minecraft profile") => "Xbox- und Minecraft-Profil",
            (6, "Xbox and Minecraft profile") => "Xbox と Minecraft のプロフィール",
            (7, "Xbox and Minecraft profile") => "Xbox 和 Minecraft 资料",
            (1, "Already signed in as ") => "Ya has iniciado sesión como ",
            (2, "Already signed in as ") => "Já conectado como ",
            (3, "Already signed in as ") => "Déjà connecté en tant que ",
            (4, "Already signed in as ") => "Già connesso come ",
            (5, "Already signed in as ") => "Bereits angemeldet als ",
            (6, "Already signed in as ") => "次のアカウントでサインイン済み：",
            (7, "Already signed in as ") => "已登录为 ",
            (1, "Sign in to use ") => "Inicia sesión para usar ",
            (2, "Sign in to use ") => "Entre para usar ",
            (3, "Sign in to use ") => "Connectez-vous pour utiliser ",
            (4, "Sign in to use ") => "Accedi per usare ",
            (5, "Sign in to use ") => "Melde dich an, um ",
            (6, "Sign in to use ") => "次を使用するにはサインイン：",
            (7, "Sign in to use ") => "登录以使用 ",
            (1, "Microsoft") => "Microsoft",
            (2, "Microsoft") => "Microsoft",
            (3, "Microsoft") => "Microsoft",
            (4, "Microsoft") => "Microsoft",
            (5, "Microsoft") => "Microsoft",
            (6, "Microsoft") => "Microsoft",
            (7, "Microsoft") => "Microsoft",
            (1, "Xbox and Minecraft") => "Xbox y Minecraft",
            (2, "Xbox and Minecraft") => "Xbox e Minecraft",
            (3, "Xbox and Minecraft") => "Xbox et Minecraft",
            (4, "Xbox and Minecraft") => "Xbox e Minecraft",
            (5, "Xbox and Minecraft") => "Xbox und Minecraft",
            (6, "Xbox and Minecraft") => "Xbox と Minecraft",
            (7, "Xbox and Minecraft") => "Xbox 和 Minecraft",
            (1, "Alternative auth") => "Autenticación alternativa",
            (2, "Alternative auth") => "Autenticação alternativa",
            (3, "Alternative auth") => "Authentification alternative",
            (4, "Alternative auth") => "Autenticazione alternativa",
            (5, "Alternative auth") => "Alternative Anmeldung",
            (6, "Alternative auth") => "別の認証方法",
            (7, "Alternative auth") => "其他验证方式",
            (1, "Play without signing in") => "Jugar sin iniciar sesión",
            (2, "Play without signing in") => "Jogar sem entrar",
            (3, "Play without signing in") => "Jouer sans se connecter",
            (4, "Play without signing in") => "Gioca senza accedere",
            (5, "Play without signing in") => "Ohne Anmeldung spielen",
            (6, "Play without signing in") => "サインインせずにプレイ",
            (7, "Play without signing in") => "无需登录即可游玩",
            (1, "Saved accounts") => "Cuentas guardadas",
            (2, "Saved accounts") => "Contas salvas",
            (3, "Saved accounts") => "Comptes enregistrés",
            (4, "Saved accounts") => "Account salvati",
            (5, "Saved accounts") => "Gespeicherte Konten",
            (6, "Saved accounts") => "保存済みアカウント",
            (7, "Saved accounts") => "已保存账户",
            (1, "Switch account") => "Cambiar de cuenta",
            (2, "Switch account") => "Trocar de conta",
            (3, "Switch account") => "Changer de compte",
            (4, "Switch account") => "Cambia account",
            (5, "Switch account") => "Konto wechseln",
            (6, "Switch account") => "アカウントを切り替え",
            (7, "Switch account") => "切换账户",
            (1, "Current") => "Actual",
            (2, "Current") => "Atual",
            (3, "Current") => "Actuel",
            (4, "Current") => "Attuale",
            (5, "Current") => "Aktuell",
            (6, "Current") => "現在",
            (7, "Current") => "当前",
            (1, "Offline player") => "Jugador sin conexión",
            (2, "Offline player") => "Jogador offline",
            (3, "Offline player") => "Joueur hors ligne",
            (4, "Offline player") => "Giocatore offline",
            (5, "Offline player") => "Offline-Spieler",
            (6, "Offline player") => "オフラインプレイヤー",
            (7, "Offline player") => "离线玩家",
            (1, "Add account") => "Añadir cuenta",
            (2, "Add account") => "Adicionar conta",
            (3, "Add account") => "Ajouter un compte",
            (4, "Add account") => "Aggiungi account",
            (5, "Add account") => "Konto hinzufügen",
            (6, "Add account") => "アカウントを追加",
            (7, "Add account") => "添加账户",
            (1, "Username or email") => "Nombre de usuario o correo",
            (2, "Username or email") => "Nome de usuário ou e-mail",
            (3, "Username or email") => "Nom d’utilisateur ou e-mail",
            (4, "Username or email") => "Nome utente o e-mail",
            (5, "Username or email") => "Benutzername oder E-Mail",
            (6, "Username or email") => "ユーザー名またはメールアドレス",
            (7, "Username or email") => "用户名或邮箱",
            (1, "Password") => "Contraseña",
            (2, "Password") => "Senha",
            (3, "Password") => "Mot de passe",
            (4, "Password") => "Password",
            (5, "Password") => "Passwort",
            (6, "Password") => "パスワード",
            (7, "Password") => "密码",
            (1, "Two-factor code") => "Código de autenticación en dos pasos",
            (2, "Two-factor code") => "Código de autenticação em duas etapas",
            (3, "Two-factor code") => "Code de vérification à deux facteurs",
            (4, "Two-factor code") => "Codice di autenticazione a due fattori",
            (5, "Two-factor code") => "Zwei-Faktor-Code",
            (6, "Two-factor code") => "2段階認証コード",
            (7, "Two-factor code") => "双重验证码",
            (1, "Optional") => "Opcional",
            (2, "Optional") => "Opcional",
            (3, "Optional") => "Facultatif",
            (4, "Optional") => "Facoltativo",
            (5, "Optional") => "Optional",
            (6, "Optional") => "任意",
            (7, "Optional") => "可选",
            (1, "Done editing") => "Terminar edición",
            (2, "Done editing") => "Concluir edição",
            (3, "Done editing") => "Terminer la modification",
            (4, "Done editing") => "Fine modifica",
            (5, "Done editing") => "Bearbeitung abschließen",
            (6, "Done editing") => "編集を完了",
            (7, "Done editing") => "完成编辑",
            (1, "Signing in...") => "Iniciando sesión...",
            (2, "Signing in...") => "Entrando...",
            (3, "Signing in...") => "Connexion en cours...",
            (4, "Signing in...") => "Accesso in corso...",
            (5, "Signing in...") => "Anmeldung läuft...",
            (6, "Signing in...") => "サインイン中...",
            (7, "Signing in...") => "正在登录...",
            (1, "Sign in to Ely.by") => "Iniciar sesión en Ely.by",
            (2, "Sign in to Ely.by") => "Entrar no Ely.by",
            (3, "Sign in to Ely.by") => "Se connecter à Ely.by",
            (4, "Sign in to Ely.by") => "Accedi a Ely.by",
            (5, "Sign in to Ely.by") => "Bei Ely.by anmelden",
            (6, "Sign in to Ely.by") => "Ely.by にサインイン",
            (7, "Sign in to Ely.by") => "登录 Ely.by",
            (1, "Back to accounts") => "Volver a las cuentas",
            (2, "Back to accounts") => "Voltar às contas",
            (3, "Back to accounts") => "Retour aux comptes",
            (4, "Back to accounts") => "Torna agli account",
            (5, "Back to accounts") => "Zurück zu den Konten",
            (6, "Back to accounts") => "アカウントに戻る",
            (7, "Back to accounts") => "返回账户列表",
            (1, "Player name") => "Nombre del jugador",
            (2, "Player name") => "Nome do jogador",
            (3, "Player name") => "Nom du joueur",
            (4, "Player name") => "Nome giocatore",
            (5, "Player name") => "Spielername",
            (6, "Player name") => "プレイヤー名",
            (7, "Player name") => "玩家名称",
            (1, "Enter a name") => "Introduce un nombre",
            (2, "Enter a name") => "Digite um nome",
            (3, "Enter a name") => "Saisissez un nom",
            (4, "Enter a name") => "Inserisci un nome",
            (5, "Enter a name") => "Namen eingeben",
            (6, "Enter a name") => "名前を入力",
            (7, "Enter a name") => "输入名称",
            (1, "This name is local; it is not an online identity.") => "Este nombre es local; no es una identidad en línea.",
            (2, "This name is local; it is not an online identity.") => "Este nome é local; não é uma identidade online.",
            (3, "This name is local; it is not an online identity.") => "Ce nom est local ; ce n’est pas une identité en ligne.",
            (4, "This name is local; it is not an online identity.") => "Questo nome è locale; non è un'identità online.",
            (5, "This name is local; it is not an online identity.") => "Dieser Name ist lokal und keine Online-Identität.",
            (6, "This name is local; it is not an online identity.") => "この名前はローカル用で、オンラインIDではありません。",
            (7, "This name is local; it is not an online identity.") => "此名称仅用于本地，并非在线身份。",
            (1, "Use offline account") => "Usar cuenta sin conexión",
            (2, "Use offline account") => "Usar conta offline",
            (3, "Use offline account") => "Utiliser un compte hors ligne",
            (4, "Use offline account") => "Usa account offline",
            (5, "Use offline account") => "Offline-Konto verwenden",
            (6, "Use offline account") => "オフラインアカウントを使用",
            (7, "Use offline account") => "使用离线账户",
            (1, "Microsoft · Connected") => "Microsoft · Conectada",
            (2, "Microsoft · Connected") => "Microsoft · Conectada",
            (3, "Microsoft · Connected") => "Microsoft · Connecté",
            (4, "Microsoft · Connected") => "Microsoft · Connesso",
            (5, "Microsoft · Connected") => "Microsoft · Verbunden",
            (6, "Microsoft · Connected") => "Microsoft · 接続済み",
            (7, "Microsoft · Connected") => "Microsoft · 已连接",
            (1, "Microsoft · Not connected") => "Microsoft · No conectada",
            (2, "Microsoft · Not connected") => "Microsoft · Não conectada",
            (3, "Microsoft · Not connected") => "Microsoft · Non connecté",
            (4, "Microsoft · Not connected") => "Microsoft · Non connesso",
            (5, "Microsoft · Not connected") => "Microsoft · Nicht verbunden",
            (6, "Microsoft · Not connected") => "Microsoft · 未接続",
            (7, "Microsoft · Not connected") => "Microsoft · 未连接",
            (1, "SIGN-IN CODE") => "CÓDIGO DE INICIO DE SESIÓN",
            (2, "SIGN-IN CODE") => "CÓDIGO DE ACESSO",
            (3, "SIGN-IN CODE") => "CODE DE CONNEXION",
            (4, "SIGN-IN CODE") => "CODICE DI ACCESSO",
            (5, "SIGN-IN CODE") => "ANMELDECODE",
            (6, "SIGN-IN CODE") => "サインインコード",
            (7, "SIGN-IN CODE") => "登录代码",
            (1, "Open browser") => "Abrir navegador",
            (2, "Open browser") => "Abrir navegador",
            (3, "Open browser") => "Ouvrir le navigateur",
            (4, "Open browser") => "Apri browser",
            (5, "Open browser") => "Browser öffnen",
            (6, "Open browser") => "ブラウザーを開く",
            (7, "Open browser") => "打开浏览器",
            (1, "Your account is saved on this device. Sessions renew automatically.") => "Tu cuenta está guardada en este dispositivo. Las sesiones se renuevan automáticamente.",
            (2, "Your account is saved on this device. Sessions renew automatically.") => "Sua conta está salva neste dispositivo. As sessões são renovadas automaticamente.",
            (3, "Your account is saved on this device. Sessions renew automatically.") => "Votre compte est enregistré sur cet appareil. Les sessions sont renouvelées automatiquement.",
            (4, "Your account is saved on this device. Sessions renew automatically.") => "Il tuo account è salvato su questo dispositivo. Le sessioni si rinnovano automaticamente.",
            (5, "Your account is saved on this device. Sessions renew automatically.") => "Dein Konto ist auf diesem Gerät gespeichert. Sitzungen werden automatisch erneuert.",
            (6, "Your account is saved on this device. Sessions renew automatically.") => "アカウントはこの端末に保存され、セッションは自動更新されます。",
            (7, "Your account is saved on this device. Sessions renew automatically.") => "账户已保存在此设备上，会话将自动续期。",
            (1, "You sign in inside Microsoft's browser; this app never sees your password.") => "Inicias sesión en el navegador de Microsoft; esta aplicación nunca ve tu contraseña.",
            (2, "You sign in inside Microsoft's browser; this app never sees your password.") => "Você entra no navegador da Microsoft; este app nunca vê sua senha.",
            (3, "You sign in inside Microsoft's browser; this app never sees your password.") => "Vous vous connectez dans le navigateur de Microsoft ; cette application ne voit jamais votre mot de passe.",
            (4, "You sign in inside Microsoft's browser; this app never sees your password.") => "Accedi nel browser Microsoft; questa app non vede mai la tua password.",
            (5, "You sign in inside Microsoft's browser; this app never sees your password.") => "Du meldest dich im Microsoft-Browser an; diese App sieht dein Passwort nie.",
            (6, "You sign in inside Microsoft's browser; this app never sees your password.") => "Microsoft のブラウザー内でサインインするため、このアプリがパスワードを見ることはありません。",
            (7, "You sign in inside Microsoft's browser; this app never sees your password.") => "你将在 Microsoft 浏览器中登录；此应用不会获取你的密码。",
            (1, "Requesting a sign-in code...") => "Solicitando un código de inicio de sesión...",
            (2, "Requesting a sign-in code...") => "Solicitando um código de acesso...",
            (3, "Requesting a sign-in code...") => "Demande d’un code de connexion...",
            (4, "Requesting a sign-in code...") => "Richiesta del codice di accesso...",
            (5, "Requesting a sign-in code...") => "Anmeldecode wird angefordert...",
            (6, "Requesting a sign-in code...") => "サインインコードをリクエスト中...",
            (7, "Requesting a sign-in code...") => "正在请求登录代码...",
            (1, "Request Minecraft API approval") => "Solicitar aprobación de la API de Minecraft",
            (2, "Request Minecraft API approval") => "Solicitar aprovação da API do Minecraft",
            (3, "Request Minecraft API approval") => "Demander l’approbation de l’API Minecraft",
            (4, "Request Minecraft API approval") => "Richiedi l'approvazione dell'API Minecraft",
            (5, "Request Minecraft API approval") => "Minecraft-API-Freigabe anfordern",
            (6, "Request Minecraft API approval") => "Minecraft API の承認を申請",
            (7, "Request Minecraft API approval") => "申请 Minecraft API 审核",
            (1, "Copy code and open browser") => "Copiar código y abrir navegador",
            (2, "Copy code and open browser") => "Copiar código e abrir navegador",
            (3, "Copy code and open browser") => "Copier le code et ouvrir le navigateur",
            (4, "Copy code and open browser") => "Copia il codice e apri il browser",
            (5, "Copy code and open browser") => "Code kopieren und Browser öffnen",
            (6, "Copy code and open browser") => "コードをコピーしてブラウザーを開く",
            (7, "Copy code and open browser") => "复制代码并打开浏览器",
            (1, "Restart browser sign-in") => "Reiniciar inicio de sesión en el navegador",
            (2, "Restart browser sign-in") => "Reiniciar login no navegador",
            (3, "Restart browser sign-in") => "Relancer la connexion dans le navigateur",
            (4, "Restart browser sign-in") => "Riavvia accesso nel browser",
            (5, "Restart browser sign-in") => "Browser-Anmeldung neu starten",
            (6, "Restart browser sign-in") => "ブラウザーでのサインインを再開",
            (7, "Restart browser sign-in") => "重新启动浏览器登录",
            (1, "Switch Microsoft account") => "Cambiar cuenta de Microsoft",
            (2, "Switch Microsoft account") => "Trocar conta Microsoft",
            (3, "Switch Microsoft account") => "Changer de compte Microsoft",
            (4, "Switch Microsoft account") => "Cambia account Microsoft",
            (5, "Switch Microsoft account") => "Microsoft-Konto wechseln",
            (6, "Switch Microsoft account") => "Microsoft アカウントを切り替え",
            (7, "Switch Microsoft account") => "切换 Microsoft 账户",
            (1, "Sign in with browser") => "Iniciar sesión con el navegador",
            (2, "Sign in with browser") => "Entrar pelo navegador",
            (3, "Sign in with browser") => "Se connecter avec le navigateur",
            (4, "Sign in with browser") => "Accedi con il browser",
            (5, "Sign in with browser") => "Mit Browser anmelden",
            (6, "Sign in with browser") => "ブラウザーでサインイン",
            (7, "Sign in with browser") => "使用浏览器登录",
            (1, "Device code") => "Código del dispositivo",
            (2, "Device code") => "Código do dispositivo",
            (3, "Device code") => "Code de l’appareil",
            (4, "Device code") => "Codice dispositivo",
            (5, "Device code") => "Gerätecode",
            (6, "Device code") => "デバイスコード",
            (7, "Device code") => "设备代码",
            (1, "Sign out") => "Cerrar sesión",
            (2, "Sign out") => "Sair",
            (3, "Sign out") => "Se déconnecter",
            (4, "Sign out") => "Esci",
            (5, "Sign out") => "Abmelden",
            (6, "Sign out") => "サインアウト",
            (7, "Sign out") => "退出登录",
            (1, "Offline / Sign in") => "Sin conexión / Iniciar sesión",
            (2, "Offline / Sign in") => "Offline / Entrar",
            (3, "Offline / Sign in") => "Hors ligne / Connexion",
            (4, "Offline / Sign in") => "Offline / Accedi",
            (5, "Offline / Sign in") => "Offline / Anmelden",
            (6, "Offline / Sign in") => "オフライン / サインイン",
            (7, "Offline / Sign in") => "离线 / 登录",
            (1, "Signed out. Offline play is available.") => "Sesión cerrada. Puedes jugar sin conexión.",
            (2, "Signed out. Offline play is available.") => "Sessão encerrada. O jogo offline está disponível.",
            (3, "Signed out. Offline play is available.") => "Déconnexion effectuée. Le jeu hors ligne est disponible.",
            (4, "Signed out. Offline play is available.") => "Disconnessione completata. Puoi giocare offline.",
            (5, "Signed out. Offline play is available.") => "Abgemeldet. Offline-Spiel ist verfügbar.",
            (6, "Signed out. Offline play is available.") => "サインアウトしました。オフラインでプレイできます。",
            (7, "Signed out. Offline play is available.") => "已退出登录。现在可以离线游玩。",
            (1, "Code copied. Paste it on the Microsoft page.") => "Código copiado. Pégalo en la página de Microsoft.",
            (2, "Code copied. Paste it on the Microsoft page.") => "Código copiado. Cole-o na página da Microsoft.",
            (3, "Code copied. Paste it on the Microsoft page.") => "Code copié. Collez-le sur la page Microsoft.",
            (4, "Code copied. Paste it on the Microsoft page.") => "Codice copiato. Incollalo nella pagina Microsoft.",
            (5, "Code copied. Paste it on the Microsoft page.") => "Code kopiert. Füge ihn auf der Microsoft-Seite ein.",
            (6, "Code copied. Paste it on the Microsoft page.") => "コードをコピーしました。Microsoft のページに貼り付けてください。",
            (7, "Code copied. Paste it on the Microsoft page.") => "代码已复制。请将其粘贴到 Microsoft 页面。",
            (1, "Register our Microsoft public client application first, then enter its client ID.") => "Primero registra nuestra aplicación cliente pública de Microsoft y luego introduce su ID de cliente.",
            (2, "Register our Microsoft public client application first, then enter its client ID.") => "Registre primeiro nosso aplicativo cliente público da Microsoft e depois informe o ID do cliente.",
            (3, "Register our Microsoft public client application first, then enter its client ID.") => "Enregistrez d’abord notre application cliente publique Microsoft, puis saisissez son ID client.",
            (4, "Register our Microsoft public client application first, then enter its client ID.") => "Registra prima la nostra applicazione client pubblica Microsoft, quindi inserisci il suo ID client.",
            (5, "Register our Microsoft public client application first, then enter its client ID.") => "Registriere zuerst unsere öffentliche Microsoft-Clientanwendung und gib anschließend ihre Client-ID ein.",
            (6, "Register our Microsoft public client application first, then enter its client ID.") => "先注册我们的 Microsoft 公共客户端应用，然后输入其客户端 ID。",
            (7, "Register our Microsoft public client application first, then enter its client ID.") => "请先注册我们的 Microsoft 公共客户端应用，然后输入客户端 ID。",
            (1, "Ely.by sign-in was refused. Check your credentials or sign in again.") => "Ely.by rechazó el inicio de sesión. Comprueba tus credenciales o vuelve a iniciar sesión.",
            (2, "Ely.by sign-in was refused. Check your credentials or sign in again.") => "O Ely.by recusou o login. Verifique suas credenciais ou entre novamente.",
            (3, "Ely.by sign-in was refused. Check your credentials or sign in again.") => "La connexion Ely.by a été refusée. Vérifiez vos identifiants ou reconnectez-vous.",
            (4, "Ely.by sign-in was refused. Check your credentials or sign in again.") => "L'accesso a Ely.by è stato rifiutato. Controlla le credenziali o accedi di nuovo.",
            (5, "Ely.by sign-in was refused. Check your credentials or sign in again.") => "Die Ely.by-Anmeldung wurde abgelehnt. Überprüfe deine Zugangsdaten oder melde dich erneut an.",
            (6, "Ely.by sign-in was refused. Check your credentials or sign in again.") => "Ely.by のサインインが拒否されました。認証情報を確認して再度お試しください。",
            (7, "Ely.by sign-in was refused. Check your credentials or sign in again.") => "Ely.by 登录被拒绝。请检查凭据或重新登录。",
            (1, "Enter your Ely.by two-factor code and try again.") => "Introduce tu código de autenticación en dos pasos de Ely.by e inténtalo de nuevo.",
            (2, "Enter your Ely.by two-factor code and try again.") => "Informe seu código de autenticação em duas etapas do Ely.by e tente novamente.",
            (3, "Enter your Ely.by two-factor code and try again.") => "Saisissez votre code à deux facteurs Ely.by et réessayez.",
            (4, "Enter your Ely.by two-factor code and try again.") => "Inserisci il codice di autenticazione a due fattori di Ely.by e riprova.",
            (5, "Enter your Ely.by two-factor code and try again.") => "Gib deinen Ely.by-Zwei-Faktor-Code ein und versuche es erneut.",
            (6, "Enter your Ely.by two-factor code and try again.") => "Ely.by の2段階認証コードを入力して再試行してください。",
            (7, "Enter your Ely.by two-factor code and try again.") => "请输入 Ely.by 双重验证码并重试。",
            (1, "Ely.by is receiving too many requests. Try again later.") => "Ely.by está recibiendo demasiadas solicitudes. Inténtalo más tarde.",
            (2, "Ely.by is receiving too many requests. Try again later.") => "O Ely.by está recebendo muitas solicitações. Tente novamente mais tarde.",
            (3, "Ely.by is receiving too many requests. Try again later.") => "Ely.by reçoit trop de requêtes. Réessayez plus tard.",
            (4, "Ely.by is receiving too many requests. Try again later.") => "Ely.by sta ricevendo troppe richieste. Riprova più tardi.",
            (5, "Ely.by is receiving too many requests. Try again later.") => "Ely.by erhält zu viele Anfragen. Versuche es später erneut.",
            (6, "Ely.by is receiving too many requests. Try again later.") => "Ely.by へのリクエストが多すぎます。後でもう一度お試しください。",
            (7, "Ely.by is receiving too many requests. Try again later.") => "Ely.by 请求过多。请稍后重试。",
            (1, "Ely.by is unavailable. Try again later.") => "Ely.by no está disponible. Inténtalo más tarde.",
            (2, "Ely.by is unavailable. Try again later.") => "O Ely.by está indisponível. Tente novamente mais tarde.",
            (3, "Ely.by is unavailable. Try again later.") => "Ely.by est indisponible. Réessayez plus tard.",
            (4, "Ely.by is unavailable. Try again later.") => "Ely.by non è disponibile. Riprova più tardi.",
            (5, "Ely.by is unavailable. Try again later.") => "Ely.by ist nicht verfügbar. Versuche es später erneut.",
            (6, "Ely.by is unavailable. Try again later.") => "Ely.by は現在利用できません。後でもう一度お試しください。",
            (7, "Ely.by is unavailable. Try again later.") => "Ely.by 暂不可用。请稍后重试。",
            (1, "Enter your Ely.by username and password.") => "Introduce tu nombre de usuario y contraseña de Ely.by.",
            (2, "Enter your Ely.by username and password.") => "Informe seu nome de usuário e senha do Ely.by.",
            (3, "Enter your Ely.by username and password.") => "Saisissez votre nom d’utilisateur et votre mot de passe Ely.by.",
            (4, "Enter your Ely.by username and password.") => "Inserisci nome utente e password di Ely.by.",
            (5, "Enter your Ely.by username and password.") => "Gib deinen Ely.by-Benutzernamen und dein Passwort ein.",
            (6, "Enter your Ely.by username and password.") => "Ely.by のユーザー名とパスワードを入力してください。",
            (7, "Enter your Ely.by username and password.") => "请输入 Ely.by 用户名和密码。",
            (1, "Ely.by returned another profile. Sign in again.") => "Ely.by devolvió otro perfil. Vuelve a iniciar sesión.",
            (2, "Ely.by returned another profile. Sign in again.") => "O Ely.by retornou outro perfil. Entre novamente.",
            (3, "Ely.by returned another profile. Sign in again.") => "Ely.by a renvoyé un autre profil. Reconnectez-vous.",
            (4, "Ely.by returned another profile. Sign in again.") => "Ely.by ha restituito un altro profilo. Accedi di nuovo.",
            (5, "Ely.by returned another profile. Sign in again.") => "Ely.by hat ein anderes Profil zurückgegeben. Melde dich erneut an.",
            (6, "Ely.by returned another profile. Sign in again.") => "Ely.by が別のプロフィールを返しました。再度サインインしてください。",
            (7, "Ely.by returned another profile. Sign in again.") => "Ely.by 返回了其他资料。请重新登录。",
            (1, "Offline: ") => "Sin conexión: ",
            (2, "Offline: ") => "Offline: ",
            (3, "Offline: ") => "Hors ligne : ",
            (4, "Offline: ") => "Offline: ",
            (5, "Offline: ") => "Offline: ",
            (6, "Offline: ") => "オフライン：",
            (7, "Offline: ") => "离线：",
            (1, "Offline account") => "Cuenta sin conexión",
            (2, "Offline account") => "Conta offline",
            (3, "Offline account") => "Compte hors ligne",
            (4, "Offline account") => "Account offline",
            (5, "Offline account") => "Offline-Konto",
            (6, "Offline account") => "オフラインアカウント",
            (7, "Offline account") => "离线账户",
            (1, "Signed in as ") => "Sesión iniciada como ",
            (2, "Signed in as ") => "Conectado como ",
            (3, "Signed in as ") => "Connecté en tant que ",
            (4, "Signed in as ") => "Accesso effettuato come ",
            (5, "Signed in as ") => "Angemeldet als ",
            (6, "Signed in as ") => "サインイン中：",
            (7, "Signed in as ") => "已登录为 ",
            (1, "Sign in required for ") => "Se necesita iniciar sesión para ",
            (2, "Sign in required for ") => "É necessário entrar para ",
            (3, "Sign in required for ") => "Connexion requise pour ",
            (4, "Sign in required for ") => "Accesso richiesto per ",
            (5, "Sign in required for ") => "Anmeldung erforderlich für ",
            (6, "Sign in required for ") => "サインインが必要：",
            (7, "Sign in required for ") => "需要登录才能使用 ",

            (1, "Microsoft account") => "Cuenta de Microsoft",
            (2, "Microsoft account") => "Conta da Microsoft",
            (3, "Microsoft account") => "Compte Microsoft",
            (4, "Microsoft account") => "Account Microsoft",
            (5, "Microsoft account") => "Microsoft-Konto",
            (6, "Microsoft account") => "Microsoft アカウント",
            (7, "Microsoft account") => "Microsoft 账户",
            (1, "Sign in to play") => "Inicia sesión para jugar",
            (2, "Sign in to play") => "Entre para jogar",
            (3, "Sign in to play") => "Connectez-vous pour jouer",
            (4, "Sign in to play") => "Accedi per giocare",
            (5, "Sign in to play") => "Zum Spielen anmelden",
            (6, "Sign in to play") => "サインインしてプレイ",
            (7, "Sign in to play") => "登录后开始游戏",
            (1, "Horizon needs a Microsoft account that owns Minecraft: Java Edition, like other launchers.") => "Horizon necesita una cuenta Microsoft que sea propietaria de Minecraft: Java Edition, como otros launchers.",
            (2, "Horizon needs a Microsoft account that owns Minecraft: Java Edition, like other launchers.") => "O Horizon precisa de uma conta Microsoft que possua o Minecraft: Java Edition, como outros launchers.",
            (3, "Horizon needs a Microsoft account that owns Minecraft: Java Edition, like other launchers.") => "Horizon a besoin d’un compte Microsoft possédant Minecraft: Java Edition, comme les autres launchers.",
            (4, "Horizon needs a Microsoft account that owns Minecraft: Java Edition, like other launchers.") => "Horizon richiede un account Microsoft proprietario di Minecraft: Java Edition, come gli altri launcher.",
            (5, "Horizon needs a Microsoft account that owns Minecraft: Java Edition, like other launchers.") => "Horizon benötigt wie andere Launcher ein Microsoft-Konto mit Minecraft: Java Edition.",
            (6, "Horizon needs a Microsoft account that owns Minecraft: Java Edition, like other launchers.") => "他のランチャーと同様に、HorizonでプレイするにはMinecraft: Java Editionを所有するMicrosoftアカウントが必要です。",
            (7, "Horizon needs a Microsoft account that owns Minecraft: Java Edition, like other launchers.") => "与其他启动器一样，Horizon 需要一个拥有 Minecraft: Java Edition 的 Microsoft 账户。",
            (1, "No Minecraft install needed: Horizon downloads it from Mojang for your account.") => "No necesitas instalar Minecraft: Horizon lo descarga de Mojang para tu cuenta.",
            (2, "No Minecraft install needed: Horizon downloads it from Mojang for your account.") => "Não é necessário instalar o Minecraft: o Horizon o baixa da Mojang para sua conta.",
            (3, "No Minecraft install needed: Horizon downloads it from Mojang for your account.") => "Aucune installation de Minecraft nécessaire : Horizon le télécharge depuis Mojang pour votre compte.",
            (4, "No Minecraft install needed: Horizon downloads it from Mojang for your account.") => "Non serve installare Minecraft: Horizon lo scarica da Mojang per il tuo account.",
            (5, "No Minecraft install needed: Horizon downloads it from Mojang for your account.") => "Minecraft muss nicht installiert sein: Horizon lädt es für dein Konto von Mojang herunter.",
            (6, "No Minecraft install needed: Horizon downloads it from Mojang for your account.") => "Minecraftのインストールは不要です。Horizonがあなたのアカウント用にMojangからダウンロードします。",
            (7, "No Minecraft install needed: Horizon downloads it from Mojang for your account.") => "无需预先安装 Minecraft：Horizon 会从 Mojang 下载与你账户对应的游戏。",
            (1, "Your worlds, offline names and settings stay where they are.") => "Tus mundos, nombres sin conexión y ajustes permanecen donde están.",
            (2, "Your worlds, offline names and settings stay where they are.") => "Seus mundos, nomes offline e configurações permanecem onde estão.",
            (3, "Your worlds, offline names and settings stay where they are.") => "Vos mondes, noms hors ligne et paramètres restent à leur place.",
            (4, "Your worlds, offline names and settings stay where they are.") => "I tuoi mondi, nomi offline e impostazioni restano dove sono.",
            (5, "Your worlds, offline names and settings stay where they are.") => "Deine Welten, Offline-Namen und Einstellungen bleiben erhalten.",
            (6, "Your worlds, offline names and settings stay where they are.") => "ワールド、オフライン名、設定はそのまま保持されます。",
            (7, "Your worlds, offline names and settings stay where they are.") => "你的世界、离线名称和设置都会保留原样。",
            (1, "Copy code") => "Copiar código",
            (2, "Copy code") => "Copiar código",
            (3, "Copy code") => "Copier le code",
            (4, "Copy code") => "Copia codice",
            (5, "Copy code") => "Code kopieren",
            (6, "Copy code") => "コードをコピー",
            (7, "Copy code") => "复制代码",
            (1, "Open link") => "Abrir enlace",
            (2, "Open link") => "Abrir link",
            (3, "Open link") => "Ouvrir le lien",
            (4, "Open link") => "Apri link",
            (5, "Open link") => "Link öffnen",
            (6, "Open link") => "リンクを開く",
            (7, "Open link") => "打开链接",
            (1, "Waiting for Microsoft… the window goes on by itself.") => "Esperando a Microsoft… la ventana continuará automáticamente.",
            (2, "Waiting for Microsoft… the window goes on by itself.") => "Aguardando a Microsoft… a janela continuará automaticamente.",
            (3, "Waiting for Microsoft… the window goes on by itself.") => "En attente de Microsoft… la fenêtre continuera automatiquement.",
            (4, "Waiting for Microsoft… the window goes on by itself.") => "In attesa di Microsoft… la finestra continuerà automaticamente.",
            (5, "Waiting for Microsoft… the window goes on by itself.") => "Warten auf Microsoft… das Fenster fährt automatisch fort.",
            (6, "Waiting for Microsoft… the window goes on by itself.") => "Microsoftの応答を待っています… ウィンドウは自動的に次へ進みます。",
            (7, "Waiting for Microsoft… the window goes on by itself.") => "正在等待 Microsoft… 窗口会自动继续。",
            (1, "Not now") => "Ahora no",
            (2, "Not now") => "Agora não",
            (3, "Not now") => "Pas maintenant",
            (4, "Not now") => "Non ora",
            (5, "Not now") => "Nicht jetzt",
            (6, "Not now") => "後で",
            (7, "Not now") => "暂不",
            (1, "Asking Microsoft…") => "Contactando con Microsoft…",
            (2, "Asking Microsoft…") => "Conectando à Microsoft…",
            (3, "Asking Microsoft…") => "Connexion à Microsoft…",
            (4, "Asking Microsoft…") => "Contatto con Microsoft…",
            (5, "Asking Microsoft…") => "Microsoft wird kontaktiert…",
            (6, "Asking Microsoft…") => "Microsoftに問い合わせ中…",
            (7, "Asking Microsoft…") => "正在联系 Microsoft…",
            (1, "Waiting for account access…") => "Esperando acceso a la cuenta…",
            (2, "Waiting for account access…") => "Aguardando acesso à conta…",
            (3, "Waiting for account access…") => "En attente de l’accès au compte…",
            (4, "Waiting for account access…") => "In attesa dell’accesso all’account…",
            (5, "Waiting for account access…") => "Warten auf Kontozugriff…",
            (6, "Waiting for account access…") => "アカウントへのアクセスを待っています…",
            (7, "Waiting for account access…") => "正在等待账户访问…",
            (1, "Reading keychain…") => "Leyendo el almacén de credenciales…",
            (2, "Reading keychain…") => "Lendo o chaveiro…",
            (3, "Reading keychain…") => "Lecture du trousseau…",
            (4, "Reading keychain…") => "Lettura del portachiavi…",
            (5, "Reading keychain…") => "Schlüsselbund wird gelesen…",
            (6, "Reading keychain…") => "キーチェーンを読み取り中…",
            (7, "Reading keychain…") => "正在读取密钥串…",
            (1, "Renewing Microsoft sign-in…") => "Renovando el inicio de sesión de Microsoft…",
            (2, "Renewing Microsoft sign-in…") => "Renovando o acesso da Microsoft…",
            (3, "Renewing Microsoft sign-in…") => "Renouvellement de la connexion Microsoft…",
            (4, "Renewing Microsoft sign-in…") => "Rinnovo dell’accesso Microsoft…",
            (5, "Renewing Microsoft sign-in…") => "Microsoft-Anmeldung wird erneuert…",
            (6, "Renewing Microsoft sign-in…") => "Microsoftのサインインを更新中…",
            (7, "Renewing Microsoft sign-in…") => "正在续期 Microsoft 登录…",
            (1, "Signing in to Xbox Live…") => "Iniciando sesión en Xbox Live…",
            (2, "Signing in to Xbox Live…") => "Entrando no Xbox Live…",
            (3, "Signing in to Xbox Live…") => "Connexion à Xbox Live…",
            (4, "Signing in to Xbox Live…") => "Accesso a Xbox Live…",
            (5, "Signing in to Xbox Live…") => "Bei Xbox Live anmelden…",
            (6, "Signing in to Xbox Live…") => "Xbox Liveにサインイン中…",
            (7, "Signing in to Xbox Live…") => "正在登录 Xbox Live…",
            (1, "Getting Minecraft session…") => "Obteniendo la sesión de Minecraft…",
            (2, "Getting Minecraft session…") => "Obtendo a sessão do Minecraft…",
            (3, "Getting Minecraft session…") => "Récupération de la session Minecraft…",
            (4, "Getting Minecraft session…") => "Recupero della sessione Minecraft…",
            (5, "Getting Minecraft session…") => "Minecraft-Sitzung wird abgerufen…",
            (6, "Getting Minecraft session…") => "Minecraftセッションを取得中…",
            (7, "Getting Minecraft session…") => "正在获取 Minecraft 会话…",
            (1, "Checking Minecraft ownership…") => "Comprobando la propiedad de Minecraft…",
            (2, "Checking Minecraft ownership…") => "Verificando a propriedade do Minecraft…",
            (3, "Checking Minecraft ownership…") => "Vérification de la propriété de Minecraft…",
            (4, "Checking Minecraft ownership…") => "Verifica della proprietà di Minecraft…",
            (5, "Checking Minecraft ownership…") => "Minecraft-Besitz wird überprüft…",
            (6, "Checking Minecraft ownership…") => "Minecraftの所有権を確認中…",
            (7, "Checking Minecraft ownership…") => "正在检查 Minecraft 所有权…",
            (1, "Loading Minecraft profile…") => "Cargando el perfil de Minecraft…",
            (2, "Loading Minecraft profile…") => "Carregando o perfil do Minecraft…",
            (3, "Loading Minecraft profile…") => "Chargement du profil Minecraft…",
            (4, "Loading Minecraft profile…") => "Caricamento del profilo Minecraft…",
            (5, "Loading Minecraft profile…") => "Minecraft-Profil wird geladen…",
            (6, "Loading Minecraft profile…") => "Minecraftプロフィールを読み込み中…",
            (7, "Loading Minecraft profile…") => "正在加载 Minecraft 资料…",
            (1, "Saving sign-in…") => "Guardando el inicio de sesión…",
            (2, "Saving sign-in…") => "Salvando o acesso…",
            (3, "Saving sign-in…") => "Enregistrement de la connexion…",
            (4, "Saving sign-in…") => "Salvataggio dell’accesso…",
            (5, "Saving sign-in…") => "Anmeldung wird gespeichert…",
            (6, "Saving sign-in…") => "サインイン情報を保存中…",
            (7, "Saving sign-in…") => "正在保存登录信息…",
            (1, "Signing out…") => "Cerrando sesión…",
            (2, "Signing out…") => "Saindo da conta…",
            (3, "Signing out…") => "Déconnexion…",
            (4, "Signing out…") => "Disconnessione…",
            (5, "Signing out…") => "Abmelden…",
            (6, "Signing out…") => "サインアウト中…",
            (7, "Signing out…") => "正在退出登录…",
            (1, "Ready for online play") => "Listo para jugar en línea",
            (2, "Ready for online play") => "Pronto para jogar online",
            (3, "Ready for online play") => "Prêt pour le jeu en ligne",
            (4, "Ready for online play") => "Pronto per giocare online",
            (5, "Ready for online play") => "Bereit für Online-Spiel",
            (6, "Ready for online play") => "オンラインプレイの準備完了",
            (7, "Ready for online play") => "可以进行在线游戏",
            (1, "Needs refresh") => "Necesita actualizarse",
            (2, "Needs refresh") => "Precisa atualizar",
            (3, "Needs refresh") => "Actualisation nécessaire",
            (4, "Needs refresh") => "Richiede aggiornamento",
            (5, "Needs refresh") => "Aktualisierung erforderlich",
            (6, "Needs refresh") => "更新が必要です",
            (7, "Needs refresh") => "需要刷新",
            (1, "Sign in again") => "Inicia sesión de nuevo",
            (2, "Sign in again") => "Entre novamente",
            (3, "Sign in again") => "Reconnectez-vous",
            (4, "Sign in again") => "Accedi di nuovo",
            (5, "Sign in again") => "Erneut anmelden",
            (6, "Sign in again") => "再度サインイン",
            (7, "Sign in again") => "重新登录",
            (1, "Could not check sign-in") => "No se pudo comprobar el inicio de sesión",
            (2, "Could not check sign-in") => "Não foi possível verificar o acesso",
            (3, "Could not check sign-in") => "Impossible de vérifier la connexion",
            (4, "Could not check sign-in") => "Impossibile verificare l’accesso",
            (5, "Could not check sign-in") => "Anmeldung konnte nicht überprüft werden",
            (6, "Could not check sign-in") => "サインインを確認できませんでした",
            (7, "Could not check sign-in") => "无法检查登录状态",
            (1, "Minecraft account needs attention") => "La cuenta de Minecraft requiere atención",
            (2, "Minecraft account needs attention") => "A conta do Minecraft precisa de atenção",
            (3, "Minecraft account needs attention") => "Le compte Minecraft nécessite votre attention",
            (4, "Minecraft account needs attention") => "L’account Minecraft richiede attenzione",
            (5, "Minecraft account needs attention") => "Minecraft-Konto erfordert Aufmerksamkeit",
            (6, "Minecraft account needs attention") => "Minecraftアカウントの確認が必要です",
            (7, "Minecraft account needs attention") => "Minecraft 账户需要处理",
            (1, "Could not read the saved sign-in. Sign in again.") => "No se pudo leer el inicio de sesión guardado. Vuelve a iniciar sesión.",
            (2, "Could not read the saved sign-in. Sign in again.") => "Não foi possível ler o acesso salvo. Entre novamente.",
            (3, "Could not read the saved sign-in. Sign in again.") => "Impossible de lire la connexion enregistrée. Reconnectez-vous.",
            (4, "Could not read the saved sign-in. Sign in again.") => "Impossibile leggere l’accesso salvato. Accedi di nuovo.",
            (5, "Could not read the saved sign-in. Sign in again.") => "Gespeicherte Anmeldung konnte nicht gelesen werden. Bitte erneut anmelden.",
            (6, "Could not read the saved sign-in. Sign in again.") => "保存されたサインイン情報を読み取れません。再度サインインしてください。",
            (7, "Could not read the saved sign-in. Sign in again.") => "无法读取已保存的登录信息。请重新登录。",
            (1, "Sign in again in your browser.") => "Vuelve a iniciar sesión en el navegador.",
            (2, "Sign in again in your browser.") => "Entre novamente pelo navegador.",
            (3, "Sign in again in your browser.") => "Reconnectez-vous dans votre navigateur.",
            (4, "Sign in again in your browser.") => "Accedi di nuovo nel browser.",
            (5, "Sign in again in your browser.") => "Melde dich erneut im Browser an.",
            (6, "Sign in again in your browser.") => "ブラウザーで再度サインインしてください。",
            (7, "Sign in again in your browser.") => "请在浏览器中重新登录。",
            (1, "Check Minecraft: Java Edition ownership and your profile at minecraft.net.") => "Comprueba que tienes Minecraft: Java Edition y revisa tu perfil en minecraft.net.",
            (2, "Check Minecraft: Java Edition ownership and your profile at minecraft.net.") => "Verifique se você possui Minecraft: Java Edition e confira seu perfil em minecraft.net.",
            (3, "Check Minecraft: Java Edition ownership and your profile at minecraft.net.") => "Vérifiez que vous possédez Minecraft: Java Edition et consultez votre profil sur minecraft.net.",
            (4, "Check Minecraft: Java Edition ownership and your profile at minecraft.net.") => "Verifica di possedere Minecraft: Java Edition e controlla il tuo profilo su minecraft.net.",
            (5, "Check Minecraft: Java Edition ownership and your profile at minecraft.net.") => "Prüfe deinen Besitz von Minecraft: Java Edition und dein Profil auf minecraft.net.",
            (6, "Check Minecraft: Java Edition ownership and your profile at minecraft.net.") => "Minecraft: Java Editionの所有状況とプロフィールをminecraft.netで確認してください。",
            (7, "Check Minecraft: Java Edition ownership and your profile at minecraft.net.") => "请在 minecraft.net 检查 Minecraft: Java Edition 所有权和个人资料。",
            (1, "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.") => "El inicio de sesión de Microsoft estará disponible próximamente. Mientras tanto, puedes jugar sin conexión: funcionan el modo individual, la LAN y los servidores en modo offline.",
            (2, "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.") => "O login da Microsoft estará disponível em breve. Até lá, o jogo funciona offline: modo solo, LAN e servidores offline.",
            (3, "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.") => "La connexion Microsoft sera bientôt disponible. En attendant, le jeu fonctionne hors ligne : solo, LAN et serveurs en mode hors ligne.",
            (4, "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.") => "L’accesso Microsoft arriverà presto. Nel frattempo puoi giocare offline: funzionano giocatore singolo, LAN e server offline.",
            (5, "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.") => "Die Microsoft-Anmeldung kommt bald. Bis dahin kannst du offline spielen: Einzelspieler, LAN und Offline-Server funktionieren.",
            (6, "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.") => "Microsoftサインインは近日対応予定です。それまではオフラインでプレイできます。シングルプレイ、LAN、オフラインサーバーが利用できます。",
            (7, "Microsoft sign-in is coming soon. Until then the game plays offline: single player, LAN and servers in offline mode work.") => "Microsoft 登录功能即将推出。在此之前可以离线游玩：单人、局域网和离线模式服务器均可使用。",
            (1, "Sign in with a Microsoft account that owns Minecraft: Java Edition to play") => "Para jugar, inicia sesión con una cuenta Microsoft que tenga Minecraft: Java Edition",
            (2, "Sign in with a Microsoft account that owns Minecraft: Java Edition to play") => "Para jogar, entre com uma conta Microsoft que possua Minecraft: Java Edition",
            (3, "Sign in with a Microsoft account that owns Minecraft: Java Edition to play") => "Pour jouer, connectez-vous avec un compte Microsoft possédant Minecraft: Java Edition",
            (4, "Sign in with a Microsoft account that owns Minecraft: Java Edition to play") => "Per giocare, accedi con un account Microsoft che possiede Minecraft: Java Edition",
            (5, "Sign in with a Microsoft account that owns Minecraft: Java Edition to play") => "Melde dich zum Spielen mit einem Microsoft-Konto an, das Minecraft: Java Edition besitzt",
            (6, "Sign in with a Microsoft account that owns Minecraft: Java Edition to play") => "プレイするにはMinecraft: Java Editionを所有するMicrosoftアカウントでサインインしてください",
            (7, "Sign in with a Microsoft account that owns Minecraft: Java Edition to play") => "要开始游戏，请使用拥有 Minecraft: Java Edition 的 Microsoft 账户登录",
            (1, "This account doesn't own Minecraft: Java Edition.") => "Esta cuenta no tiene Minecraft: Java Edition.",
            (2, "This account doesn't own Minecraft: Java Edition.") => "Esta conta não possui Minecraft: Java Edition.",
            (3, "This account doesn't own Minecraft: Java Edition.") => "Ce compte ne possède pas Minecraft: Java Edition.",
            (4, "This account doesn't own Minecraft: Java Edition.") => "Questo account non possiede Minecraft: Java Edition.",
            (5, "This account doesn't own Minecraft: Java Edition.") => "Dieses Konto besitzt Minecraft: Java Edition nicht.",
            (6, "This account doesn't own Minecraft: Java Edition.") => "このアカウントはMinecraft: Java Editionを所有していません。",
            (7, "This account doesn't own Minecraft: Java Edition.") => "此账户未拥有 Minecraft: Java Edition。",
            (1, "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.") => "Esta cuenta todavía no tiene un perfil de Minecraft. Crea uno en minecraft.net y vuelve a iniciar sesión.",
            (2, "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.") => "Esta conta ainda não tem um perfil do Minecraft. Crie um em minecraft.net e entre novamente.",
            (3, "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.") => "Ce compte n’a pas encore de profil Minecraft. Créez-en un sur minecraft.net, puis reconnectez-vous.",
            (4, "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.") => "Questo account non ha ancora un profilo Minecraft. Creane uno su minecraft.net, poi accedi di nuovo.",
            (5, "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.") => "Dieses Konto hat noch kein Minecraft-Profil. Erstelle eines auf minecraft.net und melde dich erneut an.",
            (6, "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.") => "このアカウントにはMinecraftプロフィールがありません。minecraft.netで作成してから再度サインインしてください。",
            (7, "This account has no Minecraft profile yet. Create one at minecraft.net, then sign in again.") => "此账户尚无 Minecraft 资料。请在 minecraft.net 创建资料后重新登录。",
            (1, "The Microsoft account now has another Minecraft profile. Sign in again.") => "La cuenta Microsoft ahora tiene otro perfil de Minecraft. Vuelve a iniciar sesión.",
            (2, "The Microsoft account now has another Minecraft profile. Sign in again.") => "A conta Microsoft agora tem outro perfil do Minecraft. Entre novamente.",
            (3, "The Microsoft account now has another Minecraft profile. Sign in again.") => "Le compte Microsoft possède maintenant un autre profil Minecraft. Reconnectez-vous.",
            (4, "The Microsoft account now has another Minecraft profile. Sign in again.") => "L’account Microsoft ora ha un altro profilo Minecraft. Accedi di nuovo.",
            (5, "The Microsoft account now has another Minecraft profile. Sign in again.") => "Das Microsoft-Konto hat jetzt ein anderes Minecraft-Profil. Bitte erneut anmelden.",
            (6, "The Microsoft account now has another Minecraft profile. Sign in again.") => "Microsoftアカウントに別のMinecraftプロフィールが設定されています。再度サインインしてください。",
            (7, "The Microsoft account now has another Minecraft profile. Sign in again.") => "Microsoft 账户现在关联了另一个 Minecraft 资料。请重新登录。",
            (1, "Your Microsoft sign-in expired. Sign in again.") => "Tu inicio de sesión de Microsoft caducó. Vuelve a iniciar sesión.",
            (2, "Your Microsoft sign-in expired. Sign in again.") => "Seu acesso da Microsoft expirou. Entre novamente.",
            (3, "Your Microsoft sign-in expired. Sign in again.") => "Votre connexion Microsoft a expiré. Reconnectez-vous.",
            (4, "Your Microsoft sign-in expired. Sign in again.") => "L’accesso Microsoft è scaduto. Accedi di nuovo.",
            (5, "Your Microsoft sign-in expired. Sign in again.") => "Deine Microsoft-Anmeldung ist abgelaufen. Bitte erneut anmelden.",
            (6, "Your Microsoft sign-in expired. Sign in again.") => "Microsoftのサインインの有効期限が切れました。再度サインインしてください。",
            (7, "Your Microsoft sign-in expired. Sign in again.") => "Microsoft 登录已过期。请重新登录。",
            (1, "Sign-in was declined in the browser.") => "Se rechazó el inicio de sesión en el navegador.",
            (2, "Sign-in was declined in the browser.") => "O login foi recusado no navegador.",
            (3, "Sign-in was declined in the browser.") => "La connexion a été refusée dans le navigateur.",
            (4, "Sign-in was declined in the browser.") => "L’accesso è stato rifiutato nel browser.",
            (5, "Sign-in was declined in the browser.") => "Die Anmeldung wurde im Browser abgelehnt.",
            (6, "Sign-in was declined in the browser.") => "ブラウザーでサインインが拒否されました。",
            (7, "Sign-in was declined in the browser.") => "浏览器中的登录请求已被拒绝。",
            (1, "The sign-in code expired. Start again.") => "El código de inicio de sesión caducó. Vuelve a empezar.",
            (2, "The sign-in code expired. Start again.") => "O código de acesso expirou. Comece novamente.",
            (3, "The sign-in code expired. Start again.") => "Le code de connexion a expiré. Recommencez.",
            (4, "The sign-in code expired. Start again.") => "Il codice di accesso è scaduto. Riprova.",
            (5, "The sign-in code expired. Start again.") => "Der Anmeldecode ist abgelaufen. Starte erneut.",
            (6, "The sign-in code expired. Start again.") => "サインインコードの有効期限が切れました。最初からやり直してください。",
            (7, "The sign-in code expired. Start again.") => "登录代码已过期。请重新开始。",
            (1, "The sign-in code was not recognised. Start again.") => "No se reconoció el código de inicio de sesión. Vuelve a empezar.",
            (2, "The sign-in code was not recognised. Start again.") => "O código de acesso não foi reconhecido. Comece novamente.",
            (3, "The sign-in code was not recognised. Start again.") => "Le code de connexion n’a pas été reconnu. Recommencez.",
            (4, "The sign-in code was not recognised. Start again.") => "Il codice di accesso non è stato riconosciuto. Riprova.",
            (5, "The sign-in code was not recognised. Start again.") => "Der Anmeldecode wurde nicht erkannt. Starte erneut.",
            (6, "The sign-in code was not recognised. Start again.") => "サインインコードが認識されませんでした。最初からやり直してください。",
            (7, "The sign-in code was not recognised. Start again.") => "无法识别登录代码。请重新开始。",
            (1, "Microsoft refused this launcher's app registration (client ID).") => "Microsoft rechazó el registro de la aplicación de este launcher (ID de cliente).",
            (2, "Microsoft refused this launcher's app registration (client ID).") => "A Microsoft recusou o registro do aplicativo deste launcher (ID do cliente).",
            (3, "Microsoft refused this launcher's app registration (client ID).") => "Microsoft a refusé l’enregistrement de l’application de ce launcher (ID client).",
            (4, "Microsoft refused this launcher's app registration (client ID).") => "Microsoft ha rifiutato la registrazione dell’app di questo launcher (ID client).",
            (5, "Microsoft refused this launcher's app registration (client ID).") => "Microsoft hat die App-Registrierung dieses Launchers abgelehnt (Client-ID).",
            (6, "Microsoft refused this launcher's app registration (client ID).") => "Microsoftがこのランチャーのアプリ登録（クライアントID）を拒否しました。",
            (7, "Microsoft refused this launcher's app registration (client ID).") => "Microsoft 拒绝了此启动器的应用注册（客户端 ID）。",
            (1, "Microsoft sign-in failed.") => "Falló el inicio de sesión de Microsoft.",
            (2, "Microsoft sign-in failed.") => "Falha no login da Microsoft.",
            (3, "Microsoft sign-in failed.") => "Échec de la connexion Microsoft.",
            (4, "Microsoft sign-in failed.") => "Accesso Microsoft non riuscito.",
            (5, "Microsoft sign-in failed.") => "Microsoft-Anmeldung fehlgeschlagen.",
            (6, "Microsoft sign-in failed.") => "Microsoftのサインインに失敗しました。",
            (7, "Microsoft sign-in failed.") => "Microsoft 登录失败。",
            (1, "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.") => "Esta cuenta Microsoft todavía no tiene un perfil de Xbox. Inicia sesión en xbox.com para crearlo y vuelve a intentarlo.",
            (2, "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.") => "Esta conta Microsoft ainda não tem um perfil do Xbox. Entre em xbox.com para criá-lo e tente novamente.",
            (3, "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.") => "Ce compte Microsoft n’a pas encore de profil Xbox. Connectez-vous sur xbox.com pour en créer un, puis réessayez.",
            (4, "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.") => "Questo account Microsoft non ha ancora un profilo Xbox. Accedi a xbox.com per crearne uno, poi riprova.",
            (5, "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.") => "Dieses Microsoft-Konto hat noch kein Xbox-Profil. Melde dich auf xbox.com an, um eines zu erstellen, und versuche es erneut.",
            (6, "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.") => "このMicrosoftアカウントにはXboxプロフィールがありません。xbox.comに一度サインインして作成し、再試行してください。",
            (7, "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.") => "此 Microsoft 账户尚无 Xbox 资料。请先登录 xbox.com 创建资料，然后重试。",
            (1, "Xbox Live is not available in your country or region.") => "Xbox Live no está disponible en tu país o región.",
            (2, "Xbox Live is not available in your country or region.") => "O Xbox Live não está disponível no seu país ou região.",
            (3, "Xbox Live is not available in your country or region.") => "Xbox Live n’est pas disponible dans votre pays ou région.",
            (4, "Xbox Live is not available in your country or region.") => "Xbox Live non è disponibile nel tuo paese o nella tua area geografica.",
            (5, "Xbox Live is not available in your country or region.") => "Xbox Live ist in deinem Land oder deiner Region nicht verfügbar.",
            (6, "Xbox Live is not available in your country or region.") => "お住まいの国または地域ではXbox Liveを利用できません。",
            (7, "Xbox Live is not available in your country or region.") => "Xbox Live 在你所在的国家或地区不可用。",
            (1, "This account needs adult verification on xbox.com before it can play.") => "Esta cuenta necesita una verificación de adulto en xbox.com antes de poder jugar.",
            (2, "This account needs adult verification on xbox.com before it can play.") => "Esta conta precisa de verificação de adulto em xbox.com antes de jogar.",
            (3, "This account needs adult verification on xbox.com before it can play.") => "Ce compte nécessite une vérification par un adulte sur xbox.com avant de pouvoir jouer.",
            (4, "This account needs adult verification on xbox.com before it can play.") => "Questo account richiede la verifica di un adulto su xbox.com prima di poter giocare.",
            (5, "This account needs adult verification on xbox.com before it can play.") => "Dieses Konto benötigt vor dem Spielen eine Altersbestätigung auf xbox.com.",
            (6, "This account needs adult verification on xbox.com before it can play.") => "このアカウントでプレイするには、xbox.comで成人による確認が必要です。",
            (7, "This account needs adult verification on xbox.com before it can play.") => "此账户需要先在 xbox.com 完成成人验证才能进行游戏。",
            (1, "This is a child account: an adult has to add it to a Microsoft family first.") => "Esta es una cuenta infantil: un adulto debe agregarla primero a una familia de Microsoft.",
            (2, "This is a child account: an adult has to add it to a Microsoft family first.") => "Esta é uma conta infantil: um adulto precisa adicioná-la primeiro a uma família Microsoft.",
            (3, "This is a child account: an adult has to add it to a Microsoft family first.") => "Il s’agit d’un compte enfant : un adulte doit d’abord l’ajouter à une famille Microsoft.",
            (4, "This is a child account: an adult has to add it to a Microsoft family first.") => "Questo è un account bambino: un adulto deve prima aggiungerlo a una famiglia Microsoft.",
            (5, "This is a child account: an adult has to add it to a Microsoft family first.") => "Dies ist ein Kinderkonto: Ein Erwachsener muss es zuerst einer Microsoft-Familie hinzufügen.",
            (6, "This is a child account: an adult has to add it to a Microsoft family first.") => "これは子ども用アカウントです。大人が先にMicrosoftファミリーへ追加する必要があります。",
            (7, "This is a child account: an adult has to add it to a Microsoft family first.") => "这是儿童账户：必须先由成年人将其添加到 Microsoft 家庭组。",
            (1, "Resource Pack") => "Paquetes de recursos",
            (1, "Theme Customization") => "Personalización del tema",
            (1, "Controls & HUD Layout") => "Controles y diseño del HUD",
            (1, "Diagnostics & Logs") => "Diagnóstico y registros",
            (1, "Getting your game ready") => "Preparando el juego",
            (1, "Ready to play") => "Listo para jugar",
            (1, "Your Java worlds") => "Tus mundos de Java",
            (1, "Your Java worlds, on Android") => "Tus mundos de Java en Android",
            (1, "Downloading add-on...") => "Descargando complemento...",
            (1, "Resolve") => "Resolver",
            (1, "Download") => "Descargar",
            (1, "Verify") => "Verificar",
            (1, "Install") => "Instalar",
            (1, "Settings") => "Ajustes",
            (1, "Video Settings") => "Ajustes de vídeo",
            (1, "Launcher Settings") => "Ajustes del launcher",
            (1, "Experimental Stuff") => "Funciones experimentales",
            (1, "Diagnostics") => "Diagnóstico",
            (1, "Account") => "Cuenta",
            (1, "Rendering, resolution and performance") => "Renderizado, resolución y rendimiento",
            (1, "Theme customization, profiles, DPI scale & preferences") => "Tema, perfiles, escala DPI y preferencias",
            (1, "HUD touch layout, buttons, sensitivity and profiles") => "Diseño táctil del HUD, botones, sensibilidad y perfiles",
            (1, "Logs, device info and troubleshooting") => "Registros, información del dispositivo y solución de problemas",
            (1, "Microsoft and Xbox sign-in") => "Inicio de sesión de Microsoft y Xbox",
            (1, "← Back") => "← Volver",
            (1, "Enabled") => "Activado",
            (1, "Off") => "Desactivado",
            (1, "Open Files") => "Abrir archivos",
            (1, "Open game & world folders") => "Abrir carpetas del juego y mundos",
            (1, "Manage saves, resource packs and mods in Android Files") => "Administra mundos, paquetes y mods desde Archivos",
            (1, "Reset Default") => "Restablecer valores",
            (1, "Light") => "Claro",
            (1, "Dark") => "Oscuro",
            (1, "Search") => "Buscar",
            (1, "Play") => "Jugar",
            (1, "Home") => "Inicio",
            (1, "Installed") => "Instalados",
            (1, "Discover") => "Descubrir",
            (1, "Downloads") => "Descargas",
            (1, "Servers") => "Servidores",
            (1, "Language") => "Idioma",
            (1, "Change the launcher and in-game language") => "Cambia el idioma del launcher y del juego",
            (1, "English") => "Español",
            (2, "Resource Pack") => "Pacote de recursos",
            (2, "Shaders") => "Shaders",
            (2, "Theme Customization") => "Personalização do tema",
            (2, "Controls & HUD Layout") => "Controles e layout do HUD",
            (2, "Diagnostics & Logs") => "Diagnóstico e registros",
            (2, "Ready to play") => "Pronto para jogar",
            (2, "Download") => "Baixar",
            (2, "Verify") => "Verificar",
            (2, "Install") => "Instalar",
            (2, "Settings") => "Configurações",
            (2, "Video Settings") => "Configurações de vídeo",
            (2, "Launcher Settings") => "Configurações do launcher",
            (2, "Controls") => "Controles",
            (2, "Experimental Stuff") => "Recursos experimentais",
            (2, "Diagnostics") => "Diagnóstico",
            (2, "Account") => "Conta",
            (2, "← Back") => "← Voltar",
            (2, "Enabled") => "Ativado",
            (2, "Off") => "Desativado",
            (2, "Search") => "Pesquisar",
            (2, "Play") => "Jogar",
            (2, "Home") => "Início",
            (2, "Installed") => "Instalados",
            (2, "Discover") => "Descobrir",
            (2, "Downloads") => "Downloads",
            (2, "Skins") => "Visuais",
            (2, "Servers") => "Servidores",
            (2, "Worlds") => "Mundos",
            (2, "Language") => "Idioma",
            (2, "English") => "Português",
            (3, "Resource Pack") => "Pack de ressources",
            (3, "Shaders") => "Shaders",
            (3, "Theme Customization") => "Personnalisation du thème",
            (3, "Controls & HUD Layout") => "Commandes et disposition du HUD",
            (3, "Diagnostics & Logs") => "Diagnostics et journaux",
            (3, "Ready to play") => "Prêt à jouer",
            (3, "Download") => "Télécharger",
            (3, "Verify") => "Vérifier",
            (3, "Install") => "Installer",
            (3, "Settings") => "Paramètres",
            (3, "Video Settings") => "Paramètres vidéo",
            (3, "Launcher Settings") => "Paramètres du launcher",
            (3, "Controls") => "Commandes",
            (3, "Experimental Stuff") => "Fonctionnalités expérimentales",
            (3, "Diagnostics") => "Diagnostics",
            (3, "Account") => "Compte",
            (3, "← Back") => "← Retour",
            (3, "Enabled") => "Activé",
            (3, "Off") => "Désactivé",
            (3, "Search") => "Rechercher",
            (3, "Play") => "Jouer",
            (3, "Home") => "Accueil",
            (3, "Installed") => "Installés",
            (3, "Discover") => "Découvrir",
            (3, "Downloads") => "Téléchargements",
            (3, "Skins") => "Skins",
            (3, "Servers") => "Serveurs",
            (3, "Worlds") => "Mondes",
            (3, "Language") => "Langue",
            (3, "English") => "Français",
            (4, "Resource Pack") => "Pacchetto risorse",
            (4, "Shaders") => "Shader",
            (4, "Theme Customization") => "Personalizzazione tema",
            (4, "Controls & HUD Layout") => "Controlli e layout HUD",
            (4, "Diagnostics & Logs") => "Diagnostica e registri",
            (4, "Ready to play") => "Pronto per giocare",
            (4, "Download") => "Scarica",
            (4, "Verify") => "Verifica",
            (4, "Install") => "Installa",
            (4, "Settings") => "Impostazioni",
            (4, "Video Settings") => "Impostazioni video",
            (4, "Launcher Settings") => "Impostazioni launcher",
            (4, "Controls") => "Controlli",
            (4, "Experimental Stuff") => "Funzioni sperimentali",
            (4, "Diagnostics") => "Diagnostica",
            (4, "Account") => "Account",
            (4, "← Back") => "← Indietro",
            (4, "Enabled") => "Attivato",
            (4, "Off") => "Disattivato",
            (4, "Search") => "Cerca",
            (4, "Play") => "Gioca",
            (4, "Home") => "Home",
            (4, "Installed") => "Installati",
            (4, "Discover") => "Esplora",
            (4, "Downloads") => "Download",
            (4, "Skins") => "Skin",
            (4, "Servers") => "Server",
            (4, "Worlds") => "Mondi",
            (4, "Language") => "Lingua",
            (4, "English") => "Italiano",
            (5, "Resource Pack") => "Ressourcenpaket",
            (5, "Shaders") => "Shader",
            (5, "Theme Customization") => "Design anpassen",
            (5, "Controls & HUD Layout") => "Steuerung und HUD-Layout",
            (5, "Diagnostics & Logs") => "Diagnose und Protokolle",
            (5, "Ready to play") => "Spielbereit",
            (5, "Download") => "Herunterladen",
            (5, "Verify") => "Überprüfen",
            (5, "Install") => "Installieren",
            (5, "Settings") => "Einstellungen",
            (5, "Video Settings") => "Videoeinstellungen",
            (5, "Launcher Settings") => "Launcher-Einstellungen",
            (5, "Controls") => "Steuerung",
            (5, "Experimental Stuff") => "Experimentelle Funktionen",
            (5, "Diagnostics") => "Diagnose",
            (5, "Account") => "Konto",
            (5, "← Back") => "← Zurück",
            (5, "Enabled") => "Aktiviert",
            (5, "Off") => "Aus",
            (5, "Search") => "Suchen",
            (5, "Play") => "Spielen",
            (5, "Home") => "Startseite",
            (5, "Installed") => "Installiert",
            (5, "Discover") => "Entdecken",
            (5, "Downloads") => "Downloads",
            (5, "Skins") => "Skins",
            (5, "Servers") => "Server",
            (5, "Worlds") => "Welten",
            (5, "Language") => "Sprache",
            (5, "English") => "Deutsch",
            (6, "Resource Pack") => "リソースパック",
            (6, "Shaders") => "シェーダー",
            (6, "Theme Customization") => "テーマのカスタマイズ",
            (6, "Controls & HUD Layout") => "操作とHUDレイアウト",
            (6, "Diagnostics & Logs") => "診断とログ",
            (6, "Ready to play") => "プレイ準備完了",
            (6, "Download") => "ダウンロード",
            (6, "Verify") => "確認",
            (6, "Install") => "インストール",
            (6, "Settings") => "設定",
            (6, "Video Settings") => "ビデオ設定",
            (6, "Launcher Settings") => "ランチャー設定",
            (6, "Controls") => "操作",
            (6, "Experimental Stuff") => "実験的な機能",
            (6, "Diagnostics") => "診断",
            (6, "Account") => "アカウント",
            (6, "← Back") => "← 戻る",
            (6, "Enabled") => "有効",
            (6, "Off") => "オフ",
            (6, "Search") => "検索",
            (6, "Play") => "プレイ",
            (6, "Home") => "ホーム",
            (6, "Installed") => "インストール済み",
            (6, "Discover") => "見つける",
            (6, "Downloads") => "ダウンロード",
            (6, "Skins") => "スキン",
            (6, "Servers") => "サーバー",
            (6, "Worlds") => "ワールド",
            (6, "Language") => "言語",
            (6, "English") => "日本語",
            (7, "Resource Pack") => "资源包",
            (7, "Shaders") => "光影",
            (7, "Theme Customization") => "主题自定义",
            (7, "Controls & HUD Layout") => "控制与HUD布局",
            (7, "Diagnostics & Logs") => "诊断与日志",
            (7, "Ready to play") => "可以开始游戏",
            (7, "Download") => "下载",
            (7, "Verify") => "验证",
            (7, "Install") => "安装",
            (7, "Settings") => "设置",
            (7, "Video Settings") => "视频设置",
            (7, "Launcher Settings") => "启动器设置",
            (7, "Controls") => "控制",
            (7, "Experimental Stuff") => "实验功能",
            (7, "Diagnostics") => "诊断",
            (7, "Account") => "账户",
            (7, "← Back") => "← 返回",
            (7, "Enabled") => "已启用",
            (7, "Off") => "关闭",
            (7, "Search") => "搜索",
            (7, "Play") => "开始游戏",
            (7, "Home") => "主页",
            (7, "Installed") => "已安装",
            (7, "Discover") => "发现",
            (7, "Downloads") => "下载",
            (7, "Skins") => "皮肤",
            (7, "Servers") => "服务器",
            (7, "Worlds") => "世界",
            (7, "Language") => "语言",
            (7, "English") => "简体中文",
            (1, "Shader Packs") => "Paquetes de shaders",
            (1, "Available Versions") => "Versiones disponibles",
            (1, "Search catalog...") => "Buscar en el catálogo...",
            (1, "Search mods or paste .hmod HTTPS link...") => "Buscar mods o pegar enlace HTTPS .hmod...",
            (1, "Import .hmod") => "Importar .hmod",
            (1, "Import file") => "Importar archivo",
            (1, "Loading content catalog...") => "Cargando catálogo de contenido...",
            (1, "Syncing Modrinth details...") => "Sincronizando datos de Modrinth...",
            (1, "Downloading Java Edition 26.3 client.jar") => "Descargando client.jar de Java Edition 26.3",
            (1, "Retry installation") => "Reintentar instalación",
            (1, "Download Minecraft 26.3") => "Descargar Minecraft 26.3",
            (1, "Installed (Tap to Disable)") => "Instalado (toca para desactivar)",
            (1, "Open folder") => "Abrir carpeta",
            (1, "World Files") => "Archivos de mundos",
            (1, "Select a file to export.") => "Selecciona un archivo para exportar.",
            (2, "Shader Packs") => "Pacotes de shaders",
            (2, "Resource Packs") => "Pacotes de recursos",
            (2, "Available Versions") => "Versões disponíveis",
            (2, "Search catalog...") => "Pesquisar catálogo...",
            (2, "Search installed mods, packs & shaders...") => "Pesquisar mods, pacotes e shaders instalados...",
            (2, "Import .hmod") => "Importar .hmod",
            (2, "Import Mod") => "Importar mod",
            (2, "Import Pack") => "Importar pacote",
            (2, "Import file") => "Importar arquivo",
            (2, "No local add-ons installed yet") => "Nenhum complemento local instalado ainda",
            (2, "No installed add-ons match your filter") => "Nenhum complemento instalado corresponde ao filtro",
            (2, "Loading content catalog...") => "Carregando catálogo de conteúdo...",
            (2, "Syncing Modrinth details...") => "Sincronizando dados do Modrinth...",
            (2, "Retry installation") => "Tentar instalar novamente",
            (2, "Download Minecraft 26.3") => "Baixar Minecraft 26.3",
            (2, "Resolve") => "Resolver",
            (2, "Import") => "Importar",
            (2, "Export") => "Exportar",
            (2, "Open folder") => "Abrir pasta",
            (2, "Open Files") => "Abrir arquivos",
            (2, "World Files") => "Arquivos de mundos",
            (2, "File Manager") => "Gerenciador de arquivos",
            (2, "Confirm Delete") => "Confirmar exclusão",
            (2, "Delete selected item?") => "Excluir o item selecionado?",
            (3, "Shader Packs") => "Packs de shaders",
            (3, "Resource Packs") => "Packs de ressources",
            (3, "Available Versions") => "Versions disponibles",
            (3, "Search catalog...") => "Rechercher dans le catalogue...",
            (3, "Search installed mods, packs & shaders...") => "Rechercher les mods, packs et shaders installés...",
            (3, "Import .hmod") => "Importer .hmod",
            (3, "Import Mod") => "Importer un mod",
            (3, "Import Pack") => "Importer un pack",
            (3, "Import file") => "Importer un fichier",
            (3, "No local add-ons installed yet") => "Aucun module local installé pour le moment",
            (3, "No installed add-ons match your filter") => "Aucun module installé ne correspond au filtre",
            (3, "Loading content catalog...") => "Chargement du catalogue de contenu...",
            (3, "Syncing Modrinth details...") => "Synchronisation des informations Modrinth...",
            (3, "Retry installation") => "Réessayer l’installation",
            (3, "Download Minecraft 26.3") => "Télécharger Minecraft 26.3",
            (3, "Resolve") => "Résoudre",
            (3, "Import") => "Importer",
            (3, "Export") => "Exporter",
            (3, "Open folder") => "Ouvrir le dossier",
            (3, "Open Files") => "Ouvrir les fichiers",
            (3, "World Files") => "Fichiers des mondes",
            (3, "File Manager") => "Gestionnaire de fichiers",
            (3, "Confirm Delete") => "Confirmer la suppression",
            (3, "Delete selected item?") => "Supprimer l’élément sélectionné ?",
            (4, "Shader Packs") => "Pacchetti shader",
            (4, "Resource Packs") => "Pacchetti risorse",
            (4, "Available Versions") => "Versioni disponibili",
            (4, "Search catalog...") => "Cerca nel catalogo...",
            (4, "Search installed mods, packs & shaders...") => "Cerca mod, pacchetti e shader installati...",
            (4, "Import .hmod") => "Importa .hmod",
            (4, "Import Mod") => "Importa mod",
            (4, "Import Pack") => "Importa pacchetto",
            (4, "Import file") => "Importa file",
            (4, "No local add-ons installed yet") => "Nessun componente aggiuntivo locale installato",
            (4, "No installed add-ons match your filter") => "Nessun componente installato corrisponde al filtro",
            (4, "Loading content catalog...") => "Caricamento catalogo contenuti...",
            (4, "Syncing Modrinth details...") => "Sincronizzazione dettagli Modrinth...",
            (4, "Retry installation") => "Riprova installazione",
            (4, "Download Minecraft 26.3") => "Scarica Minecraft 26.3",
            (4, "Resolve") => "Risolvi",
            (4, "Import") => "Importa",
            (4, "Export") => "Esporta",
            (4, "Open folder") => "Apri cartella",
            (4, "Open Files") => "Apri file",
            (4, "World Files") => "File dei mondi",
            (4, "File Manager") => "Gestione file",
            (4, "Confirm Delete") => "Conferma eliminazione",
            (4, "Delete selected item?") => "Eliminare l'elemento selezionato?",
            (5, "Shader Packs") => "Shader-Pakete",
            (5, "Resource Packs") => "Ressourcenpakete",
            (5, "Available Versions") => "Verfügbare Versionen",
            (5, "Search catalog...") => "Katalog durchsuchen...",
            (5, "Search installed mods, packs & shaders...") => "Installierte Mods, Pakete und Shader suchen...",
            (5, "Import .hmod") => ".hmod importieren",
            (5, "Import Mod") => "Mod importieren",
            (5, "Import Pack") => "Paket importieren",
            (5, "Import file") => "Datei importieren",
            (5, "No local add-ons installed yet") => "Noch keine lokalen Erweiterungen installiert",
            (5, "No installed add-ons match your filter") => "Keine installierte Erweiterung entspricht dem Filter",
            (5, "Loading content catalog...") => "Inhaltskatalog wird geladen...",
            (5, "Syncing Modrinth details...") => "Modrinth-Details werden synchronisiert...",
            (5, "Retry installation") => "Installation erneut versuchen",
            (5, "Download Minecraft 26.3") => "Minecraft 26.3 herunterladen",
            (5, "Resolve") => "Beheben",
            (5, "Import") => "Importieren",
            (5, "Export") => "Exportieren",
            (5, "Open folder") => "Ordner öffnen",
            (5, "Open Files") => "Dateien öffnen",
            (5, "World Files") => "Welten-Dateien",
            (5, "File Manager") => "Dateimanager",
            (5, "Confirm Delete") => "Löschen bestätigen",
            (5, "Delete selected item?") => "Ausgewähltes Element löschen?",
            (6, "Shader Packs") => "シェーダーパック",
            (6, "Resource Packs") => "リソースパック",
            (6, "Available Versions") => "利用可能なバージョン",
            (6, "Search catalog...") => "カタログを検索...",
            (6, "Search installed mods, packs & shaders...") => "インストール済みの MOD・パック・シェーダーを検索...",
            (6, "Import .hmod") => ".hmod をインポート",
            (6, "Import Mod") => "MOD をインポート",
            (6, "Import Pack") => "パックをインポート",
            (6, "Import file") => "ファイルをインポート",
            (6, "No local add-ons installed yet") => "ローカルの追加コンテンツはまだありません",
            (6, "No installed add-ons match your filter") => "条件に一致するインストール済みコンテンツはありません",
            (6, "Loading content catalog...") => "コンテンツカタログを読み込み中...",
            (6, "Syncing Modrinth details...") => "Modrinth の情報を同期中...",
            (6, "Retry installation") => "インストールを再試行",
            (6, "Download Minecraft 26.3") => "Minecraft 26.3 をダウンロード",
            (6, "Resolve") => "解決",
            (6, "Import") => "インポート",
            (6, "Export") => "エクスポート",
            (6, "Open folder") => "フォルダーを開く",
            (6, "Open Files") => "ファイルを開く",
            (6, "World Files") => "ワールドファイル",
            (6, "File Manager") => "ファイルマネージャー",
            (6, "Confirm Delete") => "削除の確認",
            (6, "Delete selected item?") => "選択した項目を削除しますか？",
            (7, "Shader Packs") => "光影包",
            (7, "Resource Packs") => "资源包",
            (7, "Available Versions") => "可用版本",
            (7, "Search catalog...") => "搜索目录...",
            (7, "Search installed mods, packs & shaders...") => "搜索已安装的模组、资源包和光影...",
            (7, "Import .hmod") => "导入 .hmod",
            (7, "Import Mod") => "导入模组",
            (7, "Import Pack") => "导入资源包",
            (7, "Import file") => "导入文件",
            (7, "No local add-ons installed yet") => "尚未安装本地附加内容",
            (7, "No installed add-ons match your filter") => "没有符合筛选条件的已安装内容",
            (7, "Loading content catalog...") => "正在加载内容目录...",
            (7, "Syncing Modrinth details...") => "正在同步 Modrinth 信息...",
            (7, "Retry installation") => "重试安装",
            (7, "Download Minecraft 26.3") => "下载 Minecraft 26.3",
            (7, "Resolve") => "解决",
            (7, "Import") => "导入",
            (7, "Export") => "导出",
            (7, "Open folder") => "打开文件夹",
            (7, "Open Files") => "打开文件",
            (7, "World Files") => "世界文件",
            (7, "File Manager") => "文件管理器",
            (7, "Confirm Delete") => "确认删除",
            (7, "Delete selected item?") => "删除所选项目？",
            (0, "PavoHorizon para Android") => "PavoHorizon for Android",
            (0, "Exportar mundos (SAF)") => "Export worlds (SAF)",
            (0, "Play Minecraft 26.3") => "Play Minecraft 26.3",
            (0, "Retry installation") => "Retry installation",
            (0, "Download Minecraft 26.3") => "Download Minecraft 26.3",
            (0, "Launching...") => "Launching...",
            (1, "PavoHorizon para Android") => "PavoHorizon para Android",
            (1, "Exportar mundos (SAF)") => "Exportar mundos (SAF)",
            (1, "Play Minecraft 26.3") => "Jugar Minecraft 26.3",
            (1, "Launching...") => "Iniciando...",
            (2, "PavoHorizon para Android") => "PavoHorizon para Android",
            (2, "Exportar mundos (SAF)") => "Exportar mundos (SAF)",
            (2, "Play Minecraft 26.3") => "Jogar Minecraft 26.3",
            (2, "Launching...") => "Iniciando...",
            (3, "PavoHorizon para Android") => "PavoHorizon pour Android",
            (3, "Exportar mundos (SAF)") => "Exporter les mondes (SAF)",
            (3, "Play Minecraft 26.3") => "Jouer à Minecraft 26.3",
            (3, "Launching...") => "Démarrage...",
            (4, "PavoHorizon para Android") => "PavoHorizon per Android",
            (4, "Exportar mundos (SAF)") => "Esporta mondi (SAF)",
            (4, "Play Minecraft 26.3") => "Gioca a Minecraft 26.3",
            (4, "Launching...") => "Avvio...",
            (5, "PavoHorizon para Android") => "PavoHorizon für Android",
            (5, "Exportar mundos (SAF)") => "Welten exportieren (SAF)",
            (5, "Play Minecraft 26.3") => "Minecraft 26.3 spielen",
            (5, "Launching...") => "Wird gestartet...",
            (6, "PavoHorizon para Android") => "Android 版 PavoHorizon",
            (6, "Exportar mundos (SAF)") => "ワールドをエクスポート (SAF)",
            (6, "Play Minecraft 26.3") => "Minecraft 26.3 をプレイ",
            (6, "Launching...") => "起動中...",
            (7, "PavoHorizon para Android") => "Android 版 PavoHorizon",
            (7, "Exportar mundos (SAF)") => "导出世界 (SAF)",
            (7, "Play Minecraft 26.3") => "开始游戏 Minecraft 26.3",
            (7, "Launching...") => "正在启动...",
            (1, "Client JAR") => "Archivo JAR del cliente",
            (1, "Exit PavoHorizon?") => "¿Salir de PavoHorizon?",
            (1, "Syncing account session & skins...") => "Sincronizando la sesión de la cuenta y los aspectos...",
            (1, "About Project") => "Acerca del proyecto",
            (1, "Diagnostics & Runtime Health Summary") => "Resumen de diagnóstico y estado del sistema",
            (1, "Live renderer pipeline, profile state, error log & telemetry status") => "Estado del renderizador, perfil, registro de errores y telemetría en tiempo real",
            (1, "GRAPHICS & DISPLAY PIPELINE") => "GRÁFICOS Y PANTALLA",
            (1, "ACTIVE PROFILE & INPUT HOST") => "PERFIL ACTIVO Y DISPOSITIVO DE ENTRADA",
            (1, "ANIMATION & MOTION STATE") => "ESTADO DE ANIMACIONES Y MOVIMIENTO",
            (1, "PERFORMANCE & UPLOAD BOOST") => "RENDIMIENTO Y ACELERACIÓN DE CARGA",
            (1, "None — last session exited cleanly with zero unhandled errors.") => "Ninguno: la última sesión finalizó correctamente, sin errores no controlados.",
            (1, "DIAGNOSTICS SUMMARY & LAST HANDLED ERROR") => "RESUMEN DE DIAGNÓSTICO Y ÚLTIMO ERROR CONTROLADO",
            (1, "Open Reports") => "Abrir informes",
            (1, "Export ZIP") => "Exportar ZIP",
            (1, "Unstable features. We put the weird shit here.") => "Funciones inestables y experimentales.",
            (1, "Unlimited ›") => "Ilimitado ›",
            (1, "Off ›") => "Desactivado ›",
            (1, "Fast ›") => "Rápido ›",
            (1, "Fancy ›") => "Detallado ›",
            (1, "DISPLAY, RESOLUTION & RENDERER PIPELINE") => "PANTALLA, RESOLUCIÓN Y MOTOR DE RENDERIZADO",
            (1, "Hardware GPU backend, 3D resolution scale, refresh rate & display geometry") => "Backend de GPU, escala de resolución 3D, frecuencia de actualización y formato de pantalla",
            (1, "Rendering backend (Vulkan / GLES)") => "Backend de renderizado (Vulkan / GLES)",
            (1, "Hardware GPU driver pipeline used when launching Minecraft") => "Controlador de GPU utilizado al iniciar Minecraft",
            (1, "Client resolution scale") => "Escala de resolución del cliente",
            (1, "3D framebuffer resolution percentage (also adjustable live in-game via Floating Menu)") => "Porcentaje de resolución del búfer 3D (también ajustable durante el juego desde el menú flotante)",
            (1, "SCALE %") => "ESCALA %",
            (1, "Display refresh rate") => "Frecuencia de actualización de la pantalla",
            (1, "Preferred Android screen refresh rate (60Hz / 90Hz / 120Hz)") => "Frecuencia de actualización preferida de Android (60 Hz / 90 Hz / 120 Hz)",
            (1, "Display aspect ratio") => "Relación de aspecto de la pantalla",
            (1, "Native fullscreen, 16:9 widescreen, 4:3 classic or square") => "Pantalla completa nativa, panorámica 16:9, clásica 4:3 o cuadrada",
            (1, "Screen orientation") => "Orientación de la pantalla",
            (1, "Sensor landscape, locked landscape or portrait layout") => "Horizontal según el sensor, horizontal fijo o vertical",
            (1, "Immersive fullscreen") => "Pantalla completa inmersiva",
            (1, "Hide Android system navigation bars during launcher and gameplay") => "Oculta las barras de navegación de Android en el launcher y durante el juego",
            (1, "Avoid camera cutout / notch") => "Evitar el recorte de cámara / notch",
            (1, "Inset HUD away from punch-hole cameras and curved display edges") => "Aleja el HUD de las cámaras perforadas y de los bordes curvos de la pantalla",
            (1, "IN-GAME GRAPHICS, DISTANCES & MOTION") => "GRÁFICOS, DISTANCIAS Y MOVIMIENTO DEL JUEGO",
            (1, "Chunk visibility, simulation radius, FOV, framerate & animation controls") => "Visibilidad de chunks, radio de simulación, FOV, FPS y controles de animación",
            (1, "Minecraft Video") => "Vídeo de Minecraft",
            (1, "Render Distance") => "Distancia de renderizado",
            (1, "Visible chunk radius (6–8 chunks recommended on Mali-G52 with shaders)") => "Radio de chunks visibles (se recomiendan 6–8 en Mali-G52 con shaders)",
            (1, "Simulation Distance") => "Distancia de simulación",
            (1, "Active entity and block-tick radius around the player") => "Radio de entidades activas y actualización de bloques alrededor del jugador",
            (1, "Field of View (FOV)") => "Campo de visión (FOV)",
            (1, "Horizontal camera view angle in degrees") => "Ángulo de visión horizontal de la cámara en grados",
            (1, "Graphics Quality Preset") => "Preajuste de calidad gráfica",
            (1, "Cycle between Fast, Fancy and Fabulous rendering modes") => "Alterna entre los modos de renderizado Rápido, Detallado y Fabuloso",
            (1, "Max Framerate Ceiling") => "Límite máximo de FPS",
            (1, "Cap gameplay FPS to save power or unlock for high-refresh displays") => "Limita los FPS para ahorrar energía o desbloquéalos para pantallas de alta frecuencia",
            (1, "Vertical Sync & Cloud Rendering") => "Sincronización vertical y renderizado de nubes",
            (1, "Tap switch to toggle VSync, or cycle Clouds in in-game video options") => "Pulsa para activar VSync o cambia las nubes en las opciones de vídeo del juego",
            (1, "Menu Background Blur") => "Desenfoque del fondo de los menús",
            (1, "Cached zero-lag backdrop blur when opening inventory or pause menus") => "Desenfoque en caché y sin retrasos al abrir el inventario o el menú de pausa",
            (1, "Disable In-Game Animations") => "Desactivar las animaciones del juego",
            (1, "Turn off animated block textures, chunk fade, hand bobbing & UI transitions completely") => "Desactiva las texturas animadas, las transiciones de chunks, el balanceo de la mano y las transiciones de la interfaz",
            (1, "Auto (Big.LITTLE Safe) v") => "Automático (compatible con big.LITTLE) v",
            (1, "Default (80 MiB) v") => "Predeterminado (80 MiB) v",
            (1, "Singleplayer / Tap to set") => "Un jugador / Toca para configurar",
            (1, "APPEARANCE, DPI SCALING & MOTION") => "APARIENCIA, ESCALA DPI Y MOVIMIENTO",
            (1, "Material 3 Expressive theme studio, adaptive phone DPI scaling & animation toggles") => "Editor de temas Material 3 Expressive, escala DPI adaptable y controles de animación",
            (1, "Preset themes, custom solid/accent colors, multi-stop gradients & light/dark mode") => "Temas predefinidos, colores de fondo y acento, degradados y modo claro/oscuro",
            (1, "Launcher UI scale (Phone DPI)") => "Escala de interfaz del launcher (DPI del teléfono)",
            (1, "Adapts launcher cards, text and buttons to your screen DPI") => "Adapta las tarjetas, textos y botones del launcher a los DPI de la pantalla",
            (1, "Disable Launcher Animations") => "Desactivar animaciones del launcher",
            (1, "Turn off page transitions, nav rail slides, shimmer & modal animations in launcher") => "Desactiva las transiciones de página, animaciones de navegación, brillos y ventanas del launcher",
            (1, "Turn off animated block textures, chunk fade, view bobbing & HUD animations in-game") => "Desactiva las texturas animadas, transiciones de chunks, balanceo de cámara y animaciones del HUD",
            (1, "PROFILES, WORKER THREADS & STORAGE") => "PERFILES, HILOS DE TRABAJO Y ALMACENAMIENTO",
            (1, "Isolated game profiles, CPU worker threads, RAM cache & direct server launch") => "Perfiles de juego independientes, hilos de CPU, caché RAM e inicio directo en servidores",
            (1, "Active game profile") => "Perfil de juego activo",
            (1, "Each profile isolates its own worlds, mods and options") => "Cada perfil mantiene separados sus mundos, mods y opciones",
            (1, "Input host mode") => "Modo de entrada",
            (1, "Switch between touchscreen HUD and physical mouse/keyboard") => "Alterna entre el HUD táctil y el ratón/teclado físicos",
            (1, "Chunk worker thread ceiling") => "Límite de hilos para chunks",
            (1, "Background worldgen and chunk meshing worker limit") => "Límite de hilos en segundo plano para generar mundos y preparar chunks",
            (1, "Reusable RAM cache budget") => "Límite de caché RAM reutilizable",
            (1, "Pooled audio & mesh buffer cache ceiling") => "Límite de caché compartida para audio y búferes de mallas",
            (1, "Quick-join server address") => "Dirección del servidor para conexión rápida",
            (1, "Optional server IP:port to connect immediately on Play") => "IP:puerto opcional para conectarse al pulsar Jugar",
            (1, "SERVER IP") => "IP DEL SERVIDOR",
            (1, "Solid BG") => "Fondo sólido",
            (1, "Gradient BG") => "Fondo degradado",
            (1, "PRESET THEMES") => "TEMAS PREDEFINIDOS",
            (1, "CUSTOM ACCENT COLOR") => "COLOR DE ACENTO PERSONALIZADO",
            (1, "ACCENT HEX") => "HEX DEL COLOR DE ACENTO",
            (1, "CUSTOM SOLID BACKGROUND & SURFACE COLORS") => "COLORES PERSONALIZADOS DE FONDO Y SUPERFICIE",
            (1, "BG HEX") => "HEX DEL FONDO",
            (1, "CARD HEX") => "HEX DE LAS TARJETAS",
            (1, "CUSTOM GRADIENT DIRECTION & COLOR STOPS") => "DIRECCIÓN DEL DEGRADADO Y COLORES PERSONALIZADOS",
            (1, "Stop 1") => "Punto 1",
            (1, "Mid Stop") => "Punto intermedio",
            (1, "Mid (Off)") => "Intermedio (desactivado)",
            (1, "End Stop") => "Punto final",
            (1, "3-Stop Gradient: Enabled") => "Degradado de 3 puntos: activado",
            (1, "2-Stop Gradient (Tap for 3)") => "Degradado de 2 puntos (toca para usar 3)",
            (1, " (Protected Default)") => " (predeterminado protegido)",
            (1, "Customize MCPE controls with exact Minecraft sprites, size, opacity & alignment") => "Personaliza los controles de MCPE con sprites originales de Minecraft, tamaño, opacidad y alineación",
            (1, "Customize GoyControl buttons, custom keys, toggle, swipe & pass-through") => "Personaliza los botones de GoyControl, teclas, alternancia, deslizamiento y paso de entrada",
            (1, "Typing Name...") => "Escribiendo nombre...",
            (1, "Typing Desc...") => "Escribiendo descripción...",
            (1, "Copy Preset") => "Copiar preajuste",
            (1, "Default layout is protected and cannot be renamed or overwritten; use Copy Preset") => "El diseño predeterminado está protegido y no se puede renombrar ni sobrescribir; usa Copiar preajuste",
            (1, "Pencil / Edit: rename or update description of the selected user preset") => "Lápiz / Editar: cambia el nombre o la descripción del preajuste seleccionado",
            (1, "Edit (Pencil)") => "Editar (lápiz)",
            (1, "LAYOUT EDITOR & PRESET PROFILES") => "EDITOR DE DISEÑO Y PERFILES PREDEFINIDOS",
            (1, "Visual HUD canvas editor, multi-profile switcher, duplication & JSON export") => "Editor visual del HUD, selector de perfiles, duplicación y exportación JSON",
            (1, "Customize Controls") => "Personalizar controles",
            (1, "Duplicate selected layout into a new independent preset with custom name & description") => "Duplica el diseño seleccionado en un preajuste independiente con nombre y descripción propios",
            (1, "PRESET NAME") => "NOMBRE DEL PREAJUSTE",
            (1, "Enter preset name") => "Introduce el nombre del preajuste",
            (1, "Enter preset description") => "Introduce la descripción del preajuste",
            (1, "Export Active Control Preset") => "Exportar preajuste de controles activo",
            (1, "Export current layout JSON to Horizon Reports & controls folder") => "Exporta el diseño actual en JSON a la carpeta Reports/controls de PavoHorizon",
            (1, "Export JSON") => "Exportar JSON",
            (1, "CAMERA LOOK & AIMING SENSITIVITY") => "CÁMARA Y SENSIBILIDAD DE APUNTADO",
            (1, "Touch swipe responsiveness, 3D look multiplier, Y-axis inversion & crosshair mode") => "Respuesta al deslizamiento, multiplicador de cámara 3D, inversión del eje Y y modo de mira",
            (1, "Sensitivity (Touch Look Speed)") => "Sensibilidad (velocidad de cámara táctil)",
            (1, "Direct finger drag camera rotation speed multiplier") => "Multiplicador de velocidad de rotación al deslizar el dedo",
            (1, "3D Camera Base Sensitivity") => "Sensibilidad base de cámara 3D",
            (1, "Base in-game 3D look sensitivity stored in options.txt") => "Sensibilidad base de la cámara 3D guardada en options.txt",
            (1, "Invert Y-Axis") => "Invertir eje Y",
            (1, "Inverts vertical camera look direction for touch and mouse") => "Invierte la dirección vertical de la cámara para controles táctiles y ratón",
            (1, "Split Touch (Aim & Look)") => "Separar toque (apuntar y mirar)",
            (1, "Separates aiming and camera look with center crosshair") => "Separa el apuntado y el movimiento de cámara mediante una mira central",
            (1, "MOVEMENT, HUD SCALE & ERGONOMICS") => "MOVIMIENTO, ESCALA DEL HUD Y ERGONOMÍA",
            (1, "On-screen button scale, thumbstick vs D-Pad, active touch zone & haptics") => "Escala de botones, joystick o cruceta, zona táctil activa y vibración",
            (1, "HUD Button Scale") => "Escala de botones del HUD",
            (1, "Global size multiplier for on-screen touch buttons") => "Multiplicador global del tamaño de los botones táctiles",
            (1, "Movement Control Scheme") => "Esquema de controles de movimiento",
            (1, "Switch between classic D-Pad buttons and analog thumb joystick") => "Alterna entre la cruceta clásica y el joystick analógico",
            (1, "Joystick Active Touch Zone") => "Zona táctil activa del joystick",
            (1, "Choose Follow Finger, Mid-Bottom Left, Right Side, or Fixed origin") => "Elige Seguir el dedo, centro inferior izquierdo, lado derecho u origen fijo",
            (1, "Left-Handed HUD Mirroring") => "Invertir HUD para zurdos",
            (1, "Mirrors movement controls to the right side of the screen") => "Mueve los controles de movimiento al lado derecho de la pantalla",
            (1, "Toggle Sprint Mode") => "Modo de esprintar con alternancia",
            (1, "Latch sprint on a single tap instead of holding the sprint button") => "Activa el esprint con un toque, sin mantener pulsado el botón",
            (1, "Inventory Walk Controls") => "Controles de movimiento en el inventario",
            (1, "Keep movement controls active while inventory or chest screens are open") => "Mantiene activos los controles de movimiento al abrir el inventario o cofres",
            (1, "Automatically jump when walking up 1-block terrain steps") => "Salta automáticamente al subir escalones de un bloque",
            (1, "Control Hub Button") => "Botón del centro de controles",
            (1, "Show the top-left control menu button") => "Muestra el botón del menú de controles en la esquina superior izquierda",
            (1, "UI Vibration") => "Vibración de la interfaz",
            (1, "Vibration when pressing interface buttons") => "Vibra al pulsar botones de la interfaz",
            (1, "Gameplay Vibration") => "Vibración durante el juego",
            (1, "Vibration for damage and block breaking") => "Vibra al recibir daño y romper bloques",
            (1, "VIRTUAL MOUSE & GYROSCOPE MOTION") => "RATÓN VIRTUAL Y MOVIMIENTO DEL GIROSCOPIO",
            (1, "Windows 11 menu cursor scaling and motion-assisted gyroscope aiming") => "Escala del cursor de los menús de Windows 11 y apuntado asistido por giroscopio",
            (1, "POINTER & GYRO") => "PUNTERO Y GIROSCOPIO",
            (1, "Authoritative Virtual Mouse") => "Ratón virtual principal",
            (1, "Enable virtual mouse pointer in menus and on-demand in GoyControl") => "Activa el puntero virtual en los menús y bajo demanda en GoyControl",
            (1, "Virtual Cursor Scale") => "Escala del cursor virtual",
            (1, "Adjust size of the Windows 11 virtual mouse arrow in menus") => "Ajusta el tamaño de la flecha del ratón virtual en los menús de Windows 11",
            (1, "Gyroscope Aiming") => "Apuntado con giroscopio",
            (1, "Tilt your phone for fine bow and crosshair aiming adjustments") => "Inclina el teléfono para ajustar con precisión el arco y la mira",
            (1, "Gyroscope Sensitivity") => "Sensibilidad del giroscopio",
            (1, "Fine-tune motion tilt speed when Gyroscope Aiming is enabled") => "Ajusta la velocidad de inclinación cuando el apuntado con giroscopio está activado",
            (1, "MCPE (Default)") => "MCPE (predeterminado)",
            (1, "Vanilla touch sprites, D-Pad & thumbstick") => "Sprites táctiles originales, cruceta y joystick",
            (1, "CLASSIC HUD") => "HUD CLÁSICO",
            (1, "Custom multi-bind HUD, macros & pass-through") => "HUD personalizable con varias asignaciones, macros y paso de entrada",
            (1, "PRO OVERLAY") => "SUPERPOSICIÓN PRO",
            (1, "Super Perf Active") => "Rendimiento máximo activo",
            (1, "Battery Saver Active") => "Ahorro de batería activo",
            (1, "260 FPS Uncapped") => "260 FPS sin límite",
            (1, "Balanced Default") => "Equilibrado (predeterminado)",
            (1, "PERFORMANCE PROFILES & GPU PIPELINE") => "PERFILES DE RENDIMIENTO Y PROCESAMIENTO DE GPU",
            (1, "Hardware-tuned presets for Mali-G52 / Adreno GPUs and high-refresh displays") => "Preajustes optimizados para GPU Mali-G52 / Adreno y pantallas de alta frecuencia",
            (1, "Super Performance Mode") => "Modo de rendimiento máximo",
            (1, "Aggressive chunk culling, fast clouds, minimal particles & Vulkan batching") => "Culling agresivo de chunks, nubes rápidas, partículas mínimas y agrupación Vulkan",
            (1, "Battery Performance Mode") => "Modo de ahorro de batería",
            (1, "Caps framerate to 60 FPS with VSync and reduces background worker wakeups") => "Limita a 60 FPS con VSync y reduce la actividad de los procesos en segundo plano",
            (1, "Max FPS Mode (Uncapped 260 FPS)") => "Modo FPS máximos (260 FPS sin límite)",
            (1, "Disables VSync, unlocks framerate ceiling and requests maximum display Hz") => "Desactiva VSync, elimina el límite de FPS y solicita la frecuencia máxima de pantalla",
            (1, "LOW-LATENCY INPUT, STREAMING & SCHEDULER") => "ENTRADA DE BAJA LATENCIA, STREAMING Y PLANIFICADOR",
            (1, "Direct touch dispatch, 4 MiB chunk upload budget boost & Android ADPF thermal hints") => "Entrada táctil directa, aumento de carga de chunks a 4 MiB y avisos térmicos Android ADPF",
            (1, "Engine Tuning") => "Ajustes del motor",
            (1, "Zero-Latency Touch Pipeline") => "Procesamiento táctil de latencia cero",
            (1, "Bypasses redundant pointer filtering for instant camera & virtual mouse response") => "Evita filtros de puntero innecesarios para responder al instante con la cámara y el ratón virtual",
            (1, "Fast Chunk Mesh Upload Boost") => "Aceleración de carga de mallas de chunks",
            (1, "Increases per-frame GPU upload budget to 4 MiB to eliminate movement stutter") => "Aumenta a 4 MiB la carga de GPU por fotograma para reducir los tirones al moverse",
            (1, "Android ADPF Performance Hints") => "Indicaciones de rendimiento Android ADPF",
            (1, "Sends real-time CPU thermal & frame-work hints to the Android scheduler") => "Envía al planificador de Android información térmica de CPU y fotogramas en tiempo real",
            (1, "Detailed GPU Pass Profiling") => "Análisis detallado de etapas de GPU",
            (1, "Records per-pass GPU timings in diagnostic reports (adds minor overhead)") => "Registra los tiempos de cada etapa de GPU en los informes de diagnóstico (añade una pequeña carga)",
            (1, "Experimental Leaf Culling") => "Culling experimental de hojas",
            (1, "Simplifies dense foliage and changes its appearance; applies on next Play") => "Simplifica el follaje denso y cambia su apariencia; se aplica al iniciar el juego",
            (1, "Crash Log Recorded") => "Registro del cierre guardado",
            (1, "Runtime Healthy") => "Ejecución estable",
            (1, "RUNTIME HEALTH & CRASH DIAGNOSTICS") => "ESTADO DEL SISTEMA Y DIAGNÓSTICO DE CIERRES",
            (1, "Live engine summary, shader/Vulkan health check, crash logs & ZIP bundle export") => "Resumen del motor, estado de shaders/Vulkan, registros de cierres y exportación ZIP",
            (1, "Inspect logs & device summary") => "Consultar registros y resumen del dispositivo",
            (1, "Open interactive Diagnostics & Runtime Health Summary dialog") => "Abre el panel interactivo de diagnóstico y estado del sistema",
            (1, "View Summary") => "Ver resumen",
            (1, "Export diagnostic report (.zip)") => "Exportar informe de diagnóstico (.zip)",
            (1, "Packages logs and device info into a local ZIP for troubleshooting") => "Agrupa los registros y la información del dispositivo en un ZIP local para solucionar problemas",
            (1, "FRAME TELEMETRY & WORLD STORAGE") => "TELEMETRÍA DE FOTOGRAMAS Y ALMACENAMIENTO DE MUNDOS",
            (1, "JSONL frame-time recorder and direct access to profile world saves") => "Registro de tiempos de fotogramas JSONL y acceso directo a los mundos del perfil",
            (1, "Telemetry & Saves") => "Telemetría y partidas",
            (1, "Record gameplay performance") => "Registrar el rendimiento del juego",
            (1, "Captures frame-time and chunk-build telemetry during Play (up to 30 min)") => "Registra tiempos de fotogramas y generación de chunks durante la partida (hasta 30 min)",
            (1, "Export raw performance data (.jsonl)") => "Exportar datos de rendimiento sin procesar (.jsonl)",
            (1, "Share or inspect recorded frame telemetry in Android Files") => "Comparte o consulta la telemetría registrada en Archivos de Android",
            (1, "Export JSONL") => "Exportar JSONL",
            (1, "World backup & file manager") => "Copias de seguridad y administrador de mundos",
            (1, "Open worlds folder in system Files to back up or copy saves") => "Abre la carpeta de mundos en Archivos del sistema para copiar o respaldar partidas",
            (1, "Game preparation cancelled.") => "Preparación del juego cancelada.",
            (1, "Super Performance Mode enabled: fast chunk culling, minimal particles & Vulkan batching.") => "Modo de rendimiento máximo activado: culling rápido de chunks, partículas mínimas y agrupación Vulkan.",
            (1, "Super Performance Mode disabled.") => "Modo de rendimiento máximo desactivado.",
            (1, "Battery Performance Mode enabled: 60 FPS cap with VSync and balanced workers.") => "Modo de ahorro de batería activado: límite de 60 FPS con VSync y procesos equilibrados.",
            (1, "Battery Performance Mode disabled.") => "Modo de ahorro de batería desactivado.",
            (1, "Max FPS Mode enabled: 260 FPS uncapped with VSync disabled.") => "Modo FPS máximos activado: 260 FPS sin límite y VSync desactivado.",
            (1, "Max FPS Mode disabled.") => "Modo FPS máximos desactivado.",
            (1, "Zero-Latency Touch Pipeline active.") => "Procesamiento táctil de latencia cero activado.",
            (1, "Standard touch pipeline active.") => "Procesamiento táctil estándar activado.",
            (1, "Fast Chunk Mesh Upload Boost active.") => "Aceleración de carga de mallas de chunks activada.",
            (1, "Standard chunk mesh upload active.") => "Carga estándar de mallas de chunks activada.",
            (1, "Disposable cache budget saved. Applies on next Play; not a total RAM or VRAM limit.") => "Límite de caché temporal guardado. Se aplica al iniciar el juego; no limita toda la RAM ni la VRAM.",
            (1, "Open github.com/JuanLuci/starling/releases to download Starling.") => "Abre github.com/JuanLuci/starling/releases para descargar Starling.",
            (1, "Game files opened. Worlds, mods, packs, shaders and reports are available here.") => "Archivos del juego abiertos. Aquí están disponibles los mundos, mods, paquetes, shaders e informes.",
            (1, "Open system Files > Horizon Android.") => "Abre Archivos del sistema > PavoHorizon.",
            (1, "Open system Files > Horizon Android > Worlds. Copy complete world folders while the game is closed.") => "Abre Archivos del sistema > PavoHorizon > Worlds. Copia carpetas completas de mundos con el juego cerrado.",
            (1, "Chunk worker ceiling saved. Applies on the next Play; other engine threads are unchanged.") => "Límite de hilos para chunks guardado. Se aplica al iniciar el juego; los demás hilos del motor no cambian.",
            (1, "Detailed GPU profiling records diagnostics and has overhead. Reports remain on this device.") => "El análisis detallado de GPU registra diagnósticos y consume recursos. Los informes permanecen en este dispositivo.",
            (1, "Opened in Files. Return here after copying files.") => "Abierto en Archivos. Vuelve aquí cuando termines de copiar los archivos.",
            (1, "Open the system Files app and choose Horizon Android.") => "Abre la aplicación Archivos del sistema y selecciona PavoHorizon.",
            (1, "Repository opened in browser.") => "Repositorio abierto en el navegador.",
            (1, "No browser available to open the repository.") => "No hay un navegador disponible para abrir el repositorio.",
            (1, "Opened Reports folder in system Files.") => "Carpeta Reports abierta en Archivos del sistema.",
            (1, "Reports are saved under Horizon Android > Reports.") => "Los informes se guardan en PavoHorizon > Reports.",
            (1, "Launcher animations disabled (instant page & modal transitions).") => "Animaciones del launcher desactivadas (transiciones instantáneas).",
            (1, "Launcher animations enabled.") => "Animaciones del launcher activadas.",
            (1, "In-game animations disabled (static textures, instant FOV/menus, no view bobbing).") => "Animaciones del juego desactivadas (texturas estáticas, FOV y menús instantáneos, sin balanceo de cámara).",
            (1, "In-game animations enabled.") => "Animaciones del juego activadas.",
            (1, "Preparing local diagnostic ZIP. No upload; review before sharing.") => "Preparando un ZIP de diagnóstico local. No se subirá; revísalo antes de compartirlo.",
            (1, "Recording starts on Play. Detailed timings add overhead. Return here to save the report.") => "La grabación comienza al pulsar Jugar. Las mediciones detalladas consumen recursos. Vuelve aquí para guardar el informe.",
            (1, "Performance recording off.") => "Registro de rendimiento desactivado.",
            (1, "Reports opened in Files. Copy or share a report from there.") => "Informes abiertos en Archivos. Copia o comparte el informe desde allí.",
            (1, "Theme reset to Horizon default (Obsidian Violet).") => "Tema restablecido al predeterminado de PavoHorizon (Violeta obsidiana).",
            (1, "New Folder") => "Nueva carpeta",
            (1, "Built-in profile root folders cannot be renamed.") => "No se pueden renombrar las carpetas raíz del perfil integrado.",
            (1, "Select a single file or folder to rename.") => "Selecciona un único archivo o carpeta para cambiarle el nombre.",
            (1, "Built-in profile root folders cannot be deleted.") => "No se pueden eliminar las carpetas raíz del perfil integrado.",
            (1, "Select one or more items to delete.") => "Selecciona uno o más elementos para eliminar.",
            (1, "installed & enabled") => "instalado y activado",
            (1, "No additional description available.") => "No hay ninguna descripción adicional disponible.",
            (1, "Built-in • Tap for info") => "Integrado • Toca para ver información",
            (1, "Horizon Built-in • Tap for versions, Modrinth info & screenshots") => "Integrado de PavoHorizon • Toca para ver versiones, información de Modrinth y capturas",
            (1, "Native .hnmod temporarily unsupported on Android; built-in mods are available.") => "Los mods .hnmod nativos no son compatibles temporalmente con Android; puedes usar los mods integrados.",
            (1, "Native .hnmod temporarily unsupported on Android") => "Los mods .hnmod nativos no son compatibles temporalmente con Android",
            (1, "Horizon Built-in") => "Integrado de PavoHorizon",
            (2, "Getting your game ready") => "Preparando seu jogo",
            (3, "Getting your game ready") => "Préparation du jeu",
            (4, "Getting your game ready") => "Preparazione del gioco",
            (5, "Getting your game ready") => "Spiel wird vorbereitet",
            (6, "Getting your game ready") => "ゲームを準備しています",
            (7, "Getting your game ready") => "正在准备游戏",
            (2, "Your Java worlds") => "Seus mundos Java",
            (3, "Your Java worlds") => "Vos mondes Java",
            (4, "Your Java worlds") => "I tuoi mondi Java",
            (5, "Your Java worlds") => "Deine Java-Welten",
            (6, "Your Java worlds") => "Javaワールド",
            (7, "Your Java worlds") => "你的 Java 世界",
            (2, "Your Java worlds, on Android") => "Seus mundos Java no Android",
            (3, "Your Java worlds, on Android") => "Vos mondes Java sur Android",
            (4, "Your Java worlds, on Android") => "I tuoi mondi Java su Android",
            (5, "Your Java worlds, on Android") => "Deine Java-Welten auf Android",
            (6, "Your Java worlds, on Android") => "AndroidでJavaワールド",
            (7, "Your Java worlds, on Android") => "在 Android 上使用你的 Java 世界",
            (2, "Downloading add-on...") => "Baixando complemento...",
            (3, "Downloading add-on...") => "Téléchargement du module complémentaire...",
            (4, "Downloading add-on...") => "Download del componente aggiuntivo...",
            (5, "Downloading add-on...") => "Add-on wird heruntergeladen...",
            (6, "Downloading add-on...") => "アドオンをダウンロード中...",
            (7, "Downloading add-on...") => "正在下载附加组件...",
            (2, "Rendering, resolution and performance") => "Renderização, resolução e desempenho",
            (3, "Rendering, resolution and performance") => "Rendu, résolution et performances",
            (4, "Rendering, resolution and performance") => "Rendering, risoluzione e prestazioni",
            (5, "Rendering, resolution and performance") => "Rendering, Auflösung und Leistung",
            (6, "Rendering, resolution and performance") => "描画・解像度・パフォーマンス",
            (7, "Rendering, resolution and performance") => "渲染、分辨率和性能",
            (2, "Theme customization, profiles, DPI scale & preferences") => "Personalização do tema, perfis, escala DPI e preferências",
            (3, "Theme customization, profiles, DPI scale & preferences") => "Personnalisation du thème, profils, échelle DPI et préférences",
            (4, "Theme customization, profiles, DPI scale & preferences") => "Personalizzazione del tema, profili, scala DPI e preferenze",
            (5, "Theme customization, profiles, DPI scale & preferences") => "Designanpassung, Profile, DPI-Skalierung und Einstellungen",
            (6, "Theme customization, profiles, DPI scale & preferences") => "テーマ、プロファイル、DPI倍率と設定",
            (7, "Theme customization, profiles, DPI scale & preferences") => "主题自定义、配置文件、DPI 缩放和偏好设置",
            (2, "HUD touch layout, buttons, sensitivity and profiles") => "Layout tátil do HUD, botões, sensibilidade e perfis",
            (3, "HUD touch layout, buttons, sensitivity and profiles") => "Disposition tactile du HUD, boutons, sensibilité et profils",
            (4, "HUD touch layout, buttons, sensitivity and profiles") => "Layout touch HUD, pulsanti, sensibilità e profili",
            (5, "HUD touch layout, buttons, sensitivity and profiles") => "Touch-HUD-Layout, Schaltflächen, Empfindlichkeit und Profile",
            (6, "HUD touch layout, buttons, sensitivity and profiles") => "HUDタッチ配置、ボタン、感度、プロファイル",
            (7, "HUD touch layout, buttons, sensitivity and profiles") => "HUD 触控布局、按钮、灵敏度和配置文件",
            (2, "Logs, device info and troubleshooting") => "Registros, informações do dispositivo e solução de problemas",
            (3, "Logs, device info and troubleshooting") => "Journaux, informations sur l’appareil et dépannage",
            (4, "Logs, device info and troubleshooting") => "Log, informazioni sul dispositivo e risoluzione dei problemi",
            (5, "Logs, device info and troubleshooting") => "Protokolle, Geräteinformationen und Fehlerbehebung",
            (6, "Logs, device info and troubleshooting") => "ログ、端末情報、トラブルシューティング",
            (7, "Logs, device info and troubleshooting") => "日志、设备信息和故障排除",
            (2, "Microsoft and Xbox sign-in") => "Entrar com Microsoft e Xbox",
            (3, "Microsoft and Xbox sign-in") => "Connexion Microsoft et Xbox",
            (4, "Microsoft and Xbox sign-in") => "Accesso Microsoft e Xbox",
            (5, "Microsoft and Xbox sign-in") => "Microsoft- und Xbox-Anmeldung",
            (6, "Microsoft and Xbox sign-in") => "Microsoft・Xboxにサインイン",
            (7, "Microsoft and Xbox sign-in") => "Microsoft 和 Xbox 登录",
            (2, "Open game & world folders") => "Abrir pastas do jogo e dos mundos",
            (3, "Open game & world folders") => "Ouvrir les dossiers du jeu et des mondes",
            (4, "Open game & world folders") => "Apri le cartelle del gioco e dei mondi",
            (5, "Open game & world folders") => "Spiel- und Weltordner öffnen",
            (6, "Open game & world folders") => "ゲームとワールドのフォルダーを開く",
            (7, "Open game & world folders") => "打开游戏和世界文件夹",
            (2, "Manage saves, resource packs and mods in Android Files") => "Gerencie saves, pacotes de recursos e mods nos Arquivos do Android",
            (3, "Manage saves, resource packs and mods in Android Files") => "Gérez les sauvegardes, packs de ressources et mods dans Fichiers Android",
            (4, "Manage saves, resource packs and mods in Android Files") => "Gestisci salvataggi, pacchetti risorse e mod in File Android",
            (5, "Manage saves, resource packs and mods in Android Files") => "Spielstände, Ressourcenpakete und Mods in Android-Dateien verwalten",
            (6, "Manage saves, resource packs and mods in Android Files") => "Androidのファイルでセーブ、リソースパック、MODを管理",
            (7, "Manage saves, resource packs and mods in Android Files") => "在 Android 文件中管理存档、资源包和模组",
            (2, "Reset Default") => "Restaurar padrão",
            (3, "Reset Default") => "Rétablir les valeurs par défaut",
            (4, "Reset Default") => "Ripristina predefiniti",
            (5, "Reset Default") => "Standard wiederherstellen",
            (6, "Reset Default") => "デフォルトに戻す",
            (7, "Reset Default") => "恢复默认",
            (2, "Light") => "Claro",
            (3, "Light") => "Clair",
            (4, "Light") => "Chiaro",
            (5, "Light") => "Hell",
            (6, "Light") => "ライト",
            (7, "Light") => "浅色",
            (2, "Dark") => "Escuro",
            (3, "Dark") => "Sombre",
            (4, "Dark") => "Scuro",
            (5, "Dark") => "Dunkel",
            (6, "Dark") => "ダーク",
            (7, "Dark") => "深色",
            (2, "Change the launcher and in-game language") => "Altere o idioma do launcher e do jogo",
            (3, "Change the launcher and in-game language") => "Modifier la langue du launcher et du jeu",
            (4, "Change the launcher and in-game language") => "Cambia la lingua del launcher e del gioco",
            (5, "Change the launcher and in-game language") => "Sprache des Launchers und des Spiels ändern",
            (6, "Change the launcher and in-game language") => "ランチャーとゲーム内の言語を変更",
            (7, "Change the launcher and in-game language") => "更改启动器和游戏内语言",
            (2, "Search mods or paste .hmod HTTPS link...") => "Pesquise mods ou cole um link HTTPS .hmod...",
            (3, "Search mods or paste .hmod HTTPS link...") => "Rechercher des mods ou coller un lien HTTPS .hmod...",
            (4, "Search mods or paste .hmod HTTPS link...") => "Cerca mod o incolla un link HTTPS .hmod...",
            (5, "Search mods or paste .hmod HTTPS link...") => "Mods suchen oder einen .hmod-HTTPS-Link einfügen...",
            (6, "Search mods or paste .hmod HTTPS link...") => "MODを検索、または.hmodのHTTPSリンクを貼り付け...",
            (7, "Search mods or paste .hmod HTTPS link...") => "搜索模组或粘贴 .hmod HTTPS 链接...",
            (2, "Downloading Java Edition 26.3 client.jar") => "Baixando client.jar do Java Edition 26.3",
            (3, "Downloading Java Edition 26.3 client.jar") => "Téléchargement de client.jar de Java Edition 26.3",
            (4, "Downloading Java Edition 26.3 client.jar") => "Download di client.jar di Java Edition 26.3",
            (5, "Downloading Java Edition 26.3 client.jar") => "Java Edition 26.3 client.jar wird heruntergeladen",
            (6, "Downloading Java Edition 26.3 client.jar") => "Java Edition 26.3のclient.jarをダウンロード中",
            (7, "Downloading Java Edition 26.3 client.jar") => "正在下载 Java 版 26.3 client.jar",
            (2, "Installed (Tap to Disable)") => "Instalado (toque para desativar)",
            (3, "Installed (Tap to Disable)") => "Installé (appuyer pour désactiver)",
            (4, "Installed (Tap to Disable)") => "Installato (tocca per disattivare)",
            (5, "Installed (Tap to Disable)") => "Installiert (tippen zum Deaktivieren)",
            (6, "Installed (Tap to Disable)") => "インストール済み（タップして無効化）",
            (7, "Installed (Tap to Disable)") => "已安装（点击以禁用）",
            (2, "Client JAR") => "JAR do cliente",
            (3, "Client JAR") => "JAR du client",
            (4, "Client JAR") => "JAR del client",
            (5, "Client JAR") => "Client-JAR",
            (6, "Client JAR") => "クライアントJAR",
            (7, "Client JAR") => "客户端 JAR",
            (2, "Exit PavoHorizon?") => "Sair do PavoHorizon?",
            (3, "Exit PavoHorizon?") => "Quitter PavoHorizon ?",
            (4, "Exit PavoHorizon?") => "Uscire da PavoHorizon?",
            (5, "Exit PavoHorizon?") => "PavoHorizon beenden?",
            (6, "Exit PavoHorizon?") => "PavoHorizonを終了しますか？",
            (7, "Exit PavoHorizon?") => "退出 PavoHorizon？",
            (1, "Exit") => "Salir",
            (2, "Exit") => "Sair",
            (3, "Exit") => "Quitter",
            (4, "Exit") => "Esci",
            (5, "Exit") => "Beenden",
            (6, "Exit") => "終了",
            (7, "Exit") => "退出",
            (2, "Syncing account session & skins...") => "Sincronizando sessão da conta e skins...",
            (3, "Syncing account session & skins...") => "Synchronisation de la session du compte et des skins...",
            (4, "Syncing account session & skins...") => "Sincronizzazione della sessione account e delle skin...",
            (5, "Syncing account session & skins...") => "Kontositzung und Skins werden synchronisiert...",
            (6, "Syncing account session & skins...") => "アカウントセッションとスキンを同期中...",
            (7, "Syncing account session & skins...") => "正在同步账户会话和皮肤...",
            (2, "About Project") => "Sobre o projeto",
            (3, "About Project") => "À propos du projet",
            (4, "About Project") => "Informazioni sul progetto",
            (5, "About Project") => "Über das Projekt",
            (6, "About Project") => "プロジェクトについて",
            (7, "About Project") => "关于项目",
            (2, "Diagnostics & Runtime Health Summary") => "Resumo de diagnóstico e integridade do sistema",
            (3, "Diagnostics & Runtime Health Summary") => "Résumé des diagnostics et de l’état du système",
            (4, "Diagnostics & Runtime Health Summary") => "Riepilogo diagnostica e stato del sistema",
            (5, "Diagnostics & Runtime Health Summary") => "Diagnose- und Laufzeitstatusübersicht",
            (6, "Diagnostics & Runtime Health Summary") => "診断と実行状態の概要",
            (7, "Diagnostics & Runtime Health Summary") => "诊断与运行状态摘要",
            (2, "Live renderer pipeline, profile state, error log & telemetry status") => "Status do renderizador, perfil, registro de erros e telemetria em tempo real",
            (3, "Live renderer pipeline, profile state, error log & telemetry status") => "État du moteur de rendu, du profil, du journal d’erreurs et de la télémétrie en direct",
            (4, "Live renderer pipeline, profile state, error log & telemetry status") => "Stato del renderer, profilo, registro errori e telemetria in tempo reale",
            (5, "Live renderer pipeline, profile state, error log & telemetry status") => "Live-Status von Renderer, Profil, Fehlerprotokoll und Telemetrie",
            (6, "Live renderer pipeline, profile state, error log & telemetry status") => "レンダラー、プロファイル、エラーログ、テレメトリの状態",
            (7, "Live renderer pipeline, profile state, error log & telemetry status") => "实时渲染器、配置文件、错误日志和遥测状态",
            (2, "GRAPHICS & DISPLAY PIPELINE") => "GRÁFICOS E TELA",
            (3, "GRAPHICS & DISPLAY PIPELINE") => "GRAPHIQUES ET AFFICHAGE",
            (4, "GRAPHICS & DISPLAY PIPELINE") => "GRAFICA E SCHERMO",
            (5, "GRAPHICS & DISPLAY PIPELINE") => "GRAFIK UND ANZEIGE",
            (6, "GRAPHICS & DISPLAY PIPELINE") => "グラフィックスとディスプレイ",
            (7, "GRAPHICS & DISPLAY PIPELINE") => "图形与显示",
            (2, "ACTIVE PROFILE & INPUT HOST") => "PERFIL ATIVO E DISPOSITIVO DE ENTRADA",
            (3, "ACTIVE PROFILE & INPUT HOST") => "PROFIL ACTIF ET PÉRIPHÉRIQUE D’ENTRÉE",
            (4, "ACTIVE PROFILE & INPUT HOST") => "PROFILO ATTIVO E DISPOSITIVO DI INPUT",
            (5, "ACTIVE PROFILE & INPUT HOST") => "AKTIVES PROFIL UND EINGABEGERÄT",
            (6, "ACTIVE PROFILE & INPUT HOST") => "アクティブプロファイルと入力デバイス",
            (7, "ACTIVE PROFILE & INPUT HOST") => "当前配置文件与输入设备",
            (2, "ANIMATION & MOTION STATE") => "ESTADO DE ANIMAÇÃO E MOVIMENTO",
            (3, "ANIMATION & MOTION STATE") => "ÉTAT DES ANIMATIONS ET DU MOUVEMENT",
            (4, "ANIMATION & MOTION STATE") => "STATO DI ANIMAZIONE E MOVIMENTO",
            (5, "ANIMATION & MOTION STATE") => "ANIMATIONS- UND BEWEGUNGSSTATUS",
            (6, "ANIMATION & MOTION STATE") => "アニメーションと動作状態",
            (7, "ANIMATION & MOTION STATE") => "动画与运动状态",
            (2, "PERFORMANCE & UPLOAD BOOST") => "DESEMPENHO E ACELERAÇÃO DE UPLOAD",
            (3, "PERFORMANCE & UPLOAD BOOST") => "PERFORMANCES ET ACCÉLÉRATION DU TÉLÉVERSEMENT",
            (4, "PERFORMANCE & UPLOAD BOOST") => "PRESTAZIONI E ACCELERAZIONE UPLOAD",
            (5, "PERFORMANCE & UPLOAD BOOST") => "LEISTUNG UND UPLOAD-BESCHLEUNIGUNG",
            (6, "PERFORMANCE & UPLOAD BOOST") => "パフォーマンスとアップロード高速化",
            (7, "PERFORMANCE & UPLOAD BOOST") => "性能与上传加速",
            (2, "None — last session exited cleanly with zero unhandled errors.") => "Nenhum — a última sessão foi encerrada sem erros não tratados.",
            (3, "None — last session exited cleanly with zero unhandled errors.") => "Aucun — la dernière session s’est terminée sans erreur non gérée.",
            (4, "None — last session exited cleanly with zero unhandled errors.") => "Nessuno — l’ultima sessione si è chiusa senza errori non gestiti.",
            (5, "None — last session exited cleanly with zero unhandled errors.") => "Keine — die letzte Sitzung wurde ohne unbehandelte Fehler beendet.",
            (6, "None — last session exited cleanly with zero unhandled errors.") => "なし — 前回のセッションは未処理エラーなしで終了しました。",
            (7, "None — last session exited cleanly with zero unhandled errors.") => "无 — 上次会话正常退出，没有未处理错误。",
            (2, "DIAGNOSTICS SUMMARY & LAST HANDLED ERROR") => "RESUMO DE DIAGNÓSTICO E ÚLTIMO ERRO TRATADO",
            (3, "DIAGNOSTICS SUMMARY & LAST HANDLED ERROR") => "RÉSUMÉ DES DIAGNOSTICS ET DERNIÈRE ERREUR GÉRÉE",
            (4, "DIAGNOSTICS SUMMARY & LAST HANDLED ERROR") => "RIEPILOGO DIAGNOSTICA E ULTIMO ERRORE GESTITO",
            (5, "DIAGNOSTICS SUMMARY & LAST HANDLED ERROR") => "DIAGNOSEÜBERSICHT UND LETZTER BEHANDELTER FEHLER",
            (6, "DIAGNOSTICS SUMMARY & LAST HANDLED ERROR") => "診断概要と最後に処理されたエラー",
            (7, "DIAGNOSTICS SUMMARY & LAST HANDLED ERROR") => "诊断摘要与上次处理的错误",
            (2, "Open Reports") => "Abrir relatórios",
            (3, "Open Reports") => "Ouvrir les rapports",
            (4, "Open Reports") => "Apri rapporti",
            (5, "Open Reports") => "Berichte öffnen",
            (6, "Open Reports") => "レポートを開く",
            (7, "Open Reports") => "打开报告",
            (2, "Export ZIP") => "Exportar ZIP",
            (3, "Export ZIP") => "Exporter le ZIP",
            (4, "Export ZIP") => "Esporta ZIP",
            (5, "Export ZIP") => "ZIP exportieren",
            (6, "Export ZIP") => "ZIPをエクスポート",
            (7, "Export ZIP") => "导出 ZIP",
            (2, "Unstable features. We put the weird shit here.") => "Recursos instáveis e experimentais.",
            (3, "Unstable features. We put the weird shit here.") => "Fonctionnalités instables et expérimentales.",
            (4, "Unstable features. We put the weird shit here.") => "Funzioni instabili e sperimentali.",
            (5, "Unstable features. We put the weird shit here.") => "Instabile und experimentelle Funktionen.",
            (6, "Unstable features. We put the weird shit here.") => "不安定な実験機能",
            (7, "Unstable features. We put the weird shit here.") => "不稳定的实验功能",
            (2, "Unlimited ›") => "Ilimitado ›",
            (3, "Unlimited ›") => "Illimité ›",
            (4, "Unlimited ›") => "Illimitato ›",
            (5, "Unlimited ›") => "Unbegrenzt ›",
            (6, "Unlimited ›") => "無制限 ›",
            (7, "Unlimited ›") => "无限制 ›",
            (2, "Off ›") => "Desativado ›",
            (3, "Off ›") => "Désactivé ›",
            (4, "Off ›") => "Disattivato ›",
            (5, "Off ›") => "Aus ›",
            (6, "Off ›") => "オフ ›",
            (7, "Off ›") => "关闭 ›",
            (2, "Fast ›") => "Rápido ›",
            (3, "Fast ›") => "Rapide ›",
            (4, "Fast ›") => "Veloce ›",
            (5, "Fast ›") => "Schnell ›",
            (6, "Fast ›") => "高速 ›",
            (7, "Fast ›") => "快速 ›",
            (2, "Fancy ›") => "Detalhado ›",
            (3, "Fancy ›") => "Détaillé ›",
            (4, "Fancy ›") => "Dettagliato ›",
            (5, "Fancy ›") => "Schön ›",
            (6, "Fancy ›") => "高品質 ›",
            (7, "Fancy ›") => "精美 ›",
            (2, "DISPLAY, RESOLUTION & RENDERER PIPELINE") => "TELA, RESOLUÇÃO E RENDERIZAÇÃO",
            (3, "DISPLAY, RESOLUTION & RENDERER PIPELINE") => "AFFICHAGE, RÉSOLUTION ET MOTEUR DE RENDU",
            (4, "DISPLAY, RESOLUTION & RENDERER PIPELINE") => "SCHERMO, RISOLUZIONE E RENDERING",
            (5, "DISPLAY, RESOLUTION & RENDERER PIPELINE") => "ANZEIGE, AUFLÖSUNG UND RENDERER",
            (6, "DISPLAY, RESOLUTION & RENDERER PIPELINE") => "ディスプレイ、解像度、描画パイプライン",
            (7, "DISPLAY, RESOLUTION & RENDERER PIPELINE") => "显示、分辨率与渲染管线",
            (2, "Hardware GPU backend, 3D resolution scale, refresh rate & display geometry") => "Backend de GPU, escala de resolução 3D, taxa de atualização e formato da tela",
            (3, "Hardware GPU backend, 3D resolution scale, refresh rate & display geometry") => "Backend GPU, échelle de résolution 3D, fréquence de rafraîchissement et géométrie de l’écran",
            (4, "Hardware GPU backend, 3D resolution scale, refresh rate & display geometry") => "Backend GPU, scala risoluzione 3D, frequenza di aggiornamento e geometria schermo",
            (5, "Hardware GPU backend, 3D resolution scale, refresh rate & display geometry") => "GPU-Backend, 3D-Auflösungsskalierung, Bildwiederholrate und Bildschirmgeometrie",
            (6, "Hardware GPU backend, 3D resolution scale, refresh rate & display geometry") => "GPUバックエンド、3D解像度倍率、リフレッシュレート、画面形状",
            (7, "Hardware GPU backend, 3D resolution scale, refresh rate & display geometry") => "GPU 后端、3D 分辨率缩放、刷新率和显示几何",
            (2, "Rendering backend (Vulkan / GLES)") => "Backend de renderização (Vulkan / GLES)",
            (3, "Rendering backend (Vulkan / GLES)") => "Backend de rendu (Vulkan / GLES)",
            (4, "Rendering backend (Vulkan / GLES)") => "Backend di rendering (Vulkan / GLES)",
            (5, "Rendering backend (Vulkan / GLES)") => "Rendering-Backend (Vulkan / GLES)",
            (6, "Rendering backend (Vulkan / GLES)") => "レンダリングバックエンド（Vulkan / GLES）",
            (7, "Rendering backend (Vulkan / GLES)") => "渲染后端（Vulkan / GLES）",
            (2, "Hardware GPU driver pipeline used when launching Minecraft") => "Driver de GPU usado ao iniciar o Minecraft",
            (3, "Hardware GPU driver pipeline used when launching Minecraft") => "Pilote GPU utilisé au lancement de Minecraft",
            (4, "Hardware GPU driver pipeline used when launching Minecraft") => "Driver GPU usato all’avvio di Minecraft",
            (5, "Hardware GPU driver pipeline used when launching Minecraft") => "Verwendeter GPU-Treiber beim Start von Minecraft",
            (6, "Hardware GPU driver pipeline used when launching Minecraft") => "Minecraft起動時に使用するGPUドライバー",
            (7, "Hardware GPU driver pipeline used when launching Minecraft") => "启动 Minecraft 时使用的 GPU 驱动管线",
            (2, "Client resolution scale") => "Escala de resolução do cliente",
            (3, "Client resolution scale") => "Échelle de résolution du client",
            (4, "Client resolution scale") => "Scala di risoluzione del client",
            (5, "Client resolution scale") => "Client-Auflösungsskalierung",
            (6, "Client resolution scale") => "クライアント解像度スケール",
            (7, "Client resolution scale") => "客户端分辨率缩放",
            (2, "3D framebuffer resolution percentage (also adjustable live in-game via Floating Menu)") => "Porcentagem da resolução do framebuffer 3D (também ajustável durante o jogo pelo menu flutuante)",
            (3, "3D framebuffer resolution percentage (also adjustable live in-game via Floating Menu)") => "Pourcentage de résolution du framebuffer 3D (également réglable en jeu via le menu flottant)",
            (4, "3D framebuffer resolution percentage (also adjustable live in-game via Floating Menu)") => "Percentuale di risoluzione del framebuffer 3D (regolabile anche durante il gioco dal menu mobile)",
            (5, "3D framebuffer resolution percentage (also adjustable live in-game via Floating Menu)") => "Prozentuale 3D-Framebuffer-Auflösung (auch im Spiel über das schwebende Menü einstellbar)",
            (6, "3D framebuffer resolution percentage (also adjustable live in-game via Floating Menu)") => "3Dフレームバッファ解像度の割合（ゲーム中はフローティングメニューから変更可能）",
            (7, "3D framebuffer resolution percentage (also adjustable live in-game via Floating Menu)") => "3D 帧缓冲区分辨率百分比（也可在游戏中通过悬浮菜单调整）",
            (2, "SCALE %") => "ESCALA %",
            (3, "SCALE %") => "ÉCHELLE %",
            (4, "SCALE %") => "SCALA %",
            (5, "SCALE %") => "SKALIERUNG %",
            (6, "SCALE %") => "倍率 %",
            (7, "SCALE %") => "缩放 %",
            (2, "Display refresh rate") => "Taxa de atualização da tela",
            (3, "Display refresh rate") => "Fréquence de rafraîchissement de l’écran",
            (4, "Display refresh rate") => "Frequenza di aggiornamento dello schermo",
            (5, "Display refresh rate") => "Bildschirmaktualisierungsrate",
            (6, "Display refresh rate") => "画面リフレッシュレート",
            (7, "Display refresh rate") => "显示刷新率",
            (2, "Preferred Android screen refresh rate (60Hz / 90Hz / 120Hz)") => "Taxa de atualização preferida do Android (60 Hz / 90 Hz / 120 Hz)",
            (3, "Preferred Android screen refresh rate (60Hz / 90Hz / 120Hz)") => "Fréquence de rafraîchissement Android préférée (60 Hz / 90 Hz / 120 Hz)",
            (4, "Preferred Android screen refresh rate (60Hz / 90Hz / 120Hz)") => "Frequenza di aggiornamento Android preferita (60 Hz / 90 Hz / 120 Hz)",
            (5, "Preferred Android screen refresh rate (60Hz / 90Hz / 120Hz)") => "Bevorzugte Android-Bildwiederholrate (60 Hz / 90 Hz / 120 Hz)",
            (6, "Preferred Android screen refresh rate (60Hz / 90Hz / 120Hz)") => "Androidの優先リフレッシュレート（60Hz / 90Hz / 120Hz）",
            (7, "Preferred Android screen refresh rate (60Hz / 90Hz / 120Hz)") => "首选 Android 屏幕刷新率（60Hz / 90Hz / 120Hz）",
            (2, "Display aspect ratio") => "Proporção da tela",
            (3, "Display aspect ratio") => "Format d’image de l’écran",
            (4, "Display aspect ratio") => "Rapporto d’aspetto dello schermo",
            (5, "Display aspect ratio") => "Bildschirm-Seitenverhältnis",
            (6, "Display aspect ratio") => "画面アスペクト比",
            (7, "Display aspect ratio") => "显示宽高比",
            (2, "Native fullscreen, 16:9 widescreen, 4:3 classic or square") => "Tela cheia nativa, widescreen 16:9, clássico 4:3 ou quadrado",
            (3, "Native fullscreen, 16:9 widescreen, 4:3 classic or square") => "Plein écran natif, écran large 16:9, classique 4:3 ou carré",
            (4, "Native fullscreen, 16:9 widescreen, 4:3 classic or square") => "Schermo intero nativo, widescreen 16:9, classico 4:3 o quadrato",
            (5, "Native fullscreen, 16:9 widescreen, 4:3 classic or square") => "Natives Vollbild, 16:9-Breitbild, klassisches 4:3 oder quadratisch",
            (6, "Native fullscreen, 16:9 widescreen, 4:3 classic or square") => "ネイティブ全画面、16:9ワイド、4:3クラシック、正方形",
            (7, "Native fullscreen, 16:9 widescreen, 4:3 classic or square") => "原生全屏、16:9 宽屏、经典 4:3 或正方形",
            (2, "Screen orientation") => "Orientação da tela",
            (3, "Screen orientation") => "Orientation de l’écran",
            (4, "Screen orientation") => "Orientamento dello schermo",
            (5, "Screen orientation") => "Bildschirmausrichtung",
            (6, "Screen orientation") => "画面の向き",
            (7, "Screen orientation") => "屏幕方向",
            (2, "Sensor landscape, locked landscape or portrait layout") => "Paisagem pelo sensor, paisagem bloqueada ou retrato",
            (3, "Sensor landscape, locked landscape or portrait layout") => "Paysage selon le capteur, paysage verrouillé ou portrait",
            (4, "Sensor landscape, locked landscape or portrait layout") => "Orizzontale tramite sensore, orizzontale bloccato o verticale",
            (5, "Sensor landscape, locked landscape or portrait layout") => "Sensor-Querformat, festes Querformat oder Hochformat",
            (6, "Sensor landscape, locked landscape or portrait layout") => "センサー連動横向き、横向き固定、縦向き",
            (7, "Sensor landscape, locked landscape or portrait layout") => "传感器横屏、锁定横屏或竖屏",
            (2, "Immersive fullscreen") => "Tela cheia imersiva",
            (3, "Immersive fullscreen") => "Plein écran immersif",
            (4, "Immersive fullscreen") => "Schermo intero immersivo",
            (5, "Immersive fullscreen") => "Immersiver Vollbildmodus",
            (6, "Immersive fullscreen") => "没入型全画面",
            (7, "Immersive fullscreen") => "沉浸式全屏",
            (2, "Hide Android system navigation bars during launcher and gameplay") => "Ocultar as barras de navegação do Android no launcher e durante o jogo",
            (3, "Hide Android system navigation bars during launcher and gameplay") => "Masquer les barres de navigation Android dans le launcher et en jeu",
            (4, "Hide Android system navigation bars during launcher and gameplay") => "Nasconde le barre di navigazione Android nel launcher e durante il gioco",
            (5, "Hide Android system navigation bars during launcher and gameplay") => "Android-Navigationsleisten im Launcher und Spiel ausblenden",
            (6, "Hide Android system navigation bars during launcher and gameplay") => "ランチャーとゲーム中にAndroidのナビゲーションバーを隠す",
            (7, "Hide Android system navigation bars during launcher and gameplay") => "在启动器和游戏期间隐藏 Android 系统导航栏",
            (2, "Avoid camera cutout / notch") => "Evitar recorte da câmera / notch",
            (3, "Avoid camera cutout / notch") => "Éviter l’encoche / le poinçon de caméra",
            (4, "Avoid camera cutout / notch") => "Evita foro / notch della fotocamera",
            (5, "Avoid camera cutout / notch") => "Kamera-Aussparung / Notch vermeiden",
            (6, "Avoid camera cutout / notch") => "カメラの切り欠き／ノッチを避ける",
            (7, "Avoid camera cutout / notch") => "避开摄像头挖孔 / 刘海",
            (2, "Inset HUD away from punch-hole cameras and curved display edges") => "Afasta o HUD das câmeras perfuradas e das bordas curvas da tela",
            (3, "Inset HUD away from punch-hole cameras and curved display edges") => "Éloigner le HUD des caméras perforées et des bords incurvés",
            (4, "Inset HUD away from punch-hole cameras and curved display edges") => "Allontana l’HUD dai fori della fotocamera e dai bordi curvi",
            (5, "Inset HUD away from punch-hole cameras and curved display edges") => "HUD von Kameralöchern und gebogenen Bildschirmrändern fernhalten",
            (6, "Inset HUD away from punch-hole cameras and curved display edges") => "パンチホールカメラや曲面端からHUDを離す",
            (7, "Inset HUD away from punch-hole cameras and curved display edges") => "让 HUD 避开打孔摄像头和曲面屏边缘",
            (2, "IN-GAME GRAPHICS, DISTANCES & MOTION") => "GRÁFICOS, DISTÂNCIAS E MOVIMENTO DO JOGO",
            (3, "IN-GAME GRAPHICS, DISTANCES & MOTION") => "GRAPHIQUES, DISTANCES ET MOUVEMENT EN JEU",
            (4, "IN-GAME GRAPHICS, DISTANCES & MOTION") => "GRAFICA, DISTANZE E MOVIMENTO DI GIOCO",
            (5, "IN-GAME GRAPHICS, DISTANCES & MOTION") => "SPIELGRAFIK, ENTFERNUNGEN UND BEWEGUNG",
            (6, "IN-GAME GRAPHICS, DISTANCES & MOTION") => "ゲーム内グラフィックス、距離、動作",
            (7, "IN-GAME GRAPHICS, DISTANCES & MOTION") => "游戏内图形、距离与动作",
            (2, "Chunk visibility, simulation radius, FOV, framerate & animation controls") => "Visibilidade de chunks, raio de simulação, FOV, FPS e controles de animação",
            (3, "Chunk visibility, simulation radius, FOV, framerate & animation controls") => "Visibilité des chunks, rayon de simulation, FOV, fréquence d’images et animations",
            (4, "Chunk visibility, simulation radius, FOV, framerate & animation controls") => "Visibilità chunk, raggio simulazione, FOV, FPS e controlli animazioni",
            (5, "Chunk visibility, simulation radius, FOV, framerate & animation controls") => "Chunk-Sichtweite, Simulationsradius, FOV, Bildrate und Animationen",
            (6, "Chunk visibility, simulation radius, FOV, framerate & animation controls") => "チャンク表示、シミュレーション範囲、FOV、フレームレート、アニメーション",
            (7, "Chunk visibility, simulation radius, FOV, framerate & animation controls") => "区块可见范围、模拟半径、视野、帧率和动画控制",
            (2, "Minecraft Video") => "Vídeo do Minecraft",
            (3, "Minecraft Video") => "Vidéo Minecraft",
            (4, "Minecraft Video") => "Video di Minecraft",
            (5, "Minecraft Video") => "Minecraft-Video",
            (6, "Minecraft Video") => "Minecraftのビデオ設定",
            (7, "Minecraft Video") => "Minecraft 视频",
            (2, "Render Distance") => "Distância de renderização",
            (3, "Render Distance") => "Distance de rendu",
            (4, "Render Distance") => "Distanza di rendering",
            (5, "Render Distance") => "Renderdistanz",
            (6, "Render Distance") => "描画距離",
            (7, "Render Distance") => "渲染距离",
            (2, "Visible chunk radius (6–8 chunks recommended on Mali-G52 with shaders)") => "Raio de chunks visíveis (recomendado 6–8 em Mali-G52 com shaders)",
            (3, "Visible chunk radius (6–8 chunks recommended on Mali-G52 with shaders)") => "Rayon des chunks visibles (6 à 8 recommandés sur Mali-G52 avec shaders)",
            (4, "Visible chunk radius (6–8 chunks recommended on Mali-G52 with shaders)") => "Raggio chunk visibili (consigliati 6–8 su Mali-G52 con shader)",
            (5, "Visible chunk radius (6–8 chunks recommended on Mali-G52 with shaders)") => "Sichtbarer Chunk-Radius (6–8 auf Mali-G52 mit Shadern empfohlen)",
            (6, "Visible chunk radius (6–8 chunks recommended on Mali-G52 with shaders)") => "表示チャンク範囲（Mali-G52でシェーダー使用時は6～8推奨）",
            (7, "Visible chunk radius (6–8 chunks recommended on Mali-G52 with shaders)") => "可见区块半径（Mali-G52 使用光影时建议 6–8）",
            (2, "Simulation Distance") => "Distância de simulação",
            (3, "Simulation Distance") => "Distance de simulation",
            (4, "Simulation Distance") => "Distanza di simulazione",
            (5, "Simulation Distance") => "Simulationsdistanz",
            (6, "Simulation Distance") => "シミュレーション距離",
            (7, "Simulation Distance") => "模拟距离",
            (2, "Active entity and block-tick radius around the player") => "Raio de entidades ativas e atualização de blocos ao redor do jogador",
            (3, "Active entity and block-tick radius around the player") => "Rayon des entités actives et des ticks de blocs autour du joueur",
            (4, "Active entity and block-tick radius around the player") => "Raggio di entità attive e tick dei blocchi intorno al giocatore",
            (5, "Active entity and block-tick radius around the player") => "Radius aktiver Entitäten und Block-Ticks um den Spieler",
            (6, "Active entity and block-tick radius around the player") => "プレイヤー周辺のエンティティとブロック更新範囲",
            (7, "Active entity and block-tick radius around the player") => "玩家周围活动实体和方块刻半径",
            (2, "Field of View (FOV)") => "Campo de visão (FOV)",
            (3, "Field of View (FOV)") => "Champ de vision (FOV)",
            (4, "Field of View (FOV)") => "Campo visivo (FOV)",
            (5, "Field of View (FOV)") => "Sichtfeld (FOV)",
            (6, "Field of View (FOV)") => "視野角（FOV）",
            (7, "Field of View (FOV)") => "视野（FOV）",
            (2, "Horizontal camera view angle in degrees") => "Ângulo de visão horizontal da câmera em graus",
            (3, "Horizontal camera view angle in degrees") => "Angle de vue horizontal de la caméra en degrés",
            (4, "Horizontal camera view angle in degrees") => "Angolo di visuale orizzontale della telecamera in gradi",
            (5, "Horizontal camera view angle in degrees") => "Horizontaler Kamerasichtwinkel in Grad",
            (6, "Horizontal camera view angle in degrees") => "カメラの水平視野角（度）",
            (7, "Horizontal camera view angle in degrees") => "水平摄像机视角（度）",
            (2, "Graphics Quality Preset") => "Predefinição de qualidade gráfica",
            (3, "Graphics Quality Preset") => "Préréglage de qualité graphique",
            (4, "Graphics Quality Preset") => "Preset qualità grafica",
            (5, "Graphics Quality Preset") => "Grafikqualitätsvoreinstellung",
            (6, "Graphics Quality Preset") => "グラフィック品質プリセット",
            (7, "Graphics Quality Preset") => "图形质量预设",
            (2, "Cycle between Fast, Fancy and Fabulous rendering modes") => "Alterna entre os modos de renderização Rápido, Detalhado e Fabuloso",
            (3, "Cycle between Fast, Fancy and Fabulous rendering modes") => "Basculer entre les modes de rendu Rapide, Détaillé et Fabuleux",
            (4, "Cycle between Fast, Fancy and Fabulous rendering modes") => "Alterna tra le modalità di rendering Veloce, Dettagliata e Favolosa",
            (5, "Cycle between Fast, Fancy and Fabulous rendering modes") => "Zwischen Schnell, Schön und Fabelhaft wechseln",
            (6, "Cycle between Fast, Fancy and Fabulous rendering modes") => "高速・高品質・最高品質の描画モードを切り替え",
            (7, "Cycle between Fast, Fancy and Fabulous rendering modes") => "在快速、精美和极致渲染模式之间切换",
            (2, "Max Framerate Ceiling") => "Limite máximo de FPS",
            (3, "Max Framerate Ceiling") => "Limite maximale de fréquence d’images",
            (4, "Max Framerate Ceiling") => "Limite massimo FPS",
            (5, "Max Framerate Ceiling") => "Maximale Bildratenbegrenzung",
            (6, "Max Framerate Ceiling") => "最大フレームレート上限",
            (7, "Max Framerate Ceiling") => "最大帧率上限",
            (2, "Cap gameplay FPS to save power or unlock for high-refresh displays") => "Limita os FPS para economizar energia ou libera para telas de alta taxa de atualização",
            (3, "Cap gameplay FPS to save power or unlock for high-refresh displays") => "Limiter les FPS pour économiser l’énergie ou les débloquer pour les écrans à haute fréquence",
            (4, "Cap gameplay FPS to save power or unlock for high-refresh displays") => "Limita gli FPS per risparmiare energia o sbloccarli per schermi ad alto refresh",
            (5, "Cap gameplay FPS to save power or unlock for high-refresh displays") => "FPS begrenzen, um Energie zu sparen, oder für Displays mit hoher Bildrate freigeben",
            (6, "Cap gameplay FPS to save power or unlock for high-refresh displays") => "省電力のためFPSを制限、または高リフレッシュ画面向けに解除",
            (7, "Cap gameplay FPS to save power or unlock for high-refresh displays") => "限制游戏帧率以节能，或为高刷新率屏幕解锁",
            (2, "Vertical Sync & Cloud Rendering") => "Sincronização vertical e renderização de nuvens",
            (3, "Vertical Sync & Cloud Rendering") => "Synchronisation verticale et rendu des nuages",
            (4, "Vertical Sync & Cloud Rendering") => "Sincronizzazione verticale e rendering nuvole",
            (5, "Vertical Sync & Cloud Rendering") => "Vertikale Synchronisierung und Wolkenrendering",
            (6, "Vertical Sync & Cloud Rendering") => "垂直同期と雲の描画",
            (7, "Vertical Sync & Cloud Rendering") => "垂直同步与云渲染",
            (2, "Tap switch to toggle VSync, or cycle Clouds in in-game video options") => "Toque para alternar o VSync ou alterne as nuvens nas opções de vídeo do jogo",
            (3, "Tap switch to toggle VSync, or cycle Clouds in in-game video options") => "Appuyez pour activer/désactiver VSync ou changer les nuages dans les options vidéo",
            (4, "Tap switch to toggle VSync, or cycle Clouds in in-game video options") => "Tocca per attivare VSync o cambia le nuvole nelle opzioni video del gioco",
            (5, "Tap switch to toggle VSync, or cycle Clouds in in-game video options") => "Tippen, um VSync umzuschalten oder Wolken in den Videooptionen zu ändern",
            (6, "Tap switch to toggle VSync, or cycle Clouds in in-game video options") => "スイッチでVSyncを切り替え、ゲーム内のビデオ設定で雲を変更",
            (7, "Tap switch to toggle VSync, or cycle Clouds in in-game video options") => "点击开关切换 VSync，或在游戏视频选项中调整云",
            (2, "Menu Background Blur") => "Desfoque do fundo dos menus",
            (3, "Menu Background Blur") => "Flou de l’arrière-plan des menus",
            (4, "Menu Background Blur") => "Sfocatura sfondo menu",
            (5, "Menu Background Blur") => "Menühintergrund-Unschärfe",
            (6, "Menu Background Blur") => "メニュー背景のぼかし",
            (7, "Menu Background Blur") => "菜单背景模糊",
            (2, "Cached zero-lag backdrop blur when opening inventory or pause menus") => "Desfoque de fundo em cache sem atraso ao abrir inventário ou menus de pausa",
            (3, "Cached zero-lag backdrop blur when opening inventory or pause menus") => "Flou d’arrière-plan mis en cache sans latence à l’ouverture de l’inventaire ou de la pause",
            (4, "Cached zero-lag backdrop blur when opening inventory or pause menus") => "Sfocatura dello sfondo in cache senza ritardi all’apertura dell’inventario o della pausa",
            (5, "Cached zero-lag backdrop blur when opening inventory or pause menus") => "Zwischengespeicherte Hintergrundunschärfe ohne Verzögerung beim Öffnen von Inventar oder Pause",
            (6, "Cached zero-lag backdrop blur when opening inventory or pause menus") => "インベントリやポーズメニューを開く際の遅延のない背景ぼかし",
            (7, "Cached zero-lag backdrop blur when opening inventory or pause menus") => "打开物品栏或暂停菜单时使用缓存背景模糊，避免延迟",
            (2, "Disable In-Game Animations") => "Desativar animações do jogo",
            (3, "Disable In-Game Animations") => "Désactiver les animations en jeu",
            (4, "Disable In-Game Animations") => "Disattiva animazioni di gioco",
            (5, "Disable In-Game Animations") => "Spielanimationen deaktivieren",
            (6, "Disable In-Game Animations") => "ゲーム内アニメーションを無効化",
            (7, "Disable In-Game Animations") => "禁用游戏内动画",
            (2, "Turn off animated block textures, chunk fade, hand bobbing & UI transitions completely") => "Desativa texturas animadas de blocos, transição de chunks, balanço da mão e transições da interface",
            (3, "Turn off animated block textures, chunk fade, hand bobbing & UI transitions completely") => "Désactive complètement les textures animées, transitions de chunks, balancement de la main et transitions de l’interface",
            (4, "Turn off animated block textures, chunk fade, hand bobbing & UI transitions completely") => "Disattiva texture animate, dissolvenza chunk, oscillazione mano e transizioni UI",
            (5, "Turn off animated block textures, chunk fade, hand bobbing & UI transitions completely") => "Animierte Blocktexturen, Chunk-Übergänge, Handbewegung und UI-Übergänge vollständig ausschalten",
            (6, "Turn off animated block textures, chunk fade, hand bobbing & UI transitions completely") => "ブロックアニメーション、チャンクフェード、手の揺れ、UI遷移を完全にオフ",
            (7, "Turn off animated block textures, chunk fade, hand bobbing & UI transitions completely") => "完全关闭方块动画纹理、区块淡入、手部摆动和界面过渡",
            (2, "APPEARANCE, DPI SCALING & MOTION") => "APARÊNCIA, ESCALA DPI E MOVIMENTO",
            (3, "APPEARANCE, DPI SCALING & MOTION") => "APPARENCE, MISE À L’ÉCHELLE DPI ET MOUVEMENT",
            (4, "APPEARANCE, DPI SCALING & MOTION") => "ASPETTO, SCALING DPI E MOVIMENTO",
            (5, "APPEARANCE, DPI SCALING & MOTION") => "ERSCHEINUNGSBILD, DPI-SKALIERUNG UND BEWEGUNG",
            (6, "APPEARANCE, DPI SCALING & MOTION") => "外観、DPIスケーリング、動作",
            (7, "APPEARANCE, DPI SCALING & MOTION") => "外观、DPI 缩放与动态效果",
            (2, "Material 3 Expressive theme studio, adaptive phone DPI scaling & animation toggles") => "Editor de temas Material 3 Expressive, escala DPI adaptável e controles de animação",
            (3, "Material 3 Expressive theme studio, adaptive phone DPI scaling & animation toggles") => "Studio de thèmes Material 3 Expressive, mise à l’échelle DPI adaptative et options d’animation",
            (4, "Material 3 Expressive theme studio, adaptive phone DPI scaling & animation toggles") => "Studio temi Material 3 Expressive, scala DPI adattiva e opzioni animazioni",
            (5, "Material 3 Expressive theme studio, adaptive phone DPI scaling & animation toggles") => "Material 3 Expressive-Theme-Editor, adaptive DPI-Skalierung und Animationsschalter",
            (6, "Material 3 Expressive theme studio, adaptive phone DPI scaling & animation toggles") => "Material 3 Expressiveテーマ、端末DPI調整、アニメーション設定",
            (7, "Material 3 Expressive theme studio, adaptive phone DPI scaling & animation toggles") => "Material 3 Expressive 主题工作室、自适应手机 DPI 缩放和动画开关",
            (2, "Preset themes, custom solid/accent colors, multi-stop gradients & light/dark mode") => "Temas predefinidos, cores sólidas/de destaque, gradientes com várias etapas e modo claro/escuro",
            (3, "Preset themes, custom solid/accent colors, multi-stop gradients & light/dark mode") => "Thèmes prédéfinis, couleurs unies/d’accent personnalisées, dégradés à plusieurs étapes et mode clair/sombre",
            (4, "Preset themes, custom solid/accent colors, multi-stop gradients & light/dark mode") => "Temi predefiniti, colori pieni/accento personalizzati, gradienti multipli e modalità chiara/scura",
            (5, "Preset themes, custom solid/accent colors, multi-stop gradients & light/dark mode") => "Vordefinierte Designs, eigene Vollton-/Akzentfarben, mehrstufige Verläufe und Hell-/Dunkelmodus",
            (6, "Preset themes, custom solid/accent colors, multi-stop gradients & light/dark mode") => "プリセットテーマ、単色・アクセントカラー、多段階グラデーション、ライト／ダークモード",
            (7, "Preset themes, custom solid/accent colors, multi-stop gradients & light/dark mode") => "预设主题、自定义纯色/强调色、多段渐变和浅色/深色模式",
            (2, "Launcher UI scale (Phone DPI)") => "Escala da interface do launcher (DPI do telefone)",
            (3, "Launcher UI scale (Phone DPI)") => "Échelle de l’interface du launcher (DPI du téléphone)",
            (4, "Launcher UI scale (Phone DPI)") => "Scala UI launcher (DPI telefono)",
            (5, "Launcher UI scale (Phone DPI)") => "Launcher-Oberflächenskalierung (Telefon-DPI)",
            (6, "Launcher UI scale (Phone DPI)") => "ランチャーUIスケール（端末DPI）",
            (7, "Launcher UI scale (Phone DPI)") => "启动器界面缩放（手机 DPI）",
            (2, "Adapts launcher cards, text and buttons to your screen DPI") => "Adapta cartões, textos e botões do launcher ao DPI da tela",
            (3, "Adapts launcher cards, text and buttons to your screen DPI") => "Adapte les cartes, textes et boutons du launcher au DPI de l’écran",
            (4, "Adapts launcher cards, text and buttons to your screen DPI") => "Adatta schede, testi e pulsanti del launcher al DPI dello schermo",
            (5, "Adapts launcher cards, text and buttons to your screen DPI") => "Passt Launcher-Karten, Text und Schaltflächen an die Bildschirm-DPI an",
            (6, "Adapts launcher cards, text and buttons to your screen DPI") => "画面DPIに合わせてランチャーのカード、文字、ボタンを調整",
            (7, "Adapts launcher cards, text and buttons to your screen DPI") => "根据屏幕 DPI 调整启动器卡片、文字和按钮",
            (2, "Disable Launcher Animations") => "Desativar animações do launcher",
            (3, "Disable Launcher Animations") => "Désactiver les animations du launcher",
            (4, "Disable Launcher Animations") => "Disattiva animazioni launcher",
            (5, "Disable Launcher Animations") => "Launcher-Animationen deaktivieren",
            (6, "Disable Launcher Animations") => "ランチャーアニメーションを無効化",
            (7, "Disable Launcher Animations") => "禁用启动器动画",
            (2, "Turn off page transitions, nav rail slides, shimmer & modal animations in launcher") => "Desativa transições de página, animações da barra de navegação, brilho e animações de janelas do launcher",
            (3, "Turn off page transitions, nav rail slides, shimmer & modal animations in launcher") => "Désactive les transitions de page, glissements de navigation, effets de brillance et animations modales",
            (4, "Turn off page transitions, nav rail slides, shimmer & modal animations in launcher") => "Disattiva transizioni pagina, scorrimento navigazione, shimmer e animazioni modali",
            (5, "Turn off page transitions, nav rail slides, shimmer & modal animations in launcher") => "Seitenübergänge, Navigationsleistenbewegungen, Schimmer- und Dialoganimationen deaktivieren",
            (6, "Turn off page transitions, nav rail slides, shimmer & modal animations in launcher") => "ページ遷移、ナビゲーションスライド、シマー、モーダルアニメーションをオフ",
            (7, "Turn off page transitions, nav rail slides, shimmer & modal animations in launcher") => "关闭启动器中的页面过渡、导航栏滑动、闪烁和弹窗动画",
            (2, "PROFILES, WORKER THREADS & STORAGE") => "PERFIS, THREADS DE TRABALHO E ARMAZENAMENTO",
            (3, "PROFILES, WORKER THREADS & STORAGE") => "PROFILS, THREADS DE TRAVAIL ET STOCKAGE",
            (4, "PROFILES, WORKER THREADS & STORAGE") => "PROFILI, THREAD DI LAVORO E ARCHIVIAZIONE",
            (5, "PROFILES, WORKER THREADS & STORAGE") => "PROFILE, WORKER-THREADS UND SPEICHER",
            (6, "PROFILES, WORKER THREADS & STORAGE") => "プロファイル、ワーカースレッド、ストレージ",
            (7, "PROFILES, WORKER THREADS & STORAGE") => "配置文件、工作线程与存储",
            (2, "Isolated game profiles, CPU worker threads, RAM cache & direct server launch") => "Perfis de jogo isolados, threads de CPU, cache RAM e inicialização direta de servidor",
            (3, "Isolated game profiles, CPU worker threads, RAM cache & direct server launch") => "Profils de jeu isolés, threads CPU, cache RAM et lancement direct du serveur",
            (4, "Isolated game profiles, CPU worker threads, RAM cache & direct server launch") => "Profili di gioco isolati, thread CPU, cache RAM e avvio diretto del server",
            (5, "Isolated game profiles, CPU worker threads, RAM cache & direct server launch") => "Getrennte Spielprofile, CPU-Worker-Threads, RAM-Cache und direkter Serverstart",
            (6, "Isolated game profiles, CPU worker threads, RAM cache & direct server launch") => "独立したゲームプロファイル、CPUワーカースレッド、RAMキャッシュ、サーバー直接起動",
            (7, "Isolated game profiles, CPU worker threads, RAM cache & direct server launch") => "独立游戏配置文件、CPU 工作线程、RAM 缓存和直接启动服务器",
            (2, "Active game profile") => "Perfil de jogo ativo",
            (3, "Active game profile") => "Profil de jeu actif",
            (4, "Active game profile") => "Profilo di gioco attivo",
            (5, "Active game profile") => "Aktives Spielprofil",
            (6, "Active game profile") => "アクティブなゲームプロファイル",
            (7, "Active game profile") => "当前游戏配置文件",
            (2, "Each profile isolates its own worlds, mods and options") => "Cada perfil mantém seus próprios mundos, mods e opções separados",
            (3, "Each profile isolates its own worlds, mods and options") => "Chaque profil possède ses propres mondes, mods et options",
            (4, "Each profile isolates its own worlds, mods and options") => "Ogni profilo mantiene separati mondi, mod e opzioni",
            (5, "Each profile isolates its own worlds, mods and options") => "Jedes Profil hat eigene Welten, Mods und Optionen",
            (6, "Each profile isolates its own worlds, mods and options") => "各プロファイルでワールド、MOD、設定を分離",
            (7, "Each profile isolates its own worlds, mods and options") => "每个配置文件独立保存自己的世界、模组和选项",
            (2, "Input host mode") => "Modo do dispositivo de entrada",
            (3, "Input host mode") => "Mode du périphérique d’entrée",
            (4, "Input host mode") => "Modalità dispositivo di input",
            (5, "Input host mode") => "Eingabegerätemodus",
            (6, "Input host mode") => "入力デバイスモード",
            (7, "Input host mode") => "输入设备模式",
            (2, "Switch between touchscreen HUD and physical mouse/keyboard") => "Alternar entre HUD touchscreen e mouse/teclado físico",
            (3, "Switch between touchscreen HUD and physical mouse/keyboard") => "Basculer entre le HUD tactile et la souris/clavier physiques",
            (4, "Switch between touchscreen HUD and physical mouse/keyboard") => "Passa tra HUD touch e mouse/tastiera fisici",
            (5, "Switch between touchscreen HUD and physical mouse/keyboard") => "Zwischen Touchscreen-HUD und physischer Maus/Tastatur wechseln",
            (6, "Switch between touchscreen HUD and physical mouse/keyboard") => "タッチHUDと物理マウス／キーボードを切り替え",
            (7, "Switch between touchscreen HUD and physical mouse/keyboard") => "在触屏 HUD 与实体鼠标/键盘之间切换",
            (2, "Chunk worker thread ceiling") => "Limite de threads de chunks",
            (3, "Chunk worker thread ceiling") => "Limite de threads de chunks",
            (4, "Chunk worker thread ceiling") => "Limite thread di elaborazione chunk",
            (5, "Chunk worker thread ceiling") => "Maximale Chunk-Worker-Threads",
            (6, "Chunk worker thread ceiling") => "チャンク処理スレッド上限",
            (7, "Chunk worker thread ceiling") => "区块工作线程上限",
            (2, "Background worldgen and chunk meshing worker limit") => "Limite de workers em segundo plano para geração de mundo e montagem de chunks",
            (3, "Background worldgen and chunk meshing worker limit") => "Limite des threads en arrière-plan pour la génération du monde et le maillage des chunks",
            (4, "Background worldgen and chunk meshing worker limit") => "Limite worker in background per generazione mondo e mesh chunk",
            (5, "Background worldgen and chunk meshing worker limit") => "Limit für Hintergrund-Worker zur Weltgenerierung und Chunk-Vermessung",
            (6, "Background worldgen and chunk meshing worker limit") => "ワールド生成とチャンクメッシュのバックグラウンド処理上限",
            (7, "Background worldgen and chunk meshing worker limit") => "后台世界生成和区块网格工作线程限制",
            (2, "Reusable RAM cache budget") => "Orçamento de cache RAM reutilizável",
            (3, "Reusable RAM cache budget") => "Budget du cache RAM réutilisable",
            (4, "Reusable RAM cache budget") => "Budget cache RAM riutilizzabile",
            (5, "Reusable RAM cache budget") => "Budget für wiederverwendbaren RAM-Cache",
            (6, "Reusable RAM cache budget") => "再利用可能なRAMキャッシュ容量",
            (7, "Reusable RAM cache budget") => "可复用 RAM 缓存预算",
            (2, "Pooled audio & mesh buffer cache ceiling") => "Limite do cache compartilhado de áudio e buffers de malha",
            (3, "Pooled audio & mesh buffer cache ceiling") => "Limite du cache mutualisé des tampons audio et de maillage",
            (4, "Pooled audio & mesh buffer cache ceiling") => "Limite cache condivisa buffer audio e mesh",
            (5, "Pooled audio & mesh buffer cache ceiling") => "Maximaler gemeinsamer Audio- und Mesh-Puffer-Cache",
            (6, "Pooled audio & mesh buffer cache ceiling") => "共有オーディオ・メッシュバッファキャッシュ上限",
            (7, "Pooled audio & mesh buffer cache ceiling") => "音频与网格缓冲池缓存上限",
            (2, "Quick-join server address") => "Endereço do servidor de conexão rápida",
            (3, "Quick-join server address") => "Adresse du serveur de connexion rapide",
            (4, "Quick-join server address") => "Indirizzo server accesso rapido",
            (5, "Quick-join server address") => "Schnellbeitritts-Serveradresse",
            (6, "Quick-join server address") => "クイック接続サーバーアドレス",
            (7, "Quick-join server address") => "快速加入服务器地址",
            (2, "Optional server IP:port to connect immediately on Play") => "IP:porta opcional para conectar ao tocar em Jogar",
            (3, "Optional server IP:port to connect immediately on Play") => "IP:port facultative pour se connecter dès l’appui sur Jouer",
            (4, "Optional server IP:port to connect immediately on Play") => "IP:porta opzionale per connettersi subito premendo Gioca",
            (5, "Optional server IP:port to connect immediately on Play") => "Optionale Server-IP:Port für sofortige Verbindung beim Spielen",
            (6, "Optional server IP:port to connect immediately on Play") => "プレイを押すとすぐ接続する任意のサーバーIP:ポート",
            (7, "Optional server IP:port to connect immediately on Play") => "点击开始游戏后立即连接的可选服务器 IP:端口",
            (2, "SERVER IP") => "IP DO SERVIDOR",
            (3, "SERVER IP") => "IP DU SERVEUR",
            (4, "SERVER IP") => "IP SERVER",
            (5, "SERVER IP") => "SERVER-IP",
            (6, "SERVER IP") => "サーバーIP",
            (7, "SERVER IP") => "服务器 IP",
            (2, "Solid BG") => "Fundo sólido",
            (3, "Solid BG") => "Fond uni",
            (4, "Solid BG") => "Sfondo pieno",
            (5, "Solid BG") => "Einfarbiger Hintergrund",
            (6, "Solid BG") => "単色背景",
            (7, "Solid BG") => "纯色背景",
            (2, "Gradient BG") => "Fundo em gradiente",
            (3, "Gradient BG") => "Fond dégradé",
            (4, "Gradient BG") => "Sfondo sfumato",
            (5, "Gradient BG") => "Verlaufshintergrund",
            (6, "Gradient BG") => "グラデーション背景",
            (7, "Gradient BG") => "渐变背景",
            (2, "PRESET THEMES") => "TEMAS PREDEFINIDOS",
            (3, "PRESET THEMES") => "THÈMES PRÉDÉFINIS",
            (4, "PRESET THEMES") => "TEMI PREDEFINITI",
            (5, "PRESET THEMES") => "VORDEFINIERTE DESIGNS",
            (6, "PRESET THEMES") => "プリセットテーマ",
            (7, "PRESET THEMES") => "预设主题",
            (2, "CUSTOM ACCENT COLOR") => "COR DE DESTAQUE PERSONALIZADA",
            (3, "CUSTOM ACCENT COLOR") => "COULEUR D’ACCENT PERSONNALISÉE",
            (4, "CUSTOM ACCENT COLOR") => "COLORE ACCENTO PERSONALIZZATO",
            (5, "CUSTOM ACCENT COLOR") => "BENUTZERDEFINIERTE AKZENTFARBE",
            (6, "CUSTOM ACCENT COLOR") => "カスタムアクセントカラー",
            (7, "CUSTOM ACCENT COLOR") => "自定义强调色",
            (2, "ACCENT HEX") => "HEX DA COR DE DESTAQUE",
            (3, "ACCENT HEX") => "HEX DE LA COULEUR D’ACCENT",
            (4, "ACCENT HEX") => "HEX COLORE ACCENTO",
            (5, "ACCENT HEX") => "AKZENTFARBE HEX",
            (6, "ACCENT HEX") => "アクセントカラーHEX",
            (7, "ACCENT HEX") => "强调色 HEX",
            (2, "CUSTOM SOLID BACKGROUND & SURFACE COLORS") => "CORES PERSONALIZADAS DE FUNDO E SUPERFÍCIE",
            (3, "CUSTOM SOLID BACKGROUND & SURFACE COLORS") => "COULEURS PERSONNALISÉES DE FOND ET DE SURFACE",
            (4, "CUSTOM SOLID BACKGROUND & SURFACE COLORS") => "COLORI PERSONALIZZATI DI SFONDO E SUPERFICIE",
            (5, "CUSTOM SOLID BACKGROUND & SURFACE COLORS") => "BENUTZERDEFINIERTE HINTERGRUND- UND OBERFLÄCHENFARBEN",
            (6, "CUSTOM SOLID BACKGROUND & SURFACE COLORS") => "カスタム背景色・サーフェス色",
            (7, "CUSTOM SOLID BACKGROUND & SURFACE COLORS") => "自定义背景和表面颜色",
            (2, "BG HEX") => "HEX DO FUNDO",
            (3, "BG HEX") => "HEX DU FOND",
            (4, "BG HEX") => "HEX SFONDO",
            (5, "BG HEX") => "HINTERGRUND HEX",
            (6, "BG HEX") => "背景HEX",
            (7, "BG HEX") => "背景 HEX",
            (2, "CARD HEX") => "HEX DO CARTÃO",
            (3, "CARD HEX") => "HEX DE LA CARTE",
            (4, "CARD HEX") => "HEX SCHEDA",
            (5, "CARD HEX") => "KARTEN HEX",
            (6, "CARD HEX") => "カードHEX",
            (7, "CARD HEX") => "卡片 HEX",
            (2, "CUSTOM GRADIENT DIRECTION & COLOR STOPS") => "DIREÇÃO DO GRADIENTE E PONTOS DE COR PERSONALIZADOS",
            (3, "CUSTOM GRADIENT DIRECTION & COLOR STOPS") => "DIRECTION DU DÉGRADÉ ET POINTS DE COULEUR PERSONNALISÉS",
            (4, "CUSTOM GRADIENT DIRECTION & COLOR STOPS") => "DIREZIONE GRADIENTE E INTERRUZIONI COLORE PERSONALIZZATE",
            (5, "CUSTOM GRADIENT DIRECTION & COLOR STOPS") => "BENUTZERDEFINIERTE VERLAUFSRICHTUNG UND FARBPUNKTE",
            (6, "CUSTOM GRADIENT DIRECTION & COLOR STOPS") => "カスタムグラデーション方向とカラーストップ",
            (7, "CUSTOM GRADIENT DIRECTION & COLOR STOPS") => "自定义渐变方向和颜色节点",
            (2, "Stop 1") => "Ponto 1",
            (3, "Stop 1") => "Point 1",
            (4, "Stop 1") => "Punto 1",
            (5, "Stop 1") => "Stopp 1",
            (6, "Stop 1") => "ストップ1",
            (7, "Stop 1") => "色标 1",
            (2, "Mid Stop") => "Ponto intermediário",
            (3, "Mid Stop") => "Point intermédiaire",
            (4, "Mid Stop") => "Punto intermedio",
            (5, "Mid Stop") => "Mittlerer Stopp",
            (6, "Mid Stop") => "中間ストップ",
            (7, "Mid Stop") => "中间色标",
            (2, "Mid (Off)") => "Meio (desativado)",
            (3, "Mid (Off)") => "Milieu (désactivé)",
            (4, "Mid (Off)") => "Centro (disattivato)",
            (5, "Mid (Off)") => "Mitte (aus)",
            (6, "Mid (Off)") => "中間（オフ）",
            (7, "Mid (Off)") => "中间（关闭）",
            (2, "End Stop") => "Ponto final",
            (3, "End Stop") => "Point final",
            (4, "End Stop") => "Punto finale",
            (5, "End Stop") => "Endpunkt",
            (6, "End Stop") => "終了ストップ",
            (7, "End Stop") => "结束色标",
            (2, "3-Stop Gradient: Enabled") => "Gradiente de 3 pontos: ativado",
            (3, "3-Stop Gradient: Enabled") => "Dégradé à 3 points : activé",
            (4, "3-Stop Gradient: Enabled") => "Gradiente a 3 punti: attivo",
            (5, "3-Stop Gradient: Enabled") => "3-Punkt-Verlauf: aktiviert",
            (6, "3-Stop Gradient: Enabled") => "3点グラデーション：有効",
            (7, "3-Stop Gradient: Enabled") => "三段渐变：已启用",
            (2, "2-Stop Gradient (Tap for 3)") => "Gradiente de 2 pontos (toque para 3)",
            (3, "2-Stop Gradient (Tap for 3)") => "Dégradé à 2 points (appuyer pour 3)",
            (4, "2-Stop Gradient (Tap for 3)") => "Gradiente a 2 punti (tocca per 3)",
            (5, "2-Stop Gradient (Tap for 3)") => "2-Punkt-Verlauf (tippen für 3)",
            (6, "2-Stop Gradient (Tap for 3)") => "2点グラデーション（タップで3点）",
            (7, "2-Stop Gradient (Tap for 3)") => "两段渐变（点击切换为三段）",
            (2, "Customize MCPE controls with exact Minecraft sprites, size, opacity & alignment") => "Personalize os controles MCPE com sprites originais do Minecraft, tamanho, opacidade e alinhamento",
            (3, "Customize MCPE controls with exact Minecraft sprites, size, opacity & alignment") => "Personnalisez les commandes MCPE avec les sprites Minecraft exacts, la taille, l’opacité et l’alignement",
            (4, "Customize MCPE controls with exact Minecraft sprites, size, opacity & alignment") => "Personalizza i controlli MCPE con sprite Minecraft originali, dimensioni, opacità e allineamento",
            (5, "Customize MCPE controls with exact Minecraft sprites, size, opacity & alignment") => "MCPE-Steuerung mit originalen Minecraft-Sprites, Größe, Deckkraft und Ausrichtung anpassen",
            (6, "Customize MCPE controls with exact Minecraft sprites, size, opacity & alignment") => "Minecraftのスプライト、サイズ、不透明度、配置でMCPE操作をカスタマイズ",
            (7, "Customize MCPE controls with exact Minecraft sprites, size, opacity & alignment") => "使用 Minecraft 原版精灵图、自定义大小、不透明度和对齐方式来调整 MCPE 控制",
            (2, "Customize GoyControl buttons, custom keys, toggle, swipe & pass-through") => "Personalize botões GoyControl, teclas, alternância, deslize e passagem de entrada",
            (3, "Customize GoyControl buttons, custom keys, toggle, swipe & pass-through") => "Personnalisez les boutons GoyControl, touches, bascule, glissement et transmission",
            (4, "Customize GoyControl buttons, custom keys, toggle, swipe & pass-through") => "Personalizza pulsanti GoyControl, tasti, toggle, swipe e passthrough",
            (5, "Customize GoyControl buttons, custom keys, toggle, swipe & pass-through") => "GoyControl-Schaltflächen, Tasten, Umschalten, Wischen und Durchreichen anpassen",
            (6, "Customize GoyControl buttons, custom keys, toggle, swipe & pass-through") => "GoyControlボタン、キー、切替、スワイプ、パススルーを設定",
            (7, "Customize GoyControl buttons, custom keys, toggle, swipe & pass-through") => "自定义 GoyControl 按钮、按键、切换、滑动和透传",
            (2, "Typing Name...") => "Digitando nome...",
            (3, "Typing Name...") => "Saisie du nom...",
            (4, "Typing Name...") => "Inserimento nome...",
            (5, "Typing Name...") => "Name wird eingegeben...",
            (6, "Typing Name...") => "名前を入力中...",
            (7, "Typing Name...") => "正在输入名称...",
            (2, "Typing Desc...") => "Digitando descrição...",
            (3, "Typing Desc...") => "Saisie de la description...",
            (4, "Typing Desc...") => "Inserimento descrizione...",
            (5, "Typing Desc...") => "Beschreibung wird eingegeben...",
            (6, "Typing Desc...") => "説明を入力中...",
            (7, "Typing Desc...") => "正在输入描述...",
            (2, "Copy Preset") => "Copiar predefinição",
            (3, "Copy Preset") => "Copier le préréglage",
            (4, "Copy Preset") => "Copia preset",
            (5, "Copy Preset") => "Voreinstellung kopieren",
            (6, "Copy Preset") => "プリセットをコピー",
            (7, "Copy Preset") => "复制预设",
            (2, "Default layout is protected and cannot be renamed or overwritten; use Copy Preset") => "O layout padrão é protegido e não pode ser renomeado ou substituído; use Copiar predefinição",
            (3, "Default layout is protected and cannot be renamed or overwritten; use Copy Preset") => "La disposition par défaut est protégée et ne peut être renommée ni remplacée ; utilisez Copier le préréglage",
            (4, "Default layout is protected and cannot be renamed or overwritten; use Copy Preset") => "Il layout predefinito è protetto e non può essere rinominato o sovrascritto; usa Copia preset",
            (5, "Default layout is protected and cannot be renamed or overwritten; use Copy Preset") => "Das Standardlayout ist geschützt und kann nicht umbenannt oder überschrieben werden; Voreinstellung kopieren verwenden",
            (6, "Default layout is protected and cannot be renamed or overwritten; use Copy Preset") => "デフォルト配置は保護され、名前変更や上書きはできません。「プリセットをコピー」を使用してください",
            (7, "Default layout is protected and cannot be renamed or overwritten; use Copy Preset") => "默认布局受保护，无法重命名或覆盖；请使用“复制预设”",
            (2, "Pencil / Edit: rename or update description of the selected user preset") => "Lápis / Editar: renomeia ou atualiza a descrição da predefinição selecionada",
            (3, "Pencil / Edit: rename or update description of the selected user preset") => "Crayon / Modifier : renommer ou modifier la description du préréglage sélectionné",
            (4, "Pencil / Edit: rename or update description of the selected user preset") => "Matita / Modifica: rinomina o aggiorna la descrizione del preset selezionato",
            (5, "Pencil / Edit: rename or update description of the selected user preset") => "Stift / Bearbeiten: ausgewählte Benutzervoreinstellung umbenennen oder Beschreibung ändern",
            (6, "Pencil / Edit: rename or update description of the selected user preset") => "鉛筆／編集：選択したユーザープリセットの名前や説明を変更",
            (7, "Pencil / Edit: rename or update description of the selected user preset") => "铅笔 / 编辑：重命名所选用户预设或更新其描述",
            (2, "Edit (Pencil)") => "Editar (lápis)",
            (3, "Edit (Pencil)") => "Modifier (crayon)",
            (4, "Edit (Pencil)") => "Modifica (matita)",
            (5, "Edit (Pencil)") => "Bearbeiten (Stift)",
            (6, "Edit (Pencil)") => "編集（鉛筆）",
            (7, "Edit (Pencil)") => "编辑（铅笔）",
            (2, "LAYOUT EDITOR & PRESET PROFILES") => "EDITOR DE LAYOUT E PERFIS PREDEFINIDOS",
            (3, "LAYOUT EDITOR & PRESET PROFILES") => "ÉDITEUR DE DISPOSITION ET PROFILS PRÉDÉFINIS",
            (4, "LAYOUT EDITOR & PRESET PROFILES") => "EDITOR LAYOUT E PROFILI PRESET",
            (5, "LAYOUT EDITOR & PRESET PROFILES") => "LAYOUT-EDITOR UND VOREINSTELLUNGSPROFILE",
            (6, "LAYOUT EDITOR & PRESET PROFILES") => "レイアウトエディターとプリセットプロファイル",
            (7, "LAYOUT EDITOR & PRESET PROFILES") => "布局编辑器与预设配置文件",
            (2, "Visual HUD canvas editor, multi-profile switcher, duplication & JSON export") => "Editor visual do HUD, alternador de vários perfis, duplicação e exportação JSON",
            (3, "Visual HUD canvas editor, multi-profile switcher, duplication & JSON export") => "Éditeur visuel du HUD, sélecteur multi-profils, duplication et export JSON",
            (4, "Visual HUD canvas editor, multi-profile switcher, duplication & JSON export") => "Editor visuale HUD, selettore multiprofilo, duplicazione ed esportazione JSON",
            (5, "Visual HUD canvas editor, multi-profile switcher, duplication & JSON export") => "Visueller HUD-Canvas-Editor, Mehrprofil-Umschalter, Duplizieren und JSON-Export",
            (6, "Visual HUD canvas editor, multi-profile switcher, duplication & JSON export") => "HUDキャンバス編集、複数プロファイル切替、複製、JSONエクスポート",
            (7, "Visual HUD canvas editor, multi-profile switcher, duplication & JSON export") => "可视化 HUD 画布编辑器、多配置文件切换、复制和 JSON 导出",
            (2, "Customize Controls") => "Personalizar controles",
            (3, "Customize Controls") => "Personnaliser les commandes",
            (4, "Customize Controls") => "Personalizza controlli",
            (5, "Customize Controls") => "Steuerung anpassen",
            (6, "Customize Controls") => "操作をカスタマイズ",
            (7, "Customize Controls") => "自定义控制",
            (2, "Duplicate selected layout into a new independent preset with custom name & description") => "Duplica o layout selecionado como uma nova predefinição independente com nome e descrição próprios",
            (3, "Duplicate selected layout into a new independent preset with custom name & description") => "Dupliquer la disposition sélectionnée dans un nouveau préréglage indépendant avec un nom et une description personnalisés",
            (4, "Duplicate selected layout into a new independent preset with custom name & description") => "Duplica il layout selezionato in un nuovo preset indipendente con nome e descrizione personalizzati",
            (5, "Duplicate selected layout into a new independent preset with custom name & description") => "Ausgewähltes Layout als neue unabhängige Voreinstellung mit eigenem Namen und Beschreibung duplizieren",
            (6, "Duplicate selected layout into a new independent preset with custom name & description") => "選択した配置を独自の名前と説明を持つ新しいプリセットとして複製",
            (7, "Duplicate selected layout into a new independent preset with custom name & description") => "将所选布局复制为具有自定义名称和描述的独立新预设",
            (2, "PRESET NAME") => "NOME DA PREDEFINIÇÃO",
            (3, "PRESET NAME") => "NOM DU PRÉRÉGLAGE",
            (4, "PRESET NAME") => "NOME PRESET",
            (5, "PRESET NAME") => "VOREINSTELLUNGSNAME",
            (6, "PRESET NAME") => "プリセット名",
            (7, "PRESET NAME") => "预设名称",
            (2, "Enter preset name") => "Digite o nome da predefinição",
            (3, "Enter preset name") => "Saisir le nom du préréglage",
            (4, "Enter preset name") => "Inserisci nome preset",
            (5, "Enter preset name") => "Voreinstellungsnamen eingeben",
            (6, "Enter preset name") => "プリセット名を入力",
            (7, "Enter preset name") => "输入预设名称",
            (2, "Enter preset description") => "Digite a descrição da predefinição",
            (3, "Enter preset description") => "Saisir la description du préréglage",
            (4, "Enter preset description") => "Inserisci descrizione preset",
            (5, "Enter preset description") => "Voreinstellungsbeschreibung eingeben",
            (6, "Enter preset description") => "プリセットの説明を入力",
            (7, "Enter preset description") => "输入预设描述",
            (2, "Export Active Control Preset") => "Exportar predefinição de controles ativa",
            (3, "Export Active Control Preset") => "Exporter le préréglage de commandes actif",
            (4, "Export Active Control Preset") => "Esporta preset controlli attivo",
            (5, "Export Active Control Preset") => "Aktive Steuerungsvoreinstellung exportieren",
            (6, "Export Active Control Preset") => "現在の操作プリセットをエクスポート",
            (7, "Export Active Control Preset") => "导出当前控制预设",
            (2, "Export current layout JSON to Horizon Reports & controls folder") => "Exporta o JSON do layout atual para a pasta Horizon Reports/controls",
            (3, "Export current layout JSON to Horizon Reports & controls folder") => "Exporter le JSON de la disposition actuelle dans le dossier Horizon Reports/controls",
            (4, "Export current layout JSON to Horizon Reports & controls folder") => "Esporta il JSON del layout corrente nella cartella Horizon Reports/controls",
            (5, "Export current layout JSON to Horizon Reports & controls folder") => "Aktuelles Layout-JSON in den Ordner Horizon Reports/controls exportieren",
            (6, "Export current layout JSON to Horizon Reports & controls folder") => "現在のレイアウトJSONをHorizon Reports/controlsフォルダーに出力",
            (7, "Export current layout JSON to Horizon Reports & controls folder") => "将当前布局 JSON 导出到 Horizon Reports/controls 文件夹",
            (2, "Export JSON") => "Exportar JSON",
            (3, "Export JSON") => "Exporter JSON",
            (4, "Export JSON") => "Esporta JSON",
            (5, "Export JSON") => "JSON exportieren",
            (6, "Export JSON") => "JSONをエクスポート",
            (7, "Export JSON") => "导出 JSON",
            (2, "CAMERA LOOK & AIMING SENSITIVITY") => "CÂMERA E SENSIBILIDADE DE MIRA",
            (3, "CAMERA LOOK & AIMING SENSITIVITY") => "CAMÉRA ET SENSIBILITÉ DE VISÉE",
            (4, "CAMERA LOOK & AIMING SENSITIVITY") => "VISUALE CAMERA E SENSIBILITÀ MIRA",
            (5, "CAMERA LOOK & AIMING SENSITIVITY") => "KAMERAANSICHT UND ZIELSENSITIVITÄT",
            (6, "CAMERA LOOK & AIMING SENSITIVITY") => "カメラ視点と照準感度",
            (7, "CAMERA LOOK & AIMING SENSITIVITY") => "摄像机视角与瞄准灵敏度",
            (2, "Touch swipe responsiveness, 3D look multiplier, Y-axis inversion & crosshair mode") => "Resposta ao deslize, multiplicador de visão 3D, inversão do eixo Y e modo de mira",
            (3, "Touch swipe responsiveness, 3D look multiplier, Y-axis inversion & crosshair mode") => "Réactivité du glissement tactile, multiplicateur de vue 3D, inversion de l’axe Y et mode réticule",
            (4, "Touch swipe responsiveness, 3D look multiplier, Y-axis inversion & crosshair mode") => "Reattività swipe, moltiplicatore visuale 3D, inversione asse Y e modalità mirino",
            (5, "Touch swipe responsiveness, 3D look multiplier, Y-axis inversion & crosshair mode") => "Reaktion auf Touch-Wischen, 3D-Blickmultiplikator, Y-Achsen-Umkehr und Fadenkreuzmodus",
            (6, "Touch swipe responsiveness, 3D look multiplier, Y-axis inversion & crosshair mode") => "タッチスワイプ応答、3D視点倍率、Y軸反転、照準モード",
            (7, "Touch swipe responsiveness, 3D look multiplier, Y-axis inversion & crosshair mode") => "触控滑动响应、3D 视角倍率、Y 轴反转和准星模式",
            (2, "Sensitivity (Touch Look Speed)") => "Sensibilidade (velocidade da visão tátil)",
            (3, "Sensitivity (Touch Look Speed)") => "Sensibilité (vitesse de vue tactile)",
            (4, "Sensitivity (Touch Look Speed)") => "Sensibilità (velocità visuale touch)",
            (5, "Sensitivity (Touch Look Speed)") => "Empfindlichkeit (Touch-Blickgeschwindigkeit)",
            (6, "Sensitivity (Touch Look Speed)") => "感度（タッチ視点速度）",
            (7, "Sensitivity (Touch Look Speed)") => "灵敏度（触控视角速度）",
            (2, "Direct finger drag camera rotation speed multiplier") => "Multiplicador da velocidade de rotação da câmera ao arrastar o dedo",
            (3, "Direct finger drag camera rotation speed multiplier") => "Multiplicateur de vitesse de rotation de la caméra par glissement du doigt",
            (4, "Direct finger drag camera rotation speed multiplier") => "Moltiplicatore velocità rotazione camera trascinando il dito",
            (5, "Direct finger drag camera rotation speed multiplier") => "Multiplikator der Kameradrehgeschwindigkeit beim Ziehen mit dem Finger",
            (6, "Direct finger drag camera rotation speed multiplier") => "指でドラッグしたときのカメラ回転速度倍率",
            (7, "Direct finger drag camera rotation speed multiplier") => "手指拖动时的摄像机旋转速度倍率",
            (2, "3D Camera Base Sensitivity") => "Sensibilidade base da câmera 3D",
            (3, "3D Camera Base Sensitivity") => "Sensibilité de base de la caméra 3D",
            (4, "3D Camera Base Sensitivity") => "Sensibilità base telecamera 3D",
            (5, "3D Camera Base Sensitivity") => "3D-Kamera-Basisempfindlichkeit",
            (6, "3D Camera Base Sensitivity") => "3Dカメラ基本感度",
            (7, "3D Camera Base Sensitivity") => "3D 摄像机基础灵敏度",
            (2, "Base in-game 3D look sensitivity stored in options.txt") => "Sensibilidade base da visão 3D no jogo, salva em options.txt",
            (3, "Base in-game 3D look sensitivity stored in options.txt") => "Sensibilité de vue 3D de base en jeu enregistrée dans options.txt",
            (4, "Base in-game 3D look sensitivity stored in options.txt") => "Sensibilità base visuale 3D in gioco salvata in options.txt",
            (5, "Base in-game 3D look sensitivity stored in options.txt") => "Im Spiel gespeicherte 3D-Blickempfindlichkeit in options.txt",
            (6, "Base in-game 3D look sensitivity stored in options.txt") => "options.txtに保存されるゲーム内3D視点の基本感度",
            (7, "Base in-game 3D look sensitivity stored in options.txt") => "保存在 options.txt 中的游戏内 3D 视角基础灵敏度",
            (2, "Invert Y-Axis") => "Inverter eixo Y",
            (3, "Invert Y-Axis") => "Inverser l’axe Y",
            (4, "Invert Y-Axis") => "Inverti asse Y",
            (5, "Invert Y-Axis") => "Y-Achse umkehren",
            (6, "Invert Y-Axis") => "Y軸を反転",
            (7, "Invert Y-Axis") => "反转 Y 轴",
            (2, "Inverts vertical camera look direction for touch and mouse") => "Inverte a direção vertical da câmera para toque e mouse",
            (3, "Inverts vertical camera look direction for touch and mouse") => "Inverse la direction verticale de la caméra pour le tactile et la souris",
            (4, "Inverts vertical camera look direction for touch and mouse") => "Inverte la direzione verticale della telecamera per touch e mouse",
            (5, "Inverts vertical camera look direction for touch and mouse") => "Kehrt die vertikale Kamerablickrichtung für Touch und Maus um",
            (6, "Inverts vertical camera look direction for touch and mouse") => "タッチとマウスのカメラ垂直方向を反転",
            (7, "Inverts vertical camera look direction for touch and mouse") => "反转触控和鼠标的垂直摄像机视角方向",
            (2, "Split Touch (Aim & Look)") => "Separar toque (mirar e olhar)",
            (3, "Split Touch (Aim & Look)") => "Séparer le tactile (viser et regarder)",
            (4, "Split Touch (Aim & Look)") => "Touch separato (mira e visuale)",
            (5, "Split Touch (Aim & Look)") => "Getrennte Touch-Steuerung (Zielen und Blick)",
            (6, "Split Touch (Aim & Look)") => "タッチ分離（照準と視点）",
            (7, "Split Touch (Aim & Look)") => "分离触控（瞄准与视角）",
            (2, "Separates aiming and camera look with center crosshair") => "Separa a mira e a visão da câmera com uma mira central",
            (3, "Separates aiming and camera look with center crosshair") => "Sépare la visée et la vue de la caméra avec un réticule central",
            (4, "Separates aiming and camera look with center crosshair") => "Separa mira e visuale camera con mirino centrale",
            (5, "Separates aiming and camera look with center crosshair") => "Trennt Zielen und Kamerablick mit zentralem Fadenkreuz",
            (6, "Separates aiming and camera look with center crosshair") => "中央照準を使って照準操作とカメラ視点を分離",
            (7, "Separates aiming and camera look with center crosshair") => "使用中央准星分离瞄准和摄像机视角",
            (2, "MOVEMENT, HUD SCALE & ERGONOMICS") => "MOVIMENTO, ESCALA DO HUD E ERGONOMIA",
            (3, "MOVEMENT, HUD SCALE & ERGONOMICS") => "MOUVEMENT, ÉCHELLE DU HUD ET ERGONOMIE",
            (4, "MOVEMENT, HUD SCALE & ERGONOMICS") => "MOVIMENTO, SCALA HUD ED ERGONOMIA",
            (5, "MOVEMENT, HUD SCALE & ERGONOMICS") => "BEWEGUNG, HUD-SKALIERUNG UND ERGONOMIE",
            (6, "MOVEMENT, HUD SCALE & ERGONOMICS") => "移動、HUDスケール、人間工学",
            (7, "MOVEMENT, HUD SCALE & ERGONOMICS") => "移动、HUD 缩放与人体工学",
            (2, "On-screen button scale, thumbstick vs D-Pad, active touch zone & haptics") => "Escala dos botões na tela, joystick ou direcional, zona tátil e vibração",
            (3, "On-screen button scale, thumbstick vs D-Pad, active touch zone & haptics") => "Échelle des boutons à l’écran, joystick ou croix directionnelle, zone tactile et retour haptique",
            (4, "On-screen button scale, thumbstick vs D-Pad, active touch zone & haptics") => "Scala pulsanti, joystick o D-pad, zona touch e feedback aptico",
            (5, "On-screen button scale, thumbstick vs D-Pad, active touch zone & haptics") => "Bildschirmtastengröße, Thumbstick oder Steuerkreuz, Touchzone und haptisches Feedback",
            (6, "On-screen button scale, thumbstick vs D-Pad, active touch zone & haptics") => "画面ボタンサイズ、スティック／十字キー、タッチ領域、触覚",
            (7, "On-screen button scale, thumbstick vs D-Pad, active touch zone & haptics") => "屏幕按钮缩放、摇杆或方向键、触控区域和触觉反馈",
            (2, "HUD Button Scale") => "Escala dos botões do HUD",
            (3, "HUD Button Scale") => "Échelle des boutons du HUD",
            (4, "HUD Button Scale") => "Scala pulsanti HUD",
            (5, "HUD Button Scale") => "HUD-Schaltflächengröße",
            (6, "HUD Button Scale") => "HUDボタンの大きさ",
            (7, "HUD Button Scale") => "HUD 按钮缩放",
            (2, "Global size multiplier for on-screen touch buttons") => "Multiplicador global do tamanho dos botões táteis",
            (3, "Global size multiplier for on-screen touch buttons") => "Multiplicateur global de taille des boutons tactiles à l’écran",
            (4, "Global size multiplier for on-screen touch buttons") => "Moltiplicatore globale dimensione pulsanti touch",
            (5, "Global size multiplier for on-screen touch buttons") => "Globaler Größenmultiplikator für Touch-Schaltflächen",
            (6, "Global size multiplier for on-screen touch buttons") => "画面タッチボタンの全体サイズ倍率",
            (7, "Global size multiplier for on-screen touch buttons") => "屏幕触控按钮的全局尺寸倍率",
            (2, "Movement Control Scheme") => "Esquema de controle de movimento",
            (3, "Movement Control Scheme") => "Schéma de commande des déplacements",
            (4, "Movement Control Scheme") => "Schema controlli movimento",
            (5, "Movement Control Scheme") => "Bewegungssteuerungsschema",
            (6, "Movement Control Scheme") => "移動操作方式",
            (7, "Movement Control Scheme") => "移动控制方案",
            (2, "Switch between classic D-Pad buttons and analog thumb joystick") => "Alterna entre os botões direcionais clássicos e o joystick analógico",
            (3, "Switch between classic D-Pad buttons and analog thumb joystick") => "Basculer entre les boutons directionnels classiques et le joystick analogique",
            (4, "Switch between classic D-Pad buttons and analog thumb joystick") => "Passa tra pulsanti D-pad classici e joystick analogico",
            (5, "Switch between classic D-Pad buttons and analog thumb joystick") => "Zwischen klassischem Steuerkreuz und analogem Daumenstick wechseln",
            (6, "Switch between classic D-Pad buttons and analog thumb joystick") => "従来の十字キーとアナログスティックを切り替え",
            (7, "Switch between classic D-Pad buttons and analog thumb joystick") => "在经典方向键和模拟摇杆之间切换",
            (2, "Joystick Active Touch Zone") => "Zona tátil ativa do joystick",
            (3, "Joystick Active Touch Zone") => "Zone tactile active du joystick",
            (4, "Joystick Active Touch Zone") => "Zona touch attiva joystick",
            (5, "Joystick Active Touch Zone") => "Aktive Touchzone des Joysticks",
            (6, "Joystick Active Touch Zone") => "ジョイスティックの有効タッチ領域",
            (7, "Joystick Active Touch Zone") => "摇杆活动触控区域",
            (2, "Choose Follow Finger, Mid-Bottom Left, Right Side, or Fixed origin") => "Escolha Seguir dedo, centro inferior esquerdo, lado direito ou origem fixa",
            (3, "Choose Follow Finger, Mid-Bottom Left, Right Side, or Fixed origin") => "Choisissez Suivre le doigt, milieu-bas gauche, côté droit ou origine fixe",
            (4, "Choose Follow Finger, Mid-Bottom Left, Right Side, or Fixed origin") => "Scegli Segui dito, centro-basso sinistra, lato destro o origine fissa",
            (5, "Choose Follow Finger, Mid-Bottom Left, Right Side, or Fixed origin") => "Folge Finger, Mitte unten links, rechte Seite oder festen Ursprung wählen",
            (6, "Choose Follow Finger, Mid-Bottom Left, Right Side, or Fixed origin") => "指に追従、左下中央、右側、固定位置から選択",
            (7, "Choose Follow Finger, Mid-Bottom Left, Right Side, or Fixed origin") => "选择跟随手指、左下中部、右侧或固定原点",
            (2, "Left-Handed HUD Mirroring") => "Espelhamento do HUD para canhotos",
            (3, "Left-Handed HUD Mirroring") => "Miroir du HUD pour gauchers",
            (4, "Left-Handed HUD Mirroring") => "Specchia HUD per mancini",
            (5, "Left-Handed HUD Mirroring") => "HUD-Spiegelung für Linkshänder",
            (6, "Left-Handed HUD Mirroring") => "左利き用HUD反転",
            (7, "Left-Handed HUD Mirroring") => "左手模式 HUD 镜像",
            (2, "Mirrors movement controls to the right side of the screen") => "Espelha os controles de movimento para o lado direito da tela",
            (3, "Mirrors movement controls to the right side of the screen") => "Place les commandes de déplacement en miroir à droite de l’écran",
            (4, "Mirrors movement controls to the right side of the screen") => "Specchia i controlli movimento sul lato destro dello schermo",
            (5, "Mirrors movement controls to the right side of the screen") => "Spiegelt die Bewegungssteuerung auf die rechte Bildschirmseite",
            (6, "Mirrors movement controls to the right side of the screen") => "移動操作を画面右側に反転",
            (7, "Mirrors movement controls to the right side of the screen") => "将移动控制镜像到屏幕右侧",
            (2, "Toggle Sprint Mode") => "Modo de corrida alternável",
            (3, "Toggle Sprint Mode") => "Mode sprint à bascule",
            (4, "Toggle Sprint Mode") => "Modalità sprint attivabile",
            (5, "Toggle Sprint Mode") => "Sprint-Umschaltmodus",
            (6, "Toggle Sprint Mode") => "スプリント切替モード",
            (7, "Toggle Sprint Mode") => "冲刺切换模式",
            (2, "Latch sprint on a single tap instead of holding the sprint button") => "Ativa a corrida com um toque, sem precisar manter o botão pressionado",
            (3, "Latch sprint on a single tap instead of holding the sprint button") => "Active le sprint d’un seul appui sans maintenir le bouton",
            (4, "Latch sprint on a single tap instead of holding the sprint button") => "Attiva lo sprint con un tocco invece di tenere premuto il pulsante",
            (5, "Latch sprint on a single tap instead of holding the sprint button") => "Sprint mit einem Tippen aktivieren, statt die Taste zu halten",
            (6, "Latch sprint on a single tap instead of holding the sprint button") => "ボタンを押し続けず、1回タップでスプリントを固定",
            (7, "Latch sprint on a single tap instead of holding the sprint button") => "点击一次即可保持冲刺，无需持续按住冲刺按钮",
            (2, "Inventory Walk Controls") => "Controles de movimento no inventário",
            (3, "Inventory Walk Controls") => "Commandes de déplacement dans l’inventaire",
            (4, "Inventory Walk Controls") => "Controlli movimento nell’inventario",
            (5, "Inventory Walk Controls") => "Bewegungssteuerung im Inventar",
            (6, "Inventory Walk Controls") => "インベントリ内の移動操作",
            (7, "Inventory Walk Controls") => "物品栏内移动控制",
            (2, "Keep movement controls active while inventory or chest screens are open") => "Mantém os controles de movimento ativos ao abrir inventário ou baús",
            (3, "Keep movement controls active while inventory or chest screens are open") => "Garder les commandes de déplacement actives lorsque l’inventaire ou les coffres sont ouverts",
            (4, "Keep movement controls active while inventory or chest screens are open") => "Mantieni attivi i controlli movimento con inventario o casse aperti",
            (5, "Keep movement controls active while inventory or chest screens are open") => "Bewegungssteuerung aktiv halten, während Inventar oder Truhen geöffnet sind",
            (6, "Keep movement controls active while inventory or chest screens are open") => "インベントリやチェストを開いている間も移動操作を有効にする",
            (7, "Keep movement controls active while inventory or chest screens are open") => "打开物品栏或箱子界面时保持移动控制有效",
            (2, "Automatically jump when walking up 1-block terrain steps") => "Pular automaticamente ao subir degraus de um bloco",
            (3, "Automatically jump when walking up 1-block terrain steps") => "Sauter automatiquement en montant des marches d’un bloc",
            (4, "Automatically jump when walking up 1-block terrain steps") => "Salta automaticamente salendo gradini di un blocco",
            (5, "Automatically jump when walking up 1-block terrain steps") => "Beim Hochgehen von Ein-Block-Stufen automatisch springen",
            (6, "Automatically jump when walking up 1-block terrain steps") => "1ブロックの段差を上るときに自動ジャンプ",
            (7, "Automatically jump when walking up 1-block terrain steps") => "走上一格高的地形台阶时自动跳跃",
            (2, "Control Hub Button") => "Botão do centro de controle",
            (3, "Control Hub Button") => "Bouton du centre de contrôle",
            (4, "Control Hub Button") => "Pulsante hub controlli",
            (5, "Control Hub Button") => "Steuerungs-Hub-Schaltfläche",
            (6, "Control Hub Button") => "コントロールハブボタン",
            (7, "Control Hub Button") => "控制中心按钮",
            (2, "Show the top-left control menu button") => "Mostrar o botão do menu de controles no canto superior esquerdo",
            (3, "Show the top-left control menu button") => "Afficher le bouton du menu de commandes en haut à gauche",
            (4, "Show the top-left control menu button") => "Mostra il pulsante menu controlli in alto a sinistra",
            (5, "Show the top-left control menu button") => "Steuerungsmenü-Schaltfläche oben links anzeigen",
            (6, "Show the top-left control menu button") => "左上に操作メニューボタンを表示",
            (7, "Show the top-left control menu button") => "显示左上角控制菜单按钮",
            (2, "UI Vibration") => "Vibração da interface",
            (3, "UI Vibration") => "Vibration de l’interface",
            (4, "UI Vibration") => "Vibrazione UI",
            (5, "UI Vibration") => "UI-Vibration",
            (6, "UI Vibration") => "UI振動",
            (7, "UI Vibration") => "界面振动",
            (2, "Vibration when pressing interface buttons") => "Vibração ao pressionar botões da interface",
            (3, "Vibration when pressing interface buttons") => "Vibration lors de l’appui sur les boutons de l’interface",
            (4, "Vibration when pressing interface buttons") => "Vibrazione quando si premono i pulsanti dell’interfaccia",
            (5, "Vibration when pressing interface buttons") => "Vibration beim Drücken von Oberflächenschaltflächen",
            (6, "Vibration when pressing interface buttons") => "UIボタンを押したときに振動",
            (7, "Vibration when pressing interface buttons") => "按下界面按钮时振动",
            (2, "Gameplay Vibration") => "Vibração durante o jogo",
            (3, "Gameplay Vibration") => "Vibration en jeu",
            (4, "Gameplay Vibration") => "Vibrazione durante il gioco",
            (5, "Gameplay Vibration") => "Vibration im Spiel",
            (6, "Gameplay Vibration") => "ゲームプレイ時の振動",
            (7, "Gameplay Vibration") => "游戏振动",
            (2, "Vibration for damage and block breaking") => "Vibração ao receber dano e quebrar blocos",
            (3, "Vibration for damage and block breaking") => "Vibration lors des dégâts et de la destruction de blocs",
            (4, "Vibration for damage and block breaking") => "Vibrazione per danni e rottura blocchi",
            (5, "Vibration for damage and block breaking") => "Vibration bei Schaden und Blockabbau",
            (6, "Vibration for damage and block breaking") => "ダメージやブロック破壊時に振動",
            (7, "Vibration for damage and block breaking") => "受到伤害和破坏方块时振动",
            (2, "VIRTUAL MOUSE & GYROSCOPE MOTION") => "MOUSE VIRTUAL E MOVIMENTO DO GIROSCÓPIO",
            (3, "VIRTUAL MOUSE & GYROSCOPE MOTION") => "SOURIS VIRTUELLE ET MOUVEMENT DU GYROSCOPE",
            (4, "VIRTUAL MOUSE & GYROSCOPE MOTION") => "MOUSE VIRTUALE E MOVIMENTO GIROSCOPIO",
            (5, "VIRTUAL MOUSE & GYROSCOPE MOTION") => "VIRTUELLE MAUS UND GYROSKOPBEWEGUNG",
            (6, "VIRTUAL MOUSE & GYROSCOPE MOTION") => "仮想マウスとジャイロ動作",
            (7, "VIRTUAL MOUSE & GYROSCOPE MOTION") => "虚拟鼠标与陀螺仪动作",
            (2, "Windows 11 menu cursor scaling and motion-assisted gyroscope aiming") => "Escala do cursor dos menus do Windows 11 e mira assistida por giroscópio",
            (3, "Windows 11 menu cursor scaling and motion-assisted gyroscope aiming") => "Mise à l’échelle du curseur des menus Windows 11 et visée assistée par gyroscope",
            (4, "Windows 11 menu cursor scaling and motion-assisted gyroscope aiming") => "Scala cursore menu Windows 11 e mira assistita dal giroscopio",
            (5, "Windows 11 menu cursor scaling and motion-assisted gyroscope aiming") => "Windows-11-Menücursor-Skalierung und gyroskopgestütztes Zielen",
            (6, "Windows 11 menu cursor scaling and motion-assisted gyroscope aiming") => "Windows 11メニューカーソル倍率とジャイロ照準補助",
            (7, "Windows 11 menu cursor scaling and motion-assisted gyroscope aiming") => "Windows 11 菜单光标缩放和陀螺仪辅助瞄准",
            (2, "POINTER & GYRO") => "PONTEIRO E GIRO",
            (3, "POINTER & GYRO") => "POINTEUR ET GYROSCOPE",
            (4, "POINTER & GYRO") => "PUNTATORE E GIROSCOPIO",
            (5, "POINTER & GYRO") => "ZEIGER UND GYROSKOP",
            (6, "POINTER & GYRO") => "ポインターとジャイロ",
            (7, "POINTER & GYRO") => "指针与陀螺仪",
            (2, "Authoritative Virtual Mouse") => "Mouse virtual principal",
            (3, "Authoritative Virtual Mouse") => "Souris virtuelle principale",
            (4, "Authoritative Virtual Mouse") => "Mouse virtuale principale",
            (5, "Authoritative Virtual Mouse") => "Maßgebliche virtuelle Maus",
            (6, "Authoritative Virtual Mouse") => "メイン仮想マウス",
            (7, "Authoritative Virtual Mouse") => "主虚拟鼠标",
            (2, "Enable virtual mouse pointer in menus and on-demand in GoyControl") => "Ativa o ponteiro do mouse virtual nos menus e sob demanda no GoyControl",
            (3, "Enable virtual mouse pointer in menus and on-demand in GoyControl") => "Activer le pointeur de souris virtuelle dans les menus et à la demande dans GoyControl",
            (4, "Enable virtual mouse pointer in menus and on-demand in GoyControl") => "Abilita puntatore mouse virtuale nei menu e su richiesta in GoyControl",
            (5, "Enable virtual mouse pointer in menus and on-demand in GoyControl") => "Virtuellen Mauszeiger in Menüs und bei Bedarf in GoyControl aktivieren",
            (6, "Enable virtual mouse pointer in menus and on-demand in GoyControl") => "メニューおよびGoyControlで仮想マウスポインターを有効化",
            (7, "Enable virtual mouse pointer in menus and on-demand in GoyControl") => "在菜单和 GoyControl 中按需启用虚拟鼠标指针",
            (2, "Virtual Cursor Scale") => "Escala do cursor virtual",
            (3, "Virtual Cursor Scale") => "Échelle du curseur virtuel",
            (4, "Virtual Cursor Scale") => "Scala cursore virtuale",
            (5, "Virtual Cursor Scale") => "Virtuelle Cursorgröße",
            (6, "Virtual Cursor Scale") => "仮想カーソル倍率",
            (7, "Virtual Cursor Scale") => "虚拟光标缩放",
            (2, "Adjust size of the Windows 11 virtual mouse arrow in menus") => "Ajusta o tamanho da seta do mouse virtual do Windows 11 nos menus",
            (3, "Adjust size of the Windows 11 virtual mouse arrow in menus") => "Ajuster la taille de la flèche de souris virtuelle Windows 11 dans les menus",
            (4, "Adjust size of the Windows 11 virtual mouse arrow in menus") => "Regola la dimensione della freccia mouse virtuale Windows 11 nei menu",
            (5, "Adjust size of the Windows 11 virtual mouse arrow in menus") => "Größe des virtuellen Windows-11-Mauspfeils in Menüs anpassen",
            (6, "Adjust size of the Windows 11 virtual mouse arrow in menus") => "メニュー内のWindows 11仮想マウス矢印のサイズを調整",
            (7, "Adjust size of the Windows 11 virtual mouse arrow in menus") => "调整菜单中 Windows 11 虚拟鼠标箭头的大小",
            (2, "Gyroscope Aiming") => "Mira com giroscópio",
            (3, "Gyroscope Aiming") => "Visée au gyroscope",
            (4, "Gyroscope Aiming") => "Mira con giroscopio",
            (5, "Gyroscope Aiming") => "Gyroskop-Zielen",
            (6, "Gyroscope Aiming") => "ジャイロ照準",
            (7, "Gyroscope Aiming") => "陀螺仪瞄准",
            (2, "Tilt your phone for fine bow and crosshair aiming adjustments") => "Incline o telefone para ajustar com precisão o arco e a mira",
            (3, "Tilt your phone for fine bow and crosshair aiming adjustments") => "Inclinez votre téléphone pour ajuster précisément la visée de l’arc et du réticule",
            (4, "Tilt your phone for fine bow and crosshair aiming adjustments") => "Inclina il telefono per regolare con precisione arco e mirino",
            (5, "Tilt your phone for fine bow and crosshair aiming adjustments") => "Telefon neigen, um Bogen- und Fadenkreuzzielung fein anzupassen",
            (6, "Tilt your phone for fine bow and crosshair aiming adjustments") => "スマホを傾けて弓や照準を微調整",
            (7, "Tilt your phone for fine bow and crosshair aiming adjustments") => "倾斜手机以微调弓箭和准星瞄准",
            (2, "Gyroscope Sensitivity") => "Sensibilidade do giroscópio",
            (3, "Gyroscope Sensitivity") => "Sensibilité du gyroscope",
            (4, "Gyroscope Sensitivity") => "Sensibilità giroscopio",
            (5, "Gyroscope Sensitivity") => "Gyroskop-Empfindlichkeit",
            (6, "Gyroscope Sensitivity") => "ジャイロ感度",
            (7, "Gyroscope Sensitivity") => "陀螺仪灵敏度",
            (2, "Fine-tune motion tilt speed when Gyroscope Aiming is enabled") => "Ajusta a velocidade de inclinação quando a mira por giroscópio está ativada",
            (3, "Fine-tune motion tilt speed when Gyroscope Aiming is enabled") => "Ajuster la vitesse d’inclinaison lorsque la visée au gyroscope est activée",
            (4, "Fine-tune motion tilt speed when Gyroscope Aiming is enabled") => "Regola la velocità di inclinazione quando la mira con giroscopio è attiva",
            (5, "Fine-tune motion tilt speed when Gyroscope Aiming is enabled") => "Neigungsgeschwindigkeit bei aktiviertem Gyroskop-Zielen feinabstimmen",
            (6, "Fine-tune motion tilt speed when Gyroscope Aiming is enabled") => "ジャイロ照準有効時の傾き速度を微調整",
            (7, "Fine-tune motion tilt speed when Gyroscope Aiming is enabled") => "启用陀螺仪瞄准时微调倾斜速度",
            (2, "MCPE (Default)") => "MCPE (padrão)",
            (3, "MCPE (Default)") => "MCPE (par défaut)",
            (4, "MCPE (Default)") => "MCPE (predefinito)",
            (5, "MCPE (Default)") => "MCPE (Standard)",
            (6, "MCPE (Default)") => "MCPE（デフォルト）",
            (7, "MCPE (Default)") => "MCPE（默认）",
            (2, "Vanilla touch sprites, D-Pad & thumbstick") => "Sprites táteis originais, direcional e joystick",
            (3, "Vanilla touch sprites, D-Pad & thumbstick") => "Sprites tactiles d’origine, croix directionnelle et joystick",
            (4, "Vanilla touch sprites, D-Pad & thumbstick") => "Sprite touch vanilla, D-pad e joystick",
            (5, "Vanilla touch sprites, D-Pad & thumbstick") => "Originale Touch-Sprites, Steuerkreuz und Thumbstick",
            (6, "Vanilla touch sprites, D-Pad & thumbstick") => "標準タッチスプライト、十字キー、スティック",
            (7, "Vanilla touch sprites, D-Pad & thumbstick") => "原版触控精灵图、方向键和摇杆",
            (2, "CLASSIC HUD") => "HUD CLÁSSICO",
            (3, "CLASSIC HUD") => "HUD CLASSIQUE",
            (4, "CLASSIC HUD") => "HUD CLASSICO",
            (5, "CLASSIC HUD") => "KLASSISCHES HUD",
            (6, "CLASSIC HUD") => "クラシックHUD",
            (7, "CLASSIC HUD") => "经典 HUD",
            (2, "Custom multi-bind HUD, macros & pass-through") => "HUD personalizado com múltiplas teclas, macros e passagem de entrada",
            (3, "Custom multi-bind HUD, macros & pass-through") => "HUD personnalisé multi-affectation, macros et transmission",
            (4, "Custom multi-bind HUD, macros & pass-through") => "HUD personalizzato multi-bind, macro e passthrough",
            (5, "Custom multi-bind HUD, macros & pass-through") => "Benutzerdefiniertes Multi-Bind-HUD, Makros und Durchreichen",
            (6, "Custom multi-bind HUD, macros & pass-through") => "複数割当HUD、マクロ、パススルー",
            (7, "Custom multi-bind HUD, macros & pass-through") => "自定义多重绑定 HUD、宏和透传",
            (2, "PRO OVERLAY") => "SOBREPOSIÇÃO PRO",
            (3, "PRO OVERLAY") => "SUPERPOSITION PRO",
            (4, "PRO OVERLAY") => "OVERLAY PRO",
            (5, "PRO OVERLAY") => "PRO-OVERLAY",
            (6, "PRO OVERLAY") => "PROオーバーレイ",
            (7, "PRO OVERLAY") => "专业叠加层",
            (2, "Super Perf Active") => "Desempenho máximo ativo",
            (3, "Super Perf Active") => "Performances maximales actives",
            (4, "Super Perf Active") => "Prestazioni massime attive",
            (5, "Super Perf Active") => "Maximale Leistung aktiv",
            (6, "Super Perf Active") => "最高パフォーマンス有効",
            (7, "Super Perf Active") => "超级性能已启用",
            (2, "Battery Saver Active") => "Economia de bateria ativa",
            (3, "Battery Saver Active") => "Économie de batterie activée",
            (4, "Battery Saver Active") => "Risparmio batteria attivo",
            (5, "Battery Saver Active") => "Energiesparmodus aktiv",
            (6, "Battery Saver Active") => "バッテリー節約有効",
            (7, "Battery Saver Active") => "省电模式已启用",
            (2, "260 FPS Uncapped") => "260 FPS sem limite",
            (3, "260 FPS Uncapped") => "260 FPS sans limite",
            (4, "260 FPS Uncapped") => "260 FPS senza limite",
            (5, "260 FPS Uncapped") => "260 FPS unbegrenzt",
            (6, "260 FPS Uncapped") => "260 FPS無制限",
            (7, "260 FPS Uncapped") => "260 FPS 不限帧",
            (2, "Balanced Default") => "Equilibrado (padrão)",
            (3, "Balanced Default") => "Équilibré (par défaut)",
            (4, "Balanced Default") => "Bilanciato (predefinito)",
            (5, "Balanced Default") => "Ausgewogen (Standard)",
            (6, "Balanced Default") => "バランス（デフォルト）",
            (7, "Balanced Default") => "均衡（默认）",
            (2, "PERFORMANCE PROFILES & GPU PIPELINE") => "PERFIS DE DESEMPENHO E PIPELINE DE GPU",
            (3, "PERFORMANCE PROFILES & GPU PIPELINE") => "PROFILS DE PERFORMANCE ET PIPELINE GPU",
            (4, "PERFORMANCE PROFILES & GPU PIPELINE") => "PROFILI PRESTAZIONI E PIPELINE GPU",
            (5, "PERFORMANCE PROFILES & GPU PIPELINE") => "LEISTUNGSPROFILE UND GPU-PIPELINE",
            (6, "PERFORMANCE PROFILES & GPU PIPELINE") => "パフォーマンスプロファイルとGPUパイプライン",
            (7, "PERFORMANCE PROFILES & GPU PIPELINE") => "性能配置文件与 GPU 管线",
            (2, "Hardware-tuned presets for Mali-G52 / Adreno GPUs and high-refresh displays") => "Predefinições otimizadas para GPUs Mali-G52 / Adreno e telas de alta taxa de atualização",
            (3, "Hardware-tuned presets for Mali-G52 / Adreno GPUs and high-refresh displays") => "Préréglages optimisés pour les GPU Mali-G52 / Adreno et les écrans à fréquence élevée",
            (4, "Hardware-tuned presets for Mali-G52 / Adreno GPUs and high-refresh displays") => "Preset ottimizzati per GPU Mali-G52 / Adreno e schermi ad alto refresh",
            (5, "Hardware-tuned presets for Mali-G52 / Adreno GPUs and high-refresh displays") => "Hardwareoptimierte Voreinstellungen für Mali-G52-/Adreno-GPUs und Displays mit hoher Bildrate",
            (6, "Hardware-tuned presets for Mali-G52 / Adreno GPUs and high-refresh displays") => "Mali-G52／Adreno GPUと高リフレッシュ画面向けに調整されたプリセット",
            (7, "Hardware-tuned presets for Mali-G52 / Adreno GPUs and high-refresh displays") => "针对 Mali-G52 / Adreno GPU 和高刷新率屏幕优化的预设",
            (2, "Super Performance Mode") => "Modo de desempenho máximo",
            (3, "Super Performance Mode") => "Mode performances maximales",
            (4, "Super Performance Mode") => "Modalità prestazioni massime",
            (5, "Super Performance Mode") => "Höchstleistungsmodus",
            (6, "Super Performance Mode") => "最高パフォーマンスモード",
            (7, "Super Performance Mode") => "超级性能模式",
            (2, "Aggressive chunk culling, fast clouds, minimal particles & Vulkan batching") => "Remoção agressiva de chunks, nuvens rápidas, partículas mínimas e agrupamento Vulkan",
            (3, "Aggressive chunk culling, fast clouds, minimal particles & Vulkan batching") => "Élimination agressive des chunks, nuages rapides, particules minimales et regroupement Vulkan",
            (4, "Aggressive chunk culling, fast clouds, minimal particles & Vulkan batching") => "Culling aggressivo chunk, nuvole veloci, particelle minime e batching Vulkan",
            (5, "Aggressive chunk culling, fast clouds, minimal particles & Vulkan batching") => "Aggressives Chunk-Culling, schnelle Wolken, minimale Partikel und Vulkan-Batching",
            (6, "Aggressive chunk culling, fast clouds, minimal particles & Vulkan batching") => "積極的なチャンクカリング、高速な雲、最小限のパーティクル、Vulkanバッチ処理",
            (7, "Aggressive chunk culling, fast clouds, minimal particles & Vulkan batching") => "积极区块剔除、快速云层、最少粒子和 Vulkan 批处理",
            (2, "Battery Performance Mode") => "Modo de desempenho da bateria",
            (3, "Battery Performance Mode") => "Mode performances batterie",
            (4, "Battery Performance Mode") => "Modalità prestazioni batteria",
            (5, "Battery Performance Mode") => "Akkuleistungsmodus",
            (6, "Battery Performance Mode") => "バッテリーパフォーマンスモード",
            (7, "Battery Performance Mode") => "电池性能模式",
            (2, "Caps framerate to 60 FPS with VSync and reduces background worker wakeups") => "Limita a taxa a 60 FPS com VSync e reduz ativações de processos em segundo plano",
            (3, "Caps framerate to 60 FPS with VSync and reduces background worker wakeups") => "Limite la fréquence à 60 FPS avec VSync et réduit les réveils des threads en arrière-plan",
            (4, "Caps framerate to 60 FPS with VSync and reduces background worker wakeups") => "Limita gli FPS a 60 con VSync e riduce le riattivazioni dei worker in background",
            (5, "Caps framerate to 60 FPS with VSync and reduces background worker wakeups") => "Begrenzt die Bildrate mit VSync auf 60 FPS und reduziert Hintergrund-Worker-Aktivierungen",
            (6, "Caps framerate to 60 FPS with VSync and reduces background worker wakeups") => "VSyncで60 FPSに制限し、バックグラウンドワーカーの起動を削減",
            (7, "Caps framerate to 60 FPS with VSync and reduces background worker wakeups") => "启用 VSync 将帧率限制为 60 FPS，并减少后台工作线程唤醒",
            (2, "Max FPS Mode (Uncapped 260 FPS)") => "Modo FPS máximo (260 FPS sem limite)",
            (3, "Max FPS Mode (Uncapped 260 FPS)") => "Mode FPS max. (260 FPS sans limite)",
            (4, "Max FPS Mode (Uncapped 260 FPS)") => "Modalità FPS massimi (260 FPS senza limite)",
            (5, "Max FPS Mode (Uncapped 260 FPS)") => "Max-FPS-Modus (260 FPS unbegrenzt)",
            (6, "Max FPS Mode (Uncapped 260 FPS)") => "最大FPSモード（260 FPS無制限）",
            (7, "Max FPS Mode (Uncapped 260 FPS)") => "最高帧率模式（260 FPS 不限帧）",
            (2, "Disables VSync, unlocks framerate ceiling and requests maximum display Hz") => "Desativa o VSync, remove o limite de FPS e solicita a frequência máxima da tela",
            (3, "Disables VSync, unlocks framerate ceiling and requests maximum display Hz") => "Désactive VSync, supprime la limite de FPS et demande la fréquence maximale de l’écran",
            (4, "Disables VSync, unlocks framerate ceiling and requests maximum display Hz") => "Disattiva VSync, sblocca il limite FPS e richiede la frequenza massima dello schermo",
            (5, "Disables VSync, unlocks framerate ceiling and requests maximum display Hz") => "Deaktiviert VSync, hebt das FPS-Limit auf und fordert die maximale Bildschirmfrequenz an",
            (6, "Disables VSync, unlocks framerate ceiling and requests maximum display Hz") => "VSyncを無効化し、FPS上限を解除して画面の最大Hzを要求",
            (7, "Disables VSync, unlocks framerate ceiling and requests maximum display Hz") => "禁用 VSync，解除帧率上限并请求显示器最高刷新率",
            (2, "LOW-LATENCY INPUT, STREAMING & SCHEDULER") => "ENTRADA DE BAIXA LATÊNCIA, STREAMING E ESCALONADOR",
            (3, "LOW-LATENCY INPUT, STREAMING & SCHEDULER") => "ENTRÉE FAIBLE LATENCE, STREAMING ET PLANIFICATEUR",
            (4, "LOW-LATENCY INPUT, STREAMING & SCHEDULER") => "INPUT A BASSA LATENZA, STREAMING E SCHEDULER",
            (5, "LOW-LATENCY INPUT, STREAMING & SCHEDULER") => "EINGABE MIT NIEDRIGER LATENZ, STREAMING UND SCHEDULER",
            (6, "LOW-LATENCY INPUT, STREAMING & SCHEDULER") => "低遅延入力、ストリーミング、スケジューラー",
            (7, "LOW-LATENCY INPUT, STREAMING & SCHEDULER") => "低延迟输入、流式传输与调度器",
            (2, "Direct touch dispatch, 4 MiB chunk upload budget boost & Android ADPF thermal hints") => "Envio direto de toque, aumento do orçamento de upload de chunks para 4 MiB e dicas térmicas Android ADPF",
            (3, "Direct touch dispatch, 4 MiB chunk upload budget boost & Android ADPF thermal hints") => "Distribution tactile directe, budget de téléversement des chunks augmenté à 4 Mio et indications thermiques Android ADPF",
            (4, "Direct touch dispatch, 4 MiB chunk upload budget boost & Android ADPF thermal hints") => "Dispatch touch diretto, budget upload chunk aumentato a 4 MiB e suggerimenti termici Android ADPF",
            (5, "Direct touch dispatch, 4 MiB chunk upload budget boost & Android ADPF thermal hints") => "Direkte Touch-Weiterleitung, 4-MiB-Chunk-Upload-Budget und Android-ADPF-Wärmehinweise",
            (6, "Direct touch dispatch, 4 MiB chunk upload budget boost & Android ADPF thermal hints") => "タッチ直接処理、チャンクアップロード予算4 MiB増加、Android ADPF熱情報",
            (7, "Direct touch dispatch, 4 MiB chunk upload budget boost & Android ADPF thermal hints") => "直接触控分发、区块上传预算提升至 4 MiB 和 Android ADPF 温度提示",
            (2, "Engine Tuning") => "Ajustes do motor",
            (3, "Engine Tuning") => "Réglage du moteur",
            (4, "Engine Tuning") => "Ottimizzazione motore",
            (5, "Engine Tuning") => "Engine-Abstimmung",
            (6, "Engine Tuning") => "エンジン調整",
            (7, "Engine Tuning") => "引擎调优",
            (2, "Zero-Latency Touch Pipeline") => "Pipeline de toque sem latência",
            (3, "Zero-Latency Touch Pipeline") => "Pipeline tactile sans latence",
            (4, "Zero-Latency Touch Pipeline") => "Pipeline touch a latenza zero",
            (5, "Zero-Latency Touch Pipeline") => "Touch-Pipeline ohne Latenz",
            (6, "Zero-Latency Touch Pipeline") => "ゼロ遅延タッチパイプライン",
            (7, "Zero-Latency Touch Pipeline") => "零延迟触控管线",
            (2, "Bypasses redundant pointer filtering for instant camera & virtual mouse response") => "Ignora filtros de ponteiro redundantes para resposta imediata da câmera e do mouse virtual",
            (3, "Bypasses redundant pointer filtering for instant camera & virtual mouse response") => "Contourne les filtres de pointeur redondants pour une réponse immédiate de la caméra et de la souris virtuelle",
            (4, "Bypasses redundant pointer filtering for instant camera & virtual mouse response") => "Evita filtri puntatore ridondanti per risposta immediata di camera e mouse virtuale",
            (5, "Bypasses redundant pointer filtering for instant camera & virtual mouse response") => "Umgeht redundante Zeigerfilter für sofortige Kamera- und virtuelle Mausreaktion",
            (6, "Bypasses redundant pointer filtering for instant camera & virtual mouse response") => "ポインターの不要なフィルタリングを回避し、カメラと仮想マウスを即時応答",
            (7, "Bypasses redundant pointer filtering for instant camera & virtual mouse response") => "绕过多余的指针过滤，让摄像机和虚拟鼠标即时响应",
            (2, "Fast Chunk Mesh Upload Boost") => "Aceleração de upload de malha de chunks",
            (3, "Fast Chunk Mesh Upload Boost") => "Accélération du téléversement des maillages de chunks",
            (4, "Fast Chunk Mesh Upload Boost") => "Boost upload mesh chunk",
            (5, "Fast Chunk Mesh Upload Boost") => "Beschleunigter Chunk-Mesh-Upload",
            (6, "Fast Chunk Mesh Upload Boost") => "チャンクメッシュアップロード高速化",
            (7, "Fast Chunk Mesh Upload Boost") => "区块网格上传加速",
            (2, "Increases per-frame GPU upload budget to 4 MiB to eliminate movement stutter") => "Aumenta o orçamento de upload da GPU por quadro para 4 MiB para eliminar travamentos ao mover",
            (3, "Increases per-frame GPU upload budget to 4 MiB to eliminate movement stutter") => "Augmente le budget de téléversement GPU par image à 4 Mio pour éliminer les saccades de déplacement",
            (4, "Increases per-frame GPU upload budget to 4 MiB to eliminate movement stutter") => "Aumenta il budget upload GPU per frame a 4 MiB per eliminare scatti durante il movimento",
            (5, "Increases per-frame GPU upload budget to 4 MiB to eliminate movement stutter") => "Erhöht das GPU-Uploadbudget pro Frame auf 4 MiB, um Ruckler bei Bewegung zu vermeiden",
            (6, "Increases per-frame GPU upload budget to 4 MiB to eliminate movement stutter") => "フレームごとのGPUアップロード予算を4 MiBに増やし、移動時のカクつきを解消",
            (7, "Increases per-frame GPU upload budget to 4 MiB to eliminate movement stutter") => "将每帧 GPU 上传预算提高到 4 MiB，以消除移动卡顿",
            (2, "Android ADPF Performance Hints") => "Dicas de desempenho Android ADPF",
            (3, "Android ADPF Performance Hints") => "Indications de performances Android ADPF",
            (4, "Android ADPF Performance Hints") => "Suggerimenti prestazioni Android ADPF",
            (5, "Android ADPF Performance Hints") => "Android-ADPF-Leistungshinweise",
            (6, "Android ADPF Performance Hints") => "Android ADPFパフォーマンスヒント",
            (7, "Android ADPF Performance Hints") => "Android ADPF 性能提示",
            (2, "Sends real-time CPU thermal & frame-work hints to the Android scheduler") => "Envia informações térmicas da CPU e de quadros em tempo real ao escalonador do Android",
            (3, "Sends real-time CPU thermal & frame-work hints to the Android scheduler") => "Envoie des indications thermiques CPU et de cadence d’images en temps réel au planificateur Android",
            (4, "Sends real-time CPU thermal & frame-work hints to the Android scheduler") => "Invia suggerimenti termici CPU e frame in tempo reale allo scheduler Android",
            (5, "Sends real-time CPU thermal & frame-work hints to the Android scheduler") => "Sendet Echtzeit-CPU-Thermik- und Frame-Hinweise an den Android-Scheduler",
            (6, "Sends real-time CPU thermal & frame-work hints to the Android scheduler") => "CPU温度とフレーム情報をリアルタイムでAndroidスケジューラーに送信",
            (7, "Sends real-time CPU thermal & frame-work hints to the Android scheduler") => "向 Android 调度器发送实时 CPU 温度和帧工作提示",
            (2, "Detailed GPU Pass Profiling") => "Análise detalhada de etapas da GPU",
            (3, "Detailed GPU Pass Profiling") => "Profilage détaillé des passes GPU",
            (4, "Detailed GPU Pass Profiling") => "Profilazione dettagliata passaggi GPU",
            (5, "Detailed GPU Pass Profiling") => "Detailliertes GPU-Pass-Profiling",
            (6, "Detailed GPU Pass Profiling") => "GPUパスの詳細プロファイリング",
            (7, "Detailed GPU Pass Profiling") => "GPU 渲染阶段详细分析",
            (2, "Records per-pass GPU timings in diagnostic reports (adds minor overhead)") => "Registra tempos de cada etapa da GPU nos relatórios de diagnóstico (gera pequeno custo)",
            (3, "Records per-pass GPU timings in diagnostic reports (adds minor overhead)") => "Enregistre les temps de chaque passe GPU dans les rapports de diagnostic (léger surcoût)",
            (4, "Records per-pass GPU timings in diagnostic reports (adds minor overhead)") => "Registra i tempi di ogni passaggio GPU nei report diagnostici (piccolo overhead)",
            (5, "Records per-pass GPU timings in diagnostic reports (adds minor overhead)") => "Erfasst GPU-Pass-Zeiten in Diagnoseberichten (geringer Mehraufwand)",
            (6, "Records per-pass GPU timings in diagnostic reports (adds minor overhead)") => "各GPUパスの時間を診断レポートに記録（わずかな負荷増加）",
            (7, "Records per-pass GPU timings in diagnostic reports (adds minor overhead)") => "在诊断报告中记录每个 GPU 阶段的耗时（会增加少量开销）",
            (2, "Experimental Leaf Culling") => "Remoção experimental de folhas",
            (3, "Experimental Leaf Culling") => "Élimination expérimentale des feuilles",
            (4, "Experimental Leaf Culling") => "Culling foglie sperimentale",
            (5, "Experimental Leaf Culling") => "Experimentelles Blatt-Culling",
            (6, "Experimental Leaf Culling") => "実験的な葉のカリング",
            (7, "Experimental Leaf Culling") => "实验性树叶剔除",
            (2, "Simplifies dense foliage and changes its appearance; applies on next Play") => "Simplifica a folhagem densa e altera sua aparência; aplica ao iniciar o jogo",
            (3, "Simplifies dense foliage and changes its appearance; applies on next Play") => "Simplifie le feuillage dense et modifie son apparence ; appliqué au prochain lancement",
            (4, "Simplifies dense foliage and changes its appearance; applies on next Play") => "Semplifica la vegetazione densa e ne cambia l’aspetto; si applica al prossimo avvio",
            (5, "Simplifies dense foliage and changes its appearance; applies on next Play") => "Vereinfacht dichtes Laub und ändert sein Aussehen; wird beim nächsten Start angewendet",
            (6, "Simplifies dense foliage and changes its appearance; applies on next Play") => "密集した葉を簡略化して見た目を変更。次回プレイ時に適用",
            (7, "Simplifies dense foliage and changes its appearance; applies on next Play") => "简化茂密植被并改变其外观；下次开始游戏时生效",
            (2, "Crash Log Recorded") => "Registro de falha salvo",
            (3, "Crash Log Recorded") => "Journal de plantage enregistré",
            (4, "Crash Log Recorded") => "Registro arresto anomalo registrato",
            (5, "Crash Log Recorded") => "Absturzprotokoll gespeichert",
            (6, "Crash Log Recorded") => "クラッシュログを記録しました",
            (7, "Crash Log Recorded") => "崩溃日志已记录",
            (2, "Runtime Healthy") => "Execução estável",
            (3, "Runtime Healthy") => "Exécution saine",
            (4, "Runtime Healthy") => "Runtime regolare",
            (5, "Runtime Healthy") => "Laufzeit fehlerfrei",
            (6, "Runtime Healthy") => "実行状態は正常です",
            (7, "Runtime Healthy") => "运行状态正常",
            (2, "RUNTIME HEALTH & CRASH DIAGNOSTICS") => "INTEGRIDADE DO SISTEMA E DIAGNÓSTICO DE FALHAS",
            (3, "RUNTIME HEALTH & CRASH DIAGNOSTICS") => "ÉTAT DU SYSTÈME ET DIAGNOSTIC DES PLANTAGES",
            (4, "RUNTIME HEALTH & CRASH DIAGNOSTICS") => "STATO RUNTIME E DIAGNOSTICA CRASH",
            (5, "RUNTIME HEALTH & CRASH DIAGNOSTICS") => "LAUFZEITSTATUS UND ABSTURZDIAGNOSE",
            (6, "RUNTIME HEALTH & CRASH DIAGNOSTICS") => "実行状態とクラッシュ診断",
            (7, "RUNTIME HEALTH & CRASH DIAGNOSTICS") => "运行状态与崩溃诊断",
            (2, "Live engine summary, shader/Vulkan health check, crash logs & ZIP bundle export") => "Resumo do motor em tempo real, verificação de shaders/Vulkan, registros de falhas e exportação ZIP",
            (3, "Live engine summary, shader/Vulkan health check, crash logs & ZIP bundle export") => "Résumé du moteur en direct, vérification de l’état des shaders/Vulkan, journaux de plantage et export ZIP",
            (4, "Live engine summary, shader/Vulkan health check, crash logs & ZIP bundle export") => "Riepilogo motore live, controllo shader/Vulkan, log crash ed esportazione ZIP",
            (5, "Live engine summary, shader/Vulkan health check, crash logs & ZIP bundle export") => "Live-Engine-Übersicht, Shader-/Vulkan-Prüfung, Absturzprotokolle und ZIP-Export",
            (6, "Live engine summary, shader/Vulkan health check, crash logs & ZIP bundle export") => "エンジン概要、シェーダー／Vulkan状態確認、クラッシュログ、ZIP出力",
            (7, "Live engine summary, shader/Vulkan health check, crash logs & ZIP bundle export") => "实时引擎摘要、着色器/Vulkan 健康检查、崩溃日志和 ZIP 导出",
            (2, "Inspect logs & device summary") => "Inspecionar registros e resumo do dispositivo",
            (3, "Inspect logs & device summary") => "Examiner les journaux et le résumé de l’appareil",
            (4, "Inspect logs & device summary") => "Esamina log e riepilogo dispositivo",
            (5, "Inspect logs & device summary") => "Protokolle und Geräteübersicht prüfen",
            (6, "Inspect logs & device summary") => "ログと端末概要を確認",
            (7, "Inspect logs & device summary") => "查看日志和设备摘要",
            (2, "Open interactive Diagnostics & Runtime Health Summary dialog") => "Abre o painel interativo de diagnóstico e integridade do sistema",
            (3, "Open interactive Diagnostics & Runtime Health Summary dialog") => "Ouvre le panneau interactif de diagnostics et d’état du système",
            (4, "Open interactive Diagnostics & Runtime Health Summary dialog") => "Apre il pannello interattivo diagnostica e stato runtime",
            (5, "Open interactive Diagnostics & Runtime Health Summary dialog") => "Interaktiven Diagnose- und Laufzeitstatusdialog öffnen",
            (6, "Open interactive Diagnostics & Runtime Health Summary dialog") => "診断と実行状態のインタラクティブ画面を開く",
            (7, "Open interactive Diagnostics & Runtime Health Summary dialog") => "打开交互式诊断与运行状态摘要对话框",
            (2, "View Summary") => "Ver resumo",
            (3, "View Summary") => "Voir le résumé",
            (4, "View Summary") => "Visualizza riepilogo",
            (5, "View Summary") => "Zusammenfassung anzeigen",
            (6, "View Summary") => "概要を表示",
            (7, "View Summary") => "查看摘要",
            (2, "Export diagnostic report (.zip)") => "Exportar relatório de diagnóstico (.zip)",
            (3, "Export diagnostic report (.zip)") => "Exporter le rapport de diagnostic (.zip)",
            (4, "Export diagnostic report (.zip)") => "Esporta report diagnostico (.zip)",
            (5, "Export diagnostic report (.zip)") => "Diagnosebericht exportieren (.zip)",
            (6, "Export diagnostic report (.zip)") => "診断レポートをエクスポート（.zip）",
            (7, "Export diagnostic report (.zip)") => "导出诊断报告（.zip）",
            (2, "Packages logs and device info into a local ZIP for troubleshooting") => "Agrupa registros e informações do dispositivo em um ZIP local para solução de problemas",
            (3, "Packages logs and device info into a local ZIP for troubleshooting") => "Regroupe les journaux et les informations de l’appareil dans un ZIP local pour le dépannage",
            (4, "Packages logs and device info into a local ZIP for troubleshooting") => "Raccoglie log e informazioni dispositivo in uno ZIP locale per la risoluzione problemi",
            (5, "Packages logs and device info into a local ZIP for troubleshooting") => "Packt Protokolle und Geräteinformationen zur Fehlerbehebung in eine lokale ZIP-Datei",
            (6, "Packages logs and device info into a local ZIP for troubleshooting") => "トラブルシューティング用にログと端末情報をローカルZIPにまとめる",
            (7, "Packages logs and device info into a local ZIP for troubleshooting") => "将日志和设备信息打包为本地 ZIP 以便排查问题",
            (2, "FRAME TELEMETRY & WORLD STORAGE") => "TELEMETRIA DE QUADROS E ARMAZENAMENTO DE MUNDOS",
            (3, "FRAME TELEMETRY & WORLD STORAGE") => "TÉLÉMÉTRIE DES IMAGES ET STOCKAGE DES MONDES",
            (4, "FRAME TELEMETRY & WORLD STORAGE") => "TELEMETRIA FRAME E ARCHIVIAZIONE MONDI",
            (5, "FRAME TELEMETRY & WORLD STORAGE") => "FRAME-TELEMETRIE UND WELTSPEICHER",
            (6, "FRAME TELEMETRY & WORLD STORAGE") => "フレームテレメトリとワールド保存",
            (7, "FRAME TELEMETRY & WORLD STORAGE") => "帧遥测与世界存储",
            (2, "JSONL frame-time recorder and direct access to profile world saves") => "Gravador de tempo de quadro JSONL e acesso direto aos saves do perfil",
            (3, "JSONL frame-time recorder and direct access to profile world saves") => "Enregistreur de temps d’image JSONL et accès direct aux sauvegardes du profil",
            (4, "JSONL frame-time recorder and direct access to profile world saves") => "Registratore tempi frame JSONL e accesso diretto ai salvataggi profilo",
            (5, "JSONL frame-time recorder and direct access to profile world saves") => "JSONL-Framezeitrekorder und direkter Zugriff auf Profil-Weltspeicher",
            (6, "JSONL frame-time recorder and direct access to profile world saves") => "JSONLフレーム時間記録とプロファイルワールドセーブへの直接アクセス",
            (7, "JSONL frame-time recorder and direct access to profile world saves") => "JSONL 帧时间记录器，可直接访问配置文件世界存档",
            (2, "Telemetry & Saves") => "Telemetria e saves",
            (3, "Telemetry & Saves") => "Télémétrie et sauvegardes",
            (4, "Telemetry & Saves") => "Telemetria e salvataggi",
            (5, "Telemetry & Saves") => "Telemetrie und Spielstände",
            (6, "Telemetry & Saves") => "テレメトリとセーブ",
            (7, "Telemetry & Saves") => "遥测与存档",
            (2, "Record gameplay performance") => "Registrar desempenho do jogo",
            (3, "Record gameplay performance") => "Enregistrer les performances du jeu",
            (4, "Record gameplay performance") => "Registra prestazioni di gioco",
            (5, "Record gameplay performance") => "Spielleistung aufzeichnen",
            (6, "Record gameplay performance") => "ゲームパフォーマンスを記録",
            (7, "Record gameplay performance") => "记录游戏性能",
            (2, "Captures frame-time and chunk-build telemetry during Play (up to 30 min)") => "Captura telemetria de tempo de quadro e geração de chunks durante o jogo (até 30 min)",
            (3, "Captures frame-time and chunk-build telemetry during Play (up to 30 min)") => "Capture la télémétrie des temps d’image et de construction des chunks pendant le jeu (jusqu’à 30 min)",
            (4, "Captures frame-time and chunk-build telemetry during Play (up to 30 min)") => "Acquisisce telemetria frame-time e creazione chunk durante il gioco (fino a 30 min)",
            (5, "Captures frame-time and chunk-build telemetry during Play (up to 30 min)") => "Erfasst Framezeiten und Chunk-Aufbau-Telemetrie beim Spielen (bis zu 30 Min.)",
            (6, "Captures frame-time and chunk-build telemetry during Play (up to 30 min)") => "プレイ中のフレーム時間とチャンク生成テレメトリを記録（最大30分）",
            (7, "Captures frame-time and chunk-build telemetry during Play (up to 30 min)") => "游戏时采集帧耗时和区块构建遥测（最多 30 分钟）",
            (2, "Export raw performance data (.jsonl)") => "Exportar dados brutos de desempenho (.jsonl)",
            (3, "Export raw performance data (.jsonl)") => "Exporter les données brutes de performances (.jsonl)",
            (4, "Export raw performance data (.jsonl)") => "Esporta dati prestazioni grezzi (.jsonl)",
            (5, "Export raw performance data (.jsonl)") => "Rohe Leistungsdaten exportieren (.jsonl)",
            (6, "Export raw performance data (.jsonl)") => "生のパフォーマンスデータをエクスポート（.jsonl）",
            (7, "Export raw performance data (.jsonl)") => "导出原始性能数据（.jsonl）",
            (2, "Share or inspect recorded frame telemetry in Android Files") => "Compartilhar ou inspecionar a telemetria de quadros gravada nos Arquivos do Android",
            (3, "Share or inspect recorded frame telemetry in Android Files") => "Partager ou examiner la télémétrie enregistrée dans Fichiers Android",
            (4, "Share or inspect recorded frame telemetry in Android Files") => "Condividi o controlla la telemetria registrata in File Android",
            (5, "Share or inspect recorded frame telemetry in Android Files") => "Aufgezeichnete Frame-Telemetrie in Android-Dateien teilen oder prüfen",
            (6, "Share or inspect recorded frame telemetry in Android Files") => "Androidファイルで記録したフレームテレメトリを共有・確認",
            (7, "Share or inspect recorded frame telemetry in Android Files") => "在 Android 文件中分享或检查记录的帧遥测",
            (2, "Export JSONL") => "Exportar JSONL",
            (3, "Export JSONL") => "Exporter JSONL",
            (4, "Export JSONL") => "Esporta JSONL",
            (5, "Export JSONL") => "JSONL exportieren",
            (6, "Export JSONL") => "JSONLをエクスポート",
            (7, "Export JSONL") => "导出 JSONL",
            (2, "World backup & file manager") => "Backup de mundos e gerenciador de arquivos",
            (3, "World backup & file manager") => "Sauvegarde des mondes et gestionnaire de fichiers",
            (4, "World backup & file manager") => "Backup mondi e gestione file",
            (5, "World backup & file manager") => "Welt-Backup und Dateimanager",
            (6, "World backup & file manager") => "ワールドバックアップとファイルマネージャー",
            (7, "World backup & file manager") => "世界备份与文件管理器",
            (2, "Open worlds folder in system Files to back up or copy saves") => "Abre a pasta de mundos nos Arquivos do sistema para fazer backup ou copiar saves",
            (3, "Open worlds folder in system Files to back up or copy saves") => "Ouvrir le dossier des mondes dans Fichiers système pour sauvegarder ou copier les parties",
            (4, "Open worlds folder in system Files to back up or copy saves") => "Apri la cartella mondi in File di sistema per eseguire backup o copiare salvataggi",
            (5, "Open worlds folder in system Files to back up or copy saves") => "Weltordner in der System-Dateiverwaltung öffnen, um Spielstände zu sichern oder zu kopieren",
            (6, "Open worlds folder in system Files to back up or copy saves") => "システムのファイルアプリでワールドフォルダーを開き、セーブをバックアップ／コピー",
            (7, "Open worlds folder in system Files to back up or copy saves") => "在系统文件管理器中打开世界文件夹以备份或复制存档",
            (2, "Game preparation cancelled.") => "Preparação do jogo cancelada.",
            (3, "Game preparation cancelled.") => "Préparation du jeu annulée.",
            (4, "Game preparation cancelled.") => "Preparazione del gioco annullata.",
            (5, "Game preparation cancelled.") => "Spielvorbereitung abgebrochen.",
            (6, "Game preparation cancelled.") => "ゲームの準備がキャンセルされました。",
            (7, "Game preparation cancelled.") => "游戏准备已取消。",
            (2, "Super Performance Mode enabled: fast chunk culling, minimal particles & Vulkan batching.") => "Modo de desempenho máximo ativado: remoção rápida de chunks, partículas mínimas e agrupamento Vulkan.",
            (3, "Super Performance Mode enabled: fast chunk culling, minimal particles & Vulkan batching.") => "Mode performances maximales activé : élimination rapide des chunks, particules minimales et regroupement Vulkan.",
            (4, "Super Performance Mode enabled: fast chunk culling, minimal particles & Vulkan batching.") => "Modalità prestazioni massime attivata: culling chunk veloce, particelle minime e batching Vulkan.",
            (5, "Super Performance Mode enabled: fast chunk culling, minimal particles & Vulkan batching.") => "Höchstleistungsmodus aktiviert: schnelles Chunk-Culling, minimale Partikel und Vulkan-Batching.",
            (6, "Super Performance Mode enabled: fast chunk culling, minimal particles & Vulkan batching.") => "最高パフォーマンスモード有効：高速チャンクカリング、最小限のパーティクル、Vulkanバッチ処理。",
            (7, "Super Performance Mode enabled: fast chunk culling, minimal particles & Vulkan batching.") => "超级性能模式已启用：快速区块剔除、最少粒子和 Vulkan 批处理。",
            (2, "Super Performance Mode disabled.") => "Modo de desempenho máximo desativado.",
            (3, "Super Performance Mode disabled.") => "Mode performances maximales désactivé.",
            (4, "Super Performance Mode disabled.") => "Modalità prestazioni massime disattivata.",
            (5, "Super Performance Mode disabled.") => "Höchstleistungsmodus deaktiviert.",
            (6, "Super Performance Mode disabled.") => "最高パフォーマンスモードを無効化しました。",
            (7, "Super Performance Mode disabled.") => "超级性能模式已禁用。",
            (2, "Battery Performance Mode enabled: 60 FPS cap with VSync and balanced workers.") => "Modo de bateria ativado: limite de 60 FPS com VSync e workers equilibrados.",
            (3, "Battery Performance Mode enabled: 60 FPS cap with VSync and balanced workers.") => "Mode batterie activé : limite de 60 FPS avec VSync et threads équilibrés.",
            (4, "Battery Performance Mode enabled: 60 FPS cap with VSync and balanced workers.") => "Modalità batteria attivata: limite 60 FPS con VSync e worker bilanciati.",
            (5, "Battery Performance Mode enabled: 60 FPS cap with VSync and balanced workers.") => "Akkuleistungsmodus aktiviert: 60-FPS-Limit mit VSync und ausgewogenen Workern.",
            (6, "Battery Performance Mode enabled: 60 FPS cap with VSync and balanced workers.") => "バッテリーモード有効：VSyncで60 FPSに制限し、ワーカーを調整。",
            (7, "Battery Performance Mode enabled: 60 FPS cap with VSync and balanced workers.") => "电池性能模式已启用：VSync 限制为 60 FPS，并平衡工作线程。",
            (2, "Battery Performance Mode disabled.") => "Modo de bateria desativado.",
            (3, "Battery Performance Mode disabled.") => "Mode batterie désactivé.",
            (4, "Battery Performance Mode disabled.") => "Modalità batteria disattivata.",
            (5, "Battery Performance Mode disabled.") => "Akkuleistungsmodus deaktiviert.",
            (6, "Battery Performance Mode disabled.") => "バッテリーモードを無効化しました。",
            (7, "Battery Performance Mode disabled.") => "电池性能模式已禁用。",
            (2, "Max FPS Mode enabled: 260 FPS uncapped with VSync disabled.") => "Modo FPS máximo ativado: 260 FPS sem limite e VSync desativado.",
            (3, "Max FPS Mode enabled: 260 FPS uncapped with VSync disabled.") => "Mode FPS max. activé : 260 FPS sans limite et VSync désactivé.",
            (4, "Max FPS Mode enabled: 260 FPS uncapped with VSync disabled.") => "Modalità FPS massimi attivata: 260 FPS senza limite e VSync disattivato.",
            (5, "Max FPS Mode enabled: 260 FPS uncapped with VSync disabled.") => "Max-FPS-Modus aktiviert: 260 FPS unbegrenzt, VSync deaktiviert.",
            (6, "Max FPS Mode enabled: 260 FPS uncapped with VSync disabled.") => "最大FPSモード有効：VSyncを無効にして260 FPS無制限。",
            (7, "Max FPS Mode enabled: 260 FPS uncapped with VSync disabled.") => "最高帧率模式已启用：关闭 VSync，帧率不限（最高 260 FPS）。",
            (2, "Max FPS Mode disabled.") => "Modo FPS máximo desativado.",
            (3, "Max FPS Mode disabled.") => "Mode FPS max. désactivé.",
            (4, "Max FPS Mode disabled.") => "Modalità FPS massimi disattivata.",
            (5, "Max FPS Mode disabled.") => "Max-FPS-Modus deaktiviert.",
            (6, "Max FPS Mode disabled.") => "最大FPSモードを無効化しました。",
            (7, "Max FPS Mode disabled.") => "最高帧率模式已禁用。",
            (2, "Zero-Latency Touch Pipeline active.") => "Pipeline de toque sem latência ativa.",
            (3, "Zero-Latency Touch Pipeline active.") => "Pipeline tactile sans latence actif.",
            (4, "Zero-Latency Touch Pipeline active.") => "Pipeline touch a latenza zero attiva.",
            (5, "Zero-Latency Touch Pipeline active.") => "Touch-Pipeline ohne Latenz aktiv.",
            (6, "Zero-Latency Touch Pipeline active.") => "ゼロ遅延タッチパイプラインが有効です。",
            (7, "Zero-Latency Touch Pipeline active.") => "零延迟触控管线已启用。",
            (2, "Standard touch pipeline active.") => "Pipeline de toque padrão ativa.",
            (3, "Standard touch pipeline active.") => "Pipeline tactile standard actif.",
            (4, "Standard touch pipeline active.") => "Pipeline touch standard attiva.",
            (5, "Standard touch pipeline active.") => "Standard-Touch-Pipeline aktiv.",
            (6, "Standard touch pipeline active.") => "標準タッチパイプラインが有効です。",
            (7, "Standard touch pipeline active.") => "标准触控管线已启用。",
            (2, "Fast Chunk Mesh Upload Boost active.") => "Aceleração de upload de malha de chunks ativa.",
            (3, "Fast Chunk Mesh Upload Boost active.") => "Accélération du téléversement des maillages de chunks active.",
            (4, "Fast Chunk Mesh Upload Boost active.") => "Boost upload mesh chunk attivo.",
            (5, "Fast Chunk Mesh Upload Boost active.") => "Beschleunigter Chunk-Mesh-Upload aktiv.",
            (6, "Fast Chunk Mesh Upload Boost active.") => "チャンクメッシュアップロード高速化が有効です。",
            (7, "Fast Chunk Mesh Upload Boost active.") => "区块网格上传加速已启用。",
            (2, "Standard chunk mesh upload active.") => "Upload padrão de malha de chunks ativo.",
            (3, "Standard chunk mesh upload active.") => "Téléversement standard des maillages de chunks actif.",
            (4, "Standard chunk mesh upload active.") => "Upload standard mesh chunk attivo.",
            (5, "Standard chunk mesh upload active.") => "Standard-Chunk-Mesh-Upload aktiv.",
            (6, "Standard chunk mesh upload active.") => "標準チャンクメッシュアップロードが有効です。",
            (7, "Standard chunk mesh upload active.") => "标准区块网格上传已启用。",
            (2, "Open github.com/JuanLuci/starling/releases to download Starling.") => "Abra github.com/JuanLuci/starling/releases para baixar o Starling.",
            (3, "Open github.com/JuanLuci/starling/releases to download Starling.") => "Ouvrez github.com/JuanLuci/starling/releases pour télécharger Starling.",
            (4, "Open github.com/JuanLuci/starling/releases to download Starling.") => "Apri github.com/JuanLuci/starling/releases per scaricare Starling.",
            (5, "Open github.com/JuanLuci/starling/releases to download Starling.") => "Öffne github.com/JuanLuci/starling/releases, um Starling herunterzuladen.",
            (6, "Open github.com/JuanLuci/starling/releases to download Starling.") => "Starlingをダウンロードするにはgithub.com/JuanLuci/starling/releasesを開いてください。",
            (7, "Open github.com/JuanLuci/starling/releases to download Starling.") => "打开 github.com/JuanLuci/starling/releases 下载 Starling。",
            (2, "Game files opened. Worlds, mods, packs, shaders and reports are available here.") => "Arquivos do jogo abertos. Mundos, mods, pacotes, shaders e relatórios estão disponíveis aqui.",
            (3, "Game files opened. Worlds, mods, packs, shaders and reports are available here.") => "Fichiers du jeu ouverts. Les mondes, mods, packs, shaders et rapports sont disponibles ici.",
            (4, "Game files opened. Worlds, mods, packs, shaders and reports are available here.") => "File di gioco aperti. Qui sono disponibili mondi, mod, pacchetti, shader e report.",
            (5, "Game files opened. Worlds, mods, packs, shaders and reports are available here.") => "Spiel-Dateien geöffnet. Welten, Mods, Pakete, Shader und Berichte sind hier verfügbar.",
            (6, "Game files opened. Worlds, mods, packs, shaders and reports are available here.") => "ゲームファイルを開きました。ワールド、MOD、パック、シェーダー、レポートを利用できます。",
            (7, "Game files opened. Worlds, mods, packs, shaders and reports are available here.") => "游戏文件已打开。世界、模组、资源包、光影和报告均可在此访问。",
            (2, "Open system Files > Horizon Android.") => "Abra Arquivos do sistema > PavoHorizon.",
            (3, "Open system Files > Horizon Android.") => "Ouvrez Fichiers système > PavoHorizon.",
            (4, "Open system Files > Horizon Android.") => "Apri File di sistema > PavoHorizon.",
            (5, "Open system Files > Horizon Android.") => "Öffne Systemdateien > PavoHorizon.",
            (6, "Open system Files > Horizon Android.") => "システムのファイル > PavoHorizonを開いてください。",
            (7, "Open system Files > Horizon Android.") => "打开系统文件 > PavoHorizon。",
            (2, "Open system Files > Horizon Android > Worlds. Copy complete world folders while the game is closed.") => "Abra Arquivos do sistema > PavoHorizon > Worlds. Copie pastas completas de mundos com o jogo fechado.",
            (3, "Open system Files > Horizon Android > Worlds. Copy complete world folders while the game is closed.") => "Ouvrez Fichiers système > PavoHorizon > Worlds. Copiez des dossiers de mondes complets lorsque le jeu est fermé.",
            (4, "Open system Files > Horizon Android > Worlds. Copy complete world folders while the game is closed.") => "Apri File di sistema > PavoHorizon > Worlds. Copia intere cartelle dei mondi a gioco chiuso.",
            (5, "Open system Files > Horizon Android > Worlds. Copy complete world folders while the game is closed.") => "Öffne Systemdateien > PavoHorizon > Worlds. Kopiere vollständige Weltordner, während das Spiel geschlossen ist.",
            (6, "Open system Files > Horizon Android > Worlds. Copy complete world folders while the game is closed.") => "システムのファイル > PavoHorizon > Worldsを開き、ゲーム終了中にワールドフォルダー全体をコピーしてください。",
            (7, "Open system Files > Horizon Android > Worlds. Copy complete world folders while the game is closed.") => "打开系统文件 > PavoHorizon > Worlds。请在游戏关闭时复制完整世界文件夹。",
            (2, "Repository opened in browser.") => "Repositório aberto no navegador.",
            (3, "Repository opened in browser.") => "Dépôt ouvert dans le navigateur.",
            (4, "Repository opened in browser.") => "Repository aperto nel browser.",
            (5, "Repository opened in browser.") => "Repository im Browser geöffnet.",
            (6, "Repository opened in browser.") => "リポジトリをブラウザーで開きました。",
            (7, "Repository opened in browser.") => "已在浏览器中打开代码仓库。",
            (2, "No browser available to open the repository.") => "Nenhum navegador disponível para abrir o repositório.",
            (3, "No browser available to open the repository.") => "Aucun navigateur disponible pour ouvrir le dépôt.",
            (4, "No browser available to open the repository.") => "Nessun browser disponibile per aprire il repository.",
            (5, "No browser available to open the repository.") => "Kein Browser zum Öffnen des Repositorys verfügbar.",
            (6, "No browser available to open the repository.") => "リポジトリを開くブラウザーがありません。",
            (7, "No browser available to open the repository.") => "没有可用于打开代码仓库的浏览器。",
            (2, "Reports opened in Files. Copy or share a report from there.") => "Relatórios abertos em Arquivos. Copie ou compartilhe um relatório por lá.",
            (3, "Reports opened in Files. Copy or share a report from there.") => "Rapports ouverts dans Fichiers. Copiez ou partagez un rapport depuis cet emplacement.",
            (4, "Reports opened in Files. Copy or share a report from there.") => "Rapporti aperti in File. Copia o condividi un report da lì.",
            (5, "Reports opened in Files. Copy or share a report from there.") => "Berichte in Dateien geöffnet. Kopiere oder teile dort einen Bericht.",
            (6, "Reports opened in Files. Copy or share a report from there.") => "ファイルでレポートを開きました。そこからコピーまたは共有してください。",
            (7, "Reports opened in Files. Copy or share a report from there.") => "已在文件中打开报告。请从那里复制或分享报告。",
            (2, "Launcher animations disabled (instant page & modal transitions).") => "Animações do launcher desativadas (transições instantâneas de páginas e janelas).",
            (3, "Launcher animations disabled (instant page & modal transitions).") => "Animations du launcher désactivées (transitions instantanées des pages et fenêtres).",
            (4, "Launcher animations disabled (instant page & modal transitions).") => "Animazioni launcher disattivate (transizioni istantanee di pagine e finestre).",
            (5, "Launcher animations disabled (instant page & modal transitions).") => "Launcher-Animationen deaktiviert (sofortige Seiten- und Dialogübergänge).",
            (6, "Launcher animations disabled (instant page & modal transitions).") => "ランチャーアニメーションを無効化しました（ページとダイアログの遷移が即時になります）。",
            (7, "Launcher animations disabled (instant page & modal transitions).") => "启动器动画已禁用（页面和弹窗即时切换）。",
            (2, "Launcher animations enabled.") => "Animações do launcher ativadas.",
            (3, "Launcher animations enabled.") => "Animations du launcher activées.",
            (4, "Launcher animations enabled.") => "Animazioni launcher attivate.",
            (5, "Launcher animations enabled.") => "Launcher-Animationen aktiviert.",
            (6, "Launcher animations enabled.") => "ランチャーアニメーションを有効化しました。",
            (7, "Launcher animations enabled.") => "启动器动画已启用。",
            (2, "In-game animations disabled (static textures, instant FOV/menus, no view bobbing).") => "Animações do jogo desativadas (texturas estáticas, FOV e menus instantâneos, sem balanço de visão).",
            (3, "In-game animations disabled (static textures, instant FOV/menus, no view bobbing).") => "Animations en jeu désactivées (textures statiques, FOV/menus instantanés, sans balancement de vue).",
            (4, "In-game animations disabled (static textures, instant FOV/menus, no view bobbing).") => "Animazioni di gioco disattivate (texture statiche, FOV/menu istantanei, niente oscillazione visuale).",
            (5, "In-game animations disabled (static textures, instant FOV/menus, no view bobbing).") => "Spielanimationen deaktiviert (statische Texturen, sofortiges FOV/Menüs, kein Sichtwackeln).",
            (6, "In-game animations disabled (static textures, instant FOV/menus, no view bobbing).") => "ゲーム内アニメーションを無効化しました（テクスチャ固定、FOV／メニュー即時、視点揺れなし）。",
            (7, "In-game animations disabled (static textures, instant FOV/menus, no view bobbing).") => "游戏内动画已禁用（静态纹理、FOV/菜单即时切换、无视角摆动）。",
            (2, "In-game animations enabled.") => "Animações do jogo ativadas.",
            (3, "In-game animations enabled.") => "Animations en jeu activées.",
            (4, "In-game animations enabled.") => "Animazioni di gioco attivate.",
            (5, "In-game animations enabled.") => "Spielanimationen aktiviert.",
            (6, "In-game animations enabled.") => "ゲーム内アニメーションを有効化しました。",
            (7, "In-game animations enabled.") => "游戏内动画已启用。",
            (2, "Performance recording off.") => "Registro de desempenho desativado.",
            (3, "Performance recording off.") => "Enregistrement des performances désactivé.",
            (4, "Performance recording off.") => "Registrazione prestazioni disattivata.",
            (5, "Performance recording off.") => "Leistungsaufzeichnung aus.",
            (6, "Performance recording off.") => "パフォーマンス記録はオフです。",
            (7, "Performance recording off.") => "性能记录已关闭。",
            (2, "Theme reset to Horizon default (Obsidian Violet).") => "Tema restaurado para o padrão do PavoHorizon (Violeta Obsidiana).",
            (3, "Theme reset to Horizon default (Obsidian Violet).") => "Thème réinitialisé au thème par défaut de PavoHorizon (Violet obsidienne).",
            (4, "Theme reset to Horizon default (Obsidian Violet).") => "Tema ripristinato al predefinito PavoHorizon (Viola Ossidiana).",
            (5, "Theme reset to Horizon default (Obsidian Violet).") => "Design auf PavoHorizon-Standard zurückgesetzt (Obsidianviolett).",
            (6, "Theme reset to Horizon default (Obsidian Violet).") => "テーマをPavoHorizonのデフォルト（オブシディアンバイオレット）に戻しました。",
            (7, "Theme reset to Horizon default (Obsidian Violet).") => "主题已重置为 PavoHorizon 默认值（黑曜紫）。",
            (2, "New Folder") => "Nova pasta",
            (3, "New Folder") => "Nouveau dossier",
            (4, "New Folder") => "Nuova cartella",
            (5, "New Folder") => "Neuer Ordner",
            (6, "New Folder") => "新しいフォルダー",
            (7, "New Folder") => "新建文件夹",
            (2, "Built-in profile root folders cannot be renamed.") => "As pastas raiz do perfil integrado não podem ser renomeadas.",
            (3, "Built-in profile root folders cannot be renamed.") => "Les dossiers racine du profil intégré ne peuvent pas être renommés.",
            (4, "Built-in profile root folders cannot be renamed.") => "Le cartelle radice del profilo integrato non possono essere rinominate.",
            (5, "Built-in profile root folders cannot be renamed.") => "Integrierte Profil-Stammordner können nicht umbenannt werden.",
            (6, "Built-in profile root folders cannot be renamed.") => "組み込みプロファイルのルートフォルダーは名前を変更できません。",
            (7, "Built-in profile root folders cannot be renamed.") => "内置配置文件的根文件夹无法重命名。",
            (2, "Select a single file or folder to rename.") => "Selecione um único arquivo ou pasta para renomear.",
            (3, "Select a single file or folder to rename.") => "Sélectionnez un seul fichier ou dossier à renommer.",
            (4, "Select a single file or folder to rename.") => "Seleziona un singolo file o cartella da rinominare.",
            (5, "Select a single file or folder to rename.") => "Wähle eine einzelne Datei oder einen einzelnen Ordner zum Umbenennen aus.",
            (6, "Select a single file or folder to rename.") => "名前を変更するファイルまたはフォルダーを1つ選択してください。",
            (7, "Select a single file or folder to rename.") => "请选择一个文件或文件夹进行重命名。",
            (2, "Built-in profile root folders cannot be deleted.") => "As pastas raiz do perfil integrado não podem ser excluídas.",
            (3, "Built-in profile root folders cannot be deleted.") => "Les dossiers racine du profil intégré ne peuvent pas être supprimés.",
            (4, "Built-in profile root folders cannot be deleted.") => "Le cartelle radice del profilo integrato non possono essere eliminate.",
            (5, "Built-in profile root folders cannot be deleted.") => "Integrierte Profil-Stammordner können nicht gelöscht werden.",
            (6, "Built-in profile root folders cannot be deleted.") => "組み込みプロファイルのルートフォルダーは削除できません。",
            (7, "Built-in profile root folders cannot be deleted.") => "内置配置文件的根文件夹无法删除。",
            (2, "Select one or more items to delete.") => "Selecione um ou mais itens para excluir.",
            (3, "Select one or more items to delete.") => "Sélectionnez un ou plusieurs éléments à supprimer.",
            (4, "Select one or more items to delete.") => "Seleziona uno o più elementi da eliminare.",
            (5, "Select one or more items to delete.") => "Wähle ein oder mehrere Elemente zum Löschen aus.",
            (6, "Select one or more items to delete.") => "削除する項目を1つ以上選択してください。",
            (7, "Select one or more items to delete.") => "请选择一个或多个项目进行删除。",
            (2, "installed & enabled") => "instalado e ativado",
            (3, "installed & enabled") => "installé et activé",
            (4, "installed & enabled") => "installato e attivato",
            (5, "installed & enabled") => "installiert und aktiviert",
            (6, "installed & enabled") => "インストール済み・有効",
            (7, "installed & enabled") => "已安装并启用",
            (2, "No additional description available.") => "Nenhuma descrição adicional disponível.",
            (3, "No additional description available.") => "Aucune description supplémentaire disponible.",
            (4, "No additional description available.") => "Nessuna descrizione aggiuntiva disponibile.",
            (5, "No additional description available.") => "Keine zusätzliche Beschreibung verfügbar.",
            (6, "No additional description available.") => "追加の説明はありません。",
            (7, "No additional description available.") => "没有其他说明。",
            (2, "Built-in • Tap for info") => "Integrado • Toque para ver informações",
            (3, "Built-in • Tap for info") => "Intégré • Appuyer pour plus d’informations",
            (4, "Built-in • Tap for info") => "Integrato • Tocca per info",
            (5, "Built-in • Tap for info") => "Integriert • Für Infos tippen",
            (6, "Built-in • Tap for info") => "内蔵 • タップして情報を表示",
            (7, "Built-in • Tap for info") => "内置 • 点击查看信息",
            (2, "Horizon Built-in • Tap for versions, Modrinth info & screenshots") => "Integrado do PavoHorizon • Toque para versões, informações do Modrinth e capturas",
            (3, "Horizon Built-in • Tap for versions, Modrinth info & screenshots") => "Intégré à PavoHorizon • Appuyer pour les versions, infos Modrinth et captures",
            (4, "Horizon Built-in • Tap for versions, Modrinth info & screenshots") => "Integrato PavoHorizon • Tocca per versioni, info Modrinth e screenshot",
            (5, "Horizon Built-in • Tap for versions, Modrinth info & screenshots") => "PavoHorizon integriert • Tippen für Versionen, Modrinth-Infos und Screenshots",
            (6, "Horizon Built-in • Tap for versions, Modrinth info & screenshots") => "PavoHorizon内蔵 • タップしてバージョン、Modrinth情報、スクリーンショットを表示",
            (7, "Horizon Built-in • Tap for versions, Modrinth info & screenshots") => "PavoHorizon 内置 • 点击查看版本、Modrinth 信息和截图",
            (2, "Native .hnmod temporarily unsupported on Android; built-in mods are available.") => "Mods .hnmod nativos estão temporariamente sem suporte no Android; mods integrados estão disponíveis.",
            (3, "Native .hnmod temporarily unsupported on Android; built-in mods are available.") => "Les mods .hnmod natifs ne sont temporairement pas pris en charge sur Android ; les mods intégrés sont disponibles.",
            (4, "Native .hnmod temporarily unsupported on Android; built-in mods are available.") => "I mod .hnmod nativi non sono temporaneamente supportati su Android; sono disponibili i mod integrati.",
            (5, "Native .hnmod temporarily unsupported on Android; built-in mods are available.") => "Native .hnmod-Mods werden unter Android vorübergehend nicht unterstützt; integrierte Mods sind verfügbar.",
            (6, "Native .hnmod temporarily unsupported on Android; built-in mods are available.") => "Androidではネイティブ.hnmodは一時的に非対応です。内蔵MODを利用できます。",
            (7, "Native .hnmod temporarily unsupported on Android; built-in mods are available.") => "Android 暂时不支持原生 .hnmod 模组；可使用内置模组。",
            (2, "Native .hnmod temporarily unsupported on Android") => ".hnmod nativo temporariamente sem suporte no Android",
            (3, "Native .hnmod temporarily unsupported on Android") => ".hnmod natif temporairement non pris en charge sur Android",
            (4, "Native .hnmod temporarily unsupported on Android") => ".hnmod nativo temporaneamente non supportato su Android",
            (5, "Native .hnmod temporarily unsupported on Android") => "Native .hnmod vorübergehend nicht von Android unterstützt",
            (6, "Native .hnmod temporarily unsupported on Android") => "ネイティブ.hnmodはAndroidで一時的に非対応",
            (7, "Native .hnmod temporarily unsupported on Android") => "Android 暂时不支持原生 .hnmod",
            (2, "Horizon Built-in") => "Integrado do PavoHorizon",
            (3, "Horizon Built-in") => "Intégré à PavoHorizon",
            (4, "Horizon Built-in") => "Integrato PavoHorizon",
            (5, "Horizon Built-in") => "PavoHorizon integriert",
            (6, "Horizon Built-in") => "PavoHorizon内蔵",
            (7, "Horizon Built-in") => "PavoHorizon 内置",
            (1, "Props") => "Propiedades",
            (1, "Add") => "Añadir",
            (1, "Save") => "Guardar",
            (1, "HIDDEN") => "OCULTO",
            (1, "Movement") => "Movimiento",
            (1, "Movement (Drag corners/edges to resize)") => "Movimiento (arrastra las esquinas o los bordes para cambiar el tamaño)",
            (1, "Joystick Active Zone: Follow Finger (Floating)") => "Zona activa del joystick: seguir el dedo (flotante)",
            (1, "Unsaved Layout Changes") => "Cambios de distribución sin guardar",
            (1, "You have modified your control layout in this session.") => "Has modificado la distribución de los controles durante esta sesión.",
            (1, "Save your changes before leaving, or go back without saving?") => "¿Quieres guardar los cambios antes de salir o volver sin guardar?",
            (1, "Joystick & Analog Base Inspector") => "Inspector del joystick y la base analógica",
            (1, "Customize stick knob, analog base ring, active zone & visibility") => "Personaliza la palanca, el aro de la base analógica, la zona activa y la visibilidad",
            (1, "Component Properties") => "Propiedades del componente",
            (1, "Configure control appearance & behavior") => "Configura la apariencia y el comportamiento del control",
            (1, "✓ Done") => "✓ Listo",
            (1, "1. Stick & Style") => "1. Palanca y estilo",
            (1, "2. Analog Base") => "2. Base analógica",
            (1, "3. Zone & Visibility") => "3. Zona y visibilidad",
            (1, "1. Style & Colors") => "1. Estilo y colores",
            (1, "2. Shape & Stroke") => "2. Forma y contorno",
            (1, "3. Events & Behavior") => "3. Eventos y comportamiento",
            (1, "STICK KNOB DIMENSIONS & STROKE") => "DIMENSIONES Y CONTORNO DE LA PALANCA",
            (1, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "ZONA TÁCTIL ACTIVA Y REGLAS DE VISIBILIDAD",
            (1, "Active Zone:") => "Zona activa:",
            (1, "Joystick Footprint") => "Tamaño del joystick",
            (1, "Visible in Game") => "Visible en el juego",
            (1, "Visible in Menu") => "Visible en el menú",
            (1, "Preset Vis for All") => "Visibilidad preestablecida para todos",
            (1, "Save Preset Details") => "Guardar detalles de la preconfiguración",
            (1, "Save Layout") => "Guardar distribución",
            (1, "Discard & Exit") => "Descartar y salir",
            (1, "Option A: Replace existing preset (Protected)") => "Opción A: Reemplazar la preconfiguración existente (protegida)",
            (1, "Option A: Replace existing preset") => "Opción A: Reemplazar la preconfiguración existente",
            (1, "Default layout cannot be overwritten. Please create a new preset below.") => "La distribución predeterminada no se puede sobrescribir. Crea una nueva preconfiguración abajo.",
            (1, "Protected") => "Protegido",
            (1, "Replace & Save") => "Reemplazar y guardar",
            (1, "OPTION B: CREATE A NEW PRESET AS...") => "OPCIÓN B: CREAR UNA NUEVA PRECONFIGURACIÓN COMO...",
            (1, "NEW PRESET NAME") => "NOMBRE DE LA NUEVA PRECONFIGURACIÓN",
            (1, "Tap to type") => "Toca para escribir",
            (1, "Tap a field to type; press Enter to close keyboard, then tap Save below.") => "Toca un campo para escribir; pulsa Intro para cerrar el teclado y luego toca Guardar abajo.",
            (2, "Props") => "Propriedades",
            (2, "Add") => "Adicionar",
            (2, "Save") => "Salvar",
            (2, "HIDDEN") => "OCULTO",
            (2, "Movement") => "Movimento",
            (2, "Movement (Drag corners/edges to resize)") => "Movimento (arraste os cantos ou as bordas para redimensionar)",
            (2, "Joystick Active Zone: Follow Finger (Floating)") => "Zona ativa do joystick: seguir o dedo (flutuante)",
            (2, "Unsaved Layout Changes") => "Alterações de layout não salvas",
            (2, "You have modified your control layout in this session.") => "Você modificou o layout dos controles nesta sessão.",
            (2, "Save your changes before leaving, or go back without saving?") => "Deseja salvar as alterações antes de sair ou voltar sem salvar?",
            (2, "Joystick & Analog Base Inspector") => "Inspetor do joystick e da base analógica",
            (2, "Customize stick knob, analog base ring, active zone & visibility") => "Personalize o controle do analógico, o anel da base, a zona ativa e a visibilidade",
            (2, "Component Properties") => "Propriedades do componente",
            (2, "Configure control appearance & behavior") => "Configure a aparência e o comportamento do controle",
            (2, "✓ Done") => "✓ Concluído",
            (2, "1. Stick & Style") => "1. Analógico e estilo",
            (2, "2. Analog Base") => "2. Base analógica",
            (2, "3. Zone & Visibility") => "3. Zona e visibilidade",
            (2, "1. Style & Colors") => "1. Estilo e cores",
            (2, "2. Shape & Stroke") => "2. Forma e contorno",
            (2, "3. Events & Behavior") => "3. Eventos e comportamento",
            (2, "STICK KNOB DIMENSIONS & STROKE") => "DIMENSÕES E CONTORNO DO ANALÓGICO",
            (2, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "ZONA DE TOQUE ATIVA E REGRAS DE VISIBILIDADE",
            (2, "Active Zone:") => "Zona ativa:",
            (2, "Joystick Footprint") => "Tamanho do joystick",
            (2, "Visible in Game") => "Visível no jogo",
            (2, "Visible in Menu") => "Visível no menu",
            (2, "Preset Vis for All") => "Visibilidade predefinida para todos",
            (2, "Save Preset Details") => "Salvar detalhes da predefinição",
            (2, "Save Layout") => "Salvar layout",
            (2, "Discard & Exit") => "Descartar e sair",
            (2, "Option A: Replace existing preset (Protected)") => "Opção A: Substituir a predefinição existente (protegida)",
            (2, "Option A: Replace existing preset") => "Opção A: Substituir a predefinição existente",
            (2, "Default layout cannot be overwritten. Please create a new preset below.") => "O layout padrão não pode ser sobrescrito. Crie uma nova predefinição abaixo.",
            (2, "Protected") => "Protegido",
            (2, "Replace & Save") => "Substituir e salvar",
            (2, "OPTION B: CREATE A NEW PRESET AS...") => "OPÇÃO B: CRIAR UMA NOVA PREDEFINIÇÃO COMO...",
            (2, "NEW PRESET NAME") => "NOME DA NOVA PREDEFINIÇÃO",
            (2, "Tap to type") => "Toque para digitar",
            (2, "Tap a field to type; press Enter to close keyboard, then tap Save below.") => "Toque em um campo para digitar; pressione Enter para fechar o teclado e depois toque em Salvar abaixo.",
            (3, "Props") => "Propriétés",
            (3, "Add") => "Ajouter",
            (3, "Save") => "Enregistrer",
            (3, "HIDDEN") => "MASQUÉ",
            (3, "Movement") => "Déplacement",
            (3, "Movement (Drag corners/edges to resize)") => "Déplacement (faites glisser les coins ou les bords pour redimensionner)",
            (3, "Joystick Active Zone: Follow Finger (Floating)") => "Zone active du joystick : suivre le doigt (flottante)",
            (3, "Unsaved Layout Changes") => "Modifications de disposition non enregistrées",
            (3, "You have modified your control layout in this session.") => "Vous avez modifié la disposition des commandes pendant cette session.",
            (3, "Save your changes before leaving, or go back without saving?") => "Enregistrer les modifications avant de quitter ou revenir sans enregistrer ?",
            (3, "Joystick & Analog Base Inspector") => "Inspecteur du joystick et de la base analogique",
            (3, "Customize stick knob, analog base ring, active zone & visibility") => "Personnalisez le manche, l’anneau de base, la zone active et la visibilité",
            (3, "Component Properties") => "Propriétés du composant",
            (3, "Configure control appearance & behavior") => "Configurer l’apparence et le comportement de la commande",
            (3, "✓ Done") => "✓ Terminé",
            (3, "1. Stick & Style") => "1. Manche et style",
            (3, "2. Analog Base") => "2. Base analogique",
            (3, "3. Zone & Visibility") => "3. Zone et visibilité",
            (3, "1. Style & Colors") => "1. Style et couleurs",
            (3, "2. Shape & Stroke") => "2. Forme et contour",
            (3, "3. Events & Behavior") => "3. Événements et comportement",
            (3, "STICK KNOB DIMENSIONS & STROKE") => "DIMENSIONS ET CONTOUR DU MANCHE",
            (3, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "ZONE TACTILE ACTIVE ET RÈGLES DE VISIBILITÉ",
            (3, "Active Zone:") => "Zone active :",
            (3, "Joystick Footprint") => "Taille du joystick",
            (3, "Visible in Game") => "Visible en jeu",
            (3, "Visible in Menu") => "Visible dans le menu",
            (3, "Preset Vis for All") => "Visibilité prédéfinie pour tous",
            (3, "Save Preset Details") => "Enregistrer les détails du préréglage",
            (3, "Save Layout") => "Enregistrer la disposition",
            (3, "Discard & Exit") => "Abandonner et quitter",
            (3, "Option A: Replace existing preset (Protected)") => "Option A : Remplacer le préréglage existant (protégé)",
            (3, "Option A: Replace existing preset") => "Option A : Remplacer le préréglage existant",
            (3, "Default layout cannot be overwritten. Please create a new preset below.") => "La disposition par défaut ne peut pas être remplacée. Créez un nouveau préréglage ci-dessous.",
            (3, "Protected") => "Protégé",
            (3, "Replace & Save") => "Remplacer et enregistrer",
            (3, "OPTION B: CREATE A NEW PRESET AS...") => "OPTION B : CRÉER UN NOUVEAU PRÉRÉGLAGE SOUS...",
            (3, "NEW PRESET NAME") => "NOM DU NOUVEAU PRÉRÉGLAGE",
            (3, "Tap to type") => "Touchez pour saisir",
            (3, "Tap a field to type; press Enter to close keyboard, then tap Save below.") => "Touchez un champ pour saisir du texte ; appuyez sur Entrée pour fermer le clavier, puis sur Enregistrer ci-dessous.",
            (4, "Props") => "Proprietà",
            (4, "Add") => "Aggiungi",
            (4, "Save") => "Salva",
            (4, "HIDDEN") => "NASCOSTO",
            (4, "Movement") => "Movimento",
            (4, "Movement (Drag corners/edges to resize)") => "Movimento (trascina gli angoli o i bordi per ridimensionare)",
            (4, "Joystick Active Zone: Follow Finger (Floating)") => "Zona attiva del joystick: segui il dito (flottante)",
            (4, "Unsaved Layout Changes") => "Modifiche al layout non salvate",
            (4, "You have modified your control layout in this session.") => "Hai modificato la disposizione dei controlli durante questa sessione.",
            (4, "Save your changes before leaving, or go back without saving?") => "Vuoi salvare le modifiche prima di uscire o tornare indietro senza salvare?",
            (4, "Joystick & Analog Base Inspector") => "Ispettore joystick e base analogica",
            (4, "Customize stick knob, analog base ring, active zone & visibility") => "Personalizza levetta, anello della base, zona attiva e visibilità",
            (4, "Component Properties") => "Proprietà componente",
            (4, "Configure control appearance & behavior") => "Configura l’aspetto e il comportamento del controllo",
            (4, "✓ Done") => "✓ Fatto",
            (4, "1. Stick & Style") => "1. Levetta e stile",
            (4, "2. Analog Base") => "2. Base analogica",
            (4, "3. Zone & Visibility") => "3. Zona e visibilità",
            (4, "1. Style & Colors") => "1. Stile e colori",
            (4, "2. Shape & Stroke") => "2. Forma e bordo",
            (4, "3. Events & Behavior") => "3. Eventi e comportamento",
            (4, "STICK KNOB DIMENSIONS & STROKE") => "DIMENSIONI E BORDO DELLA LEVETTA",
            (4, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "ZONA TOUCH ATTIVA E REGOLE DI VISIBILITÀ",
            (4, "Active Zone:") => "Zona attiva:",
            (4, "Joystick Footprint") => "Dimensioni joystick",
            (4, "Visible in Game") => "Visibile nel gioco",
            (4, "Visible in Menu") => "Visibile nel menu",
            (4, "Preset Vis for All") => "Visibilità predefinita per tutti",
            (4, "Save Preset Details") => "Salva dettagli preimpostazione",
            (4, "Save Layout") => "Salva layout",
            (4, "Discard & Exit") => "Scarta ed esci",
            (4, "Option A: Replace existing preset (Protected)") => "Opzione A: Sostituisci la preimpostazione esistente (protetta)",
            (4, "Option A: Replace existing preset") => "Opzione A: Sostituisci la preimpostazione esistente",
            (4, "Default layout cannot be overwritten. Please create a new preset below.") => "Il layout predefinito non può essere sovrascritto. Crea una nuova preimpostazione qui sotto.",
            (4, "Protected") => "Protetto",
            (4, "Replace & Save") => "Sostituisci e salva",
            (4, "OPTION B: CREATE A NEW PRESET AS...") => "OPZIONE B: CREA UNA NUOVA PREIMPOSTAZIONE COME...",
            (4, "NEW PRESET NAME") => "NOME NUOVA PREIMPOSTAZIONE",
            (4, "Tap to type") => "Tocca per digitare",
            (4, "Tap a field to type; press Enter to close keyboard, then tap Save below.") => "Tocca un campo per digitare; premi Invio per chiudere la tastiera, poi tocca Salva qui sotto.",
            (5, "Props") => "Eigenschaften",
            (5, "Add") => "Hinzufügen",
            (5, "Save") => "Speichern",
            (5, "HIDDEN") => "AUSGEBLENDET",
            (5, "Movement") => "Bewegung",
            (5, "Movement (Drag corners/edges to resize)") => "Bewegung (Ecken oder Kanten zum Ändern der Größe ziehen)",
            (5, "Joystick Active Zone: Follow Finger (Floating)") => "Aktive Joystick-Zone: Finger folgen (schwebend)",
            (5, "Unsaved Layout Changes") => "Nicht gespeicherte Layoutänderungen",
            (5, "You have modified your control layout in this session.") => "Du hast das Steuerungslayout in dieser Sitzung geändert.",
            (5, "Save your changes before leaving, or go back without saving?") => "Möchtest du vor dem Verlassen speichern oder ohne Speichern zurückgehen?",
            (5, "Joystick & Analog Base Inspector") => "Joystick- und Analogbasis-Inspektor",
            (5, "Customize stick knob, analog base ring, active zone & visibility") => "Joystick-Knauf, Analogbasisring, aktive Zone und Sichtbarkeit anpassen",
            (5, "Component Properties") => "Komponenteneigenschaften",
            (5, "Configure control appearance & behavior") => "Aussehen und Verhalten der Steuerung konfigurieren",
            (5, "✓ Done") => "✓ Fertig",
            (5, "1. Stick & Style") => "1. Stick und Stil",
            (5, "2. Analog Base") => "2. Analogbasis",
            (5, "3. Zone & Visibility") => "3. Zone und Sichtbarkeit",
            (5, "1. Style & Colors") => "1. Stil und Farben",
            (5, "2. Shape & Stroke") => "2. Form und Kontur",
            (5, "3. Events & Behavior") => "3. Ereignisse und Verhalten",
            (5, "STICK KNOB DIMENSIONS & STROKE") => "STICK-ABMESSUNGEN UND KONTUR",
            (5, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "AKTIVE TOUCHZONE UND SICHTBARKEITSREGELN",
            (5, "Active Zone:") => "Aktive Zone:",
            (5, "Joystick Footprint") => "Joystick-Größe",
            (5, "Visible in Game") => "Im Spiel sichtbar",
            (5, "Visible in Menu") => "Im Menü sichtbar",
            (5, "Preset Vis for All") => "Voreingestellte Sichtbarkeit für alle",
            (5, "Save Preset Details") => "Presetdetails speichern",
            (5, "Save Layout") => "Layout speichern",
            (5, "Discard & Exit") => "Verwerfen und beenden",
            (5, "Option A: Replace existing preset (Protected)") => "Option A: Vorhandenes Preset ersetzen (geschützt)",
            (5, "Option A: Replace existing preset") => "Option A: Vorhandenes Preset ersetzen",
            (5, "Default layout cannot be overwritten. Please create a new preset below.") => "Das Standardlayout kann nicht überschrieben werden. Erstelle unten ein neues Preset.",
            (5, "Protected") => "Geschützt",
            (5, "Replace & Save") => "Ersetzen und speichern",
            (5, "OPTION B: CREATE A NEW PRESET AS...") => "OPTION B: NEUES PRESET ERSTELLEN ALS...",
            (5, "NEW PRESET NAME") => "NAME DES NEUEN PRESETS",
            (5, "Tap to type") => "Zum Eingeben tippen",
            (5, "Tap a field to type; press Enter to close keyboard, then tap Save below.") => "Tippe auf ein Feld; drücke Enter, um die Tastatur zu schließen, und tippe dann unten auf Speichern.",
            (6, "Props") => "プロパティ",
            (6, "Add") => "追加",
            (6, "Save") => "保存",
            (6, "HIDDEN") => "非表示",
            (6, "Movement") => "移動",
            (6, "Movement (Drag corners/edges to resize)") => "移動（拖動角或邊緣以調整大小）",
            (6, "Joystick Active Zone: Follow Finger (Floating)") => "ジョイスティック有効範囲：指に追従（フローティング）",
            (6, "Unsaved Layout Changes") => "未保存のレイアウト変更",
            (6, "You have modified your control layout in this session.") => "このセッションで操作レイアウトを変更しました。",
            (6, "Save your changes before leaving, or go back without saving?") => "終了する前に変更を保存しますか？保存せずに戻ることもできます。",
            (6, "Joystick & Analog Base Inspector") => "ジョイスティックとアナログベースのインスペクター",
            (6, "Customize stick knob, analog base ring, active zone & visibility") => "スティック、アナログベースリング、有効範囲、表示状態をカスタマイズ",
            (6, "Component Properties") => "コンポーネントのプロパティ",
            (6, "Configure control appearance & behavior") => "操作部品の外観と動作を設定",
            (6, "✓ Done") => "✓ 完了",
            (6, "1. Stick & Style") => "1. スティックとスタイル",
            (6, "2. Analog Base") => "2. アナログベース",
            (6, "3. Zone & Visibility") => "3. 範囲と表示",
            (6, "1. Style & Colors") => "1. スタイルと色",
            (6, "2. Shape & Stroke") => "2. 形状と輪郭",
            (6, "3. Events & Behavior") => "3. イベントと動作",
            (6, "STICK KNOB DIMENSIONS & STROKE") => "スティックのサイズと輪郭",
            (6, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "タッチ有効範囲と表示ルール",
            (6, "Active Zone:") => "有効範囲：",
            (6, "Joystick Footprint") => "ジョイスティックのサイズ",
            (6, "Visible in Game") => "ゲーム内で表示",
            (6, "Visible in Menu") => "メニューで表示",
            (6, "Preset Vis for All") => "すべてにプリセット表示を適用",
            (6, "Save Preset Details") => "プリセットの詳細を保存",
            (6, "Save Layout") => "レイアウトを保存",
            (6, "Discard & Exit") => "破棄して終了",
            (6, "Option A: Replace existing preset (Protected)") => "オプションA：既存のプリセットを置換（保護）",
            (6, "Option A: Replace existing preset") => "オプションA：既存のプリセットを置換",
            (6, "Default layout cannot be overwritten. Please create a new preset below.") => "既定のレイアウトは上書きできません。下で新しいプリセットを作成してください。",
            (6, "Protected") => "保護",
            (6, "Replace & Save") => "置換して保存",
            (6, "OPTION B: CREATE A NEW PRESET AS...") => "オプションB：新しいプリセットとして作成...",
            (6, "NEW PRESET NAME") => "新しいプリセット名",
            (6, "Tap to type") => "タップして入力",
            (6, "Tap a field to type; press Enter to close keyboard, then tap Save below.") => "フィールドをタップして入力し、Enterでキーボードを閉じてから下の保存をタップしてください。",
            (7, "Props") => "属性",
            (7, "Add") => "添加",
            (7, "Save") => "保存",
            (7, "HIDDEN") => "隐藏",
            (7, "Movement") => "移动",
            (7, "Movement (Drag corners/edges to resize)") => "移动（拖动角或边缘以调整大小）",
            (7, "Joystick Active Zone: Follow Finger (Floating)") => "摇杆活动区域：跟随手指（浮动）",
            (7, "Unsaved Layout Changes") => "未保存的布局更改",
            (7, "You have modified your control layout in this session.") => "你在本次会话中修改了控制布局。",
            (7, "Save your changes before leaving, or go back without saving?") => "离开前要保存更改，还是不保存直接返回？",
            (7, "Joystick & Analog Base Inspector") => "摇杆与模拟底座检查器",
            (7, "Customize stick knob, analog base ring, active zone & visibility") => "自定义摇杆帽、模拟底座环、活动区域和可见性",
            (7, "Component Properties") => "组件属性",
            (7, "Configure control appearance & behavior") => "配置控件外观和行为",
            (7, "✓ Done") => "✓ 完成",
            (7, "1. Stick & Style") => "1. 摇杆与样式",
            (7, "2. Analog Base") => "2. 模拟底座",
            (7, "3. Zone & Visibility") => "3. 区域与可见性",
            (7, "1. Style & Colors") => "1. 样式与颜色",
            (7, "2. Shape & Stroke") => "2. 形状与描边",
            (7, "3. Events & Behavior") => "3. 事件与行为",
            (7, "STICK KNOB DIMENSIONS & STROKE") => "摇杆帽尺寸与描边",
            (7, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "活动触控区域与可见性规则",
            (7, "Active Zone:") => "活动区域：",
            (7, "Joystick Footprint") => "摇杆占用区域",
            (7, "Visible in Game") => "游戏中可见",
            (7, "Visible in Menu") => "菜单中可见",
            (7, "Preset Vis for All") => "为全部应用预设可见性",
            (7, "Save Preset Details") => "保存预设详情",
            (7, "Save Layout") => "保存布局",
            (7, "Discard & Exit") => "放弃并退出",
            (7, "Option A: Replace existing preset (Protected)") => "选项 A：替换现有预设（受保护）",
            (7, "Option A: Replace existing preset") => "选项 A：替换现有预设",
            (7, "Default layout cannot be overwritten. Please create a new preset below.") => "默认布局无法覆盖。请在下方创建新预设。",
            (7, "Protected") => "受保护",
            (7, "Replace & Save") => "替换并保存",
            (7, "OPTION B: CREATE A NEW PRESET AS...") => "选项 B：另存为新的预设...",
            (7, "NEW PRESET NAME") => "新预设名称",
            (7, "Tap to type") => "点按输入",
            (7, "Tap a field to type; press Enter to close keyboard, then tap Save below.") => "点按字段输入；按 Enter 关闭键盘，然后点按下方的保存。",
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    (1, "Copy") => "Copiar",
            (2, "Copy") => "Copiar",
            (3, "Copy") => "Copier",
            (4, "Copy") => "Copia",
            (5, "Copy") => "Kopieren",
            (6, "Copy") => "コピー",
            (7, "Copy") => "复制",
            (1, "Copy Preset Layout — Enter Name & Description") => "Copiar diseño preestablecido: introduce nombre y descripción",
            (2, "Copy Preset Layout — Enter Name & Description") => "Copiar layout predefinido — informe nome e descrição",
            (3, "Copy Preset Layout — Enter Name & Description") => "Copier la disposition prédéfinie — saisir le nom et la description",
            (4, "Copy Preset Layout — Enter Name & Description") => "Copia layout predefinito — inserisci nome e descrizione",
            (5, "Copy Preset Layout — Enter Name & Description") => "Preset-Layout kopieren — Name und Beschreibung eingeben",
            (6, "Copy Preset Layout — Enter Name & Description") => "プリセットレイアウトをコピー — 名前と説明を入力",
            (7, "Copy Preset Layout — Enter Name & Description") => "复制预设布局 — 输入名称和描述",
            (1, "Edit Preset Name & Description") => "Editar nombre y descripción del preajuste",
            (2, "Edit Preset Name & Description") => "Editar nome e descrição da predefinição",
            (3, "Edit Preset Name & Description") => "Modifier le nom et la description du préréglage",
            (4, "Edit Preset Name & Description") => "Modifica nome e descrizione preimpostati",
            (5, "Edit Preset Name & Description") => "Presetname und Beschreibung bearbeiten",
            (6, "Edit Preset Name & Description") => "プリセット名と説明を編集",
            (7, "Edit Preset Name & Description") => "编辑预设名称和说明",
            (1, "PRESET NAME") => "NOMBRE DEL PREAJUSTE",
            (2, "PRESET NAME") => "NOME DA PREDEFINIÇÃO",
            (3, "PRESET NAME") => "NOM DU PRÉRÉGLAGE",
            (4, "PRESET NAME") => "NOME PREIMPOSTAZIONE",
            (5, "PRESET NAME") => "PRESETNAME",
            (6, "PRESET NAME") => "プリセット名",
            (7, "PRESET NAME") => "预设名称",
            (1, "Create Independent Preset Copy") => "Crear una copia independiente del preajuste",
            (2, "Create Independent Preset Copy") => "Criar cópia independente da predefinição",
            (3, "Create Independent Preset Copy") => "Créer une copie indépendante du préréglage",
            (4, "Create Independent Preset Copy") => "Crea una copia indipendente della preimpostazione",
            (5, "Create Independent Preset Copy") => "Unabhängige Preset-Kopie erstellen",
            (6, "Create Independent Preset Copy") => "独立したプリセットのコピーを作成",
            (7, "Create Independent Preset Copy") => "创建独立的预设副本",
            (1, "Save Preset Details") => "Guardar detalles del preajuste",
            (2, "Save Preset Details") => "Salvar detalhes da predefinição",
            (3, "Save Preset Details") => "Enregistrer les détails du préréglage",
            (4, "Save Preset Details") => "Salva dettagli preimpostazione",
            (5, "Save Preset Details") => "Presetdetails speichern",
            (6, "Save Preset Details") => "プリセットの詳細を保存",
            (7, "Save Preset Details") => "保存预设详情",
            (1, "Square") => "Cuadrado",
            (2, "Square") => "Quadrado",
            (3, "Square") => "Carré",
            (4, "Square") => "Quadrato",
            (5, "Square") => "Quadrat",
            (6, "Square") => "四角形",
            (7, "Square") => "正方形",
            (1, "Circle/Pill") => "Círculo/cápsula",
            (2, "Circle/Pill") => "Círculo/pílula",
            (3, "Circle/Pill") => "Cercle/pilule",
            (4, "Circle/Pill") => "Cerchio/pillola",
            (5, "Circle/Pill") => "Kreis/Pille",
            (6, "Circle/Pill") => "円形／ピル型",
            (7, "Circle/Pill") => "圆形/胶囊形",
            (1, "Cut Octagon") => "Octágono recortado",
            (2, "Cut Octagon") => "Octógono recortado",
            (3, "Cut Octagon") => "Octogone coupé",
            (4, "Cut Octagon") => "Ottagono smussato",
            (5, "Cut Octagon") => "Abgeschnittenes Achteck",
            (6, "Cut Octagon") => "カット八角形",
            (7, "Cut Octagon") => "切角八边形",
            (1, "Diamond") => "Rombo",
            (2, "Diamond") => "Losango",
            (3, "Diamond") => "Losange",
            (4, "Diamond") => "Rombo",
            (5, "Diamond") => "Raute",
            (6, "Diamond") => "ひし形",
            (7, "Diamond") => "菱形",
            (1, "Hexagon") => "Hexágono",
            (2, "Hexagon") => "Hexágono",
            (3, "Hexagon") => "Hexagone",
            (4, "Hexagon") => "Esagono",
            (5, "Hexagon") => "Sechseck",
            (6, "Hexagon") => "六角形",
            (7, "Hexagon") => "六边形",
            (1, "Rounded") => "Redondeado",
            (2, "Rounded") => "Arredondado",
            (3, "Rounded") => "Arrondi",
            (4, "Rounded") => "Arrotondato",
            (5, "Rounded") => "Abgerundet",
            (6, "Rounded") => "角丸",
            (7, "Rounded") => "圆角",
            (1, "Crosshair") => "Mira",
            (2, "Crosshair") => "Mira",
            (3, "Crosshair") => "Réticule",
            (4, "Crosshair") => "Mirino",
            (5, "Crosshair") => "Fadenkreuz",
            (6, "Crosshair") => "照準",
            (7, "Crosshair") => "准星",
            (1, "Gamepad") => "Mando",
            (2, "Gamepad") => "Controle",
            (3, "Gamepad") => "Manette",
            (4, "Gamepad") => "Controller",
            (5, "Gamepad") => "Gamepad",
            (6, "Gamepad") => "ゲームパッド",
            (7, "Gamepad") => "手柄",
            (1, "Attack") => "Atacar",
            (2, "Attack") => "Atacar",
            (3, "Attack") => "Attaquer",
            (4, "Attack") => "Attacco",
            (5, "Attack") => "Angriff",
            (6, "Attack") => "攻撃",
            (7, "Attack") => "攻击",
            (1, "Pause") => "Pausa",
            (2, "Pause") => "Pausa",
            (3, "Pause") => "Pause",
            (4, "Pause") => "Pausa",
            (5, "Pause") => "Pause",
            (6, "Pause") => "一時停止",
            (7, "Pause") => "暂停",
            (1, "Settings") => "Ajustes",
            (2, "Settings") => "Configurações",
            (3, "Settings") => "Paramètres",
            (4, "Settings") => "Impostazioni",
            (5, "Settings") => "Einstellungen",
            (6, "Settings") => "設定",
            (7, "Settings") => "设置",
            (1, "Zoom") => "Zoom",
            (2, "Zoom") => "Zoom",
            (3, "Zoom") => "Zoom",
            (4, "Zoom") => "Zoom",
            (5, "Zoom") => "Zoom",
            (6, "Zoom") => "ズーム",
            (7, "Zoom") => "缩放",
            (1, "Confirm") => "Confirmar",
            (2, "Confirm") => "Confirmar",
            (3, "Confirm") => "Confirmer",
            (4, "Confirm") => "Conferma",
            (5, "Confirm") => "Bestätigen",
            (6, "Confirm") => "決定",
            (7, "Confirm") => "确认",
            (1, "Camera") => "Cámara",
            (2, "Camera") => "Câmera",
            (3, "Camera") => "Caméra",
            (4, "Camera") => "Fotocamera",
            (5, "Camera") => "Kamera",
            (6, "Camera") => "カメラ",
            (7, "Camera") => "相机",
            (1, "Use/Potion") => "Usar/poción",
            (2, "Use/Potion") => "Usar/poção",
            (3, "Use/Potion") => "Utiliser/potion",
            (4, "Use/Potion") => "Usa/pozione",
            (5, "Use/Potion") => "Benutzen/Trank",
            (6, "Use/Potion") => "使用／ポーション",
            (7, "Use/Potion") => "使用/药水",
            (1, "Debug/Cmd") => "Depuración/comando",
            (2, "Debug/Cmd") => "Depuração/comando",
            (3, "Debug/Cmd") => "Débogage/commande",
            (4, "Debug/Cmd") => "Debug/comando",
            (5, "Debug/Cmd") => "Debug/Befehl",
            (6, "Debug/Cmd") => "デバッグ／コマンド",
            (7, "Debug/Cmd") => "调试/命令",
            (1, "Inventory") => "Inventario",
            (2, "Inventory") => "Inventário",
            (3, "Inventory") => "Inventaire",
            (4, "Inventory") => "Inventario",
            (5, "Inventory") => "Inventar",
            (6, "Inventory") => "インベントリ",
            (7, "Inventory") => "物品栏",
            (1, "Swap/Drop") => "Cambiar/soltar",
            (2, "Swap/Drop") => "Trocar/soltar",
            (3, "Swap/Drop") => "Échanger/jeter",
            (4, "Swap/Drop") => "Scambia/lascia",
            (5, "Swap/Drop") => "Tauschen/Fallenlassen",
            (6, "Swap/Drop") => "交換／ドロップ",
            (7, "Swap/Drop") => "交换/丢弃",
            (1, "Text Only") => "Solo texto",
            (2, "Text Only") => "Somente texto",
            (3, "Text Only") => "Texte uniquement",
            (4, "Text Only") => "Solo testo",
            (5, "Text Only") => "Nur Text",
            (6, "Text Only") => "テキストのみ",
            (7, "Text Only") => "仅文本",
            (1, "Joystick & Analog Base Inspector") => "Inspector del joystick y la base analógica",
            (2, "Joystick & Analog Base Inspector") => "Inspetor do joystick e da base analógica",
            (3, "Joystick & Analog Base Inspector") => "Inspecteur du joystick et de la base analogique",
            (4, "Joystick & Analog Base Inspector") => "Ispettore joystick e base analogica",
            (5, "Joystick & Analog Base Inspector") => "Joystick- und Analogbasis-Inspektor",
            (6, "Joystick & Analog Base Inspector") => "ジョイスティックとアナログベースのインスペクター",
            (7, "Joystick & Analog Base Inspector") => "摇杆与模拟底座检查器",
            (1, "Customize stick knob, analog base ring, active zone & visibility") => "Personaliza la palanca, el aro de la base, la zona activa y la visibilidad",
            (2, "Customize stick knob, analog base ring, active zone & visibility") => "Personalize o analógico, o anel da base, a zona ativa e a visibilidade",
            (3, "Customize stick knob, analog base ring, active zone & visibility") => "Personnalisez le manche, l’anneau de base, la zone active et la visibilité",
            (4, "Customize stick knob, analog base ring, active zone & visibility") => "Personalizza levetta, anello della base, zona attiva e visibilità",
            (5, "Customize stick knob, analog base ring, active zone & visibility") => "Joystick-Knauf, Basisring, aktive Zone und Sichtbarkeit anpassen",
            (6, "Customize stick knob, analog base ring, active zone & visibility") => "スティック、ベースリング、有効範囲、表示をカスタマイズ",
            (7, "Customize stick knob, analog base ring, active zone & visibility") => "自定义摇杆帽、底座环、活动区域和可见性",
            (1, "Exclusive Binding (Keyboard OR Mouse) • Icon, style & geometry") => "Asignación exclusiva (teclado O ratón) • Icono, estilo y geometría",
            (2, "Exclusive Binding (Keyboard OR Mouse) • Icon, style & geometry") => "Vínculo exclusivo (teclado OU mouse) • Ícone, estilo e geometria",
            (3, "Exclusive Binding (Keyboard OR Mouse) • Icon, style & geometry") => "Affectation exclusive (clavier OU souris) • Icône, style et géométrie",
            (4, "Exclusive Binding (Keyboard OR Mouse) • Icon, style & geometry") => "Associazione esclusiva (tastiera O mouse) • Icona, stile e geometria",
            (5, "Exclusive Binding (Keyboard OR Mouse) • Icon, style & geometry") => "Exklusive Belegung (Tastatur ODER Maus) • Symbol, Stil und Geometrie",
            (6, "Exclusive Binding (Keyboard OR Mouse) • Icon, style & geometry") => "排他的割り当て（キーボードまたはマウス）• アイコン、スタイル、形状",
            (7, "Exclusive Binding (Keyboard OR Mouse) • Icon, style & geometry") => "独占绑定（键盘或鼠标）• 图标、样式和几何",
            (1, "Customize visual style, icon badge, geometry, stroke & events") => "Personaliza el estilo visual, el icono, la geometría, el contorno y los eventos",
            (2, "Customize visual style, icon badge, geometry, stroke & events") => "Personalize estilo visual, ícone, geometria, contorno e eventos",
            (3, "Customize visual style, icon badge, geometry, stroke & events") => "Personnalisez le style visuel, l’icône, la géométrie, le contour et les événements",
            (4, "Customize visual style, icon badge, geometry, stroke & events") => "Personalizza stile visivo, icona, geometria, bordo ed eventi",
            (5, "Customize visual style, icon badge, geometry, stroke & events") => "Darstellung, Symbol, Geometrie, Kontur und Ereignisse anpassen",
            (6, "Customize visual style, icon badge, geometry, stroke & events") => "表示スタイル、アイコン、形状、輪郭、イベントをカスタマイズ",
            (7, "Customize visual style, icon badge, geometry, stroke & events") => "自定义视觉样式、图标、几何形状、描边和事件",
            (1, "Customize style, icon, opacity, shape, stroke & visibility") => "Personaliza estilo, icono, opacidad, forma, contorno y visibilidad",
            (2, "Customize style, icon, opacity, shape, stroke & visibility") => "Personalize estilo, ícone, opacidade, forma, contorno e visibilidade",
            (3, "Customize style, icon, opacity, shape, stroke & visibility") => "Personnalisez le style, l’icône, l’opacité, la forme, le contour et la visibilité",
            (4, "Customize style, icon, opacity, shape, stroke & visibility") => "Personalizza stile, icona, opacità, forma, bordo e visibilità",
            (5, "Customize style, icon, opacity, shape, stroke & visibility") => "Stil, Symbol, Deckkraft, Form, Kontur und Sichtbarkeit anpassen",
            (6, "Customize style, icon, opacity, shape, stroke & visibility") => "スタイル、アイコン、不透明度、形状、輪郭、表示をカスタマイズ",
            (7, "Customize style, icon, opacity, shape, stroke & visibility") => "自定义样式、图标、不透明度、形状、描边和可见性",
            (1, "Component Properties") => "Propiedades del componente",
            (2, "Component Properties") => "Propriedades do componente",
            (3, "Component Properties") => "Propriétés du composant",
            (4, "Component Properties") => "Proprietà componente",
            (5, "Component Properties") => "Komponenteneigenschaften",
            (6, "Component Properties") => "コンポーネントのプロパティ",
            (7, "Component Properties") => "组件属性",
            (1, "Configure control appearance & behavior") => "Configura la apariencia y el comportamiento del control",
            (2, "Configure control appearance & behavior") => "Configure a aparência e o comportamento do controle",
            (3, "Configure control appearance & behavior") => "Configurer l’apparence et le comportement de la commande",
            (4, "Configure control appearance & behavior") => "Configura l’aspetto e il comportamento del controllo",
            (5, "Configure control appearance & behavior") => "Aussehen und Verhalten der Steuerung konfigurieren",
            (6, "Configure control appearance & behavior") => "操作部品の外観と動作を設定",
            (7, "Configure control appearance & behavior") => "配置控件外观和行为",
            (1, "✓ Done") => "✓ Listo",
            (2, "✓ Done") => "✓ Concluído",
            (3, "✓ Done") => "✓ Terminé",
            (4, "✓ Done") => "✓ Fatto",
            (5, "✓ Done") => "✓ Fertig",
            (6, "✓ Done") => "✓ 完了",
            (7, "✓ Done") => "✓ 完成",
            (1, "1. Stick & Style") => "1. Palanca y estilo",
            (2, "1. Stick & Style") => "1. Analógico e estilo",
            (3, "1. Stick & Style") => "1. Manche et style",
            (4, "1. Stick & Style") => "1. Levetta e stile",
            (5, "1. Stick & Style") => "1. Stick und Stil",
            (6, "1. Stick & Style") => "1. スティックとスタイル",
            (7, "1. Stick & Style") => "1. 摇杆与样式",
            (1, "2. Analog Base") => "2. Base analógica",
            (2, "2. Analog Base") => "2. Base analógica",
            (3, "2. Analog Base") => "2. Base analogique",
            (4, "2. Analog Base") => "2. Base analogica",
            (5, "2. Analog Base") => "2. Analogbasis",
            (6, "2. Analog Base") => "2. アナログベース",
            (7, "2. Analog Base") => "2. 模拟底座",
            (1, "3. Zone & Visibility") => "3. Zona y visibilidad",
            (2, "3. Zone & Visibility") => "3. Zona e visibilidade",
            (3, "3. Zone & Visibility") => "3. Zone et visibilité",
            (4, "3. Zone & Visibility") => "3. Zona e visibilità",
            (5, "3. Zone & Visibility") => "3. Zone und Sichtbarkeit",
            (6, "3. Zone & Visibility") => "3. 範囲と表示",
            (7, "3. Zone & Visibility") => "3. 区域与可见性",
            (1, "1. Style & Colors") => "1. Estilo y colores",
            (2, "1. Style & Colors") => "1. Estilo e cores",
            (3, "1. Style & Colors") => "1. Style et couleurs",
            (4, "1. Style & Colors") => "1. Stile e colori",
            (5, "1. Style & Colors") => "1. Stil und Farben",
            (6, "1. Style & Colors") => "1. スタイルと色",
            (7, "1. Style & Colors") => "1. 样式与颜色",
            (1, "2. Shape & Stroke") => "2. Forma y contorno",
            (2, "2. Shape & Stroke") => "2. Forma e contorno",
            (3, "2. Shape & Stroke") => "2. Forme et contour",
            (4, "2. Shape & Stroke") => "2. Forma e bordo",
            (5, "2. Shape & Stroke") => "2. Form und Kontur",
            (6, "2. Shape & Stroke") => "2. 形状と輪郭",
            (7, "2. Shape & Stroke") => "2. 形状与描边",
            (1, "3. Events & Behavior") => "3. Eventos y comportamiento",
            (2, "3. Events & Behavior") => "3. Eventos e comportamento",
            (3, "3. Events & Behavior") => "3. Événements et comportement",
            (4, "3. Events & Behavior") => "3. Eventi e comportamento",
            (5, "3. Events & Behavior") => "3. Ereignisse und Verhalten",
            (6, "3. Events & Behavior") => "3. イベントと動作",
            (7, "3. Events & Behavior") => "3. 事件与行为",
            (1, "STICK KNOB DIMENSIONS & STROKE") => "DIMENSIONES Y CONTORNO DE LA PALANCA",
            (2, "STICK KNOB DIMENSIONS & STROKE") => "DIMENSÕES E CONTORNO DO ANALÓGICO",
            (3, "STICK KNOB DIMENSIONS & STROKE") => "DIMENSIONS ET CONTOUR DU MANCHE",
            (4, "STICK KNOB DIMENSIONS & STROKE") => "DIMENSIONI E BORDO DELLA LEVETTA",
            (5, "STICK KNOB DIMENSIONS & STROKE") => "STICK-ABMESSUNGEN UND KONTUR",
            (6, "STICK KNOB DIMENSIONS & STROKE") => "スティックのサイズと輪郭",
            (7, "STICK KNOB DIMENSIONS & STROKE") => "摇杆帽尺寸与描边",
            (1, "Stick Size") => "Tamaño de la palanca",
            (2, "Stick Size") => "Tamanho do analógico",
            (3, "Stick Size") => "Taille du manche",
            (4, "Stick Size") => "Dimensione levetta",
            (5, "Stick Size") => "Stickgröße",
            (6, "Stick Size") => "スティックサイズ",
            (7, "Stick Size") => "摇杆大小",
            (1, "Stick Alpha") => "Opacidad de la palanca",
            (2, "Stick Alpha") => "Opacidade do analógico",
            (3, "Stick Alpha") => "Opacité du manche",
            (4, "Stick Alpha") => "Opacità levetta",
            (5, "Stick Alpha") => "Stick-Deckkraft",
            (6, "Stick Alpha") => "スティックの不透明度",
            (7, "Stick Alpha") => "摇杆不透明度",
            (1, "Stick Stroke") => "Contorno de la palanca",
            (2, "Stick Stroke") => "Contorno do analógico",
            (3, "Stick Stroke") => "Contour du manche",
            (4, "Stick Stroke") => "Bordo levetta",
            (5, "Stick Stroke") => "Stick-Kontur",
            (6, "Stick Stroke") => "スティックの輪郭",
            (7, "Stick Stroke") => "摇杆描边",
            (1, "STICK COLOR") => "COLOR DE LA PALANCA",
            (2, "STICK COLOR") => "COR DO ANALÓGICO",
            (3, "STICK COLOR") => "COULEUR DU MANCHE",
            (4, "STICK COLOR") => "COLORE LEVETTA",
            (5, "STICK COLOR") => "STICK-FARBE",
            (6, "STICK COLOR") => "スティックの色",
            (7, "STICK COLOR") => "摇杆颜色",
            (1, "● Cycle Stick Stroke Col") => "● Cambiar color del contorno",
            (2, "● Cycle Stick Stroke Col") => "● Alternar cor do contorno",
            (3, "● Cycle Stick Stroke Col") => "● Changer la couleur du contour",
            (4, "● Cycle Stick Stroke Col") => "● Cambia colore bordo",
            (5, "● Cycle Stick Stroke Col") => "● Konturfarbe wechseln",
            (6, "● Cycle Stick Stroke Col") => "● 輪郭色を切り替え",
            (7, "● Cycle Stick Stroke Col") => "● 切换描边颜色",
            (1, "ANALOG BASE RING GEOMETRY & INPUT MODE") => "GEOMETRÍA DEL ARO Y MODO DE ENTRADA",
            (2, "ANALOG BASE RING GEOMETRY & INPUT MODE") => "GEOMETRIA DO ANEL E MODO DE ENTRADA",
            (3, "ANALOG BASE RING GEOMETRY & INPUT MODE") => "GÉOMÉTRIE DE L’ANNEAU ET MODE D’ENTRÉE",
            (4, "ANALOG BASE RING GEOMETRY & INPUT MODE") => "GEOMETRIA ANELLO E MODALITÀ INPUT",
            (5, "ANALOG BASE RING GEOMETRY & INPUT MODE") => "BASISRING-GEOMETRIE UND EINGABEMODUS",
            (6, "ANALOG BASE RING GEOMETRY & INPUT MODE") => "アナログベースの形状と入力モード",
            (7, "ANALOG BASE RING GEOMETRY & INPUT MODE") => "模拟底座环几何形状和输入模式",
            (1, "● Mode: D-Pad ⌄") => "● Modo: cruceta ⌄",
            (2, "● Mode: D-Pad ⌄") => "● Modo: direcional ⌄",
            (3, "● Mode: D-Pad ⌄") => "● Mode : croix directionnelle ⌄",
            (4, "● Mode: D-Pad ⌄") => "● Modalità: croce direzionale ⌄",
            (5, "● Mode: D-Pad ⌄") => "● Modus: Steuerkreuz ⌄",
            (6, "● Mode: D-Pad ⌄") => "● モード：十字キー ⌄",
            (7, "● Mode: D-Pad ⌄") => "● 模式：方向键 ⌄",
            (1, "● Mode: Analog Stick ⌄") => "● Modo: palanca analógica ⌄",
            (2, "● Mode: Analog Stick ⌄") => "● Modo: analógico ⌄",
            (3, "● Mode: Analog Stick ⌄") => "● Mode : stick analogique ⌄",
            (4, "● Mode: Analog Stick ⌄") => "● Modalità: levetta analogica ⌄",
            (5, "● Mode: Analog Stick ⌄") => "● Modus: Analogstick ⌄",
            (6, "● Mode: Analog Stick ⌄") => "● モード：アナログスティック ⌄",
            (7, "● Mode: Analog Stick ⌄") => "● 模式：模拟摇杆 ⌄",
            (1, "Base Alpha") => "Opacidad de la base",
            (2, "Base Alpha") => "Opacidade da base",
            (3, "Base Alpha") => "Opacité de la base",
            (4, "Base Alpha") => "Opacità base",
            (5, "Base Alpha") => "Basis-Deckkraft",
            (6, "Base Alpha") => "ベースの不透明度",
            (7, "Base Alpha") => "底座不透明度",
            (1, "Base Stroke") => "Contorno de la base",
            (2, "Base Stroke") => "Contorno da base",
            (3, "Base Stroke") => "Contour de la base",
            (4, "Base Stroke") => "Bordo base",
            (5, "Base Stroke") => "Basiskontur",
            (6, "Base Stroke") => "ベースの輪郭",
            (7, "Base Stroke") => "底座描边",
            (1, "Base Round") => "Redondez de la base",
            (2, "Base Round") => "Arredondamento da base",
            (3, "Base Round") => "Arrondi de la base",
            (4, "Base Round") => "Arrotondamento base",
            (5, "Base Round") => "Basisabrundung",
            (6, "Base Round") => "ベースの丸み",
            (7, "Base Round") => "底座圆角",
            (1, "BASE COLOR") => "COLOR DE LA BASE",
            (2, "BASE COLOR") => "COR DA BASE",
            (3, "BASE COLOR") => "COULEUR DE LA BASE",
            (4, "BASE COLOR") => "COLORE BASE",
            (5, "BASE COLOR") => "BASISFARBE",
            (6, "BASE COLOR") => "ベースの色",
            (7, "BASE COLOR") => "底座颜色",
            (1, "● Cycle Base Stroke Col") => "● Cambiar color del contorno de la base",
            (2, "● Cycle Base Stroke Col") => "● Alternar cor do contorno da base",
            (3, "● Cycle Base Stroke Col") => "● Changer la couleur du contour de la base",
            (4, "● Cycle Base Stroke Col") => "● Cambia colore bordo base",
            (5, "● Cycle Base Stroke Col") => "● Basiskonturfarbe wechseln",
            (6, "● Cycle Base Stroke Col") => "● ベースの輪郭色を切り替え",
            (7, "● Cycle Base Stroke Col") => "● 切换底座描边颜色",
            (1, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "ZONA TÁCTIL ACTIVA Y REGLAS DE VISIBILIDAD",
            (2, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "ZONA DE TOQUE ATIVA E REGRAS DE VISIBILIDADE",
            (3, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "ZONE TACTILE ACTIVE ET RÈGLES DE VISIBILITÉ",
            (4, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "ZONA TOUCH ATTIVA E REGOLE DI VISIBILITÀ",
            (5, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "AKTIVE TOUCHZONE UND SICHTBARKEITSREGELN",
            (6, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "タッチ有効範囲と表示ルール",
            (7, "ACTIVE TOUCH ZONE & VISIBILITY RULES") => "活动触控区域与可见性规则",
            (1, "Joystick Footprint") => "Tamaño del joystick",
            (2, "Joystick Footprint") => "Tamanho do joystick",
            (3, "Joystick Footprint") => "Taille du joystick",
            (4, "Joystick Footprint") => "Dimensioni joystick",
            (5, "Joystick Footprint") => "Joystick-Größe",
            (6, "Joystick Footprint") => "ジョイスティックのサイズ",
            (7, "Joystick Footprint") => "摇杆占用区域",
            (1, "BUTTON STYLE, ICON BADGE & OPACITY") => "ESTILO DEL BOTÓN, ICONO Y OPACIDAD",
            (2, "BUTTON STYLE, ICON BADGE & OPACITY") => "ESTILO DO BOTÃO, ÍCONE E OPACIDADE",
            (3, "BUTTON STYLE, ICON BADGE & OPACITY") => "STYLE DU BOUTON, ICÔNE ET OPACITÉ",
            (4, "BUTTON STYLE, ICON BADGE & OPACITY") => "STILE PULSANTE, ICONA E OPACITÀ",
            (5, "BUTTON STYLE, ICON BADGE & OPACITY") => "TASTENSTIL, SYMBOL UND DECKKRAFT",
            (6, "BUTTON STYLE, ICON BADGE & OPACITY") => "ボタンのスタイル、アイコン、不透明度",
            (7, "BUTTON STYLE, ICON BADGE & OPACITY") => "按钮样式、图标和不透明度",
            (1, "● Style: Static (GoyControl) ⌄") => "● Estilo: estático (GoyControl) ⌄",
            (2, "● Style: Static (GoyControl) ⌄") => "● Estilo: estático (GoyControl) ⌄",
            (3, "● Style: Static (GoyControl) ⌄") => "● Style : statique (GoyControl) ⌄",
            (4, "● Style: Static (GoyControl) ⌄") => "● Stile: statico (GoyControl) ⌄",
            (5, "● Style: Static (GoyControl) ⌄") => "● Stil: statisch (GoyControl) ⌄",
            (6, "● Style: Static (GoyControl) ⌄") => "● スタイル：固定（GoyControl）⌄",
            (7, "● Style: Static (GoyControl) ⌄") => "● 样式：静态（GoyControl）⌄",
            (1, "● Style: Default (MCPE) ⌄") => "● Estilo: predeterminado (MCPE) ⌄",
            (2, "● Style: Default (MCPE) ⌄") => "● Estilo: padrão (MCPE) ⌄",
            (3, "● Style: Default (MCPE) ⌄") => "● Style : par défaut (MCPE) ⌄",
            (4, "● Style: Default (MCPE) ⌄") => "● Stile: predefinito (MCPE) ⌄",
            (5, "● Style: Default (MCPE) ⌄") => "● Stil: Standard (MCPE) ⌄",
            (6, "● Style: Default (MCPE) ⌄") => "● スタイル：標準（MCPE）⌄",
            (7, "● Style: Default (MCPE) ⌄") => "● 样式：默认（MCPE）⌄",
            (1, "Opacity") => "Opacidad",
            (2, "Opacity") => "Opacidade",
            (3, "Opacity") => "Opacité",
            (4, "Opacity") => "Opacità",
            (5, "Opacity") => "Deckkraft",
            (6, "Opacity") => "不透明度",
            (7, "Opacity") => "不透明度",
            (1, "Icon Badge") => "Icono",
            (2, "Icon Badge") => "Ícone",
            (3, "Icon Badge") => "Icône",
            (4, "Icon Badge") => "Icona",
            (5, "Icon Badge") => "Symbol",
            (6, "Icon Badge") => "アイコン",
            (7, "Icon Badge") => "图标",
            (1, "Hint Label") => "Etiqueta de ayuda",
            (2, "Hint Label") => "Rótulo de dica",
            (3, "Hint Label") => "Libellé d’aide",
            (4, "Hint Label") => "Etichetta suggerimento",
            (5, "Hint Label") => "Hinweisbeschriftung",
            (6, "Hint Label") => "ヒントラベル",
            (7, "Hint Label") => "提示标签",
            (1, "BUTTON COLOR") => "COLOR DEL BOTÓN",
            (2, "BUTTON COLOR") => "COR DO BOTÃO",
            (3, "BUTTON COLOR") => "COULEUR DU BOUTON",
            (4, "BUTTON COLOR") => "COLORE PULSANTE",
            (5, "BUTTON COLOR") => "TASTENFARBE",
            (6, "BUTTON COLOR") => "ボタンの色",
            (7, "BUTTON COLOR") => "按钮颜色",
            (1, "onClick Col (Cycle)") => "Color al pulsar (cambiar)",
            (2, "onClick Col (Cycle)") => "Cor ao clicar (alternar)",
            (3, "onClick Col (Cycle)") => "Couleur au clic (cycle)",
            (4, "onClick Col (Cycle)") => "Colore al clic (ciclo)",
            (5, "onClick Col (Cycle)") => "Farbe bei Klick (wechseln)",
            (6, "onClick Col (Cycle)") => "クリック時の色（切替）",
            (7, "onClick Col (Cycle)") => "点击颜色（循环）",
            (1, "onToggle Col (Cycle)") => "Color al alternar (cambiar)",
            (2, "onToggle Col (Cycle)") => "Cor ao alternar (ciclo)",
            (3, "onToggle Col (Cycle)") => "Couleur à l’activation (cycle)",
            (4, "onToggle Col (Cycle)") => "Colore attivazione (ciclo)",
            (5, "onToggle Col (Cycle)") => "Farbe beim Umschalten (wechseln)",
            (6, "onToggle Col (Cycle)") => "切替時の色（循環）",
            (7, "onToggle Col (Cycle)") => "切换颜色（循环）",
            (1, "SHAPE GEOMETRY, STROKE & ASPECT RATIO") => "GEOMETRÍA, CONTORNO Y PROPORCIÓN",
            (2, "SHAPE GEOMETRY, STROKE & ASPECT RATIO") => "GEOMETRIA, CONTORNO E PROPORÇÃO",
            (3, "SHAPE GEOMETRY, STROKE & ASPECT RATIO") => "GÉOMÉTRIE, CONTOUR ET PROPORTIONS",
            (4, "SHAPE GEOMETRY, STROKE & ASPECT RATIO") => "GEOMETRIA, BORDO E PROPORZIONI",
            (5, "SHAPE GEOMETRY, STROKE & ASPECT RATIO") => "FORM, KONTUR UND SEITENVERHÄLTNIS",
            (6, "SHAPE GEOMETRY, STROKE & ASPECT RATIO") => "形状、輪郭、アスペクト比",
            (7, "SHAPE GEOMETRY, STROKE & ASPECT RATIO") => "形状、描边和宽高比",
            (1, "Stroke") => "Contorno",
            (2, "Stroke") => "Contorno",
            (3, "Stroke") => "Contour",
            (4, "Stroke") => "Bordo",
            (5, "Stroke") => "Kontur",
            (6, "Stroke") => "輪郭",
            (7, "Stroke") => "描边",
            (1, "Roundness") => "Redondez",
            (2, "Roundness") => "Arredondamento",
            (3, "Roundness") => "Arrondi",
            (4, "Roundness") => "Arrotondamento",
            (5, "Roundness") => "Rundung",
            (6, "Roundness") => "丸み",
            (7, "Roundness") => "圆角度",
            (1, "Shadow") => "Sombra",
            (2, "Shadow") => "Sombra",
            (3, "Shadow") => "Ombre",
            (4, "Shadow") => "Ombra",
            (5, "Shadow") => "Schatten",
            (6, "Shadow") => "影",
            (7, "Shadow") => "阴影",
            (1, "Scale") => "Escala",
            (2, "Scale") => "Escala",
            (3, "Scale") => "Échelle",
            (4, "Scale") => "Scala",
            (5, "Scale") => "Skalierung",
            (6, "Scale") => "倍率",
            (7, "Scale") => "缩放",
            (1, "Width") => "Ancho",
            (2, "Width") => "Largura",
            (3, "Width") => "Largeur",
            (4, "Width") => "Larghezza",
            (5, "Width") => "Breite",
            (6, "Width") => "幅",
            (7, "Width") => "宽度",
            (1, "Height") => "Alto",
            (2, "Height") => "Altura",
            (3, "Height") => "Hauteur",
            (4, "Height") => "Altezza",
            (5, "Height") => "Höhe",
            (6, "Height") => "高さ",
            (7, "Height") => "高度",
            (1, "STROKE COLOR") => "COLOR DEL CONTORNO",
            (2, "STROKE COLOR") => "COR DO CONTORNO",
            (3, "STROKE COLOR") => "COULEUR DU CONTOUR",
            (4, "STROKE COLOR") => "COLORE BORDO",
            (5, "STROKE COLOR") => "KONTURFARBE",
            (6, "STROKE COLOR") => "輪郭の色",
            (7, "STROKE COLOR") => "描边颜色",
            (1, "Reset Shape & Scale") => "Restablecer forma y escala",
            (2, "Reset Shape & Scale") => "Redefinir forma e escala",
            (3, "Reset Shape & Scale") => "Réinitialiser la forme et l’échelle",
            (4, "Reset Shape & Scale") => "Reimposta forma e scala",
            (5, "Reset Shape & Scale") => "Form und Skalierung zurücksetzen",
            (6, "Reset Shape & Scale") => "形状と倍率をリセット",
            (7, "Reset Shape & Scale") => "重置形状和缩放",
            (1, "Inactive (Cleared)") => "Inactivo (sin asignar)",
            (2, "Inactive (Cleared)") => "Inativo (limpo)",
            (3, "Inactive (Cleared)") => "Inactif (effacé)",
            (4, "Inactive (Cleared)") => "Inattivo (cancellato)",
            (5, "Inactive (Cleared)") => "Inaktiv (gelöscht)",
            (6, "Inactive (Cleared)") => "無効（解除済み）",
            (7, "Inactive (Cleared)") => "未激活（已清除）",
            (1, "KEYBOARD BINDING (EXCLUSIVE)") => "ASIGNACIÓN DE TECLADO (EXCLUSIVA)",
            (2, "KEYBOARD BINDING (EXCLUSIVE)") => "VÍNCULO DE TECLADO (EXCLUSIVO)",
            (3, "KEYBOARD BINDING (EXCLUSIVE)") => "AFFECTATION CLAVIER (EXCLUSIVE)",
            (4, "KEYBOARD BINDING (EXCLUSIVE)") => "ASSEGNAZIONE TASTIERA (ESCLUSIVA)",
            (5, "KEYBOARD BINDING (EXCLUSIVE)") => "TASTATURBELEGUNG (EXKLUSIV)",
            (6, "KEYBOARD BINDING (EXCLUSIVE)") => "キーボード割り当て（排他的）",
            (7, "KEYBOARD BINDING (EXCLUSIVE)") => "键盘绑定（独占）",
            (1, "MOUSE / ACTION BINDING (EXCLUSIVE)") => "ASIGNACIÓN DE RATÓN / ACCIÓN (EXCLUSIVA)",
            (2, "MOUSE / ACTION BINDING (EXCLUSIVE)") => "VÍNCULO DE MOUSE / AÇÃO (EXCLUSIVO)",
            (3, "MOUSE / ACTION BINDING (EXCLUSIVE)") => "AFFECTATION SOURIS / ACTION (EXCLUSIVE)",
            (4, "MOUSE / ACTION BINDING (EXCLUSIVE)") => "ASSEGNAZIONE MOUSE / AZIONE (ESCLUSIVA)",
            (5, "MOUSE / ACTION BINDING (EXCLUSIVE)") => "MAUS-/AKTIONSBELEGUNG (EXKLUSIV)",
            (6, "MOUSE / ACTION BINDING (EXCLUSIVE)") => "マウス／アクション割り当て（排他的）",
            (7, "MOUSE / ACTION BINDING (EXCLUSIVE)") => "鼠标/动作绑定（独占）",
            (1, "Unassigned") => "Sin asignar",
            (2, "Unassigned") => "Não atribuído",
            (3, "Unassigned") => "Non attribué",
            (4, "Unassigned") => "Non assegnato",
            (5, "Unassigned") => "Nicht zugewiesen",
            (6, "Unassigned") => "未割り当て",
            (7, "Unassigned") => "未分配",
            (1, "Built-in") => "Integrado",
            (2, "Built-in") => "Integrado",
            (3, "Built-in") => "Intégré",
            (4, "Built-in") => "Integrato",
            (5, "Built-in") => "Integriert",
            (6, "Built-in") => "内蔵",
            (7, "Built-in") => "内置",
            (1, "None") => "Ninguno",
            (2, "None") => "Nenhum",
            (3, "None") => "Aucun",
            (4, "None") => "Nessuno",
            (5, "None") => "Keine",
            (6, "None") => "なし",
            (7, "None") => "无",
            (1, "Pass-Thru: ON") => "Paso directo: ACTIVADO",
            (2, "Pass-Thru: ON") => "Passagem: ATIVADA",
            (3, "Pass-Thru: ON") => "Transmission : ACTIVÉE",
            (4, "Pass-Thru: ON") => "Passaggio: ATTIVO",
            (5, "Pass-Thru: ON") => "Durchleitung: EIN",
            (6, "Pass-Thru: ON") => "パススルー：オン",
            (7, "Pass-Thru: ON") => "直通：开启",
            (1, "Pass-Thru: OFF") => "Paso directo: DESACTIVADO",
            (2, "Pass-Thru: OFF") => "Passagem: DESATIVADA",
            (3, "Pass-Thru: OFF") => "Transmission : DÉSACTIVÉE",
            (4, "Pass-Thru: OFF") => "Passaggio: DISATTIVO",
            (5, "Pass-Thru: OFF") => "Durchleitung: AUS",
            (6, "Pass-Thru: OFF") => "パススルー：オフ",
            (7, "Pass-Thru: OFF") => "直通：关闭",
            (1, "Mode: Toggle") => "Modo: alternar",
            (2, "Mode: Toggle") => "Modo: alternar",
            (3, "Mode: Toggle") => "Mode : bascule",
            (4, "Mode: Toggle") => "Modalità: interruttore",
            (5, "Mode: Toggle") => "Modus: Umschalten",
            (6, "Mode: Toggle") => "モード：切替",
            (7, "Mode: Toggle") => "模式：切换",
            (1, "Mode: Hold") => "Modo: mantener",
            (2, "Mode: Hold") => "Modo: pressionar",
            (3, "Mode: Hold") => "Mode : maintenir",
            (4, "Mode: Hold") => "Modalità: pressione",
            (5, "Mode: Hold") => "Modus: Halten",
            (6, "Mode: Hold") => "モード：長押し",
            (7, "Mode: Hold") => "模式：按住",
            (1, "Swipe: ON") => "Deslizar: ACTIVADO",
            (2, "Swipe: ON") => "Deslizar: ATIVADO",
            (3, "Swipe: ON") => "Glissement : ACTIVÉ",
            (4, "Swipe: ON") => "Scorrimento: ATTIVO",
            (5, "Swipe: ON") => "Wischen: EIN",
            (6, "Swipe: ON") => "スワイプ：オン",
            (7, "Swipe: ON") => "滑动：开启",
            (1, "Swipe: OFF") => "Deslizar: DESACTIVADO",
            (2, "Swipe: OFF") => "Deslizar: DESATIVADO",
            (3, "Swipe: OFF") => "Glissement : DÉSACTIVÉ",
            (4, "Swipe: OFF") => "Scorrimento: DISATTIVO",
            (5, "Swipe: OFF") => "Wischen: AUS",
            (6, "Swipe: OFF") => "スワイプ：オフ",
            (7, "Swipe: OFF") => "滑动：关闭",
            (1, "Delete Button") => "Eliminar botón",
            (2, "Delete Button") => "Excluir botão",
            (3, "Delete Button") => "Supprimer le bouton",
            (4, "Delete Button") => "Elimina pulsante",
            (5, "Delete Button") => "Schaltfläche löschen",
            (6, "Delete Button") => "ボタンを削除",
            (7, "Delete Button") => "删除按钮",
            (1, "Visible: YES") => "Visible: SÍ",
            (2, "Visible: YES") => "Visível: SIM",
            (3, "Visible: YES") => "Visible : OUI",
            (4, "Visible: YES") => "Visibile: SÌ",
            (5, "Visible: YES") => "Sichtbar: JA",
            (6, "Visible: YES") => "表示：はい",
            (7, "Visible: YES") => "可见：是",
            (1, "Visible: NO") => "Visible: NO",
            (2, "Visible: NO") => "Visível: NÃO",
            (3, "Visible: NO") => "Visible : NON",
            (4, "Visible: NO") => "Visibile: NO",
            (5, "Visible: NO") => "Sichtbar: NEIN",
            (6, "Visible: NO") => "表示：いいえ",
            (7, "Visible: NO") => "可见：否",
            (1, "Copy") => "Copiar",
            (2, "Copy") => "Copiar",
            (3, "Copy") => "Copier",
            (4, "Copy") => "Copia",
            (5, "Copy") => "Kopieren",
            (6, "Copy") => "コピー",
            (7, "Copy") => "复制",
            (1, "Discard & Exit") => "Descartar y salir",
            (2, "Discard & Exit") => "Descartar e sair",
            (3, "Discard & Exit") => "Abandonner et quitter",
            (4, "Discard & Exit") => "Scarta ed esci",
            (5, "Discard & Exit") => "Verwerfen und beenden",
            (6, "Discard & Exit") => "破棄して終了",
            (7, "Discard & Exit") => "放弃并退出",
            (1, "Option A: Replace existing preset (Protected)") => "Opción A: Reemplazar el preajuste existente (protegido)",
            (2, "Option A: Replace existing preset (Protected)") => "Opção A: Substituir a predefinição existente (protegida)",
            (3, "Option A: Replace existing preset (Protected)") => "Option A : Remplacer le préréglage existant (protégé)",
            (4, "Option A: Replace existing preset (Protected)") => "Opzione A: Sostituisci la preimpostazione esistente (protetta)",
            (5, "Option A: Replace existing preset (Protected)") => "Option A: Vorhandenes Preset ersetzen (geschützt)",
            (6, "Option A: Replace existing preset (Protected)") => "オプションA：既存のプリセットを置換（保護）",
            (7, "Option A: Replace existing preset (Protected)") => "选项 A：替换现有预设（受保护）",
            (1, "Option A: Replace existing preset") => "Opción A: Reemplazar el preajuste existente",
            (2, "Option A: Replace existing preset") => "Opção A: Substituir a predefinição existente",
            (3, "Option A: Replace existing preset") => "Option A : Remplacer le préréglage existant",
            (4, "Option A: Replace existing preset") => "Opzione A: Sostituisci la preimpostazione esistente",
            (5, "Option A: Replace existing preset") => "Option A: Vorhandenes Preset ersetzen",
            (6, "Option A: Replace existing preset") => "オプションA：既存のプリセットを置換",
            (7, "Option A: Replace existing preset") => "选项 A：替换现有预设",
            (1, "Default layout cannot be overwritten. Please create a new preset below.") => "La distribución predeterminada no se puede sobrescribir. Crea un preajuste nuevo abajo.",
            (2, "Default layout cannot be overwritten. Please create a new preset below.") => "O layout padrão não pode ser sobrescrito. Crie uma nova predefinição abaixo.",
            (3, "Default layout cannot be overwritten. Please create a new preset below.") => "La disposition par défaut ne peut pas être remplacée. Créez un nouveau préréglage ci-dessous.",
            (4, "Default layout cannot be overwritten. Please create a new preset below.") => "Il layout predefinito non può essere sovrascritto. Crea una nuova preimpostazione qui sotto.",
            (5, "Default layout cannot be overwritten. Please create a new preset below.") => "Das Standardlayout kann nicht überschrieben werden. Erstelle unten ein neues Preset.",
            (6, "Default layout cannot be overwritten. Please create a new preset below.") => "既定のレイアウトは上書きできません。下で新しいプリセットを作成してください。",
            (7, "Default layout cannot be overwritten. Please create a new preset below.") => "默认布局无法覆盖。请在下方创建新预设。",
            (1, "Protected") => "Protegido",
            (2, "Protected") => "Protegido",
            (3, "Protected") => "Protégé",
            (4, "Protected") => "Protetto",
            (5, "Protected") => "Geschützt",
            (6, "Protected") => "保護",
            (7, "Protected") => "受保护",
            (1, "Replace & Save") => "Reemplazar y guardar",
            (2, "Replace & Save") => "Substituir e salvar",
            (3, "Replace & Save") => "Remplacer et enregistrer",
            (4, "Replace & Save") => "Sostituisci e salva",
            (5, "Replace & Save") => "Ersetzen und speichern",
            (6, "Replace & Save") => "置換して保存",
            (7, "Replace & Save") => "替换并保存",
            (1, "OPTION B: CREATE A NEW PRESET AS...") => "OPCIÓN B: CREAR UN PREAJUSTE NUEVO COMO...",
            (2, "OPTION B: CREATE A NEW PRESET AS...") => "OPÇÃO B: CRIAR UMA NOVA PREDEFINIÇÃO COMO...",
            (3, "OPTION B: CREATE A NEW PRESET AS...") => "OPTION B : CRÉER UN NOUVEAU PRÉRÉGLAGE SOUS...",
            (4, "OPTION B: CREATE A NEW PRESET AS...") => "OPZIONE B: CREA UNA NUOVA PREIMPOSTAZIONE COME...",
            (5, "OPTION B: CREATE A NEW PRESET AS...") => "OPTION B: NEUES PRESET ERSTELLEN ALS...",
            (6, "OPTION B: CREATE A NEW PRESET AS...") => "オプションB：新しいプリセットとして作成...",
            (7, "OPTION B: CREATE A NEW PRESET AS...") => "选项 B：另存为新的预设...",
            (1, "NEW PRESET NAME") => "NOMBRE DEL NUEVO PREAJUSTE",
            (2, "NEW PRESET NAME") => "NOME DA NOVA PREDEFINIÇÃO",
            (3, "NEW PRESET NAME") => "NOM DU NOUVEAU PRÉRÉGLAGE",
            (4, "NEW PRESET NAME") => "NOME NUOVA PREIMPOSTAZIONE",
            (5, "NEW PRESET NAME") => "NAME DES NEUEN PRESETS",
            (6, "NEW PRESET NAME") => "新しいプリセット名",
            (7, "NEW PRESET NAME") => "新预设名称",
            (1, "DESCRIPTION") => "DESCRIPCIÓN",
            (2, "DESCRIPTION") => "DESCRIÇÃO",
            (3, "DESCRIPTION") => "DESCRIPTION",
            (4, "DESCRIPTION") => "DESCRIZIONE",
            (5, "DESCRIPTION") => "BESCHREIBUNG",
            (6, "DESCRIPTION") => "説明",
            (7, "DESCRIPTION") => "描述",
            (1, "Tap to type") => "Toca para escribir",
            (2, "Tap to type") => "Toque para digitar",
            (3, "Tap to type") => "Touchez pour saisir",
            (4, "Tap to type") => "Tocca per digitare",
            (5, "Tap to type") => "Zum Eingeben tippen",
            (6, "Tap to type") => "タップして入力",
            (7, "Tap to type") => "点按输入",
            (1, "Tap Name or Desc to type; press Enter, then tap Create New Preset.") => "Toca Nombre o Descripción para escribir; pulsa Intro y luego Crear preajuste nuevo.",
            (2, "Tap Name or Desc to type; press Enter, then tap Create New Preset.") => "Toque em Nome ou Descrição para digitar; pressione Enter e depois Criar nova predefinição.",
            (3, "Tap Name or Desc to type; press Enter, then tap Create New Preset.") => "Touchez Nom ou Description pour saisir ; appuyez sur Entrée, puis sur Créer un nouveau préréglage.",
            (4, "Tap Name or Desc to type; press Enter, then tap Create New Preset.") => "Tocca Nome o Descrizione; premi Invio, poi Crea nuova preimpostazione.",
            (5, "Tap Name or Desc to type; press Enter, then tap Create New Preset.") => "Tippe auf Name oder Beschreibung, drücke Enter und dann Neues Preset erstellen.",
            (6, "Tap Name or Desc to type; press Enter, then tap Create New Preset.") => "名前または説明をタップして入力し、Enterを押してから新しいプリセットを作成してください。",
            (7, "Tap Name or Desc to type; press Enter, then tap Create New Preset.") => "点按名称或描述输入；按 Enter，然后点按创建新预设。",
            (1, "Create New Preset & Save") => "Crear preajuste nuevo y guardar",
            (2, "Create New Preset & Save") => "Criar nova predefinição e salvar",
            (3, "Create New Preset & Save") => "Créer un nouveau préréglage et enregistrer",
            (4, "Create New Preset & Save") => "Crea nuova preimpostazione e salva",
            (5, "Create New Preset & Save") => "Neues Preset erstellen und speichern",
            (6, "Create New Preset & Save") => "新しいプリセットを作成して保存",
            (7, "Create New Preset & Save") => "创建新预设并保存",
            (1, "Resume") => "Continuar",
            (2, "Resume") => "Retomar",
            (3, "Resume") => "Reprendre",
            (4, "Resume") => "Riprendi",
            (5, "Resume") => "Fortsetzen",
            (6, "Resume") => "再開",
            (7, "Resume") => "继续",
            (1, "Save Preset (Replace / Save As...)") => "Guardar preajuste (reemplazar / guardar como...)",
            (2, "Save Preset (Replace / Save As...)") => "Salvar predefinição (substituir / salvar como...)",
            (3, "Save Preset (Replace / Save As...)") => "Enregistrer le préréglage (remplacer / enregistrer sous...)",
            (4, "Save Preset (Replace / Save As...)") => "Salva preimpostazione (sostituisci / salva con nome...)",
            (5, "Save Preset (Replace / Save As...)") => "Preset speichern (Ersetzen / Speichern unter...)",
            (6, "Save Preset (Replace / Save As...)") => "プリセットを保存（置換／名前を付けて保存...）",
            (7, "Save Preset (Replace / Save As...)") => "保存预设（替换/另存为...）",
            (1, "Reset Canvas to Default Layout") => "Restablecer el lienzo al diseño predeterminado",
            (2, "Reset Canvas to Default Layout") => "Redefinir tela para o layout padrão",
            (3, "Reset Canvas to Default Layout") => "Réinitialiser le canevas à la disposition par défaut",
            (4, "Reset Canvas to Default Layout") => "Reimposta area al layout predefinito",
            (5, "Reset Canvas to Default Layout") => "Leinwand auf Standardlayout zurücksetzen",
            (6, "Reset Canvas to Default Layout") => "キャンバスを既定のレイアウトに戻す",
            (7, "Reset Canvas to Default Layout") => "将画布重置为默认布局",
            (1, "3. MOVEMENT, JOYSTICK AREA & GRID SNAP") => "3. MOVIMIENTO, ZONA DEL JOYSTICK Y CUADRÍCULA",
            (2, "3. MOVEMENT, JOYSTICK AREA & GRID SNAP") => "3. MOVIMENTO, ÁREA DO JOYSTICK E GRADE",
            (3, "3. MOVEMENT, JOYSTICK AREA & GRID SNAP") => "3. MOUVEMENT, ZONE DU JOYSTICK ET GRILLE",
            (4, "3. MOVEMENT, JOYSTICK AREA & GRID SNAP") => "3. MOVIMENTO, AREA JOYSTICK E GRIGLIA",
            (5, "3. MOVEMENT, JOYSTICK AREA & GRID SNAP") => "3. BEWEGUNG, JOYSTICK-BEREICH UND RASTER",
            (6, "3. MOVEMENT, JOYSTICK AREA & GRID SNAP") => "3. 移動、ジョイスティック範囲、グリッド",
            (7, "3. MOVEMENT, JOYSTICK AREA & GRID SNAP") => "3. 移动、摇杆区域和网格吸附",
            (1, "Move: D-Pad") => "Movimiento: cruceta",
            (2, "Move: D-Pad") => "Mover: direcional",
            (3, "Move: D-Pad") => "Déplacement : croix",
            (4, "Move: D-Pad") => "Movimento: croce",
            (5, "Move: D-Pad") => "Bewegen: Steuerkreuz",
            (6, "Move: D-Pad") => "移動：十字キー",
            (7, "Move: D-Pad") => "移动：方向键",
            (1, "Move: Joystick") => "Movimiento: joystick",
            (2, "Move: Joystick") => "Mover: joystick",
            (3, "Move: Joystick") => "Déplacement : joystick",
            (4, "Move: Joystick") => "Movimento: joystick",
            (5, "Move: Joystick") => "Bewegen: Joystick",
            (6, "Move: Joystick") => "移動：ジョイスティック",
            (7, "Move: Joystick") => "移动：摇杆",
            (1, "Move: Tap Stick") => "Movimiento: tocar joystick",
            (2, "Move: Tap Stick") => "Mover: tocar analógico",
            (3, "Move: Tap Stick") => "Déplacement : toucher le stick",
            (4, "Move: Tap Stick") => "Movimento: tocca levetta",
            (5, "Move: Tap Stick") => "Bewegen: Stick antippen",
            (6, "Move: Tap Stick") => "移動：スティックをタップ",
            (7, "Move: Tap Stick") => "移动：点击摇杆",
            (1, "Area: Mid-Left") => "Zona: centro-izquierda",
            (2, "Area: Mid-Left") => "Área: meio à esquerda",
            (3, "Area: Mid-Left") => "Zone : milieu gauche",
            (4, "Area: Mid-Left") => "Area: centro-sinistra",
            (5, "Area: Mid-Left") => "Bereich: Mitte links",
            (6, "Area: Mid-Left") => "範囲：左中央",
            (7, "Area: Mid-Left") => "区域：中左",
            (1, "Area: Right Side") => "Zona: lado derecho",
            (2, "Area: Right Side") => "Área: lado direito",
            (3, "Area: Right Side") => "Zone : côté droit",
            (4, "Area: Right Side") => "Area: lato destro",
            (5, "Area: Right Side") => "Bereich: rechte Seite",
            (6, "Area: Right Side") => "範囲：右側",
            (7, "Area: Right Side") => "区域：右侧",
            (1, "Area: Fixed") => "Zona: fija",
            (2, "Area: Fixed") => "Área: fixa",
            (3, "Area: Fixed") => "Zone : fixe",
            (4, "Area: Fixed") => "Area: fissa",
            (5, "Area: Fixed") => "Bereich: fest",
            (6, "Area: Fixed") => "範囲：固定",
            (7, "Area: Fixed") => "区域：固定",
            (1, "Area: Follow") => "Zona: seguir dedo",
            (2, "Area: Follow") => "Área: seguir dedo",
            (3, "Area: Follow") => "Zone : suivre le doigt",
            (4, "Area: Follow") => "Area: segui dito",
            (5, "Area: Follow") => "Bereich: Finger folgen",
            (6, "Area: Follow") => "範囲：指に追従",
            (7, "Area: Follow") => "区域：跟随手指",
            (1, "Grid Snap: ON") => "Ajuste a cuadrícula: ACTIVADO",
            (2, "Grid Snap: ON") => "Ajustar à grade: ATIVADO",
            (3, "Grid Snap: ON") => "Alignement sur la grille : ACTIVÉ",
            (4, "Grid Snap: ON") => "Aggancio griglia: ATTIVO",
            (5, "Grid Snap: ON") => "Am Raster ausrichten: EIN",
            (6, "Grid Snap: ON") => "グリッド吸着：オン",
            (7, "Grid Snap: ON") => "网格吸附：开启",
            (1, "Grid Snap: OFF") => "Ajuste a cuadrícula: DESACTIVADO",
            (2, "Grid Snap: OFF") => "Ajustar à grade: DESATIVADO",
            (3, "Grid Snap: OFF") => "Alignement sur la grille : DÉSACTIVÉ",
            (4, "Grid Snap: OFF") => "Aggancio griglia: DISATTIVO",
            (5, "Grid Snap: OFF") => "Am Raster ausrichten: AUS",
            (6, "Grid Snap: OFF") => "グリッド吸着：オフ",
            (7, "Grid Snap: OFF") => "网格吸附：关闭",
            (1, "Hidden: SHOWN") => "Ocultos: MOSTRAR",
            (2, "Hidden: SHOWN") => "Ocultos: EXIBIR",
            (3, "Hidden: SHOWN") => "Masqués : AFFICHÉS",
            (4, "Hidden: SHOWN") => "Nascosti: MOSTRATI",
            (5, "Hidden: SHOWN") => "Ausgeblendete: ANZEIGEN",
            (6, "Hidden: SHOWN") => "非表示：表示",
            (7, "Hidden: SHOWN") => "隐藏项：显示",
            (1, "Hidden: HIDE") => "Ocultos: OCULTAR",
            (2, "Hidden: HIDE") => "Ocultos: OCULTAR",
            (3, "Hidden: HIDE") => "Masqués : MASQUER",
            (4, "Hidden: HIDE") => "Nascosti: NASCONDI",
            (5, "Hidden: HIDE") => "Ausgeblendete: AUSBLENDEN",
            (6, "Hidden: HIDE") => "非表示：隠す",
            (7, "Hidden: HIDE") => "隐藏项：隐藏",
            (1, "MCPE Custom Button — Choose Exclusive Binding") => "Botón personalizado MCPE — Elegir asignación exclusiva",
            (2, "MCPE Custom Button — Choose Exclusive Binding") => "Botão personalizado MCPE — Escolher vínculo exclusivo",
            (3, "MCPE Custom Button — Choose Exclusive Binding") => "Bouton personnalisé MCPE — Choisir une affectation exclusive",
            (4, "MCPE Custom Button — Choose Exclusive Binding") => "Pulsante personalizzato MCPE — Scegli associazione esclusiva",
            (5, "MCPE Custom Button — Choose Exclusive Binding") => "Benutzerdefinierte MCPE-Taste — Exklusive Belegung wählen",
            (6, "MCPE Custom Button — Choose Exclusive Binding") => "MCPEカスタムボタン — 排他的な割り当てを選択",
            (7, "MCPE Custom Button — Choose Exclusive Binding") => "MCPE自定义按钮 — 选择独占绑定",
            (1, "Exclusive binding: Keyboard OR Mouse (selecting one clears the other).") => "Asignación exclusiva: teclado O ratón (al elegir uno se borra el otro).",
            (2, "Exclusive binding: Keyboard OR Mouse (selecting one clears the other).") => "Vínculo exclusivo: teclado OU mouse (ao escolher um, o outro é removido).",
            (3, "Exclusive binding: Keyboard OR Mouse (selecting one clears the other).") => "Affectation exclusive : clavier OU souris (en choisir un efface l’autre).",
            (4, "Exclusive binding: Keyboard OR Mouse (selecting one clears the other).") => "Associazione esclusiva: tastiera O mouse (sceglierne uno rimuove l’altro).",
            (5, "Exclusive binding: Keyboard OR Mouse (selecting one clears the other).") => "Exklusive Belegung: Tastatur ODER Maus (die andere wird dabei gelöscht).",
            (6, "Exclusive binding: Keyboard OR Mouse (selecting one clears the other).") => "排他的な割り当て：キーボードまたはマウス（一方を選ぶと他方は解除されます）。",
            (7, "Exclusive binding: Keyboard OR Mouse (selecting one clears the other).") => "独占绑定：键盘或鼠标（选择其中一个会清除另一个）。",
            (1, "Keyboard Key") => "Tecla del teclado",
            (2, "Keyboard Key") => "Tecla do teclado",
            (3, "Keyboard Key") => "Touche du clavier",
            (4, "Keyboard Key") => "Tasto della tastiera",
            (5, "Keyboard Key") => "Tastaturtaste",
            (6, "Keyboard Key") => "キーボードキー",
            (7, "Keyboard Key") => "键盘按键",
            (1, "Bind 1 key (clears mouse binding)") => "Asignar 1 tecla (borra la asignación del ratón)",
            (2, "Bind 1 key (clears mouse binding)") => "Vincular 1 tecla (remove o vínculo do mouse)",
            (3, "Bind 1 key (clears mouse binding)") => "Affecter 1 touche (efface l’affectation de la souris)",
            (4, "Bind 1 key (clears mouse binding)") => "Associa 1 tasto (rimuove l’associazione del mouse)",
            (5, "Bind 1 key (clears mouse binding)") => "1 Taste belegen (löscht die Mausbelegung)",
            (6, "Bind 1 key (clears mouse binding)") => "キーを1つ割り当て（マウスの割り当てを解除）",
            (7, "Bind 1 key (clears mouse binding)") => "绑定一个按键（清除鼠标绑定）",
            (1, "Full 104-Key horizontal PC keyboard") => "Teclado horizontal de PC de 104 teclas",
            (2, "Full 104-Key horizontal PC keyboard") => "Teclado horizontal de PC com 104 teclas",
            (3, "Full 104-Key horizontal PC keyboard") => "Clavier PC horizontal de 104 touches",
            (4, "Full 104-Key horizontal PC keyboard") => "Tastiera PC orizzontale a 104 tasti",
            (5, "Full 104-Key horizontal PC keyboard") => "Horizontale PC-Tastatur mit 104 Tasten",
            (6, "Full 104-Key horizontal PC keyboard") => "104キーの横型PCキーボード",
            (7, "Full 104-Key horizontal PC keyboard") => "104键横向电脑键盘",
            (1, "Mouse & Actions") => "Ratón y acciones",
            (2, "Mouse & Actions") => "Mouse e ações",
            (3, "Mouse & Actions") => "Souris et actions",
            (4, "Mouse & Actions") => "Mouse e azioni",
            (5, "Mouse & Actions") => "Maus und Aktionen",
            (6, "Mouse & Actions") => "マウスとアクション",
            (7, "Mouse & Actions") => "鼠标与操作",
            (1, "Bind 1 mouse/action (clears key)") => "Asignar 1 acción/ratón (borra la tecla)",
            (2, "Bind 1 mouse/action (clears key)") => "Vincular 1 mouse/ação (remove a tecla)",
            (3, "Bind 1 mouse/action (clears key)") => "Affecter 1 souris/action (efface la touche)",
            (4, "Bind 1 mouse/action (clears key)") => "Associa 1 mouse/azione (rimuove il tasto)",
            (5, "Bind 1 mouse/action (clears key)") => "1 Maus/Aktion belegen (löscht die Taste)",
            (6, "Bind 1 mouse/action (clears key)") => "マウス／アクションを1つ割り当て（キーを解除）",
            (7, "Bind 1 mouse/action (clears key)") => "绑定一个鼠标/操作（清除按键）",
            (1, "LMB, RMB, MMB, Scroll, Look & Actions") => "Clic izquierdo, derecho y central, rueda, cámara y acciones",
            (2, "LMB, RMB, MMB, Scroll, Look & Actions") => "Botões esquerdo, direito e do meio, rolagem, visão e ações",
            (3, "LMB, RMB, MMB, Scroll, Look & Actions") => "Clics gauche, droit et central, molette, vue et actions",
            (4, "LMB, RMB, MMB, Scroll, Look & Actions") => "Tasti sinistro, destro e centrale, rotella, visuale e azioni",
            (5, "LMB, RMB, MMB, Scroll, Look & Actions") => "Linke, rechte und mittlere Taste, Scrollrad, Blick und Aktionen",
            (6, "LMB, RMB, MMB, Scroll, Look & Actions") => "左・右・中クリック、スクロール、視点、アクション",
            (7, "LMB, RMB, MMB, Scroll, Look & Actions") => "鼠标左键、右键、中键、滚轮、视角和操作",
            (1, "⌨ Type / Capture Key (System / Physical Keyboard)") => "⌨ Escribir / capturar tecla (teclado del sistema o físico)",
            (2, "⌨ Type / Capture Key (System / Physical Keyboard)") => "⌨ Digitar / capturar tecla (teclado do sistema ou físico)",
            (3, "⌨ Type / Capture Key (System / Physical Keyboard)") => "⌨ Saisir / capturer une touche (clavier système ou physique)",
            (4, "⌨ Type / Capture Key (System / Physical Keyboard)") => "⌨ Digita / acquisisci tasto (tastiera di sistema o fisica)",
            (5, "⌨ Type / Capture Key (System / Physical Keyboard)") => "⌨ Taste eingeben/erfassen (System- oder physische Tastatur)",
            (6, "⌨ Type / Capture Key (System / Physical Keyboard)") => "⌨ キーを入力／取得（システム／物理キーボード）",
            (7, "⌨ Type / Capture Key (System / Physical Keyboard)") => "⌨ 输入/捕获按键（系统/实体键盘）",
            (1, "Clear / Unassign Slot") => "Borrar / quitar asignación",
            (2, "Clear / Unassign Slot") => "Limpar / remover vínculo",
            (3, "Clear / Unassign Slot") => "Effacer / supprimer l’affectation",
            (4, "Clear / Unassign Slot") => "Cancella / rimuovi assegnazione",
            (5, "Clear / Unassign Slot") => "Belegung löschen / entfernen",
            (6, "Clear / Unassign Slot") => "割り当てをクリア／解除",
            (7, "Clear / Unassign Slot") => "清除/取消槽位绑定",
            (1, "Send Custom Input — Choose Input Type") => "Enviar entrada personalizada — Elegir tipo de entrada",
            (2, "Send Custom Input — Choose Input Type") => "Enviar entrada personalizada — Escolher tipo de entrada",
            (3, "Send Custom Input — Choose Input Type") => "Envoyer une entrée personnalisée — Choisir le type d’entrée",
            (4, "Send Custom Input — Choose Input Type") => "Invia input personalizzato — Scegli tipo di input",
            (5, "Send Custom Input — Choose Input Type") => "Benutzerdefinierte Eingabe senden — Eingabetyp wählen",
            (6, "Send Custom Input — Choose Input Type") => "カスタム入力を送信 — 入力タイプを選択",
            (7, "Send Custom Input — Choose Input Type") => "发送自定义输入 — 选择输入类型",
            (1, "Tap any physical key, use System Keyboard, or pick from the PC layout below.") => "Pulsa una tecla física, usa el teclado del sistema o elige una tecla del teclado de PC de abajo.",
            (2, "Tap any physical key, use System Keyboard, or pick from the PC layout below.") => "Toque uma tecla física, use o teclado do sistema ou escolha no layout de PC abaixo.",
            (3, "Tap any physical key, use System Keyboard, or pick from the PC layout below.") => "Appuyez sur une touche physique, utilisez le clavier système ou choisissez dans le clavier PC ci-dessous.",
            (4, "Tap any physical key, use System Keyboard, or pick from the PC layout below.") => "Premi un tasto fisico, usa la tastiera di sistema o scegli dal layout PC qui sotto.",
            (5, "Tap any physical key, use System Keyboard, or pick from the PC layout below.") => "Drücke eine physische Taste, nutze die Systemtastatur oder wähle unten im PC-Layout.",
            (6, "Tap any physical key, use System Keyboard, or pick from the PC layout below.") => "物理キーを押すか、システムキーボードを使うか、下のPC配列から選択してください。",
            (7, "Tap any physical key, use System Keyboard, or pick from the PC layout below.") => "按下实体按键、使用系统键盘，或从下方电脑键盘布局中选择。",
            (1, "Each GoyControl button can trigger up to 3 Keyboard or Mouse events simultaneously.") => "Cada botón de GoyControl puede activar hasta 3 eventos de teclado o ratón a la vez.",
            (2, "Each GoyControl button can trigger up to 3 Keyboard or Mouse events simultaneously.") => "Cada botão do GoyControl pode acionar até 3 eventos de teclado ou mouse simultaneamente.",
            (3, "Each GoyControl button can trigger up to 3 Keyboard or Mouse events simultaneously.") => "Chaque bouton GoyControl peut déclencher jusqu’à 3 événements clavier ou souris simultanément.",
            (4, "Each GoyControl button can trigger up to 3 Keyboard or Mouse events simultaneously.") => "Ogni pulsante GoyControl può attivare fino a 3 eventi di tastiera o mouse contemporaneamente.",
            (5, "Each GoyControl button can trigger up to 3 Keyboard or Mouse events simultaneously.") => "Jede GoyControl-Taste kann bis zu 3 Tastatur- oder Mausereignisse gleichzeitig auslösen.",
            (6, "Each GoyControl button can trigger up to 3 Keyboard or Mouse events simultaneously.") => "各GoyControlボタンは、キーボードまたはマウスのイベントを最大3つ同時に実行できます。",
            (7, "Each GoyControl button can trigger up to 3 Keyboard or Mouse events simultaneously.") => "每个 GoyControl 按钮最多可同时触发 3 个键盘或鼠标事件。",
            (1, "MCPE Exclusive Keyboard Binding (Clears Mouse)") => "Asignación exclusiva de teclado MCPE (borra el ratón)",
            (2, "MCPE Exclusive Keyboard Binding (Clears Mouse)") => "Vínculo exclusivo de teclado MCPE (remove o mouse)",
            (3, "MCPE Exclusive Keyboard Binding (Clears Mouse)") => "Affectation clavier exclusive MCPE (efface la souris)",
            (4, "MCPE Exclusive Keyboard Binding (Clears Mouse)") => "Associazione esclusiva tastiera MCPE (rimuove il mouse)",
            (5, "MCPE Exclusive Keyboard Binding (Clears Mouse)") => "Exklusive MCPE-Tastaturbelegung (löscht die Mausbelegung)",
            (6, "MCPE Exclusive Keyboard Binding (Clears Mouse)") => "MCPEキーボードの排他的割り当て（マウスを解除）",
            (7, "MCPE Exclusive Keyboard Binding (Clears Mouse)") => "MCPE键盘独占绑定（清除鼠标绑定）",
            (1, "⌨ Sys Key") => "⌨ Tecla del sistema",
            (2, "⌨ Sys Key") => "⌨ Tecla do sistema",
            (3, "⌨ Sys Key") => "⌨ Touche système",
            (4, "⌨ Sys Key") => "⌨ Tasto sistema",
            (5, "⌨ Sys Key") => "⌨ Systemtaste",
            (6, "⌨ Sys Key") => "⌨ システムキー",
            (7, "⌨ Sys Key") => "⌨ 系统键",
            (1, "◀ Left") => "◀ Izquierda",
            (2, "◀ Left") => "◀ Esquerda",
            (3, "◀ Left") => "◀ Gauche",
            (4, "◀ Left") => "◀ Sinistra",
            (5, "◀ Left") => "◀ Links",
            (6, "◀ Left") => "◀ 左",
            (7, "◀ Left") => "◀ 左",
            (1, "Right ▶") => "Derecha ▶",
            (2, "Right ▶") => "Direita ▶",
            (3, "Right ▶") => "Droite ▶",
            (4, "Right ▶") => "Destra ▶",
            (5, "Right ▶") => "Rechts ▶",
            (6, "Right ▶") => "右 ▶",
            (7, "Right ▶") => "右 ▶",
            (1, "Send Custom Input — Full PC Keyboard (Tap or Swipe)") => "Enviar entrada personalizada — teclado completo de PC (toca o desliza)",
            (2, "Send Custom Input — Full PC Keyboard (Tap or Swipe)") => "Enviar entrada personalizada — teclado completo de PC (toque ou deslize)",
            (3, "Send Custom Input — Full PC Keyboard (Tap or Swipe)") => "Envoyer une entrée personnalisée — clavier PC complet (appuyer ou balayer)",
            (4, "Send Custom Input — Full PC Keyboard (Tap or Swipe)") => "Invia input personalizzato — tastiera PC completa (tocca o scorri)",
            (5, "Send Custom Input — Full PC Keyboard (Tap or Swipe)") => "Benutzerdefinierte Eingabe — vollständige PC-Tastatur (Tippen oder Wischen)",
            (6, "Send Custom Input — Full PC Keyboard (Tap or Swipe)") => "カスタム入力 — PCキーボード全体（タップまたはスワイプ）",
            (7, "Send Custom Input — Full PC Keyboard (Tap or Swipe)") => "发送自定义输入 — 完整电脑键盘（点按或滑动）",
            (1, "MCPE Exclusive Mouse/Action Binding (Clears Keyboard Binding)") => "Asignación exclusiva de ratón/acción MCPE (borra el teclado)",
            (2, "MCPE Exclusive Mouse/Action Binding (Clears Keyboard Binding)") => "Vínculo exclusivo de mouse/ação MCPE (remove o teclado)",
            (3, "MCPE Exclusive Mouse/Action Binding (Clears Keyboard Binding)") => "Affectation souris/action exclusive MCPE (efface le clavier)",
            (4, "MCPE Exclusive Mouse/Action Binding (Clears Keyboard Binding)") => "Associazione esclusiva mouse/azione MCPE (rimuove la tastiera)",
            (5, "MCPE Exclusive Mouse/Action Binding (Clears Keyboard Binding)") => "Exklusive MCPE-Maus-/Aktionsbelegung (löscht die Tastaturbelegung)",
            (6, "MCPE Exclusive Mouse/Action Binding (Clears Keyboard Binding)") => "MCPEマウス／アクションの排他的割り当て（キーボードを解除）",
            (7, "MCPE Exclusive Mouse/Action Binding (Clears Keyboard Binding)") => "MCPE鼠标/操作独占绑定（清除键盘绑定）",
            (1, "Send Custom Input — Mouse Buttons, Wheel & Actions") => "Enviar entrada personalizada — botones del ratón, rueda y acciones",
            (2, "Send Custom Input — Mouse Buttons, Wheel & Actions") => "Enviar entrada personalizada — botões do mouse, roda e ações",
            (3, "Send Custom Input — Mouse Buttons, Wheel & Actions") => "Envoyer une entrée personnalisée — boutons de souris, molette et actions",
            (4, "Send Custom Input — Mouse Buttons, Wheel & Actions") => "Invia input personalizzato — pulsanti mouse, rotella e azioni",
            (5, "Send Custom Input — Mouse Buttons, Wheel & Actions") => "Benutzerdefinierte Eingabe — Maustasten, Rad und Aktionen",
            (6, "Send Custom Input — Mouse Buttons, Wheel & Actions") => "カスタム入力 — マウスボタン、ホイール、アクション",
            (7, "Send Custom Input — Mouse Buttons, Wheel & Actions") => "发送自定义输入 — 鼠标按键、滚轮和操作",
            _ => text,
        };
        translated.to_owned()
    })
}

"""
    if source.count(ui_anchor) != 1:
        raise SystemExit("Could not locate Horizon UI struct for language support.")
    source = source.replace(ui_anchor, language_ui + ui_anchor, 1)
    fit_anchor = "    pub fn fit_text(&self, face: Face, size: f32, text: &str, width: f32) -> String {\n"
    if source.count(fit_anchor) != 1:
        raise SystemExit("Could not locate Horizon translated text fitting.")
    source = source.replace(
        fit_anchor,
        fit_anchor + "        let translated = pavo_launcher_text(text);\n        let text = translated.as_str();\n",
        1,
    )
    measure_anchor = "    pub fn measure(&self, face: Face, size: f32, text: &str) -> f32 {\n"
    if source.count(measure_anchor) != 1:
        raise SystemExit("Could not locate Horizon translated text measurement.")
    source = source.replace(
        measure_anchor,
        measure_anchor + "        let translated = pavo_launcher_text(text);\n        let text = translated.as_str();\n",
        1,
    )
    text_anchor = "        self.text_line(face, size, (size * 1.45).round(), x, y, color, text)\n"
    if source.count(text_anchor) != 1:
        raise SystemExit("Could not locate Horizon UI text renderer.")
    source = source.replace(
        text_anchor,
        "        let translated = pavo_launcher_text(text);\n        self.text_line(face, size, (size * 1.45).round(), x, y, color, &translated)\n",
        1,
    )

    centered_fit_old = """    pub fn centered_fit(&mut self, face: Face, size: f32, rect: [f32; 4], color: u32, text: &str) {
        let [x, y, w, h] = rect;
        if w <= 2.0 || h <= 2.0 || text.is_empty() {
            return;
        }
        let fitted = self.fit_text(face, size, text, (w - 4.0).max(4.0));
        let tw = self.measure(face, size, &fitted);
        let line_h = (size * 1.45).round();
        self.text(
            face,
            size,
            x + (w - tw) * 0.5,
            y + (h - line_h) * 0.5,
            color,
            &fitted,
        );
    }
"""
    centered_fit_new = """    pub fn centered_fit(&mut self, face: Face, size: f32, rect: [f32; 4], color: u32, text: &str) {
        let [x, y, w, h] = rect;
        if w <= 2.0 || h <= 2.0 || text.is_empty() {
            return;
        }
        let max_w = (w - 4.0).max(4.0);
        let mut fitted_size = size.min(((h - 2.0) / 1.45).max(6.0));
        let measured = self.measure(face, fitted_size, text);
        if measured > max_w && measured > 0.0 {
            fitted_size = (fitted_size * max_w / measured).max(6.0).min(fitted_size);
        }
        let fitted = if self.measure(face, fitted_size, text) <= max_w {
            text.to_owned()
        } else {
            self.fit_text(face, fitted_size, text, max_w)
        };
        let tw = self.measure(face, fitted_size, &fitted);
        let line_h = (fitted_size * 1.45).round().min(h - 2.0);
        self.text(
            face,
            fitted_size,
            x + (w - tw) * 0.5,
            y + (h - line_h) * 0.5,
            color,
            &fitted,
        );
    }
"""
    if source.count(centered_fit_old) != 1:
        raise SystemExit("Could not locate Horizon centered text fitting.")
    source = source.replace(centered_fit_old, centered_fit_new, 1)
    clipped_old = """        let fitted = self.fit_text(face, size, &single_line, max_w);
        self.text(face, size, x, y, color, &fitted)
"""
    clipped_new = """        let mut fitted_size = size;
        let measured = self.measure(face, fitted_size, &single_line);
        if measured > max_w && measured > 0.0 {
            fitted_size = (fitted_size * max_w / measured).max(6.0).min(fitted_size);
        }
        let fitted = if self.measure(face, fitted_size, &single_line) <= max_w {
            single_line.into_owned()
        } else {
            self.fit_text(face, fitted_size, &single_line, max_w)
        };
        self.text(face, fitted_size, x, y, color, &fitted)
"""
    if source.count(clipped_old) != 1:
        raise SystemExit("Could not locate Horizon clipped text fitting.")
    source = source.replace(clipped_old, clipped_new, 1)
    font_import_old = "use ab_glyph::{Font as _, FontRef, PxScale, ScaleFont as _};"
    font_import_new = "use ab_glyph::{Font as _, FontRef, FontVec, PxScale, ScaleFont as _};"
    if source.count(font_import_old) != 1:
        raise SystemExit("Could not locate Android UI font imports.")
    source = source.replace(font_import_old, font_import_new, 1)

    fonts_struct_old = """struct Fonts {
    faces: [FontRef<'static>; 4],
}
impl Fonts {
    fn load() -> Self {
        let f = |b: &'static [u8]| FontRef::try_from_slice(b).expect("bundled font");
        Self {
            faces: [
                f(horizon_theme::fonts::GEIST_REGULAR),
                f(horizon_theme::fonts::GEIST_MEDIUM),
                f(horizon_theme::fonts::GEIST_SEMIBOLD),
                f(horizon_theme::fonts::GEIST_MONO),
            ],
        }
    }
    fn face(&self, f: Face) -> &FontRef<'static> {
        &self.faces[f as usize]
    }
    /// The ab_glyph scale for an em size in pixels.
    fn scale(&self, f: Face, px: f32) -> PxScale {
        let font = self.face(f);
        let upem = font.units_per_em().unwrap_or(1000.0);
        PxScale::from(px * font.height_unscaled() / upem)
    }
}
"""
    fonts_struct_new = """struct Fonts {
    faces: [FontRef<'static>; 4],
    cjk: Option<FontVec>,
}
impl Fonts {
    fn load() -> Self {
        let f = |b: &'static [u8]| FontRef::try_from_slice(b).expect("bundled font");
        let language = PAVO_LAUNCHER_LANGUAGE.with(|current| current.get());
        let candidates: &[(&str, u32)] = match language {
            6 => &[
                ("/system/fonts/NotoSansCJK-Regular.ttc", 0),
                ("/product/fonts/NotoSansCJK-Regular.ttc", 0),
                ("/system_ext/fonts/NotoSansCJK-Regular.ttc", 0),
                ("/system/fonts/NotoSansJP-Regular.otf", 0),
                ("/system/fonts/DroidSansFallback.ttf", 0),
            ],
            7 => &[
                ("/system/fonts/NotoSansCJK-Regular.ttc", 2),
                ("/product/fonts/NotoSansCJK-Regular.ttc", 2),
                ("/system_ext/fonts/NotoSansCJK-Regular.ttc", 2),
                ("/system/fonts/NotoSansSC-Regular.otf", 0),
                ("/system/fonts/DroidSansFallback.ttf", 0),
            ],
            _ => &[],
        };
        let cjk = candidates.iter().find_map(|(path, index)| {
            let bytes = std::fs::read(path).ok()?;
            FontVec::try_from_vec_and_index(bytes, *index).ok()
        });
        if matches!(language, 6 | 7) && cjk.is_none() {
            log::warn!("PavoHorizon: no Android CJK fallback font found; Japanese/Chinese glyphs may be missing");
        }
        Self {
            faces: [
                f(horizon_theme::fonts::GEIST_REGULAR),
                f(horizon_theme::fonts::GEIST_MEDIUM),
                f(horizon_theme::fonts::GEIST_SEMIBOLD),
                f(horizon_theme::fonts::GEIST_MONO),
            ],
            cjk,
        }
    }
    fn face(&self, f: Face) -> &FontRef<'static> {
        &self.faces[f as usize]
    }
    fn glyph(&self, f: Face, ch: char) -> (ab_glyph::GlyphId, bool) {
        let id = self.face(f).glyph_id(ch);
        if id.0 != 0 {
            return (id, false);
        }
        if let Some(font) = &self.cjk {
            let fallback = font.glyph_id(ch);
            if fallback.0 != 0 {
                return (fallback, true);
            }
        }
        (id, false)
    }
    fn scale(&self, f: Face, px: f32) -> PxScale {
        let font = self.face(f);
        let upem = font.units_per_em().unwrap_or(1000.0);
        PxScale::from(px * font.height_unscaled() / upem)
    }
    fn cjk_scale(&self, px: f32) -> PxScale {
        let font = self.cjk.as_ref().expect("CJK fallback font");
        let upem = font.units_per_em().unwrap_or(1000.0);
        PxScale::from(px * font.height_unscaled() / upem)
    }
}
"""
    if source.count(fonts_struct_old) != 1:
        raise SystemExit("Could not locate Android UI bundled font registry.")
    source = source.replace(fonts_struct_old, fonts_struct_new, 1)

    key_old = "    Glyph(Face, u16, u16),"
    key_new = "    Glyph(Face, u16, u16, bool),"
    if source.count(key_old) != 1:
        raise SystemExit("Could not locate Android UI glyph cache key.")
    source = source.replace(key_old, key_new, 1)

    glyph_old = """    fn glyph(&mut self, atlas: &HudAtlas, face: Face, id: ab_glyph::GlyphId, px: f32) -> Cached {
        let size = (px * 4.0).round() as u16;
        let key = Key::Glyph(face, id.0, size);
        if let Some(c) = self.entries.get(&key) {
            return *c;
        }
        let scale = self.fonts.scale(face, f32::from(size) / 4.0);
        let glyph = id.with_scale_and_position(scale, ab_glyph::point(0.0, 0.0));
        let made = match self.fonts.face(face).outline_glyph(glyph) {
"""
    glyph_new = """    fn glyph(&mut self, atlas: &HudAtlas, face: Face, id: ab_glyph::GlyphId, px: f32, cjk: bool) -> Cached {
        let size = (px * 4.0).round() as u16;
        let key = Key::Glyph(face, id.0, size, cjk);
        if let Some(c) = self.entries.get(&key) {
            return *c;
        }
        let scale = if cjk {
            self.fonts.cjk_scale(f32::from(size) / 4.0)
        } else {
            self.fonts.scale(face, f32::from(size) / 4.0)
        };
        let glyph = id.with_scale_and_position(scale, ab_glyph::point(0.0, 0.0));
        let outline = if cjk {
            self.fonts.cjk.as_ref().and_then(|font| font.outline_glyph(glyph))
        } else {
            self.fonts.face(face).outline_glyph(glyph)
        };
        let made = match outline {
"""
    if source.count(glyph_old) != 1:
        raise SystemExit("Could not locate Android UI glyph rasterizer.")
    source = source.replace(glyph_old, glyph_new, 1)

    fit_old = """        with_cache(self.atlas, |cache| {
            let font = cache.fonts.face(face);
            let scaled = font.as_scaled(cache.fonts.scale(face, px));
            let mut total = 0.0;
            let mut prev = None;
            for ch in text.chars() {
                let id = font.glyph_id(ch);
                if let Some(p) = prev {
                    total += scaled.kern(p, id);
                }
                total += scaled.h_advance(id);
                prev = Some(id);
            }
            if total <= max_px {
                return text.to_owned();
            }
            crate::ui_text::fit(text, max_px, |previous, ch| {
                let id = font.glyph_id(ch);
                previous.map_or(0.0, |p| scaled.kern(font.glyph_id(p), id)) + scaled.h_advance(id)
            })
        })
"""
    fit_new = """        with_cache(self.atlas, |cache| {
            let advance = |ch: char| {
                let (id, cjk) = cache.fonts.glyph(face, ch);
                if cjk {
                    cache.fonts.cjk.as_ref().map_or(0.0, |font| {
                        font.as_scaled(cache.fonts.cjk_scale(px)).h_advance(id)
                    })
                } else {
                    cache.fonts.face(face).as_scaled(cache.fonts.scale(face, px)).h_advance(id)
                }
            };
            let mut total = 0.0;
            for ch in text.chars() {
                total += advance(ch);
            }
            if total <= max_px {
                return text.to_owned();
            }
            crate::ui_text::fit(text, max_px, |_, ch| advance(ch))
        })
"""
    if source.count(fit_old) != 1:
        raise SystemExit("Could not locate Android UI text fitting implementation.")
    source = source.replace(fit_old, fit_new, 1)

    measure_old = """            let font = c.fonts.face(face);
            let scaled = font.as_scaled(c.fonts.scale(face, px));
            let mut w = 0.0;
            let mut prev = None;
            for ch in text.chars() {
                let id = font.glyph_id(ch);
                if let Some(p) = prev {
                    w += scaled.kern(p, id);
                }
                w += scaled.h_advance(id);
                prev = Some(id);
            }
            w / self.density
"""
    measure_new = """            let mut w = 0.0;
            for ch in text.chars() {
                let (id, cjk) = c.fonts.glyph(face, ch);
                w += if cjk {
                    c.fonts.cjk.as_ref().map_or(0.0, |font| {
                        font.as_scaled(c.fonts.cjk_scale(px)).h_advance(id)
                    })
                } else {
                    c.fonts.face(face).as_scaled(c.fonts.scale(face, px)).h_advance(id)
                };
            }
            w / self.density
"""
    if source.count(measure_old) != 1:
        raise SystemExit("Could not locate Android UI text measurement implementation.")
    source = source.replace(measure_old, measure_new, 1)

    baseline_old = """            let (ascent, descent) = {
                let f = c.fonts.face(face).as_scaled(scale);
                (f.ascent(), f.descent())
            };
"""
    baseline_new = """            let (mut ascent, mut descent) = {
                let f = c.fonts.face(face).as_scaled(scale);
                (f.ascent(), f.descent())
            };
            if let Some(font) = &c.fonts.cjk {
                let fallback = font.as_scaled(c.fonts.cjk_scale(px));
                ascent = ascent.max(fallback.ascent());
                descent = descent.min(fallback.descent());
            }
"""
    if source.count(baseline_old) != 1:
        raise SystemExit("Could not locate Android UI text baseline metrics.")
    source = source.replace(baseline_old, baseline_new, 1)

    previous_glyph_old = """            let mut pen = x0;
            let mut prev = None;
            for ch in text.chars() {
"""
    previous_glyph_new = """            let mut pen = x0;
            let mut prev: Option<(ab_glyph::GlyphId, bool)> = None;
            for ch in text.chars() {
"""
    if source.count(previous_glyph_old) != 1:
        raise SystemExit("Could not locate Android UI previous-glyph state.")
    source = source.replace(previous_glyph_old, previous_glyph_new, 1)
    previous_glyph_assignment_old = "                pen += advance;\n                prev = Some(id);"
    previous_glyph_assignment_new = "                pen += advance;\n                prev = Some((id, cjk));"
    if source.count(previous_glyph_assignment_old) != 1:
        raise SystemExit("Could not locate Android UI previous-glyph assignment.")
    source = source.replace(previous_glyph_assignment_old, previous_glyph_assignment_new, 1)

    draw_old = """                let (id, advance, kern) = {
                    let font = c.fonts.face(face);
                    let id = font.glyph_id(ch);
                    let f = font.as_scaled(scale);
                    (id, f.h_advance(id), prev.map_or(0.0, |p| f.kern(p, id)))
                };
                pen += kern;
                if real && !ch.is_whitespace() {
                    let g = c.glyph(atlas, face, id, px);
"""
    draw_new = """                let (id, cjk) = c.fonts.glyph(face, ch);
                let (advance, kern) = if cjk {
                    let font = c.fonts.cjk.as_ref().expect("CJK fallback font");
                    let f = font.as_scaled(c.fonts.cjk_scale(px));
                    (f.h_advance(id), 0.0)
                } else {
                    let font = c.fonts.face(face);
                    let f = font.as_scaled(scale);
                    let kern = prev.map_or(0.0, |(previous, previous_cjk)| {
                        if previous_cjk { 0.0 } else { f.kern(previous, id) }
                    });
                    (f.h_advance(id), kern)
                };
                pen += kern;
                if real && !ch.is_whitespace() {
                    let g = c.glyph(atlas, face, id, px, cjk);
"""
    if source.count(draw_old) != 1:
        raise SystemExit("Could not locate Android UI text drawing glyph selection.")
    source = source.replace(draw_old, draw_new, 1)
    ui_theme.write_text(source, encoding="utf-8")

    touch_ui = stage / "crates/horizon-client/src/touch_ui.rs"
    touch_source = touch_ui.read_text(encoding="utf-8")
    touch_replacements = [
        (
            """            ui.text(
                Face::Medium,
                10.0,
                zx + 10.0,
                zy + 8.0,
                accent,
                &format!(
                    "Joystick Active Zone: {}",
                    tc.settings.joystick_style.move_area.label()
                ),
            );""",
            """            ui.centered_fit(
                Face::Medium,
                10.0,
                [zx + 8.0, zy + 4.0, (zw - 16.0).max(24.0), 22.0],
                accent,
                &format!(
                    "Joystick Active Zone: {}",
                    tc.settings.joystick_style.move_area.label()
                ),
            );""",
        ),
        (
            """                    ui.text(
                        Face::SemiBold,
                        9.6,
                        wx + 12.0,
                        body_y + 3.0,
                        st_text,
                        "STICK KNOB DIMENSIONS & STROKE",
                    );""",
            """                    ui.text_clipped(
                        Face::SemiBold, 9.6, wx + 12.0, body_y + 3.0,
                        (ww * 0.52).max(84.0), st_text, "STICK KNOB DIMENSIONS & STROKE",
                    );""",
        ),
        (
            """                    ui.text(
                        Face::SemiBold,
                        9.6,
                        wx + 12.0,
                        body_y + 3.0,
                        st_text,
                        "ANALOG BASE RING GEOMETRY & INPUT MODE",
                    );""",
            """                    ui.text_clipped(
                        Face::SemiBold, 9.6, wx + 12.0, body_y + 3.0,
                        (ww * 0.52).max(84.0), st_text, "ANALOG BASE RING GEOMETRY & INPUT MODE",
                    );""",
        ),
        (
            """                    ui.text(
                        Face::SemiBold,
                        9.6,
                        wx + 12.0,
                        body_y + 3.0,
                        st_text,
                        "ACTIVE TOUCH ZONE & VISIBILITY RULES",
                    );""",
            """                    ui.text_clipped(
                        Face::SemiBold, 9.6, wx + 12.0, body_y + 3.0,
                        (ww - 24.0).max(84.0), st_text, "ACTIVE TOUCH ZONE & VISIBILITY RULES",
                    );""",
        ),
        (
            """                    ui.text(
                        Face::SemiBold,
                        9.6,
                        wx + 12.0,
                        body_y + 3.0,
                        st_text,
                        "BUTTON STYLE, ICON BADGE & OPACITY",
                    );""",
            """                    ui.text_clipped(
                        Face::SemiBold, 9.6, wx + 12.0, body_y + 3.0,
                        (ww * 0.52).max(84.0), st_text, "BUTTON STYLE, ICON BADGE & OPACITY",
                    );""",
        ),
        (
            """                    ui.text(
                        Face::SemiBold,
                        9.6,
                        wx + 12.0,
                        body_y + 3.0,
                        st_text,
                        "SHAPE GEOMETRY, STROKE & ASPECT RATIO",
                    );""",
            """                    ui.text_clipped(
                        Face::SemiBold, 9.6, wx + 12.0, body_y + 3.0,
                        (ww * 0.52).max(84.0), st_text, "SHAPE GEOMETRY, STROKE & ASPECT RATIO",
                    );""",
        ),
        (
            """        ui.text(
            Face::SemiBold,
            13.0,
            dx + 14.0,
            dy + 10.0,
            text_c,
            &format!(
                "Save {} Layout — {}",
                tc.settings.control_style.label(),
                tc.settings.preset_name
            ),
        );""",
            """        ui.text_clipped(
            Face::SemiBold, 13.0, dx + 14.0, dy + 10.0, (dw - 190.0).max(100.0), text_c,
            &format!(
                "Save {} Layout — {}",
                tc.settings.control_style.label(),
                tc.settings.preset_name
            ),
        );""",
        ),
        (
            """        ui.text(
            Face::SemiBold,
            10.5,
            opt_a_r[0] + 10.0,
            opt_a_r[1] + 6.0,
            if is_def { muted_c } else { text_c },
            if is_def {
                "Option A: Replace existing preset (Protected)"
            } else {
                "Option A: Replace existing preset"
            },
        );""",
            """        ui.text_clipped(
            Face::SemiBold, 10.5, opt_a_r[0] + 10.0, opt_a_r[1] + 6.0,
            (opt_a_r[2] - 132.0).max(90.0), if is_def { muted_c } else { text_c },
            if is_def {
                "Option A: Replace existing preset (Protected)"
            } else {
                "Option A: Replace existing preset"
            },
        );""",
        ),
        (
            """        ui.text(
            Face::Regular,
            9.0,
            opt_a_r[0] + 10.0,
            opt_a_r[1] + 23.0,
            muted_c,
            &opt_a_sub,
        );""",
            """        ui.text_clipped(
            Face::Regular, 9.0, opt_a_r[0] + 10.0, opt_a_r[1] + 23.0,
            (opt_a_r[2] - 20.0).max(90.0), muted_c, &opt_a_sub,
        );""",
        ),
        (
            """            ui.text(
                Face::SemiBold,
                13.5,
                dx + 16.0,
                dy + 12.0,
                text_c,
                &title_str,
            );
            ui.text(Face::Regular, 10.0, dx + 16.0, dy + 31.0, muted_c, sub_str);""",
            """            ui.centered_fit(
                Face::SemiBold, 13.5,
                [dx + 16.0, dy + 8.0, dw - 32.0, 22.0], text_c, &title_str,
            );
            ui.centered_fit(
                Face::Regular, 10.0,
                [dx + 16.0, dy + 30.0, dw - 32.0, 20.0], muted_c, sub_str,
            );""",
        ),
        (
            """            ui.text(
                Face::SemiBold,
                13.0,
                dx + 14.0,
                dy + 11.0,
                text_c,
                &title_str,
            );""",
            """            ui.text_clipped(
                Face::SemiBold, 13.0, dx + 14.0, dy + 11.0,
                (dw - 104.0).max(100.0), text_c, &title_str,
            );""",
        ),
        (
            """        ui.text(
            Face::SemiBold,
            9.5,
            dx + 14.0,
            dy + 86.0,
            accent,
            "OPTION B: CREATE A NEW PRESET AS...",
        );""",
            """        ui.text_clipped(
            Face::SemiBold, 9.5, dx + 14.0, dy + 86.0, dw - 28.0, accent,
            "OPTION B: CREATE A NEW PRESET AS...",
        );""",
        ),

        (
            """    let pod_w = if ed.pod_expanded { 356.0 } else { 52.0 };""",
            """    let pod_w = if ed.pod_expanded { 400.0 } else { 52.0 };""",
        ),
        (
            """            (Some(Icon::Gear), "Props", 72.0, true, ed.props_open),
            (Some(Icon::Plus), "Add", 64.0, true, false),
            (Some(Icon::Check), "Save", 68.0, true, true),""",
            """            (Some(Icon::Gear), "Props", 86.0, true, ed.props_open),
            (Some(Icon::Plus), "Add", 82.0, true, false),
            (Some(Icon::Check), "Save", 74.0, true, true),""",
        ),
        (
            """                    ui.text(Face::SemiBold, 11.5, r[0] + 29.0, r[1] + 10.0, fg, lbl);""",
            """                    ui.centered_fit(
                        Face::SemiBold, 11.5,
                        [r[0] + 28.0, r[1] + 6.0, (iw - 34.0).max(28.0), 26.0],
                        fg, lbl,
                    );""",
        ),
        (
            """            let widths = [42.0, 42.0, 72.0, 64.0, 68.0];""",
            """            let widths = [42.0, 42.0, 86.0, 82.0, 74.0];""",
        ),
    ]
    for old, new in touch_replacements:
        matches = touch_source.count(old)
        if old.startswith("    let pod_w = if ed.pod_expanded"):
            if matches < 1:
                raise SystemExit("Could not locate GoyControl floating menu width anchor.")
            touch_source = touch_source.replace(old, new)
        else:
            if matches != 1:
                raise SystemExit("Could not locate a GoyControl text layout anchor: " + old[:80])
            touch_source = touch_source.replace(old, new, 1)
    touch_ui.write_text(touch_source, encoding="utf-8")

    source = pages.read_text(encoding="utf-8")
    draw_anchor = "        if r.suspended {\n            return Ok(());\n        }\n"
    if source.count(draw_anchor) != 1:
        raise SystemExit("Could not locate Android launcher frame entry point.")
    source = source.replace(
        draw_anchor,
        draw_anchor + "        horizon_client::ui_theme::set_launcher_language(&self.catalog.config.language);\n        horizon_client::ui_theme::set_content_library_context(matches!(self.catalog.page, Page::Installed | Page::Skins));\n",
        1,
    )
    pages.write_text(source, encoding="utf-8")
    login = stage / "crates/horizon-client/src/android/login.rs"
    login_source = login.read_text(encoding="utf-8")
    paragraph_old = """fn paragraph(ui: &mut Ui, x: f32, y: f32, w: f32, text: &str, tone: u32, max_lines: usize) -> f32 {
    let limit = (w / 6.8).max(16.0) as usize;
    let mut line = String::new();
    let mut row = 0usize;
    for word in text.split_whitespace() {
        if !line.is_empty() && line.len() + word.len() + 1 > limit {
            ui.text(Face::Regular, 12.5, x, y + row as f32 * 18.0, tone, &line);
            row += 1;
            line.clear();
            if row >= max_lines {
                break;
            }
        }
        if !line.is_empty() {
            line.push(' ');
        }
        line.push_str(word);
    }
    if row < max_lines && !line.is_empty() {
        ui.text(Face::Regular, 12.5, x, y + row as f32 * 18.0, tone, &line);
        row += 1;
    }
    y + row as f32 * 18.0
}
"""
    paragraph_new = """fn paragraph(ui: &mut Ui, x: f32, y: f32, w: f32, text: &str, tone: u32, max_lines: usize) -> f32 {
    let mut line = String::new();
    let mut row = 0usize;
    for ch in text.chars() {
        let mut candidate = line.clone();
        candidate.push(ch);
        if !line.is_empty() && ui.measure(Face::Regular, 12.5, &candidate) > w {
            ui.text(Face::Regular, 12.5, x, y + row as f32 * 18.0, tone, &line);
            row += 1;
            line.clear();
            if row >= max_lines {
                return y + row as f32 * 18.0;
            }
        }
        line.push(ch);
    }
    if row < max_lines && !line.is_empty() {
        ui.text(Face::Regular, 12.5, x, y + row as f32 * 18.0, tone, &line);
        row += 1;
    }
    y + row as f32 * 18.0
}
"""
    if login_source.count(paragraph_old) != 1:
        raise SystemExit("Could not locate Android account message wrapping.")
    login_source = login_source.replace(paragraph_old, paragraph_new, 1)
    login.write_text(login_source, encoding="utf-8")
    print("PavoHorizon language support: detects Android locale, persists manual override, and translates launcher UI plus Minecraft.", flush=True)

def patch_android_catalog_compatibility(stage):
    catalog = stage / "crates/horizon-client/src/android/catalog.rs"
    source = catalog.read_text(encoding="utf-8")

    install_anchor = """        let Some(project) = self.results.get(index).cloned() else {
            return;
        };

        if source_only_mod(&project) {"""
    install_replacement = """        let Some(project) = self.results.get(index).cloned() else {
            return;
        };

        if !(project.kind == Kind::Shader
            && project.source == browser::SourceId::Modrinth)
        {
            if let browser::Support::No(reason) = project.support() {
                self.status = format!("{} doesn't run in Horizon: {reason}", project.title);
                return;
            }
        }

        if source_only_mod(&project) {"""
    if source.count(install_anchor) != 1:
        raise SystemExit("Could not uniquely locate Android mod compatibility install guard.")
    source = source.replace(install_anchor, install_replacement, 1)

    fallback = """                    Err(first_err)
                        if project.kind == Kind::Mod
                            && project.source == browser::SourceId::Modrinth =>
                    {
                        // Fallback for Modrinth Java mods without port-pack content: download the
                        // primary .jar into horizon-mods/ and register it in Installed.
                        install_modrinth_jar_fallback(source.as_ref(), &project, &game, &report)
                            .map_err(|_| first_err)?
                    }
                    Err(e) => return Err(e),"""
    if source.count(fallback) != 1:
        raise SystemExit("Could not uniquely locate the unsafe raw-JAR fallback.")
    source = source.replace(fallback, "                    Err(e) => return Err(e),", 1)
    catalog.write_text(source, encoding="utf-8")

    pages = stage / "crates/horizon-client/src/android/launcher_pages.rs"
    source = pages.read_text(encoding="utf-8")

    profile_anchor = """                        &format!("Profile {} v", self.catalog.config.profile + 1),"""
    profile_replacement = """                        &format!("{} {}", match self.catalog.config.language.as_str() {
                            "es_es" => "Perfil", "pt_br" => "Perfil", "fr_fr" => "Profil",
                            "it_it" => "Profilo", "de_de" => "Profil", "ja_jp" => "プロフィール",
                            "zh_cn" => "配置文件", _ => "Profile",
                        }, self.catalog.config.profile + 1),"""
    if source.count(profile_anchor) != 1:
        raise SystemExit("Could not uniquely locate the Play-page profile selector label.")
    source = source.replace(profile_anchor, profile_replacement, 1)

    row_anchor = """                let download = self.catalog.download_label(p);
                let card_rect = [content_x, y, content_w - 118.0, 64.0];"""
    row_replacement = """                let download = self.catalog.download_label(p);
                let support = p.support();
                let lang = self.catalog.config.language.as_str();
                let unavailable = match lang {
                    "es_es" => "No disponible en Android",
                    "pt_br" => "Indisponível no Android",
                    "fr_fr" => "Indisponible sur Android",
                    "it_it" => "Non disponibile su Android",
                    "de_de" => "Auf Android nicht verfügbar",
                    "ja_jp" => "Androidでは利用不可",
                    "zh_cn" => "Android 上不可用",
                    _ => "Unavailable on Android",
                };
                let experimental = match lang {
                    "es_es" => "Experimental",
                    "pt_br" => "Experimental",
                    "fr_fr" => "Expérimental",
                    "it_it" => "Sperimentale",
                    "de_de" => "Experimentell",
                    "ja_jp" => "実験的",
                    "zh_cn" => "实验性",
                    _ => "Experimental",
                };
                let support_label = match (lang, &support) {
                    ("es_es", crate::browser::Support::Works) => "Compatible",
                    ("es_es", crate::browser::Support::Partial(_)) => "Parcial",
                    ("es_es", crate::browser::Support::No(_)) => "No compatible",
                    ("pt_br", crate::browser::Support::Works) => "Compatível",
                    ("pt_br", crate::browser::Support::Partial(_)) => "Parcial",
                    ("pt_br", crate::browser::Support::No(_)) => "Incompatível",
                    ("fr_fr", crate::browser::Support::Works) => "Compatible",
                    ("fr_fr", crate::browser::Support::Partial(_)) => "Partiel",
                    ("fr_fr", crate::browser::Support::No(_)) => "Incompatible",
                    ("it_it", crate::browser::Support::Works) => "Compatibile",
                    ("it_it", crate::browser::Support::Partial(_)) => "Parziale",
                    ("it_it", crate::browser::Support::No(_)) => "Non compatibile",
                    ("de_de", crate::browser::Support::Works) => "Kompatibel",
                    ("de_de", crate::browser::Support::Partial(_)) => "Teilweise",
                    ("de_de", crate::browser::Support::No(_)) => "Nicht kompatibel",
                    ("ja_jp", crate::browser::Support::Works) => "対応",
                    ("ja_jp", crate::browser::Support::Partial(_)) => "一部対応",
                    ("ja_jp", crate::browser::Support::No(_)) => "非対応",
                    ("zh_cn", crate::browser::Support::Works) => "兼容",
                    ("zh_cn", crate::browser::Support::Partial(_)) => "部分兼容",
                    ("zh_cn", crate::browser::Support::No(_)) => "不兼容",
                    (_, crate::browser::Support::Works) => "Works",
                    (_, crate::browser::Support::Partial(_)) => "Partly",
                    (_, crate::browser::Support::No(_)) => "Doesn't run",
                };
                let rejected = self.catalog.install_button(p) == "Retry"
                    && (self.catalog.status.contains("doesn't run in Horizon:")
                        || self.catalog.status.contains("has no Fabric, NeoForge or Forge version Horizon can port."));
                let incompatible = match lang {
                    "es_es" => "No compatible", "pt_br" => "Incompatível",
                    "fr_fr" => "Incompatible", "it_it" => "Non compatibile",
                    "de_de" => "Nicht kompatibel", "ja_jp" => "非対応",
                    "zh_cn" => "不兼容", _ => "Not compatible",
                };
                let precheck_mod = p.kind == crate::browser::Kind::Mod
                    && p.source == crate::browser::SourceId::Modrinth;
                let check_label = match lang {
                    "es_es" => "Comprobar", "pt_br" => "Verificar",
                    "fr_fr" => "Vérifier", "it_it" => "Verifica",
                    "de_de" => "Prüfen", "ja_jp" => "確認",
                    "zh_cn" => "检查", _ => "Check",
                };
                let (support_label, can_install) = if rejected {
                    (incompatible, false)
                } else if crate::catalog::source_only_mod(p) {
                    (unavailable, false)
                } else if p.kind == crate::browser::Kind::Shader
                    && p.source == crate::browser::SourceId::Modrinth
                {
                    (experimental, true)
                } else {
                    (support_label, support.installable())
                };
                let card_rect = [content_x, y, content_w - 118.0, 64.0];"""
    if source.count(row_anchor) != 1:
        raise SystemExit("Could not uniquely locate the Android catalog result row.")
    source = source.replace(row_anchor, row_replacement, 1)

    meta_anchor = """                };
                let fitted_meta = ui.fit_text(Face::Medium, 11.0, &meta_tag, text_max);"""
    meta_replacement = """                };
                let meta_tag = format!("{meta_tag} • {support_label}");
                let fitted_meta = ui.fit_text(Face::Medium, 11.0, &meta_tag, text_max);"""
    if source.count(meta_anchor) != 1:
        raise SystemExit("Could not uniquely locate Android catalog metadata label.")
    source = source.replace(meta_anchor, meta_replacement, 1)

    target = """                if download.is_none() {
                    self.list_targets.push((btn_rect, Action::Install(i)));
                }"""
    replacement = """                if download.is_none() && can_install {
                    self.list_targets.push((btn_rect, if precheck_mod {
                        Action::OpenProject(i)
                    } else {
                        Action::Install(i)
                    }));
                }"""
    if source.count(target) != 1:
        raise SystemExit("Could not uniquely locate Android catalog install hit target.")
    source = source.replace(target, replacement, 1)

    target = """                } else {
                    button(
                        &mut ui,
                        &mut self.targets,
                        btn_rect,
                        self.catalog.install_button(p),
                        Action::Install(i),
                        true,
                    );
                }"""
    replacement = """                } else if can_install {
                    button(
                        &mut ui,
                        &mut self.targets,
                        btn_rect,
                        if precheck_mod { check_label } else { self.catalog.install_button(p) },
                        if precheck_mod { Action::OpenProject(i) } else { Action::Install(i) },
                        true,
                    );
                } else {
                    ui.rounded(
                        btn_rect[0], btn_rect[1], btn_rect[2], btn_rect[3], 19.0,
                        my3_surface_high(),
                    );
                    ui.border(
                        btn_rect[0], btn_rect[1], btn_rect[2], btn_rect[3], 19.0,
                        my3_border(),
                    );
                    let disabled_label = ui.fit_text(
                        Face::Medium, 13.0, support_label, (btn_rect[2] - 16.0).max(16.0),
                    );
                    let disabled_width = ui.measure(Face::Medium, 13.0, &disabled_label);
                    ui.text(
                        Face::Medium,
                        13.0,
                        btn_rect[0] + ((btn_rect[2] - disabled_width) * 0.5).max(8.0),
                        btn_rect[1] + 10.0,
                        my3_muted(),
                        &disabled_label,
                    );
                }"""
    if source.count(target) != 1:
        raise SystemExit("Could not uniquely locate Android catalog install button block.")
    source = source.replace(target, replacement, 1)

    modal_rejected_anchor = """        let Some(modal) = &mut self.catalog.project_modal else {
            return;
        };"""
    modal_rejected_replacement = """        let rejected = self.catalog.project_modal.as_ref().is_some_and(|modal| {
            self.catalog.install_button(&modal.project) == "Retry"
                && (self.catalog.status.contains("doesn't run in Horizon:")
                    || self.catalog.status.contains("has no Fabric, NeoForge or Forge version Horizon can port."))
        });
        let Some(modal) = &mut self.catalog.project_modal else {
            return;
        };"""
    if source.count(modal_rejected_anchor) != 1:
        raise SystemExit("Could not uniquely locate the project modal borrow.")
    source = source.replace(modal_rejected_anchor, modal_rejected_replacement, 1)

    modal_button = """        button(
            ui,
            &mut self.targets,
            [mx + 136.0, my + mh - 48.0, mw - 154.0, 38.0],
            &install_label,
            Action::InstallModalProject,
            true,
        );"""
    modal_replacement = """        let cached_incompatible = modal.project.kind == crate::browser::Kind::Mod
            && modal.project.source == crate::browser::SourceId::Modrinth
            && modal.versions.get(modal.selected_version)
                .and_then(|version| version.file())
                .and_then(|file| crate::browser::java::cached(&self.home, file))
                .is_some_and(|check| matches!(
                    crate::browser::java::support_of(&check),
                    crate::browser::Support::No(_)
                ));
        if modal.project.support().installable() && !rejected && !cached_incompatible {
            button(
                ui,
                &mut self.targets,
                [mx + 136.0, my + mh - 48.0, mw - 154.0, 38.0],
                &install_label,
                Action::InstallModalProject,
                true,
            );
        } else {
            let disabled_label = match self.catalog.config.language.as_str() {
                "es_es" => "No compatible", "pt_br" => "Incompatível",
                "fr_fr" => "Incompatible", "it_it" => "Non compatibile",
                "de_de" => "Nicht kompatible", "ja_jp" => "非対応",
                "zh_cn" => "不兼容", _ => "Not compatible",
            };
            let rect = [mx + 136.0, my + mh - 48.0, mw - 154.0, 38.0];
            ui.rounded(rect[0], rect[1], rect[2], rect[3], 19.0, my3_surface_high());
            ui.border(rect[0], rect[1], rect[2], rect[3], 19.0, my3_border());
            let fitted = ui.fit_text(Face::Medium, 13.0, disabled_label, rect[2] - 16.0);
            let tw = ui.measure(Face::Medium, 13.0, &fitted);
            ui.text(Face::Medium, 13.0, rect[0] + (rect[2] - tw) * 0.5,
                rect[1] + 10.0, my3_muted(), &fitted);
        }"""
    if source.count(modal_button) != 1:
        raise SystemExit("Could not uniquely locate the project modal install button.")
    source = source.replace(modal_button, modal_replacement, 1)

    modal_label_anchor = """            let version = modal
                .versions
                .get(modal.selected_version)
                .map_or_else(|| "Latest".to_owned(), |v| v.number.clone());
            if let Some(bundled) = modal.bundled_id {"""
    modal_label_replacement = """            let version = modal
                .versions
                .get(modal.selected_version)
                .map_or_else(|| "Latest".to_owned(), |v| v.number.clone());
            let cached_incompatible = modal.project.kind == crate::browser::Kind::Mod
                && modal.project.source == crate::browser::SourceId::Modrinth
                && modal.versions.get(modal.selected_version)
                    .and_then(|version| version.file())
                    .and_then(|file| crate::browser::java::cached(&self.home, file))
                    .is_some_and(|check| matches!(
                        crate::browser::java::support_of(&check),
                        crate::browser::Support::No(_)
                    ));
            if cached_incompatible {
                match self.catalog.config.language.as_str() {
                    "es_es" => "No compatible".to_owned(),
                    "pt_br" => "Incompatível".to_owned(),
                    "fr_fr" => "Incompatible".to_owned(),
                    "it_it" => "Non compatibile".to_owned(),
                    "de_de" => "Nicht kompatibel".to_owned(),
                    "ja_jp" => "非対応".to_owned(),
                    "zh_cn" => "不兼容".to_owned(),
                    _ => "Not compatible".to_owned(),
                }
            } else if let Some(bundled) = modal.bundled_id {"""
    if source.count(modal_label_anchor) != 1:
        raise SystemExit("Could not uniquely locate project modal install label.")
    source = source.replace(modal_label_anchor, modal_label_replacement, 1)

    modal_check_label_anchor = """            } else if let Some(state) = self.catalog.download_label(&modal.project) {
                state
            } else {"""
    modal_check_label_replacement = """            } else if modal.project.kind == crate::browser::Kind::Mod
                && modal.project.source == crate::browser::SourceId::Modrinth
            {
                match self.catalog.config.language.as_str() {
                    "es_es" => "Comprobar e instalar".to_owned(),
                    "pt_br" => "Verificar e instalar".to_owned(),
                    "fr_fr" => "Vérifier et installer".to_owned(),
                    "it_it" => "Verifica e installa".to_owned(),
                    "de_de" => "Prüfen und installieren".to_owned(),
                    "ja_jp" => "確認してインストール".to_owned(),
                    "zh_cn" => "检查并安装".to_owned(),
                    _ => "Check & install".to_owned(),
                }
            } else if let Some(state) = self.catalog.download_label(&modal.project) {
                state
            } else {"""
    if source.count(modal_check_label_anchor) != 1:
        raise SystemExit("Could not uniquely locate the Modrinth mod modal action label.")
    source = source.replace(modal_check_label_anchor, modal_check_label_replacement, 1)

    page_anchor = """            Some(Action::Page(page)) => {
                if page == Page::Skins {"""
    page_replacement = """            Some(Action::Page(page)) => {
                if page == Page::Installed || page == Page::Skins {
                    let game_home = self.catalog.config.game_home(&self.home);
                    let initialized = (|| -> std::io::Result<()> {
                        std::fs::create_dir_all(&game_home)?;
                        for kind in horizon_client::content_files::Kind::ALL {
                            std::fs::create_dir_all(game_home.join(kind.folder()))?;
                        }
                        std::fs::create_dir_all(self.home.join("wardrobe"))?;
                        std::fs::create_dir_all(self.home.join("performance"))?;
                        Ok(())
                    })();
                    if let Err(error) = initialized {
                        self.error = Some(format!("Could not prepare local game folders: {error}"));
                    }
                    if page == Page::Installed {
                        self.catalog.refresh(&self.home);
                    }
                }
                if page == Page::Skins {"""
    if source.count(page_anchor) != 1:
        raise SystemExit("Could not uniquely locate Android page navigation action.")
    source = source.replace(page_anchor, page_replacement, 1)

    card_anchor = """                self.list_targets.push((card_rect, Action::OpenProject(i)));"""
    card_replacement = """                if !crate::shader_catalog::is_curated(&p.id) {
                    self.list_targets.push((card_rect, Action::OpenProject(i)));
                }"""
    if source.count(card_anchor) != 1:
        raise SystemExit("Could not uniquely locate Android catalog project detail target.")
    source = source.replace(card_anchor, card_replacement, 1)
    pages.write_text(source, encoding="utf-8")

    # Keep Modrinth mod searches restricted to the game's version and supported loaders.
    catalog = stage / "crates/horizon-client/src/android/catalog.rs"
    source = catalog.read_text(encoding="utf-8")
    query_anchor = """            } else if page == Page::Packs
                || (page == Page::Mods && source == browser::SourceId::Modrinth)
            {
                query.everything = true;
                browser::modrinth::Modrinth.search(&query)"""
    query_replacement = """            } else if page == Page::Packs
                || (page == Page::Mods && source == browser::SourceId::Modrinth)
            {
                query.everything = true;
                browser::modrinth::Modrinth.search(&query)"""
    if source.count(query_anchor) != 1:
        raise SystemExit("Could not uniquely locate Modrinth mod search compatibility filter.")
    source = source.replace(query_anchor, query_replacement, 1)
    catalog.write_text(source, encoding="utf-8")

    search_anchor = """            } else {
                browser::horizon::Registry.search(&query)
            };
            let _ = tx.send(result);"""
    search_replacement = """            } else if page == Page::Shaders {
                let mut items = browser::horizon::Registry.search(&query).unwrap_or_default();
                items.extend(crate::shader_catalog::curated_projects(&text));
                Ok(items)
            } else {
                browser::horizon::Registry.search(&query)
            };
            let _ = tx.send(result);"""
    if source.count(search_anchor) != 1:
        raise SystemExit("Could not uniquely locate Horizon shader source search.")
    source = source.replace(search_anchor, search_replacement, 1)

    install_anchor = """            let count = if project.kind == Kind::Shader
                && project.source == browser::SourceId::Modrinth
            {
                crate::shader_catalog::install(source.as_ref(), &project, &game, &report)?"""
    install_replacement = """            let count = if project.kind == Kind::Shader
                && project.source == browser::SourceId::Horizon
                && crate::shader_catalog::is_curated(&project.id)
            {
                crate::shader_catalog::install_curated(&project, &game, &report)?
            } else if project.kind == Kind::Shader
                && project.source == browser::SourceId::Modrinth
            {
                crate::shader_catalog::install(source.as_ref(), &project, &game, &report)?"""
    if source.count(install_anchor) != 1:
        raise SystemExit("Could not uniquely locate catalog shader download dispatch.")
    source = source.replace(install_anchor, install_replacement, 1)
    catalog.write_text(source, encoding="utf-8")

    # A classic Modrinth shader ZIP is experimental only for the exact game version.
    shader = stage / "crates/horizon-client/src/android/shader_catalog.rs"
    source = shader.read_text(encoding="utf-8")
    version_anchor = """    versions
        .iter()
        .filter(usable)
        .find(|v| v.game_versions.iter().any(|g| g == browser::GAME))
        .or_else(|| versions.iter().find(usable))"""
    version_replacement = """    versions
        .iter()
        .filter(usable)
        .find(|v| v.game_versions.iter().any(|g| g == browser::GAME))"""
    if source.count(version_anchor) != 1:
        raise SystemExit("Could not uniquely locate shader version compatibility fallback.")
    source = source.replace(version_anchor, version_replacement, 1)
    shader.write_text(source, encoding="utf-8")

    # Add verified Horizon-native API 0.1 shader releases to the Horizon source.
    shader = stage / "crates/horizon-client/src/android/shader_catalog.rs"
    source = shader.read_text(encoding="utf-8")
    origin_anchor = """impl Origin {
    pub fn source(self) -> SourceId {
        match self {
            Self::Horizon => SourceId::Horizon,
            Self::Modrinth => SourceId::Modrinth,
        }
    }
}

fn version(versions: &[Version]) -> Option<&Version> {"""
    origin_replacement = "impl Origin {\n    pub fn source(self) -> SourceId {\n        match self {\n            Self::Horizon => SourceId::Horizon,\n            Self::Modrinth => SourceId::Modrinth,\n        }\n    }\n}\n\n#[derive(Clone, Copy)]\nstruct CuratedShader {\n    id: &'static str, title: &'static str, version: &'static str, summary: &'static str, author: &'static str,\n    license: &'static str, page: &'static str, file: &'static str, url: &'static str, sha256: &'static str,\n}\nconst CURATED_SHADERS: &[CuratedShader] = &[\n    CuratedShader { id: \"pavo-horizon-amidrunk\", title: \"Am I Drunk?\", version: \"1.1.0\", summary: \"A playful distorted view with sway, fisheye, double vision and blur.\", author: \"xsoras, fbikat\", license: \"Apache-2.0\", page: \"https://github.com/fbikat/amidrunk-horizon\", file: \"amidrunk-1.1.0.hshader\", url: \"https://github.com/fbikat/amidrunk-horizon/releases/download/v1.1.0/amidrunk-1.1.0.hshader\", sha256: \"7298520614472ced2ab6e93cdbd465f0d1778f6160bfb2b7208aec5bc1a6f1f1\" },\n    CuratedShader { id: \"pavo-horizon-bodycam\", title: \"Bodycam\", version: \"1.6.2\", summary: \"A body-camera look with fisheye, 4:3 framing, lens flare and grain.\", author: \"LoLip_p, fbikat\", license: \"CC-BY-4.0\", page: \"https://github.com/fbikat/bodycam-horizon\", file: \"bodycam-1.6.2.hshader\", url: \"https://github.com/fbikat/bodycam-horizon/releases/download/v1.6.2/bodycam-1.6.2.hshader\", sha256: \"a5877525ed872da6d4e617b88fe02b6d65891d23a9d4bb5ccffc7cd9c8f419b3\" },\n    CuratedShader { id: \"pavo-horizon-daybreak\", title: \"Daybreak\", version: \"0.3.0\", summary: \"Sun shadows, reflective water, waving plants, coloured light, sun rays and bloom.\", author: \"hildlabs\", license: \"MIT\", page: \"https://github.com/hildlabs/horizon-shaders\", file: \"daybreak-0.3.0.hshader\", url: \"https://github.com/hildlabs/horizon-shaders/releases/download/v0.3.0/daybreak-0.3.0.hshader\", sha256: \"a24c755e4f3432bce4b08abd4249927f17aa6e3f03ddaed4bdad7b4ba2010ed1\" },\n    CuratedShader { id: \"pavo-horizon-lumina\", title: \"Lumina\", version: \"1.0.0\", summary: \"Real-time shadows, physical water, volumetric clouds and sharp anti-aliasing.\", author: \"cosmo-jar\", license: \"GPL-3.0\", page: \"https://github.com/cosmo-jar/Lumina-Shader-Pack-for-Horizon-Minecraft-on-Rust\", file: \"lumina-1.0.0.hshader\", url: \"https://github.com/cosmo-jar/Lumina-Shader-Pack-for-Horizon-Minecraft-on-Rust/releases/download/1.0.0/lumina-1.0.0.hshader\", sha256: \"3b81722173fc4c4476def75fbfeff964ccd8a2fde0e31b49507078ea7616dd43\" },\n    CuratedShader { id: \"pavo-horizon-nimbe\", title: \"Nimbe\", version: \"1.0.0\", summary: \"Painted skies, volumetric clouds, sunbeams, soft shadows and coloured lights.\", author: \"Reminuscul\", license: \"MIT\", page: \"https://github.com/Reminuscul/nimbe\", file: \"nimbe.hshader\", url: \"https://github.com/Reminuscul/nimbe/releases/download/v1.0.0/nimbe.hshader\", sha256: \"d17202a45baa9f2a80239b8d272bb01d980bb7c390d4b8350124c9bf9443a603\" },\n    CuratedShader { id: \"pavo-horizon-photon\", title: \"Photon\", version: \"1.4.0\", summary: \"A realistic sky, volumetric clouds, soft coloured shadows, water, fog and bloom.\", author: \"fbi\", license: \"LicenseRef-Photon-Shaders\", page: \"https://github.com/fbikat/photon-horizon\", file: \"photon-1.4.0.hshader\", url: \"https://github.com/fbikat/photon-horizon/releases/download/v1.4.0/photon-1.4.0.hshader\", sha256: \"9641bfd672c8b3608025a71d5cc1c927d0da75ed6f8d8c46f29213004a8019ba\" },\n    CuratedShader { id: \"pavo-horizon-radiant\", title: \"Radiant\", version: \"1.0.0\", summary: \"Cinematic warm sunlight, soft shadows, light shafts, haze and filmic colour.\", author: \"Daniel\", license: \"MIT\", page: \"https://github.com/expensiverest/radiant\", file: \"radiant-1.0.0.hshader\", url: \"https://github.com/expensiverest/radiant/releases/download/v1.0.0/radiant-1.0.0.hshader\", sha256: \"4d079d8ee411a6a70189c3d12b415b96531532fe3cd46be0a778114db08a1605\" },\n    CuratedShader { id: \"pavo-horizon-vanilla\", title: \"Vanilla Horizon\", version: \"2.10.2\", summary: \"Vanilla Minecraft lighting with real sunrises, sunsets, water and rain.\", author: \"PureEvilValera\", license: \"MIT\", page: \"https://github.com/PureEvilValera/vanilla-horizon-shader\", file: \"vanilla_horizon-2.10.2.hshader\", url: \"https://github.com/PureEvilValera/vanilla-horizon-shader/releases/download/v2.10.2/vanilla_horizon-2.10.2.hshader\", sha256: \"694e86f4049d7ffdfa6b35754901cf8d49f9cfa2e94f269b6e7127aa189649df\" },\n    CuratedShader { id: \"pavo-horizon-vivid\", title: \"Vivid Horizon\", version: \"1.1.1\", summary: \"Vivid colours, volumetric clouds, mirror-like water and warm torch-lit nights.\", author: \"Evan-lhm\", license: \"MIT\", page: \"https://github.com/Evan-lhm/vivid-horizon\", file: \"vivid_horizon-1.1.1.hshader\", url: \"https://github.com/Evan-lhm/vivid-horizon/releases/download/v1.1.1/vivid_horizon-1.1.1.hshader\", sha256: \"3fc0d94bbfe6c309bdeb6504009cb8f022cda460619c54865025bf7955c8e678\" },\n];\n\npub fn is_curated(id: &str) -> bool {\n    CURATED_SHADERS.iter().any(|shader| shader.id == id)\n}\n\npub fn curated_projects(query: &str) -> Vec<Project> {\n    let query = query.trim().to_lowercase();\n    CURATED_SHADERS.iter().filter(|shader| {\n        query.is_empty() || shader.title.to_lowercase().contains(&query)\n            || shader.author.to_lowercase().contains(&query)\n            || shader.summary.to_lowercase().contains(&query)\n    }).map(|shader| Project {\n        source: SourceId::Horizon, id: shader.id.to_owned(), slug: shader.id.to_owned(),\n        title: shader.title.to_owned(), summary: shader.summary.to_owned(), author: shader.author.to_owned(),\n        downloads: 0, page: shader.page.to_owned(), icon: None, license: shader.license.to_owned(),\n        kind: Kind::Shader, game_versions: vec![browser::GAME.to_owned()],\n        loaders: vec![browser::horizon::LOADER.to_owned()],\n    }).collect()\n}\n\npub fn install_curated(project: &Project, home: &Path, progress: &dyn Fn(&str, f32)) -> Result<usize, String> {\n    use sha2::{Digest, Sha256};\n    use std::io::Read;\n    let shader = CURATED_SHADERS.iter().find(|shader| shader.id == project.id)\n        .ok_or(\"Unknown curated Horizon shader\")?;\n    let folder = home.join(\"shaderpacks\");\n    if fs::symlink_metadata(&folder).is_ok_and(|meta| meta.file_type().is_symlink()) {\n        return Err(\"Shader folder cannot be a symbolic link\".into());\n    }\n    fs::create_dir_all(&folder).map_err(|error| error.to_string())?;\n    let target = folder.join(shader.file);\n    if target.exists() { return Err(\"This shader is already installed\".into()); }\n    let downloads = home.join(\"mod-browser/downloads\");\n    fs::create_dir_all(&downloads).map_err(|error| error.to_string())?;\n    let stage = downloads.join(format!(\"{}.hshader.part\", shader.id));\n    let result = (|| {\n        progress(&format!(\"Downloading {}\", shader.title), 0.05);\n        let response = ureq::AgentBuilder::new().https_only(true)\n            .timeout_connect(std::time::Duration::from_secs(20))\n            .timeout_read(std::time::Duration::from_secs(90))\n            .build().get(shader.url).call().map_err(|error| error.to_string())?;\n        let mut bytes = Vec::new();\n        response.into_reader().take(horizon_client::content_files::MAX_INPUT + 1)\n            .read_to_end(&mut bytes).map_err(|error| error.to_string())?;\n        if bytes.is_empty() || bytes.len() as u64 > horizon_client::content_files::MAX_INPUT {\n            return Err(\"Shader package is empty or exceeds 256 MiB\".into());\n        }\n        let digest = format!(\"{:x}\", Sha256::digest(&bytes));\n        if digest != shader.sha256 {\n            return Err(\"Shader SHA-256 does not match the published GitHub release\".into());\n        }\n        progress(&format!(\"Checking {}\", shader.title), 0.8);\n        fs::write(&stage, &bytes).map_err(|error| error.to_string())?;\n        let native = horizon_client::content_files::validate(\n            &stage, horizon_client::content_files::Kind::Shaders, shader.file, || false,\n        ).map_err(|error| error.to_string())?;\n        if !native { return Err(\"Downloaded file is not a native Horizon .hshader package\".into()); }\n        let checked = horizon_shader_api::Pack::read(&stage)?;\n        if checked.manifest.api != horizon_shader_api::API {\n            return Err(format!(\"Unsupported Horizon shader API {}\", checked.manifest.api));\n        }\n        fs::rename(&stage, &target).map_err(|error| error.to_string())?;\n        let relative = format!(\"shaderpacks/{}\", shader.file);\n        let mut list = installed::Installed::load(home);\n        list.entries.retain(|entry| !(entry.source == project.source && entry.project == project.id));\n        list.entries.push(installed::Entry {\n            source: project.source, project: project.id.clone(), slug: project.slug.clone(),\n            title: project.title.clone(), kind: Kind::Shader, version: shader.version.to_owned(),\n            number: shader.version.to_owned(), file: relative, checksum: format!(\"SHA-256:{}\", shader.sha256),\n            page: project.page.clone(), dependency: false,\n            verdict: Some(\"Native Horizon shader API 0.1\".into()), skipped: vec![], namespaces: vec![],\n        });\n        list.save(home)?;\n        progress(&format!(\"Installed {}\", shader.title), 1.0);\n        Ok(1)\n    })();\n    if result.is_err() { let _ = fs::remove_file(&stage); }\n    result\n}\n\nfn version(versions: &[Version]) -> Option<&Version> {"
    if source.count(origin_anchor) != 1:
        raise SystemExit("Could not uniquely locate the native shader catalog insertion point.")
    source = source.replace(origin_anchor, origin_replacement, 1)
    shader.write_text(source, encoding="utf-8")

    # Show and enforce the actual version compatibility state on shader search results.
    pages = stage / "crates/horizon-client/src/android/launcher_pages.rs"
    source = pages.read_text(encoding="utf-8")
    shader_anchor = """                } else if p.kind == crate::browser::Kind::Shader
                    && p.source == crate::browser::SourceId::Modrinth
                {
                    (experimental, true)
                } else {"""
    shader_replacement = """                } else if p.kind == crate::browser::Kind::Shader
                    && p.source == crate::browser::SourceId::Modrinth
                    && p.game_versions.iter().any(|version| version == crate::browser::GAME)
                {
                    (experimental, true)
                } else if p.kind == crate::browser::Kind::Shader
                    && p.source == crate::browser::SourceId::Modrinth
                {
                    let incompatible = match lang {
                        "es_es" => "No compatible",
                        "pt_br" => "Incompatível",
                        "fr_fr" => "Incompatible",
                        "it_it" => "Non compatibile",
                        "de_de" => "Nicht kompatibel",
                        "ja_jp" => "非対応",
                        "zh_cn" => "不兼容",
                        _ => "Not compatible",
                    };
                    (incompatible, false)
                } else {"""
    if source.count(shader_anchor) != 1:
        raise SystemExit("Could not uniquely locate classic shader compatibility label.")
    source = source.replace(shader_anchor, shader_replacement, 1)
    pages.write_text(source, encoding="utf-8")

    # Initialize profile and wardrobe storage before either screen is constructed.
    # Doing this only when navigating to Installed/Skins is too late for first-run
    # constructors and can make the first visit behave differently from later visits.
    launcher = stage / "crates/horizon-client/src/android/launcher.rs"
    source = launcher.read_text(encoding="utf-8")
    startup_anchor = """        let mut catalog = Catalog::new(&home);
"""
    startup_replacement = """        let mut catalog = Catalog::new(&home);
        let game_home = catalog.config.game_home(&home);
        let storage_result = (|| -> std::io::Result<()> {
            std::fs::create_dir_all(&game_home)?;
            for kind in horizon_client::content_files::Kind::ALL {
                std::fs::create_dir_all(game_home.join(kind.folder()))?;
            }
            let wardrobe_home = home.join("wardrobe");
            std::fs::create_dir_all(&wardrobe_home)?;
            std::fs::create_dir_all(wardrobe_home.join("images"))?;
            std::fs::create_dir_all(wardrobe_home.join("heads"))?;
            std::fs::create_dir_all(home.join("performance"))?;
            Ok(())
        })();
        if let Err(error) = storage_result {
            log::warn!("Could not initialize Installed/Skins storage: {error}");
            catalog.status = format!("Could not initialize local storage: {error}");
        }
"""
    if source.count(startup_anchor) != 1:
        raise SystemExit("Could not uniquely locate launcher startup catalog initialization.")
    source = source.replace(startup_anchor, startup_replacement, 1)
    launcher.write_text(source, encoding="utf-8")
    print("Android catalog and profile/wardrobe storage initialized before first screen construction.", flush=True)




def patch_pavo_brand_mark(stage):
    ui_theme = stage / "crates/horizon-client/src/ui_theme.rs"
    source = ui_theme.read_text(encoding="utf-8")

    old = """        Icon::HorizonLogo => {
            let left_bar = seg_dist(u, v, 0.22, 0.16, 0.22, 0.84) <= 0.095;
            let right_bar = seg_dist(u, v, 0.78, 0.16, 0.78, 0.84) <= 0.095;
            let bridge = seg_dist(u, v, 0.22, 0.56, 0.78, 0.42) <= 0.088;
            left_bar || right_bar || bridge
        }"""
    new = """        Icon::HorizonLogo => {
            let stem = seg_dist(u, v, 0.27, 0.16, 0.27, 0.84) <= 0.095;
            let top = seg_dist(u, v, 0.27, 0.18, 0.70, 0.18) <= 0.095;
            let upper_right = seg_dist(u, v, 0.70, 0.18, 0.76, 0.25) <= 0.095;
            let right = seg_dist(u, v, 0.76, 0.25, 0.76, 0.43) <= 0.095;
            let middle = seg_dist(u, v, 0.27, 0.50, 0.70, 0.50) <= 0.095;
            stem || top || upper_right || right || middle
        }"""
    if source.count(old) != 1:
        raise SystemExit("Could not uniquely locate the shared Horizon H icon geometry.")
    source = source.replace(old, new, 1)

    doc_old = "    /// Draw the stylized two-tone Horizon `H` mark at `(x, y)` in `size x size` dp."
    doc_new = "    /// Draw the stylized two-tone PavoHorizon `P` mark at `(x, y)` in `size x size` dp."
    if source.count(doc_old) != 1:
        raise SystemExit("Could not uniquely locate the shared Horizon logo documentation.")
    source = source.replace(doc_old, doc_new, 1)
    ui_theme.write_text(source, encoding="utf-8")
    print("PavoHorizon branding: shared launcher and in-game Horizon mark now renders as P.", flush=True)


def verify_no_starlight_in_apk(apk):
    import zipfile

    needles = (b"starlight", "starlight".encode("utf-16le"), "starlight".encode("utf-16be"))
    matches = []
    with zipfile.ZipFile(apk) as archive:
        for entry in archive.infolist():
            name = entry.filename.lower().encode("utf-8", errors="ignore")
            if b"starlight" in name:
                matches.append(entry.filename)
                continue
            try:
                payload = archive.read(entry)
            except Exception:
                continue
            if any(needle in payload.lower() for needle in needles):
                matches.append(entry.filename)
                continue
            for encoding in ("utf-16le", "utf-16be"):
                try:
                    decoded = payload.decode(encoding, errors="ignore").lower()
                except Exception:
                    continue
                if "starlight" in decoded:
                    matches.append(entry.filename)
                    break
    if matches:
        raise SystemExit("Starlight references remain in APK entries: " + ", ".join(matches))
    print("Starlight scan: no references found in APK entries.", flush=True)



def verify_android_api22_release(apk, sdk, java_home, build_tools_version, abi):
    import subprocess

    tools = sdk / "build-tools" / build_tools_version
    aapt = tools / ("aapt.exe" if os.name == "nt" else "aapt")
    if not aapt.is_file():
        raise SystemExit(f"Android aapt is missing: {aapt}")
    badging = subprocess.check_output(
        [str(aapt), "dump", "badging", str(apk)],
        text=True,
        stderr=subprocess.STDOUT,
    )
    if "sdkVersion:'22'" not in badging:
        raise SystemExit("APK is not installable on Android 5.1: expected minSdkVersion 22.")
    if f"native-code: '{abi}'" not in badging:
        raise SystemExit(f"APK does not contain the requested native ABI: {abi}.")

    java = java_home / "bin" / ("java.exe" if os.name == "nt" else "java")
    apksigner = tools / "lib" / "apksigner.jar"
    signature = subprocess.check_output(
        [str(java), "-jar", str(apksigner), "verify", "--verbose", str(apk)],
        text=True,
        stderr=subprocess.STDOUT,
    )
    required = (
        "Verified using v1 scheme (JAR signing): true",
        "Verified using v2 scheme (APK Signature Scheme v2): true",
    )
    missing = [line for line in required if line not in signature]
    if missing:
        raise SystemExit("APK is not compatible with Android 5.1 update signing; missing: " + ", ".join(missing))
    print(f"Android release audit: API 22, {abi}, persistent v1+v2 signature verified.", flush=True)

def main():
    parser = argparse.ArgumentParser(description="Apply the API-80 voice-chat mixin and build a Horizon Android APK.")
    parser.add_argument("--horizon-source", type=Path, required=True, help="Clean Horizon v0.7.8 source checkout")
    parser.add_argument("--out", type=Path, default=ROOT / ".build/horizon-078-android")
    parser.add_argument("--abi", choices=["arm64-v8a", "armeabi-v7a", "x86", "x86_64"], default="arm64-v8a")
    parser.add_argument("--sdk", type=Path, default=Path(os.environ["ANDROID_HOME"]) if os.environ.get("ANDROID_HOME") else Path(os.environ["ANDROID_SDK_ROOT"]) if os.environ.get("ANDROID_SDK_ROOT") else None)
    parser.add_argument("--java-home", type=Path, default=Path(os.environ["JAVA_HOME"]) if os.environ.get("JAVA_HOME") else None)
    parser.add_argument("--ndk-version", default="28.2.13676358")
    parser.add_argument("--build-tools-version", default="35.0.0")
    parser.add_argument("--gradle", type=Path, help="Explicit Gradle 8.14 executable")
    parser.add_argument("--profile", choices=["fast", "release", "dev"], default="fast")
    parser.add_argument("--check-only", action="store_true", help="Run cargo check for the Android ABI instead of producing an APK")
    parser.add_argument("--trust-native-code", action="store_true", help="Allow Cargo to compile and execute the reviewed native mod build scripts")
    parser.add_argument("--jade-source", type=Path, help="Pinned Jade-Horizon source checkout; adds Jade adapted to the pinned Horizon API")
    parser.add_argument("--public", action="store_true", help="Build a distributable APK with generated tables only and Mojang resources downloaded by the app")
    args = parser.parse_args()

    source = args.horizon_source.expanduser().resolve()
    stage = args.out.expanduser().resolve()
    verify_source(source)
    patch_android_cpal_manifest(source)
    run(
        ["cargo", "update", "--manifest-path", source / "Cargo.toml", "-p", "cpal", "--precise", "0.15.3"],
        cwd=source,
    )
    lockfile = (source / "Cargo.lock").read_text(encoding="utf-8")
    if 'name = "cpal"\nversion = "0.15.3"' not in lockfile or 'name = "oboe"' not in lockfile:
        raise SystemExit("Android audio dependency lock did not resolve CPAL 0.15.3 with Oboe.")
    patch_pavo_native_builds(source)
    if args.jade_source is not None:
        verify_jade_compatibility(args.jade_source.expanduser().resolve())
    if args.sdk is None or not args.sdk.is_dir():
        raise SystemExit("Pass --sdk or set ANDROID_HOME to the installed Android SDK.")
    if args.java_home is None or not args.java_home.is_dir():
        raise SystemExit("Pass --java-home or set JAVA_HOME to a JDK directory.")
    if not args.trust_native_code:
        raise SystemExit("This build executes native mod code and build scripts. Review the source and pass --trust-native-code.")

    mixins = install_mixins()
    stage.parent.mkdir(parents=True, exist_ok=True)
    mods_root = stage.parent / "mod-bundles"
    bundle = mods_root / "simple-voice-chat"
    if mods_root.exists():
        shutil.rmtree(mods_root)
    mods_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "mod", bundle, ignore=shutil.ignore_patterns("atlas-upstream"))
    patch_android_mod_bundle_cpal(bundle)
    if args.jade_source is not None:
        jade_source = args.jade_source.expanduser().resolve()
        jade_bundle_source = jade_source / "mixins" / "jade"
        jade_manifest = jade_bundle_source / "horizon-mixin.toml"
        jade_native = jade_source / "horizon-native.json"
        jade_license = jade_source / "LICENSE"
        if not jade_manifest.is_file() or not jade_native.is_file() or not jade_license.is_file():
            raise SystemExit("The selected Jade source is incomplete; expected mixins/jade, horizon-native.json and LICENSE.")
        jade_bundle = mods_root / "jade"
        shutil.copytree(jade_bundle_source, jade_bundle)
        shutil.copy2(jade_license, jade_bundle / "LICENSE")
    run([
        mixins, "apply",
        "--workspace", source,
        "--mods", mods_root,
        "--out", stage
    ])
    copy_prepared_data(source, stage)
    if args.jade_source is not None:
        notices = stage / "THIRD_PARTY_NOTICES.md"
        jade_license_text = (args.jade_source.expanduser().resolve() / "LICENSE").read_text(encoding="utf-8")
        with notices.open("a", encoding="utf-8") as stream:
            stream.write(
                "\n\n## Jade for Horizon (unofficial port)\n\n"
                "Upstream: https://github.com/Joeypc6/Jade-Horizon\n"
                "Source revision: 4ee222801ca156b508344ef3b2d739a0b0f2de6c\n"
                "Jade by Snownee; unofficial Horizon port. Licensed CC BY-NC-SA 4.0. "
                "Non-commercial use only; adaptations must retain the same licence.\n\n"
            )
            stream.write(jade_license_text)
            stream.write("\n")
    # A check-only run validates the patched source and Android compilation;
    # it does not produce an installable APK and must not require release
    # signing material. Actual APK builds still require the persistent key so
    # the result can update an existing PavoHorizon installation in place.
    if not args.check_only:
        import base64
        signing_key = os.environ.get("PAVO_ANDROID_KEYSTORE_BASE64", "").strip()
        if not signing_key:
            raise SystemExit(
                "A persistent PavoHorizon signing key is required for in-place Android updates. "
                "Create the PAVO_ANDROID_KEYSTORE_BASE64 GitHub Actions secret before building."
            )
        try:
            signing_bytes = base64.b64decode(signing_key, validate=True)
        except Exception as error:
            raise SystemExit(f"PAVO_ANDROID_KEYSTORE_BASE64 is not valid base64: {error}")
        if len(signing_bytes) < 1024:
            raise SystemExit("The PavoHorizon signing keystore is unexpectedly small.")
        signing_path = stage / ".local/android/debug.keystore"
        signing_path.parent.mkdir(parents=True, exist_ok=True)
        signing_path.write_bytes(signing_bytes)
        print("Android signing: persistent PavoHorizon keystore loaded.", flush=True)

    patch_android_microphone(stage)
    patch_android_identity(stage)
    patch_android_api22_compatibility(stage)
    patch_android_launcher_branding(stage)
    patch_android_language(stage)
    patch_android_catalog_compatibility(stage)
    patch_pavo_brand_mark(stage)

    command = [
        sys.executable,
        stage / "tools/android_build.py",
        "--abi", args.abi,
        "--sdk", args.sdk,
        "--java-home", args.java_home,
        "--ndk-version", args.ndk_version,
        "--build-tools-version", args.build_tools_version,
    ]
    if args.gradle is not None:
        gradle = args.gradle.expanduser().resolve()
        if not gradle.is_file():
            raise SystemExit(f"Gradle executable does not exist: {gradle}")
        command.extend(["--gradle", gradle])
    if args.check_only:
        command.append("--check")
    else:
        command.extend(["--profile", args.profile])
        if args.public:
            command.append("--public")
        if not (stage / ".local/horizon-client/26.3/horizon-resources.json").is_file():
            raise SystemExit(
                "Prepared engine data is missing. Run tools/android_prepare.py in the Horizon source checkout, "
                "then rerun this script so it can copy .local/horizon-client into the staged workspace."
            )
    run(command, cwd=stage)
    if not args.check_only:
        apk_name = "horizon-android-public.apk" if args.public else "horizon-android.apk"
        apk = stage / ".local/android/apk" / args.abi / apk_name
        verify_no_starlight_in_apk(apk)
        verify_android_api22_release(apk, args.sdk, args.java_home, args.build_tools_version, args.abi)
        print(f"APK: {apk}", flush=True)

if __name__ == "__main__":
    main()

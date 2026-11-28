#!/usr/bin/env python3
"""Apply the first, deliberately limited Android 5 diagnostic patch to Horizon 0.7.8."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()

def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text(encoding="utf-8")
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count}")
    path.write_text(source.replace(old, new), encoding="utf-8")

provider = root / "packaging/android/java/dev/horizon/android/HorizonDocumentsProvider.java"
old_provider = """    @Override public DocumentsContract.Path findDocumentPath(String parent, String child)
            throws FileNotFoundException {
        try {
            JSONArray ids = new JSONArray(call("path", child, parent == null ? "" : parent));
            java.util.ArrayList<String> path = new java.util.ArrayList<>();
            for (int i = 0; i < ids.length(); i++) path.add(ids.getString(i));
            return new DocumentsContract.Path(parent == null ? "horizon" : null, path);
        } catch (JSONException error) { throw new FileNotFoundException("Invalid document path"); }
    }
"""
replace_once(provider, old_provider, "", "Remove API-26 DocumentsProvider.findDocumentPath")

build = root / "tools/android_build.py"
replace_once(
    build,
    "    min_sdk = 27 if legacy else 28\n",
    "    min_sdk = 22 if args.abi == 'armeabi-v7a' else (27 if legacy else 28)\n",
    "Set ARMv7 native API floor to 22",
)
replace_once(
    build,
    "    features = ['--no-default-features', '--features', 'audio'] if legacy else []\n",
    "    features = ['--no-default-features'] if args.abi == 'armeabi-v7a' else (['--no-default-features', '--features', 'audio'] if legacy else [])\n",
    "Disable audio and optional mods in ARMv7 API-22 diagnostic",
)

replace_once(
    build,
    "    assets = ROOT / '.local/android/gradle-assets'\n",
    """    if args.abi == 'armeabi-v7a':
        cxx_runtime = ndk / 'sysroot/usr/lib/arm-linux-androideabi/libc++_shared.so'
        if not cxx_runtime.is_file():
            raise FileNotFoundError(f'Android NDK ARMv7 C++ runtime not found: {cxx_runtime}')
        shutil.copyfile(cxx_runtime, staging / 'libc++_shared.so')

    assets = ROOT / '.local/android/gradle-assets'
""",
    "Package the Android NDK ARMv7 shared C++ runtime",
)

android_main = root / "crates/horizon-client/src/android_main.rs"
replace_once(
    android_main,
    "    init_logging();\n    let Some(home) = app.internal_data_path() else {",
    "    init_logging();\n    horizon_client::android_runtime::configure_atlas_limit(2048);\n    let Some(home) = app.internal_data_path() else {",
    "Set a 2048px atlas ceiling before Android launcher resources load",
)

manifest = root / "packaging/android/AndroidManifest.xml"
replace_once(
    manifest,
    '<uses-feature android:glEsVersion="0x00030000" android:required="true" />',
    '<uses-feature android:glEsVersion="0x00020000" android:required="false" />',
    "Allow installation on GLES2 for diagnostic only",
)

friends_manifest = root / "crates/horizon-friends/Cargo.toml"
replace_once(
    friends_manifest,
    'if-addrs = "0.13"\n',
    "",
    "Remove the Android-24-only interface enumeration dependency from Android",
)
replace_once(
    friends_manifest,
    "[lints]\n",
    "[target.'cfg(not(target_os = \"android\"))'.dependencies]\nif-addrs = \"0.13\"\n\n[lints]\n",
    "Keep if-addrs only on platforms whose libc exports getifaddrs",
)

friends_reach = root / "crates/horizon-friends/src/reach.rs"
replace_once(
    friends_reach,
    """    for i in if_addrs::get_if_addrs().unwrap_or_default() {
        if virtual_interface(&i.name) {
            continue;
        }
        let ip = i.ip();
        let rank = match ip {
            IpAddr::V4(v4) if v4.is_loopback() => {
                if loopback {
                    6
                } else {
                    continue;
                }
            }
            IpAddr::V4(v4) if v4.is_link_local() || v4.is_unspecified() => continue,
            IpAddr::V4(v4) if v4.is_private() => 0,
            v4 @ IpAddr::V4(_) if shared(v4) => 1,
            IpAddr::V4(_) => 2,
            IpAddr::V6(v6) if v6.is_loopback() || v6.is_unspecified() => continue,
            // fe80::/10.
            IpAddr::V6(v6) if v6.segments()[0] & 0xffc0 == 0xfe80 => continue,
            // fc00::/7: VPNs that use it (Tailscale) also give it an IPv4 address.
            IpAddr::V6(v6) if v6.segments()[0] & 0xfe00 == 0xfc00 => continue,
            IpAddr::V6(_) => 3,
        };
        if !found.iter().any(|(_, a)| *a == ip) {
            found.push((rank, ip));
        }
    }
""",
    """    #[cfg(not(target_os = "android"))]
    for i in if_addrs::get_if_addrs().unwrap_or_default() {
        if virtual_interface(&i.name) {
            continue;
        }
        let ip = i.ip();
        let rank = match ip {
            IpAddr::V4(v4) if v4.is_loopback() => {
                if loopback {
                    6
                } else {
                    continue;
                }
            }
            IpAddr::V4(v4) if v4.is_link_local() || v4.is_unspecified() => continue,
            IpAddr::V4(v4) if v4.is_private() => 0,
            v4 @ IpAddr::V4(_) if shared(v4) => 1,
            IpAddr::V4(_) => 2,
            IpAddr::V6(v6) if v6.is_loopback() || v6.is_unspecified() => continue,
            // fe80::/10.
            IpAddr::V6(v6) if v6.segments()[0] & 0xffc0 == 0xfe80 => continue,
            // fc00::/7: VPNs that use it (Tailscale) also give it an IPv4 address.
            IpAddr::V6(v6) if v6.segments()[0] & 0xfe00 == 0xfc00 => continue,
            IpAddr::V6(_) => 3,
        };
        if !found.iter().any(|(_, a)| *a == ip) {
            found.push((rank, ip));
        }
    }

    // Android API 22 has no bionic getifaddrs(). Keep the local loopback
    // candidate for local diagnostics; STUN/relay candidates still work.
    #[cfg(target_os = "android")]
    if loopback {
        found.push((6, IpAddr::V4(Ipv4Addr::LOCALHOST)));
    }
""",
    "Avoid Android API-24 getifaddrs during native library loading",
)

print("Applied Android 5 API-22 diagnostic patch (SAF API 26 removed; audio disabled; GLES2 install allowed; HUD atlas capped at 2048px; Android getifaddrs dependency excluded).")

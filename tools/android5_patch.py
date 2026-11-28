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
    "    for i in if_addrs::get_if_addrs().unwrap_or_default() {",
    '    #[cfg(not(target_os = "android"))]\n    for i in if_addrs::get_if_addrs().unwrap_or_default() {',
    "Compile interface enumeration only outside Android",
)
replace_once(
    friends_reach,
    "    found.sort_by_key(|(r, _)| *r);",
    """    // Android API 22 has no bionic getifaddrs(). Keep loopback for local
    // diagnostics; public STUN and relay candidates remain available.
    #[cfg(target_os = "android")]
    if loopback {
        found.push((6, IpAddr::V4(Ipv4Addr::LOCALHOST)));
    }

    found.sort_by_key(|(r, _)| *r);""",
    "Avoid Android API-24 getifaddrs during native library loading",
)


android_manifest = root / "crates/horizon-android/Cargo.toml"
replace_once(
    android_manifest,
    "[lints]\\n",
    "[build-dependencies]\\ncc = \"1\"\\n\\n[lints]\\n",
    "Add the C compiler helper for the Android API-22 networking shim",
)

legacy_build = root / "crates/horizon-android/build.rs"
legacy_source = root / "crates/horizon-android/android_legacy_ifaddrs.c"
if legacy_build.exists() or legacy_source.exists():
    raise SystemExit("Android API-22 networking shim files already exist")
legacy_build.write_text("""fn main() {
    println!("cargo:rerun-if-changed=android_legacy_ifaddrs.c");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("android") {
        cc::Build::new()
            .file("android_legacy_ifaddrs.c")
            .warnings(true)
            .compile("horizon_android_legacy_ifaddrs");
    }
}
""", encoding="utf-8")
legacy_source.write_text(r"""#include <errno.h>
#include <net/if.h>
#include <netinet/in.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <unistd.h>

struct ifaddrs {
    struct ifaddrs *ifa_next;
    char *ifa_name;
    unsigned int ifa_flags;
    struct sockaddr *ifa_addr;
    struct sockaddr *ifa_netmask;
    union {
        struct sockaddr *ifu_broadaddr;
        struct sockaddr *ifu_dstaddr;
    } ifa_ifu;
    void *ifa_data;
};

static void release_one(struct ifaddrs *item) {
    if (!item) return;
    free(item->ifa_name);
    free(item->ifa_addr);
    free(item->ifa_netmask);
    free(item);
}

void freeifaddrs(struct ifaddrs *head) {
    while (head) {
        struct ifaddrs *next = head->ifa_next;
        release_one(head);
        head = next;
    }
}

int getifaddrs(struct ifaddrs **result) {
    if (!result) {
        errno = EFAULT;
        return -1;
    }
    *result = NULL;

    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) return -1;

    char buffer[8192];
    struct ifconf config;
    memset(&config, 0, sizeof(config));
    config.ifc_len = (int)sizeof(buffer);
    config.ifc_buf = buffer;
    if (ioctl(fd, SIOCGIFCONF, &config) < 0) {
        int saved = errno;
        close(fd);
        errno = saved;
        return -1;
    }

    struct ifaddrs *head = NULL;
    struct ifaddrs **tail = &head;
    size_t count = (size_t)config.ifc_len / sizeof(struct ifreq);
    struct ifreq *entries = (struct ifreq *)buffer;

    for (size_t i = 0; i < count; ++i) {
        struct ifreq request;
        memset(&request, 0, sizeof(request));
        memcpy(request.ifr_name, entries[i].ifr_name, IFNAMSIZ - 1);

        struct ifaddrs *item = (struct ifaddrs *)calloc(1, sizeof(*item));
        if (!item) goto allocation_failure;
        item->ifa_name = strdup(request.ifr_name);
        struct sockaddr_in *address = (struct sockaddr_in *)calloc(1, sizeof(*address));
        struct sockaddr_in *netmask = (struct sockaddr_in *)calloc(1, sizeof(*netmask));
        if (!item->ifa_name || !address || !netmask) {
            free(address);
            free(netmask);
            release_one(item);
            goto allocation_failure;
        }

        address->sin_family = AF_INET;
        memcpy(&address->sin_addr, &entries[i].ifr_addr.sa_data[2], sizeof(address->sin_addr));
        item->ifa_addr = (struct sockaddr *)address;

        struct ifreq query;
        memset(&query, 0, sizeof(query));
        memcpy(query.ifr_name, request.ifr_name, IFNAMSIZ - 1);
        if (ioctl(fd, SIOCGIFNETMASK, &query) == 0) {
            netmask->sin_family = AF_INET;
            memcpy(&netmask->sin_addr, &query.ifr_netmask.sa_data[2], sizeof(netmask->sin_addr));
            item->ifa_netmask = (struct sockaddr *)netmask;
        } else {
            free(netmask);
        }

        memset(&query, 0, sizeof(query));
        memcpy(query.ifr_name, request.ifr_name, IFNAMSIZ - 1);
        if (ioctl(fd, SIOCGIFFLAGS, &query) == 0)
            item->ifa_flags = (unsigned int)(unsigned short)query.ifr_flags;

        item->ifa_next = NULL;
        *tail = item;
        tail = &item->ifa_next;
    }

    close(fd);
    *result = head;
    return 0;

allocation_failure: {
        int saved = ENOMEM;
        close(fd);
        freeifaddrs(head);
        errno = saved;
        return -1;
    }
}
""", encoding="utf-8")

replace_once(
    android_main,
    "    init_logging();\\n    horizon_client::android_runtime::configure_atlas_limit(2048);",
    "    init_logging();\\n    horizon_client::android_runtime::configure_atlas_limit(2048);",
    "Retain Android startup patch before adding API-22 compatibility shim",
)

print("Applied Android 5 API-22 diagnostic patch (SAF API 26 removed; audio disabled; GLES2 install allowed; HUD atlas capped at 2048px; libc++ packaged; Android API-22 getifaddrs shim linked).")

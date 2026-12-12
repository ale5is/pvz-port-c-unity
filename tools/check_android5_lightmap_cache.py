#!/usr/bin/env python3
"""Ensure GLES2 lightmap equality is checked only after EGL recovery."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
native = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
start = native.find("pub(crate) fn update_lightmap(&mut self, generation: WindowGeneration")
end = native.find("pub(crate) fn update_atlas_layer(", start)
if start < 0 or end < 0:
    raise SystemExit("FAIL: cannot isolate Runtime::update_lightmap")
method = native[start:end]
checks = {
    "EGL context recovery precedes cache equality": method.find("self.ensure_context_current()?;") < method.find("if assets.lightmap.as_ref() == rgba"),
    "Unchanged pixels return before recovery allocation": method.find("if assets.lightmap.as_ref() == rgba") < method.find("let mut replacement = Vec::new();"),
    "Unchanged pixels return before native GL upload": method.find("if assets.lightmap.as_ref() == rgba") < method.find("self.renderer.update_lightmap(rgba)?;"),
    "Changed pixels still update the GL texture": "self.renderer.update_lightmap(rgba)?;" in method,
    "Changed pixels still replace the context-recovery cache": "assets.lightmap = replacement;" in method,
    "Recovery cache memory limit remains enforced": "MAX_ASSET_RECOVERY_CACHE_BYTES" in method,
}
failed = [name for name, passed in checks.items() if not passed]
for name, passed in checks.items():
    print(("PASS: " if passed else "FAIL: ") + name)
if failed:
    raise SystemExit("GLES2 lightmap cache contract is incomplete: " + "; ".join(failed))
print("PASS: unchanged lightmap frames avoid redundant allocation and GL upload without skipping EGL recovery.")

#!/usr/bin/env python3
"""Audit the pinned Atlas source against Pavo's Horizon 0.7.8 hook registry."""

from pathlib import Path
import json
import tomllib

ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "mod/atlas-upstream"
MANIFEST = ATLAS / "horizon-mixin.toml"
PORT_MANIFEST = ROOT / "mod/horizon-mixin.toml"
REGISTRY = ROOT / "horizon-source/native-hooks.json"

EXPECTED_MISSING = {
    "horizon_client::game::native_hooks::Game<'_>::native_screen_mouse_dragged_pre",
    "horizon_client::game::native_hooks::Game<'_>::native_screen_mouse_scrolled_pre",
    "horizon_client::game::native_hooks::Game<'_>::native_screen_key_pressed_pre",
    "horizon_client::game::native_hooks::Game<'_>::native_screen_char_typed_pre",
    "horizon_client::game::native_hooks::Game<'_>::native_camera_pose_now",
    "horizon_client::game::native_hooks::Game<'_>::native_level_unload",
}


def main() -> None:
    if not MANIFEST.is_file() or not REGISTRY.is_file():
        raise SystemExit("Atlas manifest or pinned Horizon native-hooks.json is missing.")

    manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    injections = manifest.get("injection", [])
    compatibility = manifest.get("compatibility", {})
    if compatibility.get("horizon_revision") != "9f42064c11efe7ef3e5ed2baad7ddc2a3b36eea0":
        raise SystemExit("Pinned Atlas upstream revision changed; review its source before continuing.")
    hook_source = (ROOT / "horizon-source/crates/horizon-client/src/game/native_hooks.rs").read_text(encoding="utf-8")
    if "NATIVE_HOOKS_API: u32 = 80" not in hook_source:
        raise SystemExit("The checked-out Horizon source is not the expected hooks API 80.")
    hooks = {item["target"] for item in registry.get("hooks", [])}

    if len(injections) != 23:
        raise SystemExit(f"Expected 23 pinned Atlas injections; found {len(injections)}.")

    missing = {item["target"] for item in injections if item["target"] not in hooks}
    if missing != EXPECTED_MISSING:
        raise SystemExit(
            "Atlas/Horizon hook compatibility changed. Re-audit before porting.\n"
            + "\n".join(sorted(missing))
        )

    absent_sources = []
    for module in manifest.get("module", []):
        path = ATLAS / module["source"]
        if not path.is_file():
            absent_sources.append(str(path.relative_to(ROOT)))
    for injection in injections:
        helper = ATLAS / injection["helper"]
        if not helper.is_file():
            absent_sources.append(str(helper.relative_to(ROOT)))
    if absent_sources:
        raise SystemExit("Atlas source files are missing:\n" + "\n".join(absent_sources))

    print("Atlas upstream source inventory: OK")
    print(f"Upstream injection targets present in Horizon API 80: {len(injections) - len(missing)}/23")
    print(f"Upstream-only targets still requiring adaptation: {len(missing)}")

    if not PORT_MANIFEST.is_file():
        raise SystemExit("The active Pavo mixin manifest is missing.")
    port_manifest = tomllib.loads(PORT_MANIFEST.read_text(encoding="utf-8"))
    if port_manifest.get("compatibility", {}).get("horizon_revision") != "68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29":
        raise SystemExit("The active Pavo manifest is not pinned to the reviewed Horizon revision.")

    registered = {(item["name"], item["version"]) for item in registry.get("hooks", [])}
    port_injections = port_manifest.get("injection", [])
    unsupported = sorted(
        f"{item['id']}: {item['hook']}@{item.get('hook_version')}"
        for item in port_injections
        if "hook" in item and (item["hook"], item.get("hook_version")) not in registered
    )
    if unsupported:
        raise SystemExit("The active Pavo manifest uses hooks absent from Horizon API 80:\\n" + "\\n".join(unsupported))

    atlas_ids = {
        "atlas_native_minimap",
        "atlas_frame",
        "atlas_native_hud",
        "atlas_screen_render",
        "atlas_screen_mouse_pressed",
        "atlas_screen_mouse_released",
    }
    active_atlas = {item["id"] for item in port_injections}
    if not atlas_ids.issubset(active_atlas):
        raise SystemExit("The active Pavo manifest is missing Atlas API-80 adapters: " + ", ".join(sorted(atlas_ids - active_atlas)))

    missing_port_sources = []
    for module in port_manifest.get("module", []):
        if module["id"].startswith("atlas_") and not (ROOT / "mod" / module["source"]).is_file():
            missing_port_sources.append(module["source"])
    for injection in port_injections:
        if injection["id"].startswith("atlas_"):
            helper = ROOT / "mod" / injection["helper"]
            if not helper.is_file():
                missing_port_sources.append(injection["helper"])
    if missing_port_sources:
        raise SystemExit("Active Atlas adapter files are missing:\\n" + "\\n".join(missing_port_sources))

    print("Active Atlas API-80 adapter inventory: OK")
    print(f"Active Pavo hooks verified against Horizon API 80: {len(port_injections) - len(unsupported)}/" + str(len(port_injections)))
    print("World-map render and mouse input use only hooks published in the pinned API 80 registry.")

    # The map-sharing protocol is portable, but it only works on API 80 when
    # every network/server lifecycle entry point is connected to the active
    # Pavo bridge. Check target signatures against the pinned native registry,
    # not merely the upstream manifest (which targets newer APIs).
    share_hooks = {
        "atlas_share_chunk": "horizon_client::game::native_hooks::Game<'_>::native_chunk_load",
        "atlas_share_chunk_unload": "horizon_client::game::native_hooks::Game<'_>::native_chunk_unload",
        "atlas_share_tick": "horizon_client::game::native_hooks::Game<'_>::native_level_tick_post",
        "atlas_share_from_client": "horizon_client::game::native_hooks::Game<'_>::native_net_from_client",
        "atlas_share_from_server": "horizon_client::game::native_hooks::Game<'_>::native_net_from_server",
        "atlas_share_player_left": "horizon_client::game::native_hooks::Game<'_>::native_player_logged_out",
        "atlas_share_server_start": "horizon_client::game::native_hooks::Game<'_>::native_server_about_to_start",
        "atlas_share_server_stop": "horizon_client::game::native_hooks::Game<'_>::native_server_stopping",
    }
    by_id = {item["id"]: item for item in port_injections}
    bridge = (ROOT / "mod/atlas_bridge.rs").read_text(encoding="utf-8")
    missing_share = []
    for hook_id, target in share_hooks.items():
        item = by_id.get(hook_id)
        if item is None or item.get("target") != target or target not in hooks:
            missing_share.append(f"{hook_id}: {target}")
            continue
        helper = ROOT / "mod" / item["helper"]
        if not helper.is_file():
            missing_share.append(f"{hook_id}: helper {item['helper']} is missing")
    for marker in (
        "pub(super) fn share_from_client",
        "pub(super) fn share_from_server",
        "pub(super) fn share_level_tick",
        "pub(super) fn share_chunk_loaded",
        "pub(super) fn share_chunk_unloaded",
        "pub(super) fn share_player_left",
        "pub(super) fn share_server_start",
        "pub(super) fn share_server_stop",
        "share_client(game, &settings);",
        "m::ShareServer",
        "m::share_column",
        "m::encode_hello",
        "p.permission >= 2",
        "mode == m::SHARE_ALL",
        "if !s.settings().server_map || !s.share_wanted()",
        "SHARE_SCAN_BUDGET",
        "SHARE_APPLY_BUDGET",
        "native_net_send_to_player",
    ):
        if marker not in bridge:
            missing_share.append(f"bridge missing {marker}")
    if "game.pack.context.clone()" not in bridge or "game.worker_context()" in bridge:
        missing_share.append("shared map palette must use the pinned API-80 PackResources context")
    core = (ROOT / "mod/atlas.rs").read_text(encoding="utf-8")
    if (
        "self.hello_for = None;" not in core
        or "self.share_link = ShareLink::default();" not in core
        or "an incomplete transfer must be retried" not in core
        or "&& !f.done_sent" not in core
    ):
        missing_share.append("client consent/overflow retry must reopen the map-share hello gate")
    if missing_share:
        raise SystemExit("JourneyMap server/client map sharing is not fully wired:\\n" + "\\n".join(missing_share))

    workflow = (ROOT / ".github/workflows/build-horizon-078-svc-jade.yml").read_text(encoding="utf-8")
    trigger = workflow.split("permissions:", 1)[0]
    if "workflow_dispatch:" not in trigger or "pull_request:" in trigger:
        raise SystemExit("Android APK workflow must not launch duplicate PR builds.")
    allowed_branch_filters = (
        "branches: [fix/atlas-android-back-map]",
        "branches: [fix/atlas-android-back-map, optimization/android-2gb-60fps-journeymap]",
    )
    if "push:" in trigger and not any(branch_filter in trigger for branch_filter in allowed_branch_filters):
        raise SystemExit("Final Android APK build must trigger only from the JourneyMap implementation or its isolated optimization branch.")

    print("JourneyMap API-80 server/client sharing hooks and lifecycle: OK")
    if "push:" in trigger:
        print("Android APK workflow is configured for the single final branch-push build.")
    else:
        print("Android APK workflow remains manual-only while implementation is in progress.")


if __name__ == "__main__":
    main()

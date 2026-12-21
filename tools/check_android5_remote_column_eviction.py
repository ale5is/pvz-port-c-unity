#!/usr/bin/env python3
"""Check that remote chunk removals use the retryable backend eviction contract."""
from __future__ import annotations

import argparse
import re
from pathlib import Path


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit("Android remote column eviction check failed: " + message)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_root", type=Path)
    root = parser.parse_args().source_root.resolve()
    game_path = root / "crates/horizon-client/src/game.rs"
    remote_path = root / "crates/horizon-client/src/game/remote.rs"
    game = game_path.read_text(encoding="utf-8")
    remote = remote_path.read_text(encoding="utf-8")

    helper_start = game.find("fn flush_pending_column_evictions(&mut self) -> bool {")
    helper_end = game.find("\n    fn update_world(&mut self)", helper_start)
    require(helper_start >= 0 and helper_end > helper_start,
            "Game must own one shared retry helper before update_world")
    helper = game[helper_start:helper_end]
    for marker in (
        "if self.pending_column_evictions.is_empty() {\n            return true;",
        "self.pending_column_evictions.iter().copied().collect()",
        "Some(renderer) => GameRendererBackend::evict_columns(renderer, &pending_columns)",
        "None => return false",
        "if let Err(error) = result",
        "return false;",
        "self.pending_column_evictions.clear();\n        true",
    ):
        require(marker in helper, "retry helper must preserve pending removals on failure: " + marker)
    require(game.count("fn flush_pending_column_evictions(&mut self) -> bool {") == 1,
            "Game eviction helper must not be duplicated")
    transition_resets = re.findall(
        r"self\.pending_uploads\.clear\(\);\s*"
        r"if let Some\(r\) = self\.renderer\.as_mut\(\) \{\s*"
        r"r\.clear_sections\(self\.world\.layout\(\)\);\s*"
        r"self\.pending_column_evictions\.clear\(\);\s*\}",
        game,
    )
    require(len(transition_resets) == 3,
            "world-transition eviction queues must clear only after a present renderer successfully clears sections")
    failed_eviction = helper.find("if let Err(error) = result")
    failed_return = helper.find("return false;", failed_eviction)
    successful_clear = helper.find("self.pending_column_evictions.clear();")
    require(failed_eviction >= 0 and failed_return > failed_eviction and successful_clear > failed_return,
            "a failed native eviction must return before clearing the pending column set")

    update_world_start = game.find("fn update_world(&mut self)")
    update_world_end = game.find("\n    fn ", update_world_start + 8)
    update_world = game[update_world_start:update_world_end if update_world_end >= 0 else len(game)]
    flush = update_world.find("if !self.flush_pending_column_evictions()")
    upload = update_world.find("renderer.upload_section(")
    require(flush >= 0 and upload > flush,
            "queued remote removals must be retried before new terrain uploads")

    drop_start = remote.find("fn drop_remote_chunks_out_of_range(&mut self)")
    drop_end = remote.find("\n    }", drop_start)
    require(drop_start >= 0 and drop_end > drop_start,
            "remote range eviction handler is missing")
    drop_handler = remote[drop_start:drop_end]
    require("self.pending_column_evictions.extend(gone.iter().copied());" in drop_handler
            and "self.flush_pending_column_evictions();" in drop_handler,
            "view-distance/center eviction must enqueue and attempt the shared retry helper")

    forget_start = remote.find("C::ForgetLevelChunk(p) => {")
    forget_end = remote.find("\n            }", forget_start)
    require(forget_start >= 0 and forget_end > forget_start,
            "ForgetLevelChunk handler is missing")
    forget_handler = remote[forget_start:forget_end]
    require("self.pending_column_evictions.insert((x, z));" in forget_handler
            and "self.flush_pending_column_evictions();" in forget_handler,
            "ForgetLevelChunk must enqueue and attempt the shared retry helper")
    require("renderer.remove_columns(" not in remote,
            "remote handlers must not call the concrete WGPU Renderer API")

    print("PASS: remote range and ForgetLevelChunk evictions use a retry-preserving backend contract.")


if __name__ == "__main__":
    main()

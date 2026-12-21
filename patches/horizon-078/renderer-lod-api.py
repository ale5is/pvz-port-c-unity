#!/usr/bin/env python3
import argparse
from pathlib import Path
parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
types, api, gfx, game = [root / p for p in (
    "crates/horizon-render-types/src/lib.rs",
    "crates/horizon-render-api/src/lib.rs",
    "crates/horizon-client-render/src/gfx.rs",
    "crates/horizon-client/src/game.rs",
)]
for path in (types, api, gfx, game):
    if not path.is_file():
        raise SystemExit("Missing LOD backend migration source: " + str(path))
t, a, g, m = [p.read_text(encoding="utf-8") for p in (types, api, gfx, game)]

# Retain rejected native LOD work and retry it before asking Lod for another batch.
field_anchor = "    lod_covered_at: Option<(u64, (i32, i32), i32)>,\n"
field_block = "    /// Native LOD operations awaiting queue capacity or backend recovery.\n    pending_lod_queue: Option<GameLodQueueFailure>,\n    /// Retry a failed far-terrain clear before accepting new tiles.\n    pending_lod_clear: bool,\n    /// Column removals deferred until the GLES2 surface is available.\n    pending_column_evictions: horizon_client::fast_hash::FxHashSet<(i32, i32)>,\n"
game_struct_start = m.find("struct Game<'a> {")
game_struct_end = m.find("\n}", game_struct_start)
if game_struct_start < 0 or game_struct_end < 0:
    raise SystemExit("Could not isolate Game state for native LOD fields")
game_struct = m[game_struct_start:game_struct_end]
field_count = game_struct.count(field_block)
if field_count == 0:
    if game_struct.count(field_anchor) != 1:
        raise SystemExit("Could not uniquely locate Game LOD state insertion point")
    game_struct = game_struct.replace(field_anchor, field_anchor + field_block, 1)
elif field_count > 1:
    first = game_struct.find(field_block)
    tail = game_struct[first + len(field_block):].replace(field_block, "")
    game_struct = game_struct[:first + len(field_block)] + tail
if game_struct.count(field_block) != 1:
    raise SystemExit("Game native LOD fields are partial or could not be normalized to one block")
m = m[:game_struct_start] + game_struct + m[game_struct_end:]

init_anchor = "            lod_covered_at: None,\n"
init_block = "            pending_lod_queue: None,\n            pending_lod_clear: false,\n            pending_column_evictions: Default::default(),\n"
init_count = m.count(init_block)
if init_count == 0:
    if m.count(init_anchor) != 1:
        raise SystemExit("Could not uniquely locate Game native LOD initializer")
    m = m.replace(init_anchor, init_anchor + init_block, 1)
elif init_count > 1:
    first = m.find(init_block)
    tail = m[first + len(init_block):].replace(init_block, "")
    m = m[:first + len(init_block)] + tail
if m.count(init_block) != 1:
    raise SystemExit("Game native LOD initializer is partial or could not be normalized to one block")

key_type = """/// Stable identity for a far-terrain tile, independent of the renderer.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct LodTileKey {
    pub x: i32,
    pub z: i32,
    pub level: u8,
}

"""
if "pub struct LodTileKey" not in t:
    anchor = "#[cfg(test)]\nmod tests {"
    if t.count(anchor) != 1:
        raise SystemExit("Could not locate neutral render-types tests")
    t = t.replace(anchor, key_type + anchor, 1)
elif "pub level: u8" not in t:
    raise SystemExit("Existing LodTileKey has an unexpected shape")
trait = """/// Far-terrain residency and incremental upload operations.
pub trait LodStreamBackend<Mesh> {
    fn clear_lods(&mut self);
    fn queue_lods(
        &mut self,
        meshes: Vec<(horizon_render_types::LodTileKey, Mesh)>,
        removed: Vec<horizon_render_types::LodTileKey>,
        cutout: Option<Vec<(i32, i32)>>,
    );
    fn upload_lods(&mut self, budget: std::time::Duration);
    fn lod_detail_columns(&self) -> Vec<(i32, i32)>;
}

"""
if "pub trait LodStreamBackend<Mesh>" not in a:
    anchor = "#[cfg(test)]\nmod tests {"
    if a.count(anchor) != 1:
        raise SystemExit("Could not locate neutral backend API tests")
    a = a.replace(anchor, trait + anchor, 1)
api_key_export = "pub use horizon_render_types::LodTileKey;\n"
if api_key_export not in a:
    api_anchor = "pub trait LodStreamBackend<Mesh> {\n"
    if a.count(api_anchor) != 1:
        raise SystemExit("Could not uniquely export the neutral LOD key from horizon-render-api")
    a = a.replace(api_anchor, api_key_export + "\n" + api_anchor, 1)
impl_marker = "impl horizon_render_api::LodStreamBackend<SectionMesh> for Renderer {"
if impl_marker not in g:
    implementation = """
impl horizon_render_api::LodStreamBackend<SectionMesh> for Renderer {
    fn clear_lods(&mut self) { Renderer::clear_lods(self); }
    fn queue_lods(
        &mut self,
        meshes: Vec<(horizon_render_types::LodTileKey, SectionMesh)>,
        removed: Vec<horizon_render_types::LodTileKey>,
        cutout: Option<Vec<(i32, i32)>>,
    ) {
        let meshes = meshes.into_iter().map(|(key, mesh)| (
            crate::lod::TileKey { x: key.x, z: key.z, level: key.level }, mesh,
        )).collect();
        let removed = removed.into_iter().map(|key|
            crate::lod::TileKey { x: key.x, z: key.z, level: key.level }
        ).collect();
        Renderer::queue_lods(self, meshes, removed, cutout.map(|columns| columns.into_iter().collect()));
    }
    fn upload_lods(&mut self, budget: std::time::Duration) {
        Renderer::upload_lods(self, budget);
    }
    fn lod_detail_columns(&self) -> Vec<(i32, i32)> {
        Renderer::lod_detail_columns(self).collect()
    }
}
"""
    g = g.rstrip() + "\n\n" + implementation
lod_block_old = """                let at = (
                    renderer.section_lod_revision(),
                    self.streaming.center,
                    self.streaming.radius,
                );
                let covered = (self.lod_covered_at != Some(at)).then(|| {
                    self.lod_covered_at = Some(at);
                    horizon_client::spans::time("lod_covered_set", || {
                        renderer
                            .lod_detail_columns()
                            .filter(|&(x, z)| {
                                horizon_client::streaming::in_view_distance(at.1, at.2, x, z)
                            })
                            .collect()
                    })
                });
                let meshes = horizon_client::spans::time("lod_update", || {
                    lod.update(
                        [player.position.x, player.position.y, player.position.z],
                        self.streaming.radius,
                        lod_distance,
                        covered,
                    )
                });
                renderer.queue_lods(meshes, lod.removed(), lod.take_cutout());"""
lod_block_new = """                if self.pending_lod_clear {
                    if let Err(error) = GameRendererBackend::clear_lods(renderer) {
                        log::debug!("Horizon: retrying deferred LOD clear after backend error: {error}");
                    } else {
                        self.pending_lod_clear = false;
                    }
                }
                if self.pending_lod_clear {
                    // Do not enqueue new far tiles while old GPU tiles may remain.
                } else if let Some(pending) = self.pending_lod_queue.take() {
                    // Retry the exact rejected batch before collecting another.
                    // This bounds retained CPU meshes without lowering LOD distance.
                    if let Err(failure) = GameRendererBackend::queue_lods(
                        renderer, pending.meshes, pending.removed, pending.cutout,
                    ) {
                        log::debug!("Horizon: retrying deferred LOD queue after backend error: {failure}");
                        self.pending_lod_queue = Some(failure);
                    }
                } else {
                    let at = (
                        renderer.section_lod_revision(),
                        self.streaming.center,
                        self.streaming.radius,
                    );
                    let covered = (self.lod_covered_at != Some(at)).then(|| {
                        self.lod_covered_at = Some(at);
                        horizon_client::spans::time("lod_covered_set", || {
                            GameRendererBackend::lod_detail_columns(renderer)
                                .into_iter()
                                .filter(|&(x, z)| {
                                    horizon_client::streaming::in_view_distance(at.1, at.2, x, z)
                                })
                                .collect()
                        })
                    });
                    let meshes = horizon_client::spans::time("lod_update", || {
                        lod.update(
                            [player.position.x, player.position.y, player.position.z],
                            self.streaming.radius,
                            lod_distance,
                            covered,
                        )
                    });
                    let meshes = meshes
                        .into_iter()
                        .map(|(key, mesh)| (
                            horizon_render_api::LodTileKey { x: key.x, z: key.z, level: key.level },
                            mesh,
                        ))
                        .collect();
                    let removed = lod.removed()
                        .into_iter()
                        .map(|key| horizon_render_api::LodTileKey { x: key.x, z: key.z, level: key.level })
                        .collect();
                    let cutout = lod.take_cutout().map(|columns| columns.into_iter().collect());
                    if let Err(failure) = GameRendererBackend::queue_lods(renderer, meshes, removed, cutout) {
                        log::warn!("Horizon: LOD queue update deferred after backend error: {failure}");
                        self.pending_lod_queue = Some(failure);
                    }
                }"""
if lod_block_old in m:
    m = m.replace(lod_block_old, lod_block_new, 1)
elif "if let Some(pending) = self.pending_lod_queue.take()" not in m:
    raise SystemExit("Could not locate complete Game LOD update block")
clear_old = """        if let Some(renderer) = &mut self.renderer {
            renderer.clear_lods();
        }"""
clear_new = """        self.pending_lod_queue = None;
        self.pending_lod_clear = true;
        if let Some(renderer) = &mut self.renderer {
            if let Err(error) = GameRendererBackend::clear_lods(renderer) {
                log::warn!("Horizon: LOD clear deferred: {error}");
            } else {
                self.pending_lod_clear = false;
            }
        }"""
if clear_old in m:
    m = m.replace(clear_old, clear_new, 1)
elif not any(marker in m for marker in (
    "self.pending_lod_queue = None;\n        if let Some(renderer) = &mut self.renderer",
    "self.pending_lod_queue = None;\n        self.pending_lod_clear = true;\n        if let Some(renderer) = &mut self.renderer",
)):
    raise SystemExit("Could not move pending LOD reset outside renderer-present guard")
lod_upload_old = """horizon_client::spans::time("lod_upload", || {\n                    renderer.upload_lods(std::time::Duration::from_millis(2))\n                });"""
lod_upload_new = """if !self.pending_lod_clear {
                    let lod_upload = horizon_client::spans::time("lod_upload", || {
                        GameRendererBackend::upload_lods(renderer, std::time::Duration::from_millis(2))
                    });
                    if let Err(error) = lod_upload {
                        log::warn!("Horizon: LOD upload deferred after backend error: {error}");
                    }
                }"""
if lod_upload_old in m:
    m = m.replace(lod_upload_old, lod_upload_new, 1)
elif lod_upload_new not in m:
    raise SystemExit("Could not adapt Game LOD upload error propagation")
old_columns = "renderer\n                            .lod_detail_columns()"
new_columns = "GameRendererBackend::lod_detail_columns(renderer)"
if old_columns in m:
    m = m.replace(old_columns, new_columns + "\n                            .into_iter()", 1)
elif new_columns not in m:
    raise SystemExit("Could not adapt LOD detail-column collection")
if g.count(impl_marker) != 1:
    raise SystemExit("Expected exactly one wgpu LodStreamBackend adapter")
for stale in ("renderer.queue_lods(meshes, lod.removed(), lod.take_cutout());", "horizon_render_api::LodStreamBackend::<horizon_client::mesher::SectionMesh>::lod_detail_columns(renderer)"):
    if stale in m:
        raise SystemExit("Concrete LOD API call remains: " + stale)
for p, content in ((types,t),(api,a),(gfx,g),(game,m)):
    p.write_text(content, encoding="utf-8")
print("Installed neutral LOD identity, queue/upload contract and wgpu adapter.")
print("Game dispatches clear, queue, upload and detail-column queries through explicit trait calls.")

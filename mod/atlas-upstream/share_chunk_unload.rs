// A server chunk unloads: discard its pending rescan ticket so a reload is fresh.
fn atlas_share_chunk_unload(dimension: &str, chunk: [i32; 2]) {
    crate::game::atlas_bridge::share_chunk_unloaded(dimension, chunk);
}

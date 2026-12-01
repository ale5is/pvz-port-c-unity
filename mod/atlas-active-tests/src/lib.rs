// Compile the exact standalone core that PavoHorizon injects at mod/atlas.rs.
// Its #[cfg(test)] module is therefore exercised by this Cargo target.
#[path = "../../atlas.rs"]
mod active_journeymap;

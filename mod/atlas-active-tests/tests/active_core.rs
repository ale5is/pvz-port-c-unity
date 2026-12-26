// Compile the exact core source injected into Horizon. This integration-test
// crate enables cfg(test), exercising the source's own unit-test modules while
// leaving its Horizon-only API bridge out of the standalone test context.
#[path = "../../atlas.rs"]
mod active_journeymap;

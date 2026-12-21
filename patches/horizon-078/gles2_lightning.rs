//! CPU-only vanilla lightning geometry shared by GLES2 preparation and host tests.
//! The seed sequence and quad order follow the pinned gfx/lightning.rs renderer.

use crate::gles2_frame_v1::LightningBoltV1;
use horizon_core::random::{LegacyRandom, RandomSource};

pub const MAX_LIGHTNING_BOLTS: usize = 32;
pub const QUADS_PER_BOLT: usize = 4 * 14 * 4;
pub const TRIANGLE_VERTICES_PER_BOLT: usize = QUADS_PER_BOLT * 6;

/// Return camera-relative triangle positions for every active bolt.
/// World positions stay f64 until the camera origin has been subtracted.
pub fn build_triangle_positions(
    bolts: &[LightningBoltV1],
    camera: [f64; 3],
) -> Result<Vec<[f32; 3]>, String> {
    if bolts.len() > MAX_LIGHTNING_BOLTS {
        return Err(format!(
            "Frame v1 lightning has more than {MAX_LIGHTNING_BOLTS} active bolts"
        ));
    }
    if camera.iter().any(|value| !value.is_finite()) {
        return Err("Frame v1 lightning camera contains a non-finite value".to_owned());
    }
    let vertex_count = bolts
        .len()
        .checked_mul(TRIANGLE_VERTICES_PER_BOLT)
        .ok_or_else(|| "Frame v1 lightning triangle count overflow".to_owned())?;
    let mut output = Vec::new();
    output
        .try_reserve_exact(vertex_count)
        .map_err(|_| "Not enough memory for the Frame v1 lightning triangle stream".to_owned())?;

    for bolt in bolts {
        if bolt.at.iter().any(|value| !value.is_finite()) {
            return Err("Frame v1 lightning bolt position is non-finite".to_owned());
        }
        let offset = (glam::DVec3::from_array(bolt.at) - glam::DVec3::from_array(camera))
            .as_vec3()
            .to_array();
        if offset.iter().any(|value| !value.is_finite()) {
            return Err(
                "Frame v1 lightning camera-relative offset exceeds GLES2 float range".to_owned(),
            );
        }

        let (mut xs, mut zs) = ([0.0f32; 8], [0.0f32; 8]);
        let (mut x_off, mut z_off) = (0.0f32, 0.0f32);
        let mut random = LegacyRandom::new(bolt.seed);
        for index in (0..8).rev() {
            xs[index] = x_off;
            zs[index] = z_off;
            x_off += (random.next_int_bound(11).unwrap_or(5) - 5) as f32;
            z_off += (random.next_int_bound(11).unwrap_or(5) - 5) as f32;
        }

        for layer in 0..4 {
            let mut random = LegacyRandom::new(bolt.seed);
            for branch in 0..3 {
                let trunk = branch == 0;
                let start = 7 - branch;
                let end = if trunk { 0 } else { start - 3 + 1 };
                let mut sx = xs[start] - x_off;
                let mut sz = zs[start] - z_off;
                for segment in (end..=start).rev() {
                    let (ex, ez) = (sx, sz);
                    let spread = if trunk { 11 } else { 31 };
                    sx += (random.next_int_bound(spread).unwrap_or(0) - spread / 2) as f32;
                    sz += (random.next_int_bound(spread).unwrap_or(0) - spread / 2) as f32;
                    let mut top = 0.1 + layer as f32 * 0.2;
                    let mut bottom = top;
                    if trunk {
                        top *= segment as f32 * 0.1 + 1.0;
                        bottom *= (segment as f32 - 1.0) * 0.1 + 1.0;
                    }
                    for (rx, rz, lx, lz) in [
                        (false, false, true, false),
                        (true, false, true, true),
                        (true, true, false, true),
                        (false, true, false, false),
                    ] {
                        let side = |positive: bool, radius: f32| {
                            if positive { radius } else { -radius }
                        };
                        let y0 = segment as f32 * 16.0;
                        let corners = [
                            [sx + side(rx, bottom), y0, sz + side(rz, bottom)],
                            [ex + side(rx, top), y0 + 16.0, ez + side(rz, top)],
                            [ex + side(lx, top), y0 + 16.0, ez + side(lz, top)],
                            [sx + side(lx, bottom), y0, sz + side(lz, bottom)],
                        ];
                        for index in [0usize, 1, 2, 2, 3, 0] {
                            let local = corners[index];
                            let position = [
                                offset[0] + local[0],
                                offset[1] + local[1],
                                offset[2] + local[2],
                            ];
                            if position.iter().any(|value| !value.is_finite()) {
                                return Err(
                                    "Frame v1 lightning geometry exceeds GLES2 float range"
                                        .to_owned(),
                                );
                            }
                            output.push(position);
                        }
                    }
                }
            }
        }
    }

    if output.len() != vertex_count {
        return Err(
            "Frame v1 lightning geometry did not produce a complete triangle stream".to_owned(),
        );
    }
    Ok(output)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bolt(seed: i64, at: [f64; 3]) -> LightningBoltV1 {
        LightningBoltV1 { at, seed }
    }

    #[test]
    fn seeded_bolt_expands_four_layers_to_224_complete_quads() {
        let bolts = [bolt(
            123456789,
            [1_600_000_000.125, 72.5, -1_600_000_000.875],
        )];
        let positions = build_triangle_positions(&bolts, bolts[0].at).unwrap();
        assert_eq!(positions.len(), TRIANGLE_VERTICES_PER_BOLT);
        assert!(positions.iter().flatten().all(|value| value.is_finite()));
        // Golden first quad for seed 123456789 from the pinned LegacyRandom
        // reference: checks both the random stream and [0,1,2,2,3,0] winding.
        assert_eq!(
            &positions[..6],
            &[
                [-4.16, 112.0, -7.16],
                [-4.17, 128.0, -8.17],
                [-3.83, 128.0, -8.17],
                [-3.83, 128.0, -8.17],
                [-3.84, 112.0, -7.16],
                [-4.16, 112.0, -7.16],
            ]
        );
        assert!(positions.iter().any(|position| position[1] > 100.0));
    }

    #[test]
    fn camera_origin_is_subtracted_in_f64_and_seeded_output_is_deterministic() {
        let original = [bolt(77, [1_600_000_000.25, 80.0, -1_600_000_000.5])];
        let translated = [bolt(77, [1_600_000_010.25, 100.0, -1_600_000_030.5])];
        let first = build_triangle_positions(
            &original,
            [1_600_000_000.0, 64.0, -1_600_000_000.0],
        )
        .unwrap();
        let second = build_triangle_positions(
            &translated,
            [1_600_000_010.0, 84.0, -1_600_000_030.0],
        )
        .unwrap();
        assert_eq!(first, second);
        assert_eq!(
            first,
            build_triangle_positions(
                &original,
                [1_600_000_000.0, 64.0, -1_600_000_000.0],
            )
            .unwrap()
        );
    }

    #[test]
    fn empty_and_oversized_frames_are_bounded() {
        assert!(build_triangle_positions(&[], [0.0; 3]).unwrap().is_empty());
        let too_many = (0..=MAX_LIGHTNING_BOLTS)
            .map(|seed| bolt(seed as i64, [0.0; 3]))
            .collect::<Vec<_>>();
        assert!(build_triangle_positions(&too_many, [0.0; 3]).is_err());
        assert!(build_triangle_positions(&[bolt(1, [f64::MAX, 0.0, 0.0])], [-f64::MAX, 0.0, 0.0]).is_err());
    }
}

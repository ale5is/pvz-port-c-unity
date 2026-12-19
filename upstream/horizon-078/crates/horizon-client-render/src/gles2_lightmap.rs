//! CPU lightmap generation shared by the Android GLES2 renderer.
//! Equations and pixel order mirror gfx::Renderer::update_lightmap.
use crate::environment::Sky;

/// Build the 16×16 RGBA lightmap. Rows are sky light; columns are block light.
pub fn build(
    sky: &Sky, darkness: f32, gamma: f32, night_vision: f32,
    flicker: f32, boss_darken: f32, fullbright: bool,
) -> [u8; 16 * 16 * 4] {
    // Android GLES drivers are less forgiving of invalid uniforms than the
    // desktop WGPU path. Sanitize frame-derived scalars before any arithmetic
    // so NaN/Inf cannot poison the entire 16x16 upload.
    let finite_or = |value: f32, fallback: f32| {
        if value.is_finite() { value } else { fallback }
    };
    let unit = |value: f32, fallback: f32| finite_or(value, fallback).clamp(0.0, 1.0);
    let darkness = unit(darkness, 0.0);
    let gamma = unit(gamma, 0.0);
    let night_vision = unit(night_vision, 0.0);
    let flicker = finite_or(flicker, 0.0).clamp(-1.0, 1.0);
    let boss_darken = unit(boss_darken, 0.0);
    let brightness = |level: f32| level / (4.0 - 3.0 * level);
    let mut pixels = [0u8; 16 * 16 * 4];
    for s in 0..16 {
        for b in 0..16 {
            let block_level = b as f32 / 15.0;
            let sky_level = s as f32 / 15.0;
            let block_brightness = brightness(block_level) * (1.4 + flicker);
            let sky_brightness = brightness(sky_level) * sky.sky_light_factor;
            let mut color = [
                sky.ambient_light_color[0].max(0.6 * night_vision),
                sky.ambient_light_color[1].max(0.6 * night_vision),
                sky.ambient_light_color[2].max(0.6 * night_vision),
            ];
            for c in 0..3 {
                color[c] += sky.sky_light_color[c] * sky_brightness;
            }
            let parabolic = (2.0 * block_level - 1.0).powi(2);
            for c in 0..3 {
                let block_color = sky.block_light_tint[c]
                    + (1.0 - sky.block_light_tint[c]) * (0.9 * parabolic);
                color[c] += block_color * block_brightness;
                let darkened = color[c] * [0.7, 0.6, 0.6][c];
                color[c] += (darkened - color[c]) * boss_darken;
                color[c] = (color[c] - darkness).clamp(0.0, 1.0);
            }
            let max = color[0].max(color[1]).max(color[2]).max(1e-6);
            let inverted = 1.0 - max;
            let scaled = 1.0 - inverted.powi(4);
            let factor = scaled / max;
            for channel in &mut color {
                let not_gamma = *channel * factor;
                *channel += (not_gamma - *channel) * gamma;
            }
            let i = (s * 16 + b) * 4;
            pixels[i] = (color[0] * 255.0) as u8;
            pixels[i + 1] = (color[1] * 255.0) as u8;
            pixels[i + 2] = (color[2] * 255.0) as u8;
            pixels[i + 3] = 255;
        }
    }
    if fullbright { pixels.fill(255); }
    pixels
}

#[cfg(test)]
mod tests {
    use super::build;
    use crate::environment::Sky;

    #[test]
    fn fullbright_is_opaque_white() {
        let pixels = build(&Sky::default(), 0.0, 0.0, 0.0, 0.0, 0.0, true);
        assert!(pixels.chunks_exact(4).all(|p| p == [255, 255, 255, 255]));
    }

    #[test]
    fn normal_lightmap_has_rgba_alpha() {
        let pixels = build(&Sky::default(), 0.0, 0.0, 0.0, 0.0, 0.0, false);
        assert_eq!(pixels.len(), 16 * 16 * 4);
        assert!(pixels.chunks_exact(4).all(|p| p[3] == 255));
    }

    #[test]
    fn known_sky_and_light_inputs_match_the_wgpu_lightmap_equations() {
        let sky = Sky {
            sky_light_factor: 0.8,
            sky_light_color: [0.2, 0.3, 0.4],
            block_light_tint: [0.4, 0.5, 0.6],
            ambient_light_color: [0.1, 0.2, 0.3],
            ..Sky::default()
        };
        let pixels = build(&sky, 0.1, 0.35, 0.25, 0.05, 0.2, false);
        let sample = (8 * 16 + 7) * 4;
        assert_eq!(&pixels[sample..sample + 4], &[62, 92, 140, 255]);
    }

    #[test]
    fn non_finite_frame_scalars_never_poison_lightmap_bytes() {
        let pixels = build(
            &Sky::default(),
            f32::NAN,
            f32::INFINITY,
            f32::NEG_INFINITY,
            f32::NAN,
            f32::INFINITY,
            false,
        );
        let baseline = build(&Sky::default(), 0.0, 0.0, 0.0, 0.0, 0.0, false);
        assert_eq!(pixels.len(), 16 * 16 * 4);
        assert_eq!(pixels, baseline, "non-finite scalars must use documented safe defaults");
    }
}

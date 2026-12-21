//! Cloud visibility and flat/fancy cell geometry (`CloudRenderer`).
/// `LevelRenderer`: skip OFF clouds and colors with no packed alpha.
pub fn visible(mode: &str, alpha: f32) -> bool {
    mode != "false" && (alpha.clamp(0.0, 1.0) * 255.0) as u8 > 0
}

/// `buildFlatCell`: bottom plane, in both windings for the culled cloud pipeline.
pub fn flat_cell(x: f32, z: f32, bottom: f32) -> [[[f32; 3]; 4]; 2] {
    let p = [
        [x + 12.0, bottom, z],
        [x + 12.0, bottom, z + 12.0],
        [x, bottom, z + 12.0],
        [x, bottom, z],
    ];
    [p, [p[3], p[2], p[1], p[0]]]
}

/// Direction order is DOWN, UP, NORTH, SOUTH, WEST, EAST; inward faces use bits 6..12.
pub fn face_mask(x: i32, z: i32, bottom: f32, empty: [bool; 4]) -> u16 {
    let mut mask = 0;
    if bottom <= 0.0 {
        mask |= 1 << 1;
    }
    if bottom + 4.0 >= 0.0 {
        mask |= 1;
    }
    for (i, visible) in [z > 0, z < 0, x > 0, x < 0].into_iter().enumerate() {
        if empty[i] && visible {
            mask |= 1 << (i + 2);
        }
    }
    if x.abs() <= 1 && z.abs() <= 1 {
        mask |= 63 << 6;
    }
    mask
}

/// Exterior faces first, then reversed interior faces, in vanilla emission order.
pub fn faces(mask: u16) -> impl Iterator<Item = (u8, bool)> {
    [1, 0, 2, 3, 4, 5]
        .into_iter()
        .filter(move |d| mask & (1 << d) != 0)
        .map(|d| (d, false))
        .chain(
            (0..6)
                .filter(move |d| mask & (1 << (d + 6)) != 0)
                .map(|d| (d, true)),
        )
}

/// `CloudRenderer.prepare`: the cell radius for the Cloud Distance option
/// (in chunks), independent of the render distance.
pub fn radius_cells(cloud_range_chunks: i32) -> i32 {
    ((cloud_range_chunks * 16) as f32 / 12.0).ceil() as i32
}

/// CloudRenderer builds cells in expanding Manhattan rings, nearest first.
pub fn cells(radius: i32) -> impl Iterator<Item = (i32, i32)> {
    (0..=2 * radius).flat_map(move |ring| {
        (-ring..=ring).flat_map(move |x| {
            let z = ring - x.abs();
            let visible = z <= radius && x * x + z * z <= radius * radius;
            (visible && z != 0)
                .then_some((x, -z))
                .into_iter()
                .chain(visible.then_some((x, z)))
        })
    })
}

/// Per-frame cloud inputs. Resources are immutable for the renderer's lifetime:
/// resource-pack reloads replace the renderer and its cache together.
pub struct Input<'a> {
    pub texture: &'a (u32, u32, Vec<bool>),
    pub uv: [f32; 2],
    pub camera: glam::DVec3,
    pub time: i64,
    pub partial_tick: f64,
    pub range: i32,
    pub fast: bool,
    pub color: [f32; 4],
}

#[derive(Debug, PartialEq, Eq)]
struct MeshKey {
    cell_x: i64,
    cell_z: i64,
    radius: i32,
    fast: bool,
    // The two vertical face tests include both surfaces at the boundaries.
    top: bool,
    bottom: bool,
}

#[repr(C)]
#[derive(Clone, Copy, bytemuck::Pod, bytemuck::Zeroable)]
pub struct Uniform {
    pub offset: [f32; 4],
    pub colors: [[f32; 4]; 4],
}

impl Input<'_> {
    fn state(&self) -> (MeshKey, Uniform) {
        let (w, h, _) = self.texture;
        let offset = self.time.rem_euclid(i64::from(*w) * 400) as f64 + self.partial_tick;
        let mut x = self.camera.x + offset * 0.030_000_001;
        let mut z = self.camera.z + 3.96;
        let (tw, th) = (f64::from(*w) * 12.0, f64::from(*h) * 12.0);
        x -= (x / tw).floor() * tw;
        z -= (z / th).floor() * th;
        let cell_x = (x / 12.0).floor() as i64;
        let cell_z = (z / 12.0).floor() as i64;
        let bottom = (192.33 - self.camera.y) as f32;
        let key = MeshKey {
            cell_x,
            cell_z,
            radius: radius_cells(self.range),
            fast: self.fast,
            top: bottom <= 0.0,
            bottom: bottom + 4.0 >= 0.0,
        };
        let colors = [1.0, 0.7, 0.8, 0.9].map(|shade| {
            let [r, g, b, a] = self.color;
            [r * shade, g * shade, b * shade, a]
                .map(|v| (v.clamp(0.0, 1.0) * 255.0) as u8 as f32 / 255.0)
        });
        (
            key,
            Uniform {
                offset: [
                    -(x - cell_x as f64 * 12.0) as f32,
                    bottom,
                    -(z - cell_z as f64 * 12.0) as f32,
                    0.0,
                ],
                colors,
            },
        )
    }
}

#[derive(Default)]
pub struct Mesh {
    key: Option<MeshKey>,
    pub vertices: Vec<crate::mesher::Vertex>,
}

impl Mesh {
    /// Returns true only when vertices must be uploaded. Sub-cell motion and
    /// color changes update only the uniform, as in CloudRenderer.prepare.
    pub fn prepare(&mut self, input: &Input<'_>) -> (bool, Uniform) {
        let (key, uniform) = input.state();
        if self.key.as_ref() == Some(&key) {
            return (false, uniform);
        }
        self.vertices.clear();
        let (w, h, cells) = input.texture;
        let (w, h) = (i64::from(*w), i64::from(*h));
        let (cell_x, cell_z, radius) = (key.cell_x, key.cell_z, key.radius);
        let bottom = uniform.offset[1];
        let uv = input.uv;
        let filled = |cx: i64, cz: i64| cells[(cz.rem_euclid(h) * w + cx.rem_euclid(w)) as usize];
        for (dx, dz) in self::cells(radius) {
            let (dx, dz) = (i64::from(dx), i64::from(dz));
            let (cx, cz) = (cell_x + dx, cell_z + dz);
            if !filled(cx, cz) {
                continue;
            }
            let x0 = dx as f32 * 12.0;
            let z0 = dz as f32 * 12.0;
            let (x1, z1, y0, y1) = (x0 + 12.0, z0 + 12.0, 0.0, 4.0);
            // The face's normal is for shader packs (`gl_Normal`); the game's clouds shade by
            // `shade`.
            let mut quad = |p: [[f32; 3]; 4], shade: u32, normal: [i8; 4]| {
                for v in p {
                    // Overlay 4: clouds (unlit, faded by the cloud fog end).
                    self.vertices.push(crate::mesher::Vertex {
                        normal,
                        pos: v,
                        uv,
                        layer: 4,
                        color: u32::MAX,
                        light: shade,

                        glint_uv: [0.0, 0.0],
                    });
                }
            };
            if input.fast {
                for p in flat_cell(x0, z0, 0.0) {
                    quad(p, 0, [0; 4]);
                }
                continue;
            }
            let quads = [
                (
                    [[x1, y0, z0], [x1, y0, z1], [x0, y0, z1], [x0, y0, z0]],
                    1,
                    [0, -127, 0, 0],
                ),
                (
                    [[x0, y1, z0], [x0, y1, z1], [x1, y1, z1], [x1, y1, z0]],
                    0,
                    [0, 127, 0, 0],
                ),
                (
                    [[x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [x1, y0, z0]],
                    2,
                    [0, 0, -127, 0],
                ),
                (
                    [[x1, y0, z1], [x1, y1, z1], [x0, y1, z1], [x0, y0, z1]],
                    2,
                    [0, 0, 127, 0],
                ),
                (
                    [[x0, y0, z1], [x0, y1, z1], [x0, y1, z0], [x0, y0, z0]],
                    3,
                    [-127, 0, 0, 0],
                ),
                (
                    [[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]],
                    3,
                    [127, 0, 0, 0],
                ),
            ];
            let mask = face_mask(
                dx as i32,
                dz as i32,
                bottom,
                [
                    !filled(cx, cz - 1),
                    !filled(cx, cz + 1),
                    !filled(cx - 1, cz),
                    !filled(cx + 1, cz),
                ],
            );
            for (direction, inside) in faces(mask) {
                let (p, shade, n) = quads[usize::from(direction)];
                if inside {
                    quad([p[3], p[2], p[1], p[0]], shade, n.map(|c| -c));
                } else {
                    quad(p, shade, n);
                }
            }
        }
        self.key = Some(key);
        (true, uniform)
    }
}

/// Compact cloud geometry for GLES2. It keeps only position and face shade,
/// avoiding the much larger generic entity Vertex while retaining Mesh::prepare order.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Gles2Vertex {
    pub position: [f32; 3],
    pub face_index: f32,
}

/// Low-memory GLES2 profile for devices such as the 1 GiB Mali-450 target.
/// Keep the wire/settings range at 0..=128, but generate no more than 64 chunks.
pub const MAX_NATIVE_CLOUD_RANGE_CHUNKS: i32 = 64;
pub const MAX_NATIVE_CLOUD_CELLS: usize = 30_000;
/// Six exterior quads per cell plus the six inward camera-interior quads.
pub const MAX_NATIVE_CLOUD_VERTICES: usize = MAX_NATIVE_CLOUD_CELLS * 6 * 4 + 54 * 4;

#[derive(Default)]
pub struct Gles2Mesh {
    key: Option<MeshKey>,
    pub vertices: Vec<Gles2Vertex>,
}

impl Gles2Mesh {
    pub fn prepare(&mut self, input: &Input<'_>) -> Result<(bool, Uniform), String> {
        if !(0..=128).contains(&input.range) {
            return Err("GLES2 cloud distance is outside Horizon's supported 0..=128 range".to_owned());
        }
        let effective_range = input.range.min(MAX_NATIVE_CLOUD_RANGE_CHUNKS);
        let (mut key, uniform) = input.state();
        key.radius = (effective_range * 16 + 11) / 12;
        // This key tracks CPU geometry only. Runtime separately tracks the
        // EGL generation owning the native VBO and may upload these same bytes again.
        if self.key.as_ref() == Some(&key) {
            return Ok((false, uniform));
        }
        let (texture_width, texture_height, bitmap) = input.texture;
        let (w, h) = (i64::from(*texture_width), i64::from(*texture_height));
        if w <= 0 || h <= 0 || (w as usize).checked_mul(h as usize) != Some(bitmap.len()) {
            return Err("GLES2 cloud texture dimensions do not match its bitmap".to_owned());
        }
        let cell_x = key.cell_x;
        let cell_z = key.cell_z;
        let bottom = uniform.offset[1];
        let cell_extent = i64::from(key.radius) + 1;
        if cell_x.checked_add(cell_extent).is_none()
            || cell_x.checked_sub(cell_extent).is_none()
            || cell_z.checked_add(cell_extent).is_none()
            || cell_z.checked_sub(cell_extent).is_none()
        {
            return Err("GLES2 cloud camera cell is outside the safe integer range".to_owned());
        }
        let filled = |cx: i64, cz: i64| bitmap[(cz.rem_euclid(h) * w + cx.rem_euclid(w)) as usize];
        // Count the exact emitted quads first so the compact vertex allocation
        // is fallible and bounded before any geometry is generated.
        let mut cell_count = 0usize;
        let mut quad_count = 0usize;
        for (dx, dz) in cells(key.radius) {
            cell_count += 1;
            if cell_count > MAX_NATIVE_CLOUD_CELLS {
                return Err(format!("GLES2 cloud mesh exceeds its {}-cell budget", MAX_NATIVE_CLOUD_CELLS));
            }
            let (dx, dz) = (i64::from(dx), i64::from(dz));
            let (cx, cz) = (cell_x + dx, cell_z + dz);
            if !filled(cx, cz) { continue; }
            let emitted = if key.fast {
                2
            } else {
                let mask = face_mask(
                    dx as i32, dz as i32, bottom,
                    [!filled(cx, cz - 1), !filled(cx, cz + 1),
                     !filled(cx - 1, cz), !filled(cx + 1, cz)],
                );
                faces(mask).count()
            };
            quad_count = quad_count.checked_add(emitted)
                .ok_or_else(|| "GLES2 cloud quad count overflow".to_owned())?;
        }
        let vertex_count = quad_count.checked_mul(4)
            .ok_or_else(|| "GLES2 cloud vertex count overflow".to_owned())?;
        if vertex_count > MAX_NATIVE_CLOUD_VERTICES {
            return Err(format!("GLES2 cloud mesh exceeds its {}-vertex budget", MAX_NATIVE_CLOUD_VERTICES));
        }
        self.key = None;
        self.vertices.clear();
        self.vertices.try_reserve_exact(vertex_count)
            .map_err(|_| "Not enough memory to reserve the compact GLES2 cloud mesh".to_owned())?;

        let mut quad = |positions: [[f32; 3]; 4], shade: u32| {
            self.vertices.extend(positions.into_iter().map(|position| Gles2Vertex {
                position,
                face_index: shade as f32,
            }));
        };
        for (dx, dz) in cells(key.radius) {
            let (dx, dz) = (i64::from(dx), i64::from(dz));
            let (cx, cz) = (cell_x + dx, cell_z + dz);
            if !filled(cx, cz) { continue; }
            let x0 = dx as f32 * 12.0;
            let z0 = dz as f32 * 12.0;
            let (x1, z1, y0, y1) = (x0 + 12.0, z0 + 12.0, 0.0, 4.0);
            if key.fast {
                for positions in flat_cell(x0, z0, 0.0) { quad(positions, 0); }
                continue;
            }
            let quads = [
                ([[x1, y0, z0], [x1, y0, z1], [x0, y0, z1], [x0, y0, z0]], 1),
                ([[x0, y1, z0], [x0, y1, z1], [x1, y1, z1], [x1, y1, z0]], 0),
                ([[x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [x1, y0, z0]], 2),
                ([[x1, y0, z1], [x1, y1, z1], [x0, y1, z1], [x0, y0, z1]], 2),
                ([[x0, y0, z1], [x0, y1, z1], [x0, y1, z0], [x0, y0, z0]], 3),
                ([[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]], 3),
            ];
            let mask = face_mask(
                dx as i32, dz as i32, bottom,
                [!filled(cx, cz - 1), !filled(cx, cz + 1),
                 !filled(cx - 1, cz), !filled(cx + 1, cz)],
            );
            for (direction, inside) in faces(mask) {
                let (positions, shade) = quads[usize::from(direction)];
                if inside {
                    quad([positions[3], positions[2], positions[1], positions[0]], shade);
                } else {
                    quad(positions, shade);
                }
            }
        }
        debug_assert_eq!(self.vertices.len(), vertex_count);
        self.key = Some(key);
        Ok((true, uniform))
    }
}

/// Tracks native cloud VBO ownership independently from the cached CPU mesh.
/// A same-key Gles2Mesh result can still require upload after EGL recreation.
#[derive(Default)]
pub struct CloudVboResidency {
    uploaded_generation: Option<u64>,
}

impl CloudVboResidency {
    pub fn needs_upload(&self, generation: u64) -> bool {
        self.uploaded_generation != Some(generation)
    }

    pub fn mark_uploaded(&mut self, generation: u64) {
        self.uploaded_generation = Some(generation);
    }

    pub fn abandon_context(&mut self) {
        self.uploaded_generation = None;
    }

    pub fn is_ready(&self, generation: u64) -> bool {
        self.uploaded_generation == Some(generation)
    }

    pub fn prepare_if_needed(
        &mut self,
        generation: u64,
        mesh_rebuilt: bool,
        prepare: impl FnOnce() -> Result<(), String>,
    ) -> Result<bool, String> {
        if !mesh_rebuilt && !self.needs_upload(generation) {
            return Ok(false);
        }
        prepare()?;
        self.mark_uploaded(generation);
        Ok(true)
    }

    pub fn draw_if_ready(
        &self,
        generation: u64,
        draw: impl FnOnce() -> Result<(), String>,
    ) -> Result<(), String> {
        if !self.is_ready(generation) {
            return Err("Cloud mesh has no VBO uploaded for the active EGL context generation".to_owned());
        }
        draw()
    }
}

#[cfg(test)]
mod gles2_mesh_tests {
    use super::*;

    fn compare_with_upstream(input: &Input<'_>) {
        let mut upstream = Mesh::default();
        upstream.prepare(input);
        let mut native = Gles2Mesh::default();
        assert!(native.prepare(input).unwrap().0);
        assert_eq!(native.vertices.len(), upstream.vertices.len());
        for (actual, expected) in native.vertices.iter().zip(&upstream.vertices) {
            assert_eq!(actual.position, expected.pos);
            assert_eq!(actual.face_index, expected.light as f32);
        }
        let pointer = native.vertices.as_ptr();
        assert!(!native.prepare(input).unwrap().0);
        assert_eq!(native.vertices.as_ptr(), pointer);
    }

    #[test]
    fn compact_gles2_cloud_geometry_matches_upstream_fast_and_fancy_meshes() {
        let texture = (8, 8, (0..64).map(|i| i % 3 != 0).collect());
        for (range, fast, camera_y) in [(2, false, 100.0), (3, true, 196.34), (8, false, 192.33)] {
            let input = Input {
                texture: &texture,
                uv: [0.5; 2],
                camera: glam::DVec3::new(13.0, camera_y, -5.0),
                time: 42,
                partial_tick: 0.5,
                range,
                fast,
                color: [0.8, 0.7, 0.6, 0.5],
            };
            compare_with_upstream(&input);
        }
    }

    #[test]
    fn compact_gles2_cloud_mesh_bounds_range_and_texture_before_allocation() {
        let texture = (1, 1, vec![true]);
        let mut mesh = Gles2Mesh::default();
        let mut input = Input {
            texture: &texture,
            uv: [0.5; 2],
            camera: glam::DVec3::new(0.0, 100.0, 0.0),
            time: 0,
            partial_tick: 0.0,
            range: 129,
            fast: false,
            color: [1.0; 4],
        };
        assert!(mesh.prepare(&input).is_err());
        input.range = 2;
        let mismatched = (2, 2, vec![true]);
        input.texture = &mismatched;
        assert!(mesh.prepare(&input).is_err());
        assert!(mesh.vertices.is_empty());
    }

    #[test]
    fn range_128_is_clamped_to_64_chunks_and_stays_within_native_cloud_budgets() {
        let texture = (1, 1, vec![true]);
        let input = Input {
            texture: &texture,
            uv: [0.5; 2],
            camera: glam::DVec3::new(0.0, 100.0, 0.0),
            time: 0,
            partial_tick: 0.0,
            range: 128,
            fast: true,
            color: [1.0; 4],
        };
        let mut mesh = Gles2Mesh::default();
        assert!(mesh.prepare(&input).unwrap().0);
        assert_eq!(mesh.key.as_ref().unwrap().radius, 86); // ceil(64 * 16 / 12)
        let cell_count = cells(mesh.key.as_ref().unwrap().radius).count();
        assert_eq!(cell_count, 23_217);
        assert!(cell_count <= MAX_NATIVE_CLOUD_CELLS);
        assert!(mesh.vertices.len() <= MAX_NATIVE_CLOUD_VERTICES);
        assert_eq!(mesh.vertices.len(), cell_count * 2 * 4); // fast mode emits two quads per filled cell
    }

    #[test]
    fn compact_gles2_cloud_mesh_rejects_camera_cells_that_overflow_neighbour_coordinates() {
        let texture = (1, 1, vec![true]);
        let input = Input {
            texture: &texture,
            uv: [0.5; 2],
            camera: glam::DVec3::new(f64::MAX, 100.0, 0.0),
            time: 0,
            partial_tick: 0.0,
            range: 2,
            fast: false,
            color: [1.0; 4],
        };
        assert!(Gles2Mesh::default().prepare(&input).is_err());
    }
}

#[cfg(test)]
mod cloud_vbo_residency_tests {
    use super::{CloudVboResidency, Gles2Mesh, Input};

    fn input<'a>(texture: &'a (u32, u32, Vec<bool>)) -> Input<'a> {
        Input {
            texture,
            uv: [0.5; 2],
            camera: glam::DVec3::new(1.0, 100.0, 1.0),
            time: 0,
            partial_tick: 0.0,
            range: 2,
            fast: false,
            color: [1.0; 4],
        }
    }

    #[test]
    fn same_cpu_mesh_is_reuploaded_after_egl_context_loss_and_only_ready_vbo_draws() {
        let texture = (8, 8, (0..64).map(|i| i % 3 != 0).collect());
        let input = input(&texture);
        let mut mesh = Gles2Mesh::default();
        let mut residency = CloudVboResidency::default();
        let mut upload_count = 0;

        let (rebuilt, _) = mesh.prepare(&input).unwrap();
        assert!(rebuilt, "first frame builds the real GLES2 CPU mesh");
        assert!(residency.prepare_if_needed(7, rebuilt, || {
            assert!(!mesh.vertices.is_empty());
            upload_count += 1;
            Ok(())
        }).unwrap());
        assert!(residency.is_ready(7));

        residency.abandon_context();
        assert!(!residency.is_ready(7));

        let (rebuilt, _) = mesh.prepare(&input).unwrap();
        assert!(!rebuilt, "the real Gles2Mesh retains its same-key CPU geometry");
        assert!(residency.needs_upload(8));
        assert!(residency.prepare_if_needed(8, rebuilt, || {
            assert!(!mesh.vertices.is_empty());
            upload_count += 1;
            Ok(())
        }).unwrap());
        assert_eq!(upload_count, 2, "new EGL generation uploads the cached vertices again");

        let mut draw_count = 0;
        residency.draw_if_ready(8, || {
            draw_count += 1;
            Ok(())
        }).unwrap();
        assert!(residency.draw_if_ready(7, || {
            draw_count += 1;
            Ok(())
        }).is_err());
        assert_eq!(draw_count, 1, "stale generation never reaches native draw");
        assert!(!residency.prepare_if_needed(8, false, || {
            upload_count += 1;
            Ok(())
        }).unwrap());
        assert_eq!(upload_count, 2, "same generation and same CPU key reuse the VBO");
    }

    #[test]
    fn failed_native_prepare_does_not_mark_vbo_resident() {
        let mut residency = CloudVboResidency::default();
        let result = residency.prepare_if_needed(11, true, || Err("simulated upload failure".to_owned()));
        assert_eq!(result.unwrap_err(), "simulated upload failure");
        assert!(!residency.is_ready(11));
        let mut draw_count = 0;
        assert!(residency.draw_if_ready(11, || {
            draw_count += 1;
            Ok(())
        }).is_err());
        assert_eq!(draw_count, 0, "failed upload must never reach draw");
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn cached_mesh_tracks_geometry_but_not_subcell_motion_or_color() {
        let texture = (8, 8, (0..64).map(|i| i % 3 != 0).collect());
        let mut input = Input {
            texture: &texture,
            uv: [0.5; 2],
            camera: glam::DVec3::new(1.0, 100.0, 1.0),
            time: 0,
            partial_tick: 0.0,
            range: 2,
            fast: false,
            color: [1.0; 4],
        };
        let mut mesh = Mesh::default();
        assert!(mesh.prepare(&input).0);
        let vertices = bytemuck::cast_slice::<_, u8>(&mesh.vertices).to_vec();
        let pointer = mesh.vertices.as_ptr();
        for tick in 0..100 {
            input.time = tick;
            input.partial_tick = 0.5;
            input.camera.x = 2.0;
            input.camera.y = 101.0;
            input.color = [0.8, 0.7, 0.6, 0.5];
            let (rebuilt, uniform) = mesh.prepare(&input);
            assert!(!rebuilt);
            assert_eq!(mesh.vertices.as_ptr(), pointer);
            assert_eq!(bytemuck::cast_slice::<_, u8>(&mesh.vertices), vertices);
            assert_eq!(uniform.offset[1], (192.33 - input.camera.y) as f32);
            assert_eq!(
                uniform.colors[1],
                [0.8 * 0.7, 0.7 * 0.7, 0.6 * 0.7, 0.5].map(|v| (v * 255.0) as u8 as f32 / 255.0)
            );
            for color in uniform.colors {
                assert_eq!(color[3], 127.0 / 255.0);
            }
        }
        for (x, y, z, range, fast) in [
            (13.0, 101.0, 1.0, 2, false),
            (13.0, 101.0, -5.0, 2, false),
            (13.0, 192.33, -5.0, 2, false),
            (13.0, 196.34, -5.0, 2, false),
            (13.0, 196.34, -5.0, 3, false),
            (13.0, 196.34, -5.0, 3, true),
        ] {
            input.camera = glam::DVec3::new(x, y, z);
            input.range = range;
            input.fast = fast;
            assert!(mesh.prepare(&input).0);
            let mut fresh = Mesh::default();
            fresh.prepare(&input);
            assert_eq!(
                bytemuck::cast_slice::<_, u8>(&mesh.vertices),
                bytemuck::cast_slice::<_, u8>(&fresh.vertices)
            );
            assert!(!mesh.prepare(&input).0);
        }
        // Drift alone crosses a cell, even with a stationary camera.
        input.time += 400;
        assert!(mesh.prepare(&input).0);
        // Resource reload constructs a new renderer and cache, including empty packs.
        let mut reloaded = Mesh::default();
        let empty = (1, 1, vec![false]);
        input.texture = &empty;
        assert!(reloaded.prepare(&input).0);
        assert!(reloaded.vertices.is_empty());
        assert!(!reloaded.prepare(&input).0);
    }

    #[test]
    fn settings_and_packed_alpha_gate_clouds() {
        for mode in ["false", "fast", "true"] {
            assert_eq!(visible(mode, 1.0), mode != "false");
            assert!(!visible(mode, 0.0));
            assert!(!visible(mode, 0.5 / 255.0));
        }
        assert!(visible("fast", 1.0 / 255.0));
    }

    #[test]
    fn fast_cells_are_flat_at_the_bottom_and_visible_from_both_sides() {
        for bottom in [-10.0, 0.0, 10.0] {
            let [down, up] = flat_cell(-3.0, 7.0, bottom);
            assert_eq!(
                down,
                [
                    [9.0, bottom, 7.0],
                    [9.0, bottom, 19.0],
                    [-3.0, bottom, 19.0],
                    [-3.0, bottom, 7.0],
                ]
            );
            assert_eq!(up, [down[3], down[2], down[1], down[0]]);
            for (quad, sign) in [(down, -1.0), (up, 1.0)] {
                let [a, b, c] = [quad[0], quad[1], quad[2]].map(glam::Vec3::from_array);
                assert!((b - a).cross(c - a).y * sign > 0.0);
            }
        }
    }

    #[test]
    fn cells_are_nearest_first_and_unique() {
        let cells: Vec<_> = cells(2).collect();
        assert_eq!(cells[0], (0, 0));
        assert_eq!(cells.len(), 13);
        assert!(
            cells
                .windows(2)
                .all(|w| w[0].0.abs() + w[0].1.abs() <= w[1].0.abs() + w[1].1.abs())
        );
        assert_eq!(
            cells.iter().collect::<std::collections::HashSet<_>>().len(),
            cells.len()
        );
    }
    #[test]
    fn only_camera_facing_exterior_faces() {
        assert_eq!(face_mask(2, 2, 10.0, [true; 4]), 1 | 4 | 16);
        assert_eq!(face_mask(-2, -2, -5.0, [true; 4]), 2 | 8 | 32);
        assert_eq!(face_mask(2, 2, 0.0, [false; 4]), 3);
    }
    #[test]
    fn cloud_distance_sets_the_radius() {
        assert_eq!(radius_cells(2), 3);
        assert_eq!(radius_cells(12), 16);
        assert_eq!(radius_cells(128), 171);
    }
    #[test]
    fn connected_cells_have_no_exterior_walls() {
        assert_eq!(face_mask(2, 2, 10.0, [false; 4]), 1);
    }
    #[test]
    fn nearby_cells_keep_inward_faces_for_camera_inside_clouds() {
        assert_eq!(face_mask(0, 0, 0.0, [false; 4]), 3 | (63 << 6));
    }
}

/// Mirrors the pinned gfx/sunrise_fan.rs f32 construction and normal order.
fn gles2_sunrise_fan_normals(alpha: f32, sun: glam::Vec3) -> [[f32; 4]; 32] {
    let flip = if -sun.z < 0.0 { 180.0f32 } else { 0.0 };
    let (s, c) = (flip + 90.0).to_radians().sin_cos();
    let rotate_x90 = |v: glam::Vec3| glam::Vec3::new(v.x, -v.z, v.y);
    let apex = rotate_x90(glam::Vec3::new(-100.0 * s, 100.0 * c, 0.0));
    let rim: [glam::Vec3; 16] = std::array::from_fn(|i| {
        let a = i as f32 * std::f32::consts::TAU / 16.0;
        let l = glam::Vec3::new(a.sin() * 120.0, a.cos() * 120.0, -a.cos() * 40.0 * alpha);
        rotate_x90(glam::Vec3::new(l.x * c - l.y * s, l.x * s + l.y * c, l.z))
    });
    let mut out = [[0.0f32; 4]; 32];
    for i in 0..16 {
        let (r0, r1) = (rim[i], rim[(i + 1) % 16]);
        let normal = r0.cross(r1);
        out[i] = [normal.x, normal.y, normal.z, apex.dot(normal)];
        let normal = r0.cross(apex);
        out[16 + i] = [normal.x, normal.y, normal.z, 0.0];
    }
    out
}

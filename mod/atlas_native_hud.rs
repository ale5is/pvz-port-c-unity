#[derive(Clone)]
struct AtlasRadarEntity {
    position: [f64; 3],
    kind: u8,
    name: Option<String>,
    invisible: bool,
}

#[derive(Clone, Copy)]
struct AtlasRadarMobAnchor {
    position: [f64; 3],
    stationary: bool,
}

#[derive(Default)]
struct AtlasRadarSnapshot {
    session: String,
    dimension: String,
    sampled_at: Option<std::time::Instant>,
    entities: std::sync::Arc<[AtlasRadarEntity]>,
    mob_anchors: std::collections::HashMap<u32, AtlasRadarMobAnchor>,
}

thread_local! {
    static ATLAS_RADAR_SNAPSHOT: std::cell::RefCell<AtlasRadarSnapshot> =
        std::cell::RefCell::new(AtlasRadarSnapshot::default());
}

fn atlas_radar_snapshot(
    game: &crate::game::Game<'_>,
    dimension: &str,
) -> std::sync::Arc<[AtlasRadarEntity]> {
    let session = if let Some(world) = game.integrated.as_ref() {
        format!("world:{}", world.world_name)
    } else if let Some(remote) = game.remote.as_ref() {
        format!("server:{}", remote.session.address)
    } else {
        String::new()
    };
    let now = std::time::Instant::now();
    ATLAS_RADAR_SNAPSHOT.with(|cell| {
        let mut cache = cell.borrow_mut();
        let refresh = cache.session != session
            || cache.dimension != dimension
            || cache.sampled_at.is_none_or(|at| {
                now.duration_since(at)
                    >= std::time::Duration::from_millis(if cfg!(target_os = "android") { 100 } else { 50 })
            });
        if refresh {
            if cache.session != session || cache.dimension != dimension {
                cache.mob_anchors.clear();
            }
            let mut entities = Vec::with_capacity(
                game.mobs.len() + game.dropped.len() + game.others.len(),
            );
            let mut live_mobs = std::collections::HashSet::with_capacity(game.mobs.len());
            for mob in &game.mobs {
                if mob.removed {
                    continue;
                }
                live_mobs.insert(mob.id);
                let current = [mob.position.x, mob.position.y, mob.position.z];
                let nearly_still = mob.on_ground
                    && mob.velocity.x.abs() <= 0.005
                    && mob.velocity.y.abs() <= 0.005
                    && mob.velocity.z.abs() <= 0.005;
                let position = if nearly_still {
                    let anchor = cache.mob_anchors.entry(mob.id).or_insert(
                        AtlasRadarMobAnchor {
                            position: current,
                            stationary: false,
                        },
                    );
                    if !anchor.stationary {
                        anchor.position = current;
                        anchor.stationary = true;
                    }
                    anchor.position
                } else {
                    cache.mob_anchors.insert(
                        mob.id,
                        AtlasRadarMobAnchor {
                            position: current,
                            stationary: false,
                        },
                    );
                    current
                };
                let is_player = mob.kind.id == "minecraft:player"
                    || game.remote_player_name(mob.id).is_some();
                entities.push(AtlasRadarEntity {
                    position,
                    kind: if is_player {
                        0
                    } else if mob.kind.category == "misc" {
                        3
                    } else {
                        1
                    },
                    name: game
                        .remote_player_name(mob.id)
                        .map(str::to_owned)
                        .or_else(|| Some(mob.kind.id.clone())),
                    invisible: mob.invisible || mob.has_effect("minecraft:invisibility"),
                });
            }
            cache.mob_anchors.retain(|id, _| live_mobs.contains(id));
            for item in &game.dropped {
                entities.push(AtlasRadarEntity {
                    position: [item.position.x, item.position.y, item.position.z],
                    kind: 2,
                    name: Some(item.stack.item.to_string()),
                    invisible: false,
                });
            }
            for other in &game.others {
                entities.push(AtlasRadarEntity {
                    position: [other.position.x, other.position.y, other.position.z],
                    kind: 3,
                    name: Some(other.kind.clone()),
                    invisible: false,
                });
            }
            cache.session = session;
            cache.dimension = dimension.to_owned();
            cache.sampled_at = Some(now);
            cache.entities = std::sync::Arc::from(entities);
        }
        cache.entities.clone()
    })
}

pub(super) fn atlas_native_hud(
    game: &mut crate::game::Game<'_>,
    batch: &mut horizon_client::hud::HudBatch,
    corners: &mut horizon_client::extras_hud::Corners,
) {
    if !game.native_on("atlas") {
        return;
    }
    let (hide_under_screen, hide_under_f3) = crate::game::atlas_mod::with(|state| {
        let settings = state.settings();
        (settings.hide_under_screen, settings.hide_under_f3)
    });
    if hide_under_screen && !game.native_playing() {
        return;
    }

    let Some(player) = game.native_player() else {
        return;
    };

    // Keep the world clock current even when the native minimap is hidden,
    // moved to another corner, or unavailable.
    let clock = game.native_clock();
    let day_time = clock
        .filter(|_| player.dimension == "minecraft:overworld")
        .map(|value| value.day_time);
    crate::game::atlas_mod::with(|state| state.set_day_time(day_time));

    // Horizon 0.7.8 keeps the exact camera pose used by the last world
    // render for its locator bar. Reuse it instead of depending on Atlas'
    // newer API-415 camera hook, which API 80 does not expose.
    if let Some((camera_pos, camera_yaw, camera_pitch, camera_fov)) = game.locator_camera {
        let camera = crate::game::atlas_mod::Camera {
            pos: camera_pos,
            yaw: camera_yaw,
            pitch: camera_pitch,
            fov: camera_fov,
        };
        let player_pos = [player.x, player.y, player.z];
        let size = [batch.width, batch.height];
        let measure = |text: &str| game.native_text_width(text);
        let draws = crate::game::atlas_mod::with(|state| {
            state.labels(camera, player_pos, &player.dimension, size, &measure)
        });
        crate::game::atlas_bridge::paint(game, batch, draws);
    }

    let Some(minimap) = game.native_minimap_now() else {
        return;
    };
    if hide_under_f3 && !game.native_corner_shown(minimap.corner) {
        return;
    }

    let (settings, waypoints, active_set, grid) = crate::game::atlas_mod::with(|state| {
        (
            state.settings(),
            state.waypoints.clone(),
            state.set.clone(),
            state.mini_grid,
        )
    });
    if !settings.minimap {
        return;
    }
    let Some(grid) = grid else {
        return;
    };
    let size = minimap.size;
    let half = size * 0.5;
    let reserved = match minimap.corner {
        horizon_client::extras::Corner::TopRight => {
            let effects = &game.potions.effects.list;
            if effects.is_empty() {
                0.0
            } else {
                let harmful = effects.iter().any(|effect| {
                    horizon_client::brewing::effect(effect.id)
                        .is_some_and(|info| {
                            info.category != horizon_client::brewing::Category::Beneficial
                        })
                });
                if harmful { 50.0 } else { 25.0 }
            }
        }
        // Android reserves this strip for the touch HUD before placing
        // corner overlays, matching Game::draw_extras.
        horizon_client::extras::Corner::TopLeft => 26.0,
        horizon_client::extras::Corner::BottomLeft
        | horizon_client::extras::Corner::BottomRight => 0.0,
    };
    let center = [
        if minimap.corner.left() {
            2.0 + half
        } else {
            batch.width - 2.0 - half
        },
        if minimap.corner.top() {
            reserved + 2.0 + half
        } else {
            batch.height - 2.0 - half
        },
    ];
    // Use the exact grid that composed the Atlas minimap texture. Horizon's
    // native zoom can differ from Atlas' configured zoom, so rebuilding this
    // grid from minimap.blocks_per_pixel misaligns radar markers after zooming.

    // Horizon draws the whole 128x128 sprite. Atlas' grid shows 127 texels
    // and carries a fractional shift; crop the sprite by that exact shift so
    // the terrain, the player arrow and world-space markers share one origin.
    let atlas = &game.gui.atlas;
    if let Some(mut image) = atlas.sprites.get(horizon_client::hud::MINIMAP_SPRITE).copied() {
        let du = (image.u1 - image.u0) / image.w as f32;
        let dv = (image.v1 - image.v0) / image.h as f32;
        image.u0 += grid.shift[0] * du;
        image.v0 += grid.shift[1] * dv;
        image.u1 = image.u0 + grid.shown() * du;
        image.v1 = image.v0 + grid.shown() * dv;
        let x = center[0] - half;
        let y = center[1] - half;
        batch.rect_uv(x, y, size, size, image, u32::MAX);

        if let Some(arrow) = atlas.sprites.get("map/decorations/player").copied() {
            let angle = if minimap.rotate { 0.0 } else { 180.0 + player.yaw };
            let (s, c) = (angle + 180.0).to_radians().sin_cos();
            let p = |dx: f32, dy: f32| [
                center[0] + dx * c - dy * s,
                center[1] + dx * s + dy * c,
            ];
            let h = 4.0;
            batch.quad(
                [p(-h, h), p(h, h), p(h, -h), p(-h, -h)],
                [
                    [arrow.u0, arrow.v0],
                    [arrow.u1, arrow.v0],
                    [arrow.u1, arrow.v1],
                    [arrow.u0, arrow.v1],
                ],
                settings.arrow_argb(),
            );
        }
    }
    let show_radar = settings.dots
        && (settings.show_players
            || settings.show_mobs
            || settings.show_items
            || settings.show_others);
    let show_info = settings.coords || settings.biome || settings.facing || settings.dimension_line || settings.chunk_line || settings.light_line || settings.weather_line;
    if !show_info && !settings.time && !show_radar && !settings.on_map {
        return;
    }

    let time = day_time.map(crate::game::atlas_mod::time_text);
    let night = day_time.is_some_and(|ticks| {
        let value = ticks.rem_euclid(24_000);
        (13_000..23_000).contains(&value)
    });
    let language = horizon_client::lang::code();
    let title = match time {
        Some(value) => format!(
            "{}  {}",
            crate::game::atlas_bridge::atlas_localized_text(
                if night { "NIGHT" } else { "DAY" },
                &language,
            ),
            value,
        ),
        None => "JOURNEYMAP".to_owned(),
    };

    if show_radar {
        // Project and clip against the exact visible minimap viewport before
        // applying the entity limit. The radar must never have its own range.
        let max_entities = if cfg!(target_os = "android") { 256 } else { 1000 };
        let limit = settings.entity_limit.clamp(1, max_entities) as usize;
        let half = size * 0.5;
        let dot_radius = (size / 100.0).clamp(0.5, 2.0)
            * settings.dot_size.clamp(1, 6) as f32
            * 0.5;
        let snapshot = atlas_radar_snapshot(game, &player.dimension);
        let mut entities: Vec<(f64, &AtlasRadarEntity, f32, f32)> = Vec::new();

        for entity in snapshot.iter() {
            if entity.invisible && settings.hide_invisible {
                continue;
            }
            let kind = entity.kind;
            if (kind == 0 && !settings.show_players)
                || (kind == 1 && !settings.show_mobs)
                || (kind == 2 && !settings.show_items)
                || (kind == 3 && !settings.show_others)
            {
                continue;
            }
            let dx = entity.position[0] - player.x;
            let dz = entity.position[2] - player.z;
            let [screen_x, screen_y] = grid.to_screen(dx, dz, size);
            let px = center[0] + screen_x;
            let py = center[1] + screen_y;
            let local_x = px - center[0];
            let local_y = py - center[1];
            let radius = if kind == 0 { dot_radius * 1.3 } else { dot_radius };
            let inset = 3.0 + radius + 0.7;
            let visible_half = (half - inset).max(0.0);
            let inside = if minimap.round {
                local_x * local_x + local_y * local_y
                    <= visible_half * visible_half
            } else {
                local_x.abs() <= visible_half && local_y.abs() <= visible_half
            };
            if !inside {
                continue;
            }
            let dy = entity.position[1] - player.y;
            if settings.height_limit > 0
                && dy.abs() > f64::from(settings.height_limit)
            {
                continue;
            }
            let distance = dx * dx + dz * dz;
            entities.push((distance, entity, px, py));
        }

        if entities.len() > limit {
            entities.select_nth_unstable_by(limit, |a, b| a.0.total_cmp(&b.0));
            entities.truncate(limit);
        }
        entities.sort_by(|a, b| a.0.total_cmp(&b.0));

        for (_, entity, px, py) in entities {
            let position = entity.position;
            let kind = entity.kind;
            let dy = position[1] - player.y;
            let near = if settings.depth_fade {
                crate::game::atlas_mod::height_fade(dy, settings.fade_from as f32)
            } else {
                1.0
            };
            let light = 0.35 + 0.65 * near;
            let alpha = (0.3 + 0.7 * near) * 255.0;
            let color = match kind {
                0 => 0xFFFFFFFF,
                1 => 0xFFFFF050,
                2 => 0xFFFF2020,
                _ => 0xFFB860FF,
            };
            if kind == 2 {
                let r = dot_radius + 0.7;
                game.native_fill(batch, [px - r, py - r, r * 2.0, r * 2.0], 0xFF101010);
                let r = dot_radius;
                game.native_fill(
                    batch,
                    [px - r, py - r, r * 2.0, r * 2.0],
                    crate::game::atlas_mod::fade(color, light, near),
                );
            } else {
                let radius = if kind == 0 { dot_radius * 1.3 } else { dot_radius };
                let mark = crate::game::atlas_mod::fade(color, light, near);
                let outer = radius + 0.7;
                game.native_fill(batch, [px - 1.0, py - outer, 2.0, outer * 2.0], 0xFF101010);
                game.native_fill(batch, [px - outer, py - 1.0, outer * 2.0, 2.0], 0xFF101010);
                game.native_fill(batch, [px - 0.7, py - radius, 1.4, radius * 2.0], mark);
                game.native_fill(batch, [px - radius, py - 0.7, radius * 2.0, 1.4], mark);
            }

            let show_name = settings.names == 2 || (settings.names == 1 && kind == 0);
            if show_name {
                if let Some(name) = entity.name.as_deref() {
                    game.native_text(
                        batch,
                        name,
                        [px + 3.0, py + 2.0],
                        ((alpha as u32) << 24) | 0x00FFFFFF,
                        true,
                    );
                }
            }
            if settings.entity_height {
                let label = format!("{:+}", dy.round() as i32);
                game.native_text(
                    batch,
                    &label,
                    [px + 3.0, py - 7.0],
                    ((alpha as u32) << 24) | 0x00FFFFFF,
                    true,
                );
            }
        }
    }

    if settings.on_map {
        for waypoint in waypoints.iter().filter(|waypoint| {
            !waypoint.hidden
                && waypoint.dimension == player.dimension
                && (settings.render_all_sets || waypoint.set == active_set)
        }) {
            let dx = waypoint.pos[0] as f64 + 0.5 - player.x;
            let dz = waypoint.pos[2] as f64 + 0.5 - player.z;
            let [screen_x, screen_y] = grid.to_screen(dx, dz, size);
            let px = center[0] + screen_x;
            let py = center[1] + screen_y;
            let lx = px - center[0];
            let ly = py - center[1];
            let inside = if minimap.round {
                lx * lx + ly * ly <= (half - 3.0).powi(2)
            } else {
                lx.abs() <= half - 3.0 && ly.abs() <= half - 3.0
            };
            if !inside {
                continue;
            }
            let color = 0xFF000000 | (waypoint.color & 0x00FFFFFF);
            let radius = 3.0;
            game.native_fill(batch, [px - radius - 1.0, py - 1.0, (radius + 1.0) * 2.0, 2.0], 0xFF101010);
            game.native_fill(batch, [px - 1.0, py - radius - 1.0, 2.0, (radius + 1.0) * 2.0], 0xFF101010);
            game.native_fill(batch, [px - radius, py - 1.0, radius * 2.0, 2.0], color);
            game.native_fill(batch, [px - 1.0, py - radius, 2.0, radius * 2.0], color);
            game.native_text(
                batch,
                &waypoint.name,
                [px + 4.0, py - 4.0],
                0xFFFFFFFF,
                true,
            );
        }
    }

    // Render the configurable information rows instead of leaving the Info
    // settings page as a collection of no-op toggles. These values are read
    // from the same live player/world state used by the map and radar.
    let mut info_lines = Vec::<String>::new();
    if settings.time {
        info_lines.push(title.clone());
    }
    if settings.coords {
        info_lines.push(format!("{}: X {:.0}  Y {:.0}  Z {:.0}", crate::game::atlas_bridge::atlas_localized_text("Coordinates", &language), player.x, player.y, player.z));
    }
    let block_x = player.x.floor() as i32;
    let block_y = player.y.floor() as i32;
    let block_z = player.z.floor() as i32;
    if settings.biome {
        if let Some(name) = crate::game::atlas_bridge::current_biome_name(game, block_x, block_y, block_z) {
            info_lines.push(format!("{}: {name}", crate::game::atlas_bridge::atlas_localized_text("Biome", &language)));
        }
    }
    if settings.facing {
        // Horizon yaw 0 faces south and 90 faces west.
        const DIRECTIONS: [&str; 8] = ["S", "SW", "W", "NW", "N", "NE", "E", "SE"];
        let index = ((player.yaw.rem_euclid(360.0) + 22.5) / 45.0).floor() as usize % 8;
        info_lines.push(format!("{}: {}", crate::game::atlas_bridge::atlas_localized_text("Facing", &language), DIRECTIONS[index]));
    }
    if settings.dimension_line {
        info_lines.push(format!("{}: {}", crate::game::atlas_bridge::atlas_localized_text("Dimension", &language), player.dimension));
    }
    if settings.chunk_line {
        info_lines.push(format!("{}: {}, {}", crate::game::atlas_bridge::atlas_localized_text("Chunk", &language), block_x >> 4, block_z >> 4));
    }
    if settings.light_line {
        let packed = game.world.light(block_x, block_y, block_z);
        info_lines.push(format!("{}: {} {} / {} {}", crate::game::atlas_bridge::atlas_localized_text("Light Level", &language), crate::game::atlas_bridge::atlas_localized_text("Sky", &language), packed >> 4, crate::game::atlas_bridge::atlas_localized_text("Block", &language), packed & 15));
    }
    if settings.weather_line {
        let weather = game.world.weather;
        let label = if weather.thundering { "Thunder" } else if weather.raining { "Rain" } else { "Clear" };
        info_lines.push(format!("{}: {}", crate::game::atlas_bridge::atlas_localized_text("Weather", &language), crate::game::atlas_bridge::atlas_localized_text(label, &language)));
    }
    if !info_lines.is_empty() {
        let scale = settings.info_scale.clamp(0.4, 1.5);
        let width = info_lines.iter().map(|line| game.native_text_width(line) * scale).fold(0.0_f32, f32::max).min(220.0) + 10.0;
        let height = info_lines.len() as f32 * 12.0 * scale + 6.0;
        let (x, y) = corners.place(minimap.corner, width, height);
        let alpha = (settings.info_bg.clamp(0, 100) * 255 / 100) as u32;
        if alpha > 0 {
            game.native_fill(batch, [x, y, width, height], (alpha << 24) | 0x00101010);
        }
        for (index, line) in info_lines.iter().enumerate() {
            let text_width = game.native_text_width(line) * scale;
            let tx = match settings.info_align {
                1 => x + 5.0,
                2 => x + width - 5.0 - text_width,
                _ => x + (width - text_width) * 0.5,
            };
            let ty = y + 3.0 + index as f32 * 12.0 * scale;
            let start = batch.vertices.len();
            game.native_text(batch, line, [tx, ty], 0xFFFFFFFF, true);
            batch.scale_since(start, tx, ty, scale, scale);
        }
    }
}

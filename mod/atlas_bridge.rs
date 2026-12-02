use crate::game::Game;
use crate::game::atlas_mod as m;
use horizon_client::blocks::{BlockFacts, Fluid, MAP_COLORS};
use std::cell::RefCell;
use std::time::{Duration, Instant};

/// Resolve a stable storage identity before loading any map state.
///
/// A display name is not a world identity: two local saves can have the same
/// name. Prefer Horizon's save-folder identifier, then the world icon's
/// parent folder, and only use the display name as a last-resort fallback.
/// Remote servers remain keyed by their configured server identity.
fn world_key(game: &Game<'_>, settings: m::Settings) -> Option<String> {
    game.native_player()?;

    if let (None, Some(remote)) = (&game.integrated, &game.remote) {
        return Some(m::server_key(settings.server_folder, &remote.session.address, &[]));
    }

    if let Some(folder) = game.remote.as_ref().and_then(|remote| remote.save_folder.as_deref()) {
        return Some(format!("world-{folder}"));
    }

    if let Some(folder) = game
        .world_icon
        .as_ref()
        .and_then(|icon| icon.path.parent()?.file_name())
    {
        return Some(format!("world-{}", folder.to_string_lossy()));
    }

    // Some API-80 launch paths do not expose the save folder until the
    // world icon is populated. Keep the already-loaded unique key during
    // that short transition instead of switching to a shared display name.
    let current = m::with(|state| state.world.clone()).filter(|key| key.starts_with("world-"));
    let named = game.integrated.as_ref().map(|world| format!("world-{}", world.world_name));
    current.or(named).or_else(|| Some("world".into()))
}

/// API-80 adapter: keep world discovery and chunk scanning independent of
/// the newer Atlas rendering, networking and screen APIs.
pub(super) fn frame(game: &mut Game<'_>) {
    let (close_screen, open_pause_menu) = m::with(|state| {
        (state.take_close(), state.take_pause_menu_request())
    });
    if close_screen {
        // Release every Atlas-owned virtual key, including custom-bound
        // touch keys such as M. The helper also dispatches Horizon's normal
        // non-cancelling release pass. X and waypoint teleport reach this
        // shared close path; Android Back uses the same helper directly.
        #[cfg(target_os = "android")]
        game.android_release_atlas_touch_keys();
        // Flush map data immediately on leaving Atlas, so recently explored
        // regions are not lost if the game is closed before the next save tick.
        m::with(|state| state.save_now_and_then(0.0));
    }
    if close_screen && game.screen == crate::game::Screen::Paused {
        if open_pause_menu {
            game.pause_menu = true;
            game.capture(false);
        } else {
            // Atlas can be opened over the paused screen. Clear the pause-menu
            // flag as well as closing Atlas, or the next M press reopens it.
            game.pause_menu = false;
            game.screen = crate::game::Screen::Playing;
            game.capture(true);
        }
    }

    let mouse = game.native_cursor();
    m::with(|state| {
        let delta = [mouse[0] - state.mouse[0], mouse[1] - state.mouse[1]];
        if state.map.dragging || state.draw.stroke.is_some() || state.draw.erasing || state.slider.is_some() {
            let button = if state.draw.erasing { 1 } else { 0 };
            state.drag(button, delta, mouse);
        }
    });

    let dir = game.native_data_dir(m::ID);
    let settings = {
        let g = &*game;
        m::with(|s| s.settings_with(|key| g.native_setting(m::ID, key)))
    };
    if let Some(changed) = m::with(|s| s.take_changed_settings()) {
        game.native_set_setting(m::ID, m::SETTINGS_FILE, &changed.to_text());
    }

    let (teleport, say) = m::with(|state| {
        state.can_teleport = game.ui.registries.permission > 0;
        (state.take_teleport(), state.take_say())
    });
    if let Some(command) = teleport {
        // A waypoint teleport is a UI action, not a chat message. Send the
        // command through Horizon's command path directly so the player's
        // chat-visibility preference cannot silently discard it.
        game.send_command(command.strip_prefix('/').unwrap_or(&command));
    }
    if let Some(message) = say {
        game.send_chat(&message);
    }

    let native_player = game.native_player();
    let dimension = native_player.as_ref().map(|p| p.dimension.to_owned());
    let key = world_key(game, settings);
    let world_changed = m::with(|state| state.world != key);
    m::with(|state| {
        state.load_world(key.clone(), dir.clone());
        let maps = match (&key, &dimension) {
            (Some(world), Some(dimension)) => Some(m::map_dir(&dir, world, dimension)),
            _ => None,
        };
        state.load_map(dimension.clone(), maps);
    });
    if world_changed {
        // Drop the CPU-side image as well as blanking Horizon's GPU atlas.
        // Otherwise upload_minimap can republish the previous world's pixels
        // on the first frame after the player becomes available.
        m::with(|state| {
            state.mini_image.clear();
            state.mini_ready = false;
        });
        clear_minimap_sprite(game);
    }

    let Some(native_player) = native_player else {
        m::with(|state| state.save_now_and_then(1.0));
        return;
    };
    let Some(player) = game.player.as_ref() else {
        m::with(|state| state.save_now_and_then(1.0));
        return;
    };
    let head = (native_player.y + f64::from(player.dimensions.eye_height)).floor() as i32;
    let (bx, bz) = (native_player.x.floor() as i32, native_player.z.floor() as i32);
    let covered = match settings.auto_cave {
        0 => (-1..=1).all(|dx| (-1..=1).all(|dz| game.world.light(bx + dx, head, bz + dz) >> 4 == 0)),
        1 => game.world.light(bx, head, bz) >> 4 == 0,
        _ => false,
    };
    let cut = m::cut_for(
        settings.mode,
        settings.layer_y,
        head,
        covered,
        settings.cave_nether && native_player.dimension == m::NETHER,
    );
    m::with(|state| state.want_cut(cut));
    share_client(game, &settings);
    scan_loaded_chunks(game, cut, settings, native_player.x, native_player.z);
    scan_biomes(game, cut, native_player.x, native_player.z);
    upload_minimap(game, native_player.x, native_player.z, native_player.yaw);
    if m::with(|state| !matches!(&state.mode, m::Mode::Closed)) {
        upload_map_tiles(game);
    }
    m::with(|state| state.save_now_and_then(1.0));
}

/// Blank Horizon's shared minimap sprite immediately on a world change.
/// This matters when the player entity is not ready yet: otherwise the GPU
/// atlas can keep showing the previous world's last uploaded image.
fn clear_minimap_sprite(game: &mut Game<'_>) {
    let atlas = &game.gui.atlas;
    let Some(rect) = atlas.sprites.get(horizon_client::hud::MINIMAP_SPRITE).copied() else {
        return;
    };
    let (width, height) = rect.texels((atlas.width, atlas.height));
    if width == 0 || height == 0 {
        return;
    }
    game.map_patches.push(horizon_client::font::Patch {
        x: (rect.u0 * atlas.width as f32).round() as u32,
        y: (rect.v0 * atlas.height as f32).round() as u32,
        width,
        height,
        rgba: vec![0; width as usize * height as usize * 4],
    });
}

/// Compose Atlas' persistent tile cache into the exact sprite Horizon draws.
/// Horizon's own minimap updater runs before native frame hooks, so this patch
/// is queued afterwards and becomes the image used by draw_minimap.
fn upload_minimap(game: &mut Game<'_>, x: f64, z: f64, yaw: f32) {
    let (enabled, size, mut image, opacity) = m::with(|state| {
        let settings = state.settings();
        if !settings.minimap {
            return (false, 0, Vec::new(), settings.opacity);
        }
        state.update_minimap_lit(x, z, yaw, &|x, y, z| game.world.light(x, y, z));
        (true, state.mini_n, state.mini_image.clone(), settings.opacity)
    });
    if !enabled || size == 0 || image.len() != size * size * 4 {
        return;
    }
    // The native Horizon minimap draws this sprite directly; apply Atlas'
    // opacity to its texels here rather than only to the unused legacy HUD.
    let opacity = opacity.clamp(0, 100) as u16;
    for pixel in image.chunks_exact_mut(4) {
        pixel[3] = (u16::from(pixel[3]) * opacity / 100) as u8;
    }

    let atlas = &game.gui.atlas;
    let Some(rect) = atlas.sprites.get(horizon_client::hud::MINIMAP_SPRITE).copied() else {
        return;
    };
    let (width, height) = rect.texels((atlas.width, atlas.height));
    if width as usize != size || height as usize != size {
        return;
    }

    game.map_patches.push(horizon_client::font::Patch {
        x: (rect.u0 * atlas.width as f32).round() as u32,
        y: (rect.v0 * atlas.height as f32).round() as u32,
        width,
        height,
        rgba: image,
    });
}

/// A chunk is converted into 256 cached columns only when its world revision
/// changes. Zoom and minimap size never trigger this scan.
/// Resolve the player's current biome from the already-loaded chunk only.
/// The minimap information panel must never load or generate a chunk.
pub(super) fn current_biome_name(game: &Game<'_>, x: i32, y: i32, z: i32) -> Option<String> {
    let chunk = game.world.chunks.get(&(x >> 4, z >> 4))?;
    let biome_id = chunk.biome(x & 15, y, z & 15);
    Some(world_biomes!(game).get(biome_id).name.clone())
}

fn scan_loaded_chunks(
    game: &Game<'_>,
    cut: m::Cut,
    settings: m::Settings,
    player_x: f64,
    player_z: f64,
) {
    let facts = game.res.facts();
    let biomes = world_biomes!(game);
    let cave_depth = settings.cave_depth;
    let always_map_caves = settings.always_map_caves;
    let always_map_surface = settings.always_map_surface;
    let (cx, cz) = ((player_x.floor() as i32) >> 4, (player_z.floor() as i32) >> 4);
    let revision = game.world.revision;
    let air = game.world.air.0;
    let started = Instant::now();
    let budget = Duration::from_micros(2500);
    // Prune partial and completed bookkeeping even on frames that hit the
    // time budget early; otherwise a long-running walk could grow this map.
    m::with(|state| state.forget_far_scans((cx, cz), 16));

    // Every loaded chunk is eligible for discovery. Restricting this to
    // the current minimap reach left gaps whenever the player moved before
    // a chunk just outside that radius got scanned.
    let mut loaded_chunks: Vec<_> = game.world.chunks.iter().collect();
    loaded_chunks.sort_by_key(|(key, _)| (key.0 - cx).abs().max((key.1 - cz).abs()));

    // Process one cut across all loaded chunks before moving to the next.
    // Maps keeps only a few cut stores open; cut-major order avoids opening
    // and evicting the same store once per chunk when all cave layers map.
    let chunk_info: Vec<_> = loaded_chunks
        .iter()
        .map(|(_, chunk)| {
            let top = (0..chunk.sections.len())
                .rev()
                .find(|&section| {
                    chunk.sections.get(section).is_some_and(|part| !part.is_uniform(air))
                })
                .map_or(chunk.min_y(), |section| {
                    chunk.min_y() + section as i32 * 16 + 15
                });
            (top, m::cuts_for_chunk(chunk.min_y(), top, cut, always_map_caves, always_map_surface))
        })
        .collect();

    let mut cuts = vec![cut];
    for (_, chunk_cuts) in &chunk_info {
        for &candidate in chunk_cuts {
            if !cuts.contains(&candidate) {
                cuts.push(candidate);
            }
        }
    }

    for current_cut in cuts {
        for (entry, (top, eligible)) in loaded_chunks.iter().zip(chunk_info.iter()) {
            if !eligible.contains(&current_cut) {
                continue;
            }
            let (key_ref, chunk) = *entry;
            let key = *key_ref;
            let top = *top;
            let interval = if current_cut == cut { 1.0 } else { 5.0 };
            if !m::with(|state| state.wants_scan(current_cut, key, revision, interval)) {
                continue;
            }
            // Check storage admission only for chunks that actually need a
            // scan; probing every loaded chunk would eagerly read map regions.
            if !m::with(|state| state.can_scan(current_cut, key)) {
                continue;
            }

            // Resume this chunk at its first unfinished column. Partial data is
            // never visible to either compositor; only the completed tile is
            // published, so a frame budget cannot create checkerboard maps.
            let (mut next, mut tile) = m::with(|state| {
                state.take_scan_progress(current_cut, key, revision, chunk.min_y() as i16)
            });
            while next < 256 {
                let x = (next % 16) as i32;
                let z = (next / 16) as i32;
                let mut y = top;
                let mut wall_color = None;

                if let m::Cut::Below(cut_y) = current_cut {
                    if cut_y <= top {
                        let floor = (cut_y - cave_depth.max(1)).max(chunk.min_y());
                        y = cut_y;
                        while y > floor {
                            let id = chunk.get(x, y, z);
                            let Some(block) = facts.states.get(id as usize) else { break; };
                            let state = horizon_world::registry::BlockStateId(id);
                            if m::scan_block_is_filtered(
                                block.name.as_ref(),
                                block.classes.as_ref(),
                                y,
                                &settings,
                            ) {
                                y -= 1;
                                continue;
                            }
                            if facts.is_air(state) || block.fluid != Fluid::None {
                                break;
                            }
                            let vanilla = MAP_COLORS.get(usize::from(block.map_color)).copied().unwrap_or(0);
                            let base_color = m::scan_block_color(
                                block.name.as_ref(),
                                block.classes.as_ref(),
                                vanilla,
                                false,
                                0,
                                0,
                                0,
                                &settings,
                            );
                            if base_color == 0 {
                                break;
                            }
                            if wall_color.is_none() {
                                let wx = key.0 * 16 + x;
                                let wz = key.1 * 16 + z;
                                let (grass, foliage, water) = if settings.color_mode == 0 {
                                    let biome_id = chunk.biome(x, y, z);
                                    let biome = biomes.get(biome_id);
                                    (
                                        biomes.grass(biome_id, f64::from(wx), f64::from(wz)),
                                        biome.foliage,
                                        biome.water,
                                    )
                                } else {
                                    (0, 0, 0)
                                };
                                wall_color = Some(m::scan_block_color(
                                    block.name.as_ref(),
                                    block.classes.as_ref(),
                                    vanilla,
                                    false,
                                    grass,
                                    foliage,
                                    water,
                                    &settings,
                                ));
                            }
                            y -= 1;
                        }
                        if y == floor {
                            tile.color[next] = m::WALL | m::LAND | wall_color.unwrap_or(0x0030_3030);
                            tile.height[next] = cut_y as i16;
                            next += 1;
                            if started.elapsed() >= budget { break; }
                            continue;
                        }
                    }
                }

                // Chunk min_y is a valid block coordinate too; include it
                // rather than silently dropping a floor at the bottom edge.
                while y >= chunk.min_y() {
                    let id = chunk.get(x, y, z);
                    let Some(block) = facts.states.get(id as usize) else { y -= 1; continue; };
                    if m::scan_block_is_filtered(
                        block.name.as_ref(),
                        block.classes.as_ref(),
                        y,
                        &settings,
                    ) || facts.is_air(horizon_world::registry::BlockStateId(id)) {
                        y -= 1;
                        continue;
                    }
                    let vanilla = MAP_COLORS.get(usize::from(block.map_color)).copied().unwrap_or(0);
                    let base_color = m::scan_block_color(
                        block.name.as_ref(),
                        block.classes.as_ref(),
                        vanilla,
                        false,
                        0,
                        0,
                        0,
                        &settings,
                    );
                    if base_color == 0 {
                        y -= 1;
                        continue;
                    }
                    let wx = key.0 * 16 + x;
                    let wz = key.1 * 16 + z;
                    let fluid = block.fluid;
                    let (grass, foliage, water) = if settings.color_mode == 0 {
                        let biome_id = chunk.biome(x, y, z);
                        let biome = biomes.get(biome_id);
                        (
                            biomes.grass(biome_id, f64::from(wx), f64::from(wz)),
                            biome.foliage,
                            biome.water,
                        )
                    } else {
                        (0, 0, 0)
                    };
                    let exposed_water = fluid == Fluid::Water && block.sturdy_full >> 1 & 1 == 0;
                    let mut color = m::scan_block_color(
                        block.name.as_ref(),
                        block.classes.as_ref(),
                        vanilla,
                        exposed_water,
                        grass,
                        foliage,
                        water,
                        &settings,
                    );
                    let mut depth = 0u8;
                    if fluid != Fluid::None {
                        let mut below = y - 1;
                        while below >= chunk.min_y() {
                            let below_id = chunk.get(x, below, z);
                            let Some(below_block) = facts.states.get(below_id as usize) else { break; };
                            // Only contiguous blocks of the same fluid add
                            // depth. Water over lava (or vice versa) is not
                            // one continuous body for map shading.
                            if below_block.fluid != fluid { break; }
                            depth = depth.saturating_add(1);
                            below -= 1;
                        }
                        depth = depth.saturating_add(1);
                        if block.sturdy_full >> 1 & 1 == 0 && fluid == Fluid::Lava {
                            color = MAP_COLORS[4] & 0x00FF_FFFF;
                        }
                    }
                    tile.color[next] = if fluid == Fluid::Water && block.sturdy_full >> 1 & 1 == 0 {
                        m::WATER | color
                    } else { m::LAND | color };
                    tile.height[next] = y as i16;
                    tile.depth[next] = depth;
                    let wx = key.0 * 16 + x;
                    let wz = key.1 * 16 + z;
                    let above = game.world.light(wx, y + 1, wz);
                    let at_block = game.world.light(wx, y, wz);
                    let sky = (above >> 4).max(at_block >> 4) & 15;
                    let block = (above & 15).max(at_block & 15);
                    tile.light[next] = (sky << 4) | block;
                    break;
                }
                next += 1;
                // At least one column advances for an eligible chunk each
                // frame; subsequent chunks wait once the 2.5 ms budget expires.
                if started.elapsed() >= budget { break; }
            }
            m::with(|state| state.put_scan_progress(current_cut, key, revision, next, tile));
            if started.elapsed() >= budget {
                return;
            }
        }
    }
    m::with(|state| state.forget_far_scans((cx, cz), 64));
}

/// Capture the real biome at each loaded surface column. Biome IDs and all
/// four resolved colours are stored separately from terrain tiles. This reads
/// only chunks already present in the client world; it never requests/generates
/// chunks and has its own small frame budget.
fn scan_biomes(game: &Game<'_>, cut: m::Cut, player_x: f64, player_z: f64) {
    let facts = game.res.facts();
    let biomes = world_biomes!(game);
    let revision = game.world.revision;
    let (cx, cz) = ((player_x.floor() as i32) >> 4, (player_z.floor() as i32) >> 4);
    let mut chunks: Vec<_> = game.world.chunks.iter().collect();
    chunks.sort_by_key(|(key, _)| (key.0 - cx).abs().max((key.1 - cz).abs()));

    let started = Instant::now();
    let budget = Duration::from_micros(1800);
    for (key, chunk) in chunks {
        let key = *key;
        if !m::with(|state| state.wants_biome_scan(cut, key, revision, 5.0)) {
            continue;
        }
        if !m::with(|state| state.can_biome_scan(cut, key)) {
            continue;
        }
        // Do not cache a cut-height fallback before its terrain tile exists:
        // the terrain scanner may still be working through its frame budget.
        // Leave this chunk eligible so the biome scan retries next frame.
        let Some(heights) = m::with(|state| state.biome_sample_heights(cut, key)) else {
            continue;
        };
        // Resume at the first unprocessed column. A chunk is published only
        // when all 256 columns are complete, so map composition never sees a
        // half-old/half-new biome tile. The tile is moved through State rather
        // than cloned on every frame.
        let (mut next, mut tile) = m::with(|state| state.take_biome_progress(cut, key, revision));
        while next < 256 {
            let x = (next % 16) as i32;
            let z = (next / 16) as i32;
            let wx = key.0 * 16 + x;
            let wz = key.1 * 16 + z;
            // Sample the biome at the exact floor/surface height recorded
            // by this cut's terrain tile, not at the world's surface.
            let y = heights[next];
            if y >= chunk.min_y() {
                let id = chunk.biome(x, y, z);
                let biome = biomes.get(id);
                tile.biome[next] = id;
                tile.grass[next] = biomes.grass(id, f64::from(wx), f64::from(wz));
                tile.foliage[next] = biome.foliage;
                tile.dry_foliage[next] = biome.dry_foliage;
                tile.water[next] = biome.water;
            }
            next += 1;
            // Check per column, not after a whole chunk. At least one column
            // is advanced per eligible chunk per frame to prevent starvation.
            if started.elapsed() >= budget {
                break;
            }
        }
        m::with(|state| state.put_biome_progress(cut, key, revision, next, tile));
        if started.elapsed() >= budget {
            break;
        }
    }
    m::with(|state| state.forget_far_biome_scans((cx, cz), 16));
}

/// Player position shared by the minimap, world map and waypoint controls.
pub(super) fn here(game: &Game<'_>) -> Option<m::Here> {
    let player = game.native_player()?;
    Some(m::Here {
        pos: [player.x, player.y, player.z],
        dimension: player.dimension.to_owned(),
        yaw: player.yaw,
    })
}

/// Claim one of Horizon's map texture slots for a world-map tile.
fn slot_for(game: &mut Game<'_>, id: i32) -> Option<(usize, bool)> {
    if let Some(slot) = game.maps.slots.show(&id) {
        return Some((slot, false));
    }
    let (slot, old) = game.maps.slots.claim(id);
    if let Some(old) = old {
        m::with(|state| state.images.forget_id(old));
    }
    Some((slot, true))
}

/// Upload one 128x128 RGBA world-map tile into a claimed Horizon map slot.
fn upload_map_tile(game: &mut Game<'_>, slot: usize, rgba: Vec<u8>) -> bool {
    let sprite = format!("horizon/map{slot}");
    let Some(rect) = game.gui.atlas.sprites.get(&sprite).copied() else {
        return false;
    };
    game.map_patches.push(horizon_client::font::Patch {
        x: (rect.u0 * game.gui.atlas.width as f32).round() as u32,
        y: (rect.v0 * game.gui.atlas.height as f32).round() as u32,
        width: m::MINI as u32,
        height: m::MINI as u32,
        rgba,
    });
    true
}

/// Build only the visible map tiles, with a small per-frame budget.
fn upload_map_tiles(game: &mut Game<'_>) {
    let tiles = m::with(|state| {
        if state.screen_size[0] <= 0.0 || state.screen_size[1] <= 0.0 {
            return Vec::new();
        }
        state.begin_map_frame();
        let active = state.map_cut();
        let mut tiles = Vec::new();
        if active != m::Cut::Surface && state.settings().surface_above_caves {
            tiles.extend(state.map.tiles(state.screen_size, m::Cut::Surface, state.gui_scale));
        }
        tiles.extend(state.map.tiles(state.screen_size, active, state.gui_scale));
        tiles
    });
    if tiles.is_empty() {
        return;
    }

    let started = Instant::now();
    let mut budget = 6usize;
    for (key, _) in tiles {
        let id = m::with(|state| state.images.id(key));
        let Some((slot, fresh)) = slot_for(game, id) else {
            m::with(|state| state.images.slots.remove(&key));
            continue;
        };
        let (stamp, shown) = m::with(|state| {
            (state.tile_stamp(key), state.images.stamps.get(&key).copied())
        });
        if !fresh && shown == Some(stamp) {
            m::with(|state| {
                state.images.slots.insert(key, slot);
            });
            continue;
        }
        if budget == 0 || started.elapsed() > Duration::from_millis(4) {
            if fresh {
                m::with(|state| state.images.slots.remove(&key));
            }
            continue;
        }
        budget -= 1;
        let (image, whole) = m::with(|state| state.compose_tile(key));
        if upload_map_tile(game, slot, image) {
            m::with(|state| {
                if whole {
                    state.images.stamps.insert(key, stamp);
                } else {
                    state.images.stamps.remove(&key);
                }
                state.images.slots.insert(key, slot);
            });
        }
    }
}

/// Draw the portable Atlas UI using Horizon 0.7.8's native HUD primitives.
pub(super) fn paint(
    game: &Game<'_>,
    batch: &mut horizon_client::hud::HudBatch,
    draws: Vec<m::Draw>,
) {
    for draw in draws {
        match draw {
            m::Draw::Fill(rect, argb) => game.native_fill(batch, rect, argb),
            m::Draw::Text(text, at, rgb, shadow) => {
                let language = horizon_client::lang::code();
                let localized = atlas_localized_text(&text, &language);
                game.native_text(batch, &localized, at, rgb, shadow);
            }
            m::Draw::Quad(points, argb) => batch.fill_quad(&game.gui.atlas, points, argb),
            m::Draw::Item(item, at, size) => {
                let _ = game.native_item(batch, &item, at, size);
            }
            m::Draw::Skin(skin, dst) => {
                game.native_sprite(batch, &skin, [8.0, 8.0, 8.0, 8.0], dst);
                game.native_sprite(batch, &skin, [40.0, 8.0, 8.0, 8.0], dst);
            }
            m::Draw::Nine(_sprite, rect, argb) => {
                let [x, y, width, height] = rect;
                game.native_fill(batch, rect, argb);
                game.native_fill(batch, [x, y, width, 1.0], 0xFF808080);
                game.native_fill(batch, [x, y + height - 1.0, width, 1.0], 0xFF303030);
                game.native_fill(batch, [x, y, 1.0, height], 0xFF808080);
                game.native_fill(batch, [x + width - 1.0, y, 1.0, height], 0xFF303030);
            }
            m::Draw::Label(text, at, argb, scale, shadow) => {
                let start = batch.vertices.len();
                let [alpha, red, green, blue] = argb.to_be_bytes();
                let color = horizon_client::hud::rgba(red, green, blue, alpha);
                let text = horizon_client::text::Text::literal(text);
                batch.text_styled(&game.gui.atlas, &text, at[0], at[1], color, shadow);
                batch.scale_since(start, at[0], at[1], scale, scale);
            }
            m::Draw::ModImage(src, dst, tint) => {
                paint_map_image(
                    game,
                    batch,
                    horizon_client::hud::MINIMAP_SPRITE,
                    src,
                    dst,
                    tint,
                );
            }
            m::Draw::Image(slot, src, dst, tint) => {
                let sprite = format!("horizon/map{slot}");
                paint_map_image(game, batch, &sprite, src, dst, tint);
            }
        }
    }
}


/// Atlas owns its strings rather than changing Minecraft's selected language.
/// Horizon currently bundles these language families; regional Spanish codes
/// deliberately share the Spanish translation table.
pub(super) fn atlas_localized_text(text: &str, language: &str) -> String {
    const ES: &[(&str, &str)] = &[
        ("ATLAS", "JOURNEYMAP"), ("DAY", "DÍA"), ("NIGHT", "NOCHE"), ("WORLD MAP", "MAPA DEL MUNDO"), ("Mode", "Modo"), ("Light", "Luz"), ("Radar", "Radar"), ("Grid", "Cuad."), ("Info", "Info"), ("WP", "Puntos"), ("Me", "Yo"), ("Find", "Buscar"), ("Follow", "Seguir"), ("Undo", "Deshacer"),
        ("Dim", "Dim."), ("Draw", "Dibujar"), ("Waypoints", "Puntos de ruta"),
        ("Settings", "Ajustes"), ("Scale", "Escala"), ("Search", "Buscar"),
        ("Search...", "Buscar..."), ("Minimap", "Minimapa"), ("Position", "Posición"),
        ("Size", "Tamaño"), ("Shape", "Forma"), ("Rotate With Player", "Girar con jugador"),
        ("Blocks per Pixel", "Bloques por píxel"), ("Lighting", "Iluminación"),
        ("Cave Mode", "Modo cueva"), ("Layer Mode Height", "Altura de capa"),
        ("Block Color Mode", "Color de bloques"), ("Display Radar", "Mostrar radar"),
        ("Players", "Jugadores"), ("Mobs", "Criaturas"), ("Dropped Items", "Objetos"),
        ("Other Entities", "Otras entidades"), ("Coordinates", "Coordenadas"),
        ("Biome", "Bioma"), ("Surface Biome Colour Map", "Mapa de biomas de superficie"), ("Cave Biome Colour Map", "Mapa de biomas de cuevas"), ("Water Layer", "Capa de agua"), ("Time of Day", "Hora del día"), ("Facing", "Orientación"),
        ("Dimension", "Dimensión"), ("Light Level", "Nivel de luz"), ("Sky", "Cielo"), ("Block", "Bloque"), ("Clear", "Despejado"), ("Rain", "Lluvia"), ("Thunder", "Tormenta"),
        ("Share Map with Players", "Compartir mapa"), ("Use the Server's Map", "Usar mapa del servidor"),
        ("On-Map Waypoints", "Puntos de ruta en el mapa"), ("In-World Waypoints", "Puntos de ruta en el mundo"),
        ("Compass", "Brújula"), ("Name", "Nombre"), ("Colour", "Color"),
        ("Use my position", "Usar mi posición"), ("Visible", "Visible"),
        ("Save", "Guardar"), ("Cancel", "Cancelar"), ("Delete", "Eliminar"),
        ("Teleport (T)", "Teletransportar (T)"), ("Teleport requires operator permission", "El servidor requiere permisos de operador para teletransportar"), ("Cross-dimensional teleport is disabled in settings", "Activa el teletransporte entre dimensiones en los ajustes"), ("Add/Edit", "Añadir/Editar"),
        ("Share", "Compartir"), ("Enable", "Activar"), ("Disable", "Desactivar"),
        ("Done", "Listo"), ("Filter...", "Filtrar..."), ("Options", "Opciones"),
        ("Clear Set", "Vaciar grupo"), ("Enable All", "Activar todo"), ("Disable All", "Desactivar todo"),
        ("Back", "Atrás"), ("Prev", "Anterior"), ("Next", "Siguiente"),
        ("World/Server", "Mundo/Servidor"), ("Sub-World/Dimension", "Submundo/Dimensión"),
        ("Edit waypoint", "Editar punto de ruta"), ("New waypoint", "Nuevo punto de ruta"),
        ("No waypoints here. Press B in the game or on the world map.", "No hay puntos de ruta. Pulsa B en el juego o en el mapa."),
        ("other dimension", "otra dimensión"), ("deathpoint", "punto de muerte"),
        ("temporary", "temporal"), ("disabled", "desactivado"),
        ("Use my position", "Usar mi posición"), ("Visible: No", "Visible: No"),
        ("Visible: Yes", "Visible: Sí"), ("Enter save  -  Tab next field  -  Esc cancel", "Enter guardar  -  Tab siguiente campo  -  Esc cancelar"),
        ("No waypoints here", "No hay puntos de ruta"), ("Click to edit", "Pulsa para editar"),
        ("Drag to draw, right drag to erase, Z to undo, D to stop drawing", "Arrastra para dibujar, clic derecho para borrar, Z deshacer, D terminar"),
        ("Drag to move, tap +/- or [ / ] to zoom, B for a waypoint here, Space to centre, D to draw", "Arrastra para mover, +/- zoom, B crear punto, Espacio centrar, D dibujar"),
    ];
    const ZH: &[(&str, &str)] = &[
        ("ATLAS", "JOURNEYMAP"), ("DAY", "白天"), ("NIGHT", "夜晚"), ("WORLD MAP", "世界地图"), ("Mode", "模式"), ("Dim", "维度"), ("Light", "光照"), ("Radar", "雷达"), ("Grid", "网格"), ("Info", "信息"), ("WP", "路径点"), ("Me", "我"), ("Find", "查找"), ("Follow", "跟随"), ("Undo", "撤销"),
        ("Draw", "绘制"), ("Waypoints", "路径点"), ("Settings", "设置"), ("Scale", "比例"),
        ("Search", "搜索"), ("Search...", "搜索..."), ("Minimap", "小地图"), ("Position", "位置"),
        ("Size", "大小"), ("Shape", "形状"), ("Rotate With Player", "随玩家旋转"),
        ("Blocks per Pixel", "每像素方块数"), ("Lighting", "光照"), ("Cave Mode", "洞穴模式"),
        ("Layer Mode Height", "层模式高度"), ("Block Color Mode", "方块颜色模式"),
        ("Display Radar", "显示雷达"), ("Players", "玩家"), ("Mobs", "生物"),
        ("Dropped Items", "掉落物"), ("Other Entities", "其他实体"), ("Coordinates", "坐标"),
        ("Biome", "生物群系"), ("Surface Biome Colour Map", "地表生物群系地图"), ("Cave Biome Colour Map", "洞穴生物群系地图"), ("Water Layer", "水层"), ("Time of Day", "时间"), ("Facing", "朝向"),
        ("Dimension", "维度"), ("Light Level", "亮度"), ("Chunk", "区块"), ("Weather", "天气"), ("Sky", "天空"), ("Block", "方块"), ("Clear", "晴朗"), ("Rain", "下雨"), ("Thunder", "雷暴"), ("Share Map with Players", "与玩家共享地图"),
        ("Use the Server's Map", "使用服务器地图"), ("On-Map Waypoints", "地图路径点"),
        ("In-World Waypoints", "世界路径点"), ("Compass", "指南针"), ("Name", "名称"),
        ("Colour", "颜色"), ("Use my position", "使用我的位置"), ("Visible", "可见"),
        ("Save", "保存"), ("Cancel", "取消"), ("Delete", "删除"), ("Teleport (T)", "传送 (T)"), ("Teleport requires operator permission", "需要服务器管理员权限才能传送"), ("Cross-dimensional teleport is disabled in settings", "请在设置中启用跨维度传送"),
        ("Add/Edit", "添加/编辑"), ("Share", "分享"), ("Enable", "启用"), ("Disable", "禁用"),
        ("Done", "完成"), ("Filter...", "筛选..."), ("Options", "选项"), ("Clear Set", "清空组"),
        ("Enable All", "全部启用"), ("Disable All", "全部禁用"), ("Back", "返回"),
        ("Prev", "上一页"), ("Next", "下一页"), ("World/Server", "世界/服务器"),
        ("Sub-World/Dimension", "子世界/维度"), ("Edit waypoint", "编辑路径点"),
        ("New waypoint", "新建路径点"), ("other dimension", "其他维度"), ("deathpoint", "死亡点"),
        ("temporary", "临时"), ("disabled", "已禁用"), ("Visible: No", "可见：否"),
        ("Visible: Yes", "可见：是"), ("Click to edit", "点击编辑"),
        ("No waypoints here. Press B in the game or on the world map.", "此处没有路径点。在游戏或世界地图中按 B 创建。"),
        ("Drag to draw, right drag to erase, Z to undo, D to stop drawing", "拖动绘制，右键拖动擦除，Z 撤销，D 停止绘制"),
        ("Drag to move, tap +/- or [ / ] to zoom, B for a waypoint here, Space to centre, D to draw", "拖动移动，+/- 缩放，B 创建路径点，空格居中，D 绘制"),
    ];
    const RU: &[(&str, &str)] = &[
        ("ATLAS", "JOURNEYMAP"), ("DAY", "ДЕНЬ"), ("NIGHT", "НОЧЬ"), ("WORLD MAP", "КАРТА МИРА"), ("Mode", "Режим"),
        ("Dim", "Измерение"), ("Light", "Свет"), ("Radar", "Радар"), ("Grid", "Сетка"), ("Info", "Инфо"), ("WP", "Метки"), ("Me", "Я"), ("Find", "Найти"), ("Follow", "Следовать"), ("Undo", "Отмена"), ("Draw", "Рисование"), ("Waypoints", "Метки"),
        ("Settings", "Настройки"), ("Scale", "Масштаб"), ("Search", "Поиск"),
        ("Search...", "Поиск..."), ("Minimap", "Мини-карта"), ("Position", "Положение"),
        ("Size", "Размер"), ("Shape", "Форма"), ("Rotate With Player", "Поворот за игроком"),
        ("Blocks per Pixel", "Блоков на пиксель"), ("Lighting", "Освещение"),
        ("Cave Mode", "Режим пещер"), ("Layer Mode Height", "Высота слоя"),
        ("Block Color Mode", "Цвет блоков"), ("Display Radar", "Показывать радар"),
        ("Players", "Игроки"), ("Mobs", "Мобы"), ("Dropped Items", "Предметы"),
        ("Other Entities", "Другие сущности"), ("Coordinates", "Координаты"),
        ("Biome", "Биом"), ("Surface Biome Colour Map", "Карта биомов поверхности"), ("Cave Biome Colour Map", "Карта биомов пещер"), ("Water Layer", "Слой воды"), ("Time of Day", "Время суток"), ("Facing", "Направление"),
        ("Dimension", "Измерение"), ("Light Level", "Уровень света"), ("Chunk", "Чанк"), ("Weather", "Погода"), ("Sky", "Небо"), ("Block", "Блок"), ("Clear", "Ясно"), ("Rain", "Дождь"), ("Thunder", "Гроза"),
        ("Share Map with Players", "Делиться картой"), ("Use the Server's Map", "Карта сервера"),
        ("On-Map Waypoints", "Метки на карте"), ("In-World Waypoints", "Метки в мире"),
        ("Compass", "Компас"), ("Name", "Название"), ("Colour", "Цвет"),
        ("Use my position", "Моя позиция"), ("Visible", "Видимость"), ("Save", "Сохранить"),
        ("Cancel", "Отмена"), ("Delete", "Удалить"), ("Teleport (T)", "Телепорт (T)"), ("Teleport requires operator permission", "Для телепортации нужны права оператора"), ("Cross-dimensional teleport is disabled in settings", "Включите телепортацию между измерениями в настройках"),
        ("Add/Edit", "Добавить/изменить"), ("Share", "Поделиться"), ("Enable", "Включить"),
        ("Disable", "Выключить"), ("Done", "Готово"), ("Filter...", "Фильтр..."),
        ("Options", "Параметры"), ("Clear Set", "Очистить набор"), ("Enable All", "Включить все"),
        ("Disable All", "Выключить все"), ("Back", "Назад"), ("Prev", "Назад"), ("Next", "Далее"),
        ("World/Server", "Мир/Сервер"), ("Sub-World/Dimension", "Подмир/измерение"),
        ("Edit waypoint", "Изменить метку"), ("New waypoint", "Новая метка"),
        ("other dimension", "другое измерение"), ("deathpoint", "точка смерти"),
        ("temporary", "временная"), ("disabled", "отключено"), ("Visible: No", "Видимость: нет"),
        ("Visible: Yes", "Видимость: да"), ("Click to edit", "Нажмите для изменения"),
        ("No waypoints here. Press B in the game or on the world map.", "Здесь нет меток. Нажмите B в игре или на карте."),
        ("Drag to draw, right drag to erase, Z to undo, D to stop drawing", "Перетаскивайте для рисования, правая кнопка — стереть, Z — отмена, D — стоп"),
        ("Drag to move, tap +/- or [ / ] to zoom, B for a waypoint here, Space to centre, D to draw", "Перетаскивайте карту, +/- масштаб, B — метка, пробел — центр, D — рисование"),
    ];
    const PL: &[(&str, &str)] = &[
        ("ATLAS", "JOURNEYMAP"), ("DAY", "DZIEŃ"), ("NIGHT", "NOC"), ("WORLD MAP", "MAPA ŚWIATA"), ("Mode", "Tryb"), ("Dim", "Wymiar"), ("Light", "Światło"), ("Radar", "Radar"), ("Grid", "Siatka"), ("Info", "Info"), ("WP", "Punkty"), ("Me", "Ja"), ("Find", "Szukaj"), ("Follow", "Podążaj"), ("Undo", "Cofnij"),
        ("Draw", "Rysuj"), ("Waypoints", "Punkty trasy"), ("Settings", "Ustawienia"),
        ("Scale", "Skala"), ("Search", "Szukaj"), ("Search...", "Szukaj..."), ("Minimap", "Minimapa"),
        ("Position", "Pozycja"), ("Size", "Rozmiar"), ("Shape", "Kształt"),
        ("Rotate With Player", "Obracaj z graczem"), ("Blocks per Pixel", "Bloków na piksel"),
        ("Lighting", "Oświetlenie"), ("Cave Mode", "Tryb jaskiń"), ("Layer Mode Height", "Wysokość warstwy"),
        ("Block Color Mode", "Kolor bloków"), ("Display Radar", "Pokaż radar"), ("Players", "Gracze"),
        ("Mobs", "Moby"), ("Dropped Items", "Upuszczone przedmioty"), ("Other Entities", "Inne byty"),
        ("Coordinates", "Współrzędne"), ("Biome", "Biom"), ("Time of Day", "Pora dnia"),
        ("Facing", "Kierunek"), ("Dimension", "Wymiar"), ("Light Level", "Poziom światła"),
        ("Share Map with Players", "Udostępniaj mapę"), ("Use the Server's Map", "Użyj mapy serwera"),
        ("On-Map Waypoints", "Punkty na mapie"), ("In-World Waypoints", "Punkty w świecie"),
        ("Compass", "Kompas"), ("Name", "Nazwa"), ("Colour", "Kolor"), ("Use my position", "Użyj mojej pozycji"),
        ("Visible", "Widoczność"), ("Save", "Zapisz"), ("Cancel", "Anuluj"), ("Delete", "Usuń"),
        ("Teleport (T)", "Teleportuj (T)"), ("Teleport requires operator permission", "Teleport wymaga uprawnień operatora"), ("Cross-dimensional teleport is disabled in settings", "Włącz teleportację między wymiarami w ustawieniach"), ("Add/Edit", "Dodaj/Edytuj"), ("Share", "Udostępnij"),
        ("Enable", "Włącz"), ("Disable", "Wyłącz"), ("Done", "Gotowe"), ("Filter...", "Filtruj..."),
        ("Options", "Opcje"), ("Clear Set", "Wyczyść zestaw"), ("Enable All", "Włącz wszystko"),
        ("Disable All", "Wyłącz wszystko"), ("Back", "Wstecz"), ("Prev", "Poprzednia"),
        ("Next", "Następna"), ("World/Server", "Świat/Serwer"), ("Sub-World/Dimension", "Podświat/Wymiar"),
        ("Edit waypoint", "Edytuj punkt"), ("New waypoint", "Nowy punkt"), ("other dimension", "inny wymiar"),
        ("deathpoint", "punkt śmierci"), ("temporary", "tymczasowy"), ("disabled", "wyłączony"),
        ("Visible: No", "Widoczność: nie"), ("Visible: Yes", "Widoczność: tak"),
        ("Click to edit", "Kliknij, aby edytować"),
        ("No waypoints here. Press B in the game or on the world map.", "Brak punktów. Naciśnij B w grze lub na mapie."),
        ("Drag to draw, right drag to erase, Z to undo, D to stop drawing", "Przeciągnij, aby rysować; prawy przycisk usuwa; Z cofa; D kończy"),
        ("Drag to move, tap +/- or [ / ] to zoom, B for a waypoint here, Space to centre, D to draw", "Przeciągnij mapę, +/- powiększa, B dodaje punkt, spacja centruje, D rysuje"),
    ];
    const UK: &[(&str, &str)] = &[
        ("ATLAS", "JOURNEYMAP"), ("DAY", "ДЕНЬ"), ("NIGHT", "НІЧ"), ("WORLD MAP", "МАПА СВІТУ"), ("Mode", "Режим"),
        ("Dim", "Вимір"), ("Light", "Світло"), ("Radar", "Радар"), ("Grid", "Сітка"), ("Info", "Інфо"), ("WP", "Точки"), ("Me", "Я"), ("Find", "Знайти"), ("Follow", "Слідувати"), ("Undo", "Скасувати"), ("Draw", "Малювання"), ("Waypoints", "Точки маршруту"),
        ("Settings", "Налаштування"), ("Scale", "Масштаб"), ("Search", "Пошук"),
        ("Search...", "Пошук..."), ("Minimap", "Мінімапа"), ("Position", "Позиція"),
        ("Size", "Розмір"), ("Shape", "Форма"), ("Rotate With Player", "Обертати з гравцем"),
        ("Blocks per Pixel", "Блоків на піксель"), ("Lighting", "Освітлення"),
        ("Cave Mode", "Режим печер"), ("Layer Mode Height", "Висота шару"),
        ("Block Color Mode", "Колір блоків"), ("Display Radar", "Показувати радар"),
        ("Players", "Гравці"), ("Mobs", "Моби"), ("Dropped Items", "Викинуті предмети"),
        ("Other Entities", "Інші сутності"), ("Coordinates", "Координати"), ("Biome", "Біом"),
        ("Time of Day", "Час доби"), ("Facing", "Напрямок"), ("Dimension", "Вимір"),
        ("Light Level", "Рівень світла"), ("Share Map with Players", "Ділитися мапою"),
        ("Use the Server's Map", "Мапа сервера"), ("On-Map Waypoints", "Точки на мапі"),
        ("In-World Waypoints", "Точки у світі"), ("Compass", "Компас"), ("Name", "Назва"),
        ("Colour", "Колір"), ("Use my position", "Моя позиція"), ("Visible", "Видимість"),
        ("Save", "Зберегти"), ("Cancel", "Скасувати"), ("Delete", "Видалити"),
        ("Teleport (T)", "Телепортувати (T)"), ("Teleport requires operator permission", "Для телепортації потрібні права оператора"), ("Cross-dimensional teleport is disabled in settings", "Увімкніть телепортацію між вимірами в налаштуваннях"), ("Add/Edit", "Додати/Змінити"),
        ("Share", "Поділитися"), ("Enable", "Увімкнути"), ("Disable", "Вимкнути"),
        ("Done", "Готово"), ("Filter...", "Фільтр..."), ("Options", "Параметри"),
        ("Clear Set", "Очистити набір"), ("Enable All", "Увімкнути все"), ("Disable All", "Вимкнути все"),
        ("Back", "Назад"), ("Prev", "Попередня"), ("Next", "Наступна"),
        ("World/Server", "Світ/Сервер"), ("Sub-World/Dimension", "Підсвіт/Вимір"),
        ("Edit waypoint", "Редагувати точку"), ("New waypoint", "Нова точка"),
        ("other dimension", "інший вимір"), ("deathpoint", "точка смерті"),
        ("temporary", "тимчасова"), ("disabled", "вимкнено"), ("Visible: No", "Видимість: ні"),
        ("Visible: Yes", "Видимість: так"), ("Click to edit", "Натисніть для редагування"),
        ("No waypoints here. Press B in the game or on the world map.", "Тут немає точок. Натисніть B у грі або на мапі."),
        ("Drag to draw, right drag to erase, Z to undo, D to stop drawing", "Перетягуйте для малювання, права кнопка стирає, Z скасовує, D завершує"),
        ("Drag to move, tap +/- or [ / ] to zoom, B for a waypoint here, Space to centre, D to draw", "Перетягуйте мапу, +/- масштаб, B — точка, пробіл — центр, D — малювання"),
    ];
    const TR: &[(&str, &str)] = &[
        ("ATLAS", "JOURNEYMAP"), ("DAY", "GÜNDÜZ"), ("NIGHT", "GECE"), ("WORLD MAP", "DÜNYA HARİTASI"), ("Mode", "Mod"),
        ("Dim", "Boyut"), ("Light", "Işık"), ("Radar", "Radar"), ("Grid", "Izgara"), ("Info", "Bilgi"), ("WP", "İşaret"), ("Me", "Ben"), ("Find", "Bul"), ("Follow", "Takip"), ("Undo", "Geri al"), ("Draw", "Çiz"), ("Waypoints", "İşaretçiler"),
        ("Settings", "Ayarlar"), ("Scale", "Ölçek"), ("Search", "Ara"), ("Search...", "Ara..."),
        ("Minimap", "Mini harita"), ("Position", "Konum"), ("Size", "Boyut"), ("Shape", "Şekil"),
        ("Rotate With Player", "Oyuncuyla döndür"), ("Blocks per Pixel", "Piksel başına blok"),
        ("Lighting", "Aydınlatma"), ("Cave Mode", "Mağara modu"), ("Layer Mode Height", "Katman yüksekliği"),
        ("Block Color Mode", "Blok renk modu"), ("Display Radar", "Radarı göster"), ("Players", "Oyuncular"),
        ("Mobs", "Yaratıklar"), ("Dropped Items", "Düşen eşyalar"), ("Other Entities", "Diğer varlıklar"),
        ("Coordinates", "Koordinatlar"), ("Biome", "Biyom"), ("Time of Day", "Günün saati"),
        ("Facing", "Yön"), ("Dimension", "Boyut"), ("Light Level", "Işık seviyesi"),
        ("Share Map with Players", "Haritayı paylaş"), ("Use the Server's Map", "Sunucu haritasını kullan"),
        ("On-Map Waypoints", "Haritadaki işaretçiler"), ("In-World Waypoints", "Dünyadaki işaretçiler"),
        ("Compass", "Pusula"), ("Name", "Ad"), ("Colour", "Renk"), ("Use my position", "Konumumu kullan"),
        ("Visible", "Görünür"), ("Save", "Kaydet"), ("Cancel", "İptal"), ("Delete", "Sil"),
        ("Teleport (T)", "Işınlan (T)"), ("Teleport requires operator permission", "Işınlanmak için operatör izni gerekir"), ("Cross-dimensional teleport is disabled in settings", "Ayarlardan boyutlar arası ışınlanmayı etkinleştirin"), ("Add/Edit", "Ekle/Düzenle"), ("Share", "Paylaş"),
        ("Enable", "Etkinleştir"), ("Disable", "Devre dışı bırak"), ("Done", "Bitti"),
        ("Filter...", "Filtrele..."), ("Options", "Seçenekler"), ("Clear Set", "Grubu temizle"),
        ("Enable All", "Tümünü etkinleştir"), ("Disable All", "Tümünü devre dışı bırak"),
        ("Back", "Geri"), ("Prev", "Önceki"), ("Next", "Sonraki"), ("World/Server", "Dünya/Sunucu"),
        ("Sub-World/Dimension", "Alt dünya/Boyut"), ("Edit waypoint", "İşaretçiyi düzenle"),
        ("New waypoint", "Yeni işaretçi"), ("other dimension", "diğer boyut"), ("deathpoint", "ölüm noktası"),
        ("temporary", "geçici"), ("disabled", "devre dışı"), ("Visible: No", "Görünür: Hayır"),
        ("Visible: Yes", "Görünür: Evet"), ("Click to edit", "Düzenlemek için tıkla"),
        ("No waypoints here. Press B in the game or on the world map.", "Burada işaretçi yok. Oyunda veya haritada B'ye bas."),
        ("Drag to draw, right drag to erase, Z to undo, D to stop drawing", "Çizmek için sürükle, silmek için sağ sürükle, Z geri alır, D bitirir"),
        ("Drag to move, tap +/- or [ / ] to zoom, B for a waypoint here, Space to centre, D to draw", "Haritayı sürükle, +/- yakınlaştır, B işaretçi ekler, Space ortalar, D çizer"),
    ];

    let language = if language.starts_with("es_") { "es_es" } else { language };
    const ES_EXTRA: &[(&str, &str)] = &[
        ("Minimap Settings", "Ajustes del minimapa"), ("View Settings", "Ajustes de vista"),
        ("Block Map Settings", "Ajustes del mapa de bloques"), ("Entity Radar Settings", "Ajustes del radar"),
        ("Overlay Settings", "Ajustes de superposición"), ("Information Settings", "Ajustes de información"),
        ("Waypoint Settings", "Ajustes de puntos de ruta"), ("Miscellaneous Settings", "Otros ajustes"),
        ("Opacity", "Opacidad"), ("Frame Style", "Estilo del marco"), ("Frame Color", "Color del marco"),
        ("Center When Enlarged", "Centrar al ampliar"), ("Hide When Under Screen", "Ocultar bajo pantallas"),
        ("Auto Cave Mode", "Modo cueva automático"), ("Terrain Slopes", "Pendientes del terreno"),
        ("Block Transparency", "Transparencia de bloques"), ("Show Flowers", "Mostrar flores"),
        ("Display Icons", "Mostrar iconos"), ("Display Names", "Mostrar nombres"),
        ("Chunk Grid", "Cuadrícula de chunks"), ("Light Overlay", "Superposición de luz"),
        ("Slime Chunks", "Chunks de slime"), ("Portal Highlights", "Resaltar portales"),
        ("New Chunks", "Chunks nuevos"), ("Old Chunks", "Chunks antiguos"),
        ("Waypoint Beacons", "Balizas de puntos"), ("Cross-Dimensional TP", "Teletransporte entre dimensiones"),
        ("Hide Waypoint Coordinates", "Ocultar coordenadas"), ("Compass Scale", "Escala de brújula"),
    ];
    const ZH_EXTRA: &[(&str, &str)] = &[
        ("Minimap Settings", "小地图设置"), ("View Settings", "视图设置"), ("Block Map Settings", "方块地图设置"),
        ("Entity Radar Settings", "实体雷达设置"), ("Overlay Settings", "叠加层设置"),
        ("Information Settings", "信息设置"), ("Waypoint Settings", "路径点设置"), ("Miscellaneous Settings", "其他设置"),
        ("Opacity", "不透明度"), ("Frame Style", "边框样式"), ("Frame Color", "边框颜色"),
        ("Center When Enlarged", "放大时居中"), ("Hide When Under Screen", "界面打开时隐藏"),
        ("Auto Cave Mode", "自动洞穴模式"), ("Terrain Slopes", "地形坡度"), ("Block Transparency", "方块透明度"),
        ("Show Flowers", "显示花朵"), ("Display Icons", "显示图标"), ("Display Names", "显示名称"),
        ("Chunk Grid", "区块网格"), ("Light Overlay", "光照覆盖"), ("Slime Chunks", "史莱姆区块"),
        ("Portal Highlights", "突出显示传送门"), ("New Chunks", "新区块"), ("Old Chunks", "旧区块"),
        ("Waypoint Beacons", "路径点信标"), ("Cross-Dimensional TP", "跨维度传送"),
        ("Hide Waypoint Coordinates", "隐藏路径点坐标"), ("Compass Scale", "指南针大小"),
    ];
    const RU_EXTRA: &[(&str, &str)] = &[
        ("Minimap Settings", "Настройки мини-карты"), ("View Settings", "Настройки отображения"),
        ("Block Map Settings", "Настройки карты блоков"), ("Entity Radar Settings", "Настройки радара"),
        ("Overlay Settings", "Настройки слоёв"), ("Information Settings", "Настройки информации"),
        ("Waypoint Settings", "Настройки меток"), ("Miscellaneous Settings", "Прочие настройки"),
        ("Opacity", "Непрозрачность"), ("Frame Style", "Стиль рамки"), ("Frame Color", "Цвет рамки"),
        ("Center When Enlarged", "Центрировать при увеличении"), ("Hide When Under Screen", "Скрывать под экранами"),
        ("Auto Cave Mode", "Авто режим пещер"), ("Terrain Slopes", "Уклоны местности"),
        ("Block Transparency", "Прозрачность блоков"), ("Show Flowers", "Показывать цветы"),
        ("Display Icons", "Показывать значки"), ("Display Names", "Показывать имена"),
        ("Chunk Grid", "Сетка чанков"), ("Light Overlay", "Слой освещения"), ("Slime Chunks", "Слайм-чанки"),
        ("Portal Highlights", "Подсветка порталов"), ("New Chunks", "Новые чанки"), ("Old Chunks", "Старые чанки"),
        ("Waypoint Beacons", "Маяки меток"), ("Cross-Dimensional TP", "Телепорт между измерениями"),
        ("Hide Waypoint Coordinates", "Скрывать координаты меток"), ("Compass Scale", "Размер компаса"),
    ];
    const PL_EXTRA: &[(&str, &str)] = &[
        ("Minimap Settings", "Ustawienia minimapy"), ("View Settings", "Ustawienia widoku"),
        ("Block Map Settings", "Ustawienia mapy bloków"), ("Entity Radar Settings", "Ustawienia radaru"),
        ("Overlay Settings", "Ustawienia nakładki"), ("Information Settings", "Ustawienia informacji"),
        ("Waypoint Settings", "Ustawienia punktów"), ("Miscellaneous Settings", "Pozostałe ustawienia"),
        ("Opacity", "Nieprzezroczystość"), ("Frame Style", "Styl ramki"), ("Frame Color", "Kolor ramki"),
        ("Center When Enlarged", "Wyśrodkuj po powiększeniu"), ("Hide When Under Screen", "Ukryj pod ekranami"),
        ("Auto Cave Mode", "Automatyczny tryb jaskiń"), ("Terrain Slopes", "Nachylenie terenu"),
        ("Block Transparency", "Przezroczystość bloków"), ("Show Flowers", "Pokaż kwiaty"),
        ("Display Icons", "Pokaż ikony"), ("Display Names", "Pokaż nazwy"), ("Chunk Grid", "Siatka chunków"),
        ("Light Overlay", "Nakładka światła"), ("Slime Chunks", "Chunki slime"), ("Portal Highlights", "Podświetlenie portali"),
        ("New Chunks", "Nowe chunki"), ("Old Chunks", "Stare chunki"), ("Waypoint Beacons", "Latarnie punktów"),
        ("Cross-Dimensional TP", "Teleportacja między wymiarami"), ("Hide Waypoint Coordinates", "Ukryj współrzędne punktów"),
        ("Compass Scale", "Skala kompasu"),
    ];
    const UK_EXTRA: &[(&str, &str)] = &[
        ("Minimap Settings", "Налаштування мінімапи"), ("View Settings", "Налаштування вигляду"),
        ("Block Map Settings", "Налаштування мапи блоків"), ("Entity Radar Settings", "Налаштування радара"),
        ("Overlay Settings", "Налаштування накладання"), ("Information Settings", "Налаштування інформації"),
        ("Waypoint Settings", "Налаштування точок"), ("Miscellaneous Settings", "Інші налаштування"),
        ("Opacity", "Непрозорість"), ("Frame Style", "Стиль рамки"), ("Frame Color", "Колір рамки"),
        ("Center When Enlarged", "Центрувати при збільшенні"), ("Hide When Under Screen", "Ховати під екранами"),
        ("Auto Cave Mode", "Автоматичний режим печер"), ("Terrain Slopes", "Схили місцевості"),
        ("Block Transparency", "Прозорість блоків"), ("Show Flowers", "Показувати квіти"),
        ("Display Icons", "Показувати значки"), ("Display Names", "Показувати імена"),
        ("Chunk Grid", "Сітка чанків"), ("Light Overlay", "Шар освітлення"), ("Slime Chunks", "Слайм-чанки"),
        ("Portal Highlights", "Підсвічування порталів"), ("New Chunks", "Нові чанки"), ("Old Chunks", "Старі чанки"),
        ("Waypoint Beacons", "Маяки точок"), ("Cross-Dimensional TP", "Телепортація між вимірами"),
        ("Hide Waypoint Coordinates", "Ховати координати точок"), ("Compass Scale", "Розмір компаса"),
    ];
    const TR_EXTRA: &[(&str, &str)] = &[
        ("Minimap Settings", "Mini harita ayarları"), ("View Settings", "Görünüm ayarları"),
        ("Block Map Settings", "Blok haritası ayarları"), ("Entity Radar Settings", "Varlık radarı ayarları"),
        ("Overlay Settings", "Katman ayarları"), ("Information Settings", "Bilgi ayarları"),
        ("Waypoint Settings", "İşaretçi ayarları"), ("Miscellaneous Settings", "Diğer ayarlar"),
        ("Opacity", "Opaklık"), ("Frame Style", "Çerçeve stili"), ("Frame Color", "Çerçeve rengi"),
        ("Center When Enlarged", "Büyütülünce ortala"), ("Hide When Under Screen", "Ekranların altında gizle"),
        ("Auto Cave Mode", "Otomatik mağara modu"), ("Terrain Slopes", "Arazi eğimleri"),
        ("Block Transparency", "Blok saydamlığı"), ("Show Flowers", "Çiçekleri göster"),
        ("Display Icons", "Simgeleri göster"), ("Display Names", "Adları göster"), ("Chunk Grid", "Chunk ızgarası"),
        ("Light Overlay", "Işık katmanı"), ("Slime Chunks", "Slime chunkları"), ("Portal Highlights", "Portalları vurgula"),
        ("New Chunks", "Yeni chunklar"), ("Old Chunks", "Eski chunklar"), ("Waypoint Beacons", "İşaretçi ışınları"),
        ("Cross-Dimensional TP", "Boyutlar arası ışınlanma"), ("Hide Waypoint Coordinates", "İşaretçi koordinatlarını gizle"),
        ("Compass Scale", "Pusula boyutu"),
    ];
    const ES_MORE: &[(&str, &str)] = &[
        ("Cave Mode Zoom In", "Zoom del modo cueva"), ("Zoom Level When Enlarged", "Zoom al ampliar"),
        ("Undiscovered Opacity", "Opacidad de zonas no exploradas"), ("Keep Rotation When Enlarged", "Mantener rotación al ampliar"),
        ("Toggled Enlarged Minimap", "Alternar minimapa ampliado"), ("Minimap FPS Limiter", "Límite de FPS del minimapa"),
        ("Minimap Shows the Map's Dimension", "El minimapa muestra la dimensión del mapa"), ("Minimap FPS Limit", "Límite de FPS del minimapa"),
        ("Cave Mode in the Nether", "Modo cueva en el Nether"), ("Cave Mode Depth", "Profundidad del modo cueva"),
        ("Cave Mode Toggle Timer", "Tiempo para alternar modo cueva"), ("Terrain Depth", "Profundidad del terreno"),
        ("Show Grass and Plants", "Mostrar hierba y plantas"), ("Show Tree Leaves", "Mostrar hojas de árboles"),
        ("Display Stained Glass", "Mostrar cristal tintado"), ("Transparent Obsidian Roof", "Techo de obsidiana transparente"),
        ("Obsidian Roof Y", "Altura Y del techo de obsidiana"), ("Entity Dot Size", "Tamaño del punto de entidad"),
        ("Entity Icon Scale", "Escala del icono de entidad"), ("Entity Number", "Cantidad de entidades"),
        ("Entity Height Limit", "Límite de altura de entidades"), ("Show Entity Depth", "Mostrar profundidad de entidades"),
        ("Min Y Distance For Depth Fade", "Distancia Y mínima para atenuar profundidad"), ("Display Entity Height", "Mostrar altura de entidades"),
        ("Main Entity As", "Entidad principal como"), ("Arrow Scale", "Escala de flecha"), ("Arrow Color", "Color de flecha"),
        ("Arrow Opacity", "Opacidad de flecha"), ("Hide Invisible Entities", "Ocultar entidades invisibles"),
        ("Chunk Grid Line Width", "Grosor de líneas de cuadrícula"), ("Light Overlay Below Level", "Superponer luz bajo nivel"),
        ("Server View Distance", "Distancia de visión del servidor"), ("Chunk", "Chunk"), ("Weather", "Clima"),
        ("Info Display Background Opacity", "Opacidad del fondo informativo"), ("Info Text Alignment", "Alineación del texto informativo"),
        ("Map Sharing Rate", "Velocidad de compartir mapa"), ("Server Map Folder", "Carpeta del mapa del servidor"),
        ("UI Scale", "Escala de interfaz"), ("In-World Waypoint Icon Scale", "Escala del icono de punto en el mundo"),
        ("Waypoint Name Text Scale", "Escala del texto del nombre"), ("Waypoint Distance Text Scale", "Escala del texto de distancia"),
        ("Distance to WP", "Distancia al punto"), ("Waypoint Distance In Menu", "Distancia al punto en el menú"),
        ("WP Name Above Distance", "Nombre del punto sobre la distancia"), ("WP Dist. Vertic. Angle", "Ángulo vertical de distancia"),
        ("WP Dist. Horis. Angle", "Ángulo horizontal de distancia"), ("Render All Waypoint Sets", "Mostrar todos los grupos de puntos"),
        ("Deathpoints", "Puntos de muerte"), ("Keep Old Deathpoints", "Conservar puntos de muerte anteriores"),
        ("Delete Reached Deathpoints", "Eliminar puntos de muerte alcanzados"), ("Overworld Waypoints in Nether", "Puntos del Overworld en el Nether"),
        ("New Waypoints to Bottom", "Puntos nuevos al final"), ("Max WP Render Dist.", "Distancia máxima de puntos"),
        ("Waypoint Beacon Distance Min", "Distancia mínima de baliza"), ("Min WP Render Dist.", "Distancia mínima de puntos"),
        ("Convert Distance to KM at", "Convertir distancia a km desde"), ("Waypoint Distance Precision", "Precisión de distancia"),
        ("Waypoint Opacity in World", "Opacidad de puntos en el mundo"), ("Waypoint Opacity on Map", "Opacidad de puntos en el mapa"),
        ("On-Map Waypoint Scale", "Escala de puntos en el mapa"), ("North Compass Color", "Color norte de brújula"),
    ];
    const ZH_MORE: &[(&str, &str)] = &[
        ("Cave Mode Zoom In", "洞穴模式放大"), ("Zoom Level When Enlarged", "放大时的缩放级别"),
        ("Undiscovered Opacity", "未探索区域透明度"), ("Keep Rotation When Enlarged", "放大时保持旋转"),
        ("Toggled Enlarged Minimap", "切换放大小地图"), ("Minimap FPS Limiter", "小地图帧率限制"),
        ("Minimap Shows the Map's Dimension", "小地图显示当前地图维度"), ("Minimap FPS Limit", "小地图帧率上限"),
        ("Cave Mode in the Nether", "下界洞穴模式"), ("Cave Mode Depth", "洞穴模式深度"),
        ("Cave Mode Toggle Timer", "洞穴模式切换计时"), ("Terrain Depth", "地形深度"),
        ("Show Grass and Plants", "显示草和植物"), ("Show Tree Leaves", "显示树叶"),
        ("Display Stained Glass", "显示染色玻璃"), ("Transparent Obsidian Roof", "透明黑曜石屋顶"),
        ("Obsidian Roof Y", "黑曜石屋顶 Y 高度"), ("Entity Dot Size", "实体点大小"),
        ("Entity Icon Scale", "实体图标大小"), ("Entity Number", "实体数量"),
        ("Entity Height Limit", "实体高度限制"), ("Show Entity Depth", "显示实体深度"),
        ("Min Y Distance For Depth Fade", "深度淡化最小 Y 距离"), ("Display Entity Height", "显示实体高度"),
        ("Main Entity As", "主要实体显示为"), ("Arrow Scale", "箭头大小"), ("Arrow Color", "箭头颜色"),
        ("Arrow Opacity", "箭头透明度"), ("Hide Invisible Entities", "隐藏隐形实体"),
        ("Chunk Grid Line Width", "区块网格线宽"), ("Light Overlay Below Level", "低于亮度等级时显示光照"),
        ("Server View Distance", "服务器视距"), ("Chunk", "区块"), ("Weather", "天气"),
        ("Info Display Background Opacity", "信息背景透明度"), ("Info Text Alignment", "信息文本对齐"),
        ("Map Sharing Rate", "地图共享速率"), ("Server Map Folder", "服务器地图文件夹"),
        ("UI Scale", "界面缩放"), ("In-World Waypoint Icon Scale", "世界路径点图标大小"),
        ("Waypoint Name Text Scale", "路径点名称文字大小"), ("Waypoint Distance Text Scale", "路径点距离文字大小"),
        ("Distance to WP", "到路径点距离"), ("Waypoint Distance In Menu", "菜单中的路径点距离"),
        ("WP Name Above Distance", "路径点名称显示在距离上方"), ("WP Dist. Vertic. Angle", "距离垂直角度"),
        ("WP Dist. Horis. Angle", "距离水平角度"), ("Render All Waypoint Sets", "显示所有路径点组"),
        ("Deathpoints", "死亡点"), ("Keep Old Deathpoints", "保留旧死亡点"),
        ("Delete Reached Deathpoints", "删除已到达的死亡点"), ("Overworld Waypoints in Nether", "在下界显示主世界路径点"),
        ("New Waypoints to Bottom", "新路径点置底"), ("Max WP Render Dist.", "路径点最大显示距离"),
        ("Waypoint Beacon Distance Min", "路径点信标最小距离"), ("Min WP Render Dist.", "路径点最小显示距离"),
        ("Convert Distance to KM at", "距离达到此值后用公里"), ("Waypoint Distance Precision", "路径点距离精度"),
        ("Waypoint Opacity in World", "世界中路径点透明度"), ("Waypoint Opacity on Map", "地图中路径点透明度"),
        ("On-Map Waypoint Scale", "地图路径点大小"), ("North Compass Color", "指南针北方颜色"),
    ];
    const RU_MORE: &[(&str, &str)] = &[
        ("Cave Mode Zoom In", "Увеличение режима пещер"), ("Zoom Level When Enlarged", "Масштаб увеличенной карты"),
        ("Undiscovered Opacity", "Непрозрачность неизведанного"), ("Keep Rotation When Enlarged", "Сохранять поворот при увеличении"),
        ("Toggled Enlarged Minimap", "Переключение увеличенной мини-карты"), ("Minimap FPS Limiter", "Ограничение FPS мини-карты"),
        ("Minimap Shows the Map's Dimension", "Мини-карта показывает измерение карты"), ("Minimap FPS Limit", "Лимит FPS мини-карты"),
        ("Cave Mode in the Nether", "Режим пещер в Незере"), ("Cave Mode Depth", "Глубина режима пещер"),
        ("Cave Mode Toggle Timer", "Таймер переключения режима пещер"), ("Terrain Depth", "Глубина местности"),
        ("Show Grass and Plants", "Показывать траву и растения"), ("Show Tree Leaves", "Показывать листву"),
        ("Display Stained Glass", "Показывать тонированное стекло"), ("Transparent Obsidian Roof", "Прозрачная крыша из обсидиана"),
        ("Obsidian Roof Y", "Высота Y крыши из обсидиана"), ("Entity Dot Size", "Размер точки сущности"),
        ("Entity Icon Scale", "Размер значка сущности"), ("Entity Number", "Количество сущностей"),
        ("Entity Height Limit", "Ограничение высоты сущностей"), ("Show Entity Depth", "Показывать глубину сущностей"),
        ("Min Y Distance For Depth Fade", "Мин. расстояние Y для затухания глубины"), ("Display Entity Height", "Показывать высоту сущностей"),
        ("Main Entity As", "Основная сущность как"), ("Arrow Scale", "Размер стрелки"), ("Arrow Color", "Цвет стрелки"),
        ("Arrow Opacity", "Непрозрачность стрелки"), ("Hide Invisible Entities", "Скрывать невидимых сущностей"),
        ("Chunk Grid Line Width", "Толщина линий сетки чанков"), ("Light Overlay Below Level", "Слой света ниже уровня"),
        ("Server View Distance", "Дальность сервера"), ("Chunk", "Чанк"), ("Weather", "Погода"),
        ("Info Display Background Opacity", "Непрозрачность фона информации"), ("Info Text Alignment", "Выравнивание текста информации"),
        ("Map Sharing Rate", "Скорость обмена картой"), ("Server Map Folder", "Папка карты сервера"),
        ("UI Scale", "Масштаб интерфейса"), ("In-World Waypoint Icon Scale", "Размер значка метки в мире"),
        ("Waypoint Name Text Scale", "Размер текста названия метки"), ("Waypoint Distance Text Scale", "Размер текста расстояния до метки"),
        ("Distance to WP", "Расстояние до метки"), ("Waypoint Distance In Menu", "Расстояние до метки в меню"),
        ("WP Name Above Distance", "Название метки над расстоянием"), ("WP Dist. Vertic. Angle", "Вертикальный угол расстояния"),
        ("WP Dist. Horis. Angle", "Горизонтальный угол расстояния"), ("Render All Waypoint Sets", "Показывать все наборы меток"),
        ("Deathpoints", "Точки смерти"), ("Keep Old Deathpoints", "Хранить старые точки смерти"),
        ("Delete Reached Deathpoints", "Удалять достигнутые точки смерти"), ("Overworld Waypoints in Nether", "Метки Верхнего мира в Незере"),
        ("New Waypoints to Bottom", "Новые метки внизу"), ("Max WP Render Dist.", "Макс. дальность меток"),
        ("Waypoint Beacon Distance Min", "Мин. расстояние маяка метки"), ("Min WP Render Dist.", "Мин. дальность меток"),
        ("Convert Distance to KM at", "Переводить в км от"), ("Waypoint Distance Precision", "Точность расстояния"),
        ("Waypoint Opacity in World", "Непрозрачность меток в мире"), ("Waypoint Opacity on Map", "Непрозрачность меток на карте"),
        ("On-Map Waypoint Scale", "Размер метки на карте"), ("North Compass Color", "Цвет севера компаса"),
    ];
    const PL_MORE: &[(&str, &str)] = &[
        ("Cave Mode Zoom In", "Powiększenie trybu jaskiń"), ("Zoom Level When Enlarged", "Poziom powiększenia"),
        ("Undiscovered Opacity", "Nieodkryta przezroczystość"), ("Keep Rotation When Enlarged", "Zachowaj obrót po powiększeniu"),
        ("Toggled Enlarged Minimap", "Przełącz powiększoną minimapę"), ("Minimap FPS Limiter", "Limit FPS minimapy"),
        ("Minimap Shows the Map's Dimension", "Minimapa pokazuje wymiar mapy"), ("Minimap FPS Limit", "Limit FPS minimapy"),
        ("Cave Mode in the Nether", "Tryb jaskiń w Netherze"), ("Cave Mode Depth", "Głębokość trybu jaskiń"),
        ("Cave Mode Toggle Timer", "Czas przełączania trybu jaskiń"), ("Terrain Depth", "Głębokość terenu"),
        ("Show Grass and Plants", "Pokaż trawę i rośliny"), ("Show Tree Leaves", "Pokaż liście drzew"),
        ("Display Stained Glass", "Pokaż barwione szkło"), ("Transparent Obsidian Roof", "Przezroczysty dach z obsydianu"),
        ("Obsidian Roof Y", "Wysokość Y dachu z obsydianu"), ("Entity Dot Size", "Rozmiar punktu bytu"),
        ("Entity Icon Scale", "Skala ikon bytów"), ("Entity Number", "Liczba bytów"),
        ("Entity Height Limit", "Limit wysokości bytów"), ("Show Entity Depth", "Pokaż głębokość bytów"),
        ("Min Y Distance For Depth Fade", "Min. odległość Y zanikania głębi"), ("Display Entity Height", "Pokaż wysokość bytów"),
        ("Main Entity As", "Główny byt jako"), ("Arrow Scale", "Skala strzałki"), ("Arrow Color", "Kolor strzałki"),
        ("Arrow Opacity", "Nieprzezroczystość strzałki"), ("Hide Invisible Entities", "Ukryj niewidzialne byty"),
        ("Chunk Grid Line Width", "Grubość linii siatki chunków"), ("Light Overlay Below Level", "Nakładka światła poniżej poziomu"),
        ("Server View Distance", "Zasięg serwera"), ("Chunk", "Chunk"), ("Weather", "Pogoda"),
        ("Info Display Background Opacity", "Nieprzezroczystość tła informacji"), ("Info Text Alignment", "Wyrównanie tekstu informacji"),
        ("Map Sharing Rate", "Szybkość udostępniania mapy"), ("Server Map Folder", "Folder mapy serwera"),
        ("UI Scale", "Skala interfejsu"), ("In-World Waypoint Icon Scale", "Skala ikony punktu w świecie"),
        ("Waypoint Name Text Scale", "Skala tekstu nazwy punktu"), ("Waypoint Distance Text Scale", "Skala tekstu odległości punktu"),
        ("Distance to WP", "Odległość do punktu"), ("Waypoint Distance In Menu", "Odległość punktu w menu"),
        ("WP Name Above Distance", "Nazwa punktu nad odległością"), ("WP Dist. Vertic. Angle", "Kąt pionowy odległości"),
        ("WP Dist. Horis. Angle", "Kąt poziomy odległości"), ("Render All Waypoint Sets", "Wyświetl wszystkie zestawy punktów"),
        ("Deathpoints", "Punkty śmierci"), ("Keep Old Deathpoints", "Zachowaj stare punkty śmierci"),
        ("Delete Reached Deathpoints", "Usuń osiągnięte punkty śmierci"), ("Overworld Waypoints in Nether", "Punkty Nadziemia w Netherze"),
        ("New Waypoints to Bottom", "Nowe punkty na dole"), ("Max WP Render Dist.", "Maks. zasięg punktów"),
        ("Waypoint Beacon Distance Min", "Min. odległość latarni punktu"), ("Min WP Render Dist.", "Min. zasięg punktów"),
        ("Convert Distance to KM at", "Zamień odległość na km od"), ("Waypoint Distance Precision", "Dokładność odległości"),
        ("Waypoint Opacity in World", "Nieprzezroczystość punktów w świecie"), ("Waypoint Opacity on Map", "Nieprzezroczystość punktów na mapie"),
        ("On-Map Waypoint Scale", "Skala punktu na mapie"), ("North Compass Color", "Kolor północy kompasu"),
    ];
    const UK_MORE: &[(&str, &str)] = &[
        ("Cave Mode Zoom In", "Збільшення режиму печер"), ("Zoom Level When Enlarged", "Рівень масштабування"),
        ("Undiscovered Opacity", "Непрозорість невідомого"), ("Keep Rotation When Enlarged", "Зберігати обертання при збільшенні"),
        ("Toggled Enlarged Minimap", "Перемикати збільшену мінімапу"), ("Minimap FPS Limiter", "Обмеження FPS мінімапи"),
        ("Minimap Shows the Map's Dimension", "Мінімапа показує вимір мапи"), ("Minimap FPS Limit", "Ліміт FPS мінімапи"),
        ("Cave Mode in the Nether", "Режим печер у Незері"), ("Cave Mode Depth", "Глибина режиму печер"),
        ("Cave Mode Toggle Timer", "Час перемикання режиму печер"), ("Terrain Depth", "Глибина місцевості"),
        ("Show Grass and Plants", "Показувати траву та рослини"), ("Show Tree Leaves", "Показувати листя"),
        ("Display Stained Glass", "Показувати тоноване скло"), ("Transparent Obsidian Roof", "Прозорий дах з обсидіану"),
        ("Obsidian Roof Y", "Висота Y даху з обсидіану"), ("Entity Dot Size", "Розмір точки сутності"),
        ("Entity Icon Scale", "Розмір значків сутностей"), ("Entity Number", "Кількість сутностей"),
        ("Entity Height Limit", "Обмеження висоти сутностей"), ("Show Entity Depth", "Показувати глибину сутностей"),
        ("Min Y Distance For Depth Fade", "Мін. відстань Y для згасання глибини"), ("Display Entity Height", "Показувати висоту сутностей"),
        ("Main Entity As", "Основна сутність як"), ("Arrow Scale", "Розмір стрілки"), ("Arrow Color", "Колір стрілки"),
        ("Arrow Opacity", "Непрозорість стрілки"), ("Hide Invisible Entities", "Ховати невидимих сутностей"),
        ("Chunk Grid Line Width", "Товщина ліній сітки чанків"), ("Light Overlay Below Level", "Шар світла нижче рівня"),
        ("Server View Distance", "Дальність сервера"), ("Chunk", "Чанк"), ("Weather", "Погода"),
        ("Info Display Background Opacity", "Непрозорість фону інформації"), ("Info Text Alignment", "Вирівнювання тексту інформації"),
        ("Map Sharing Rate", "Швидкість обміну мапою"), ("Server Map Folder", "Тека мапи сервера"),
        ("UI Scale", "Масштаб інтерфейсу"), ("In-World Waypoint Icon Scale", "Розмір значка точки у світі"),
        ("Waypoint Name Text Scale", "Розмір тексту назви точки"), ("Waypoint Distance Text Scale", "Розмір тексту відстані до точки"),
        ("Distance to WP", "Відстань до точки"), ("Waypoint Distance In Menu", "Відстань до точки в меню"),
        ("WP Name Above Distance", "Назва точки над відстанню"), ("WP Dist. Vertic. Angle", "Вертикальний кут відстані"),
        ("WP Dist. Horis. Angle", "Горизонтальний кут відстані"), ("Render All Waypoint Sets", "Показувати всі набори точок"),
        ("Deathpoints", "Точки смерті"), ("Keep Old Deathpoints", "Зберігати старі точки смерті"),
        ("Delete Reached Deathpoints", "Видаляти досягнуті точки смерті"), ("Overworld Waypoints in Nether", "Точки Верхнього світу в Незері"),
        ("New Waypoints to Bottom", "Нові точки внизу"), ("Max WP Render Dist.", "Макс. дальність точок"),
        ("Waypoint Beacon Distance Min", "Мін. відстань маяка точки"), ("Min WP Render Dist.", "Мін. дальність точок"),
        ("Convert Distance to KM at", "Переводити в км від"), ("Waypoint Distance Precision", "Точність відстані"),
        ("Waypoint Opacity in World", "Непрозорість точок у світі"), ("Waypoint Opacity on Map", "Непрозорість точок на мапі"),
        ("On-Map Waypoint Scale", "Розмір точки на мапі"), ("North Compass Color", "Колір півночі компаса"),
    ];
    const TR_MORE: &[(&str, &str)] = &[
        ("Cave Mode Zoom In", "Mağara modu yakınlaştırma"), ("Zoom Level When Enlarged", "Büyütme düzeyi"),
        ("Undiscovered Opacity", "Keşfedilmemiş alan opaklığı"), ("Keep Rotation When Enlarged", "Büyütülünce dönüşü koru"),
        ("Toggled Enlarged Minimap", "Büyütülmüş mini haritayı değiştir"), ("Minimap FPS Limiter", "Mini harita FPS sınırı"),
        ("Minimap Shows the Map's Dimension", "Mini harita, haritanın boyutunu gösterir"), ("Minimap FPS Limit", "Mini harita FPS sınırı"),
        ("Cave Mode in the Nether", "Nether'da mağara modu"), ("Cave Mode Depth", "Mağara modu derinliği"),
        ("Cave Mode Toggle Timer", "Mağara modu geçiş süresi"), ("Terrain Depth", "Arazi derinliği"),
        ("Show Grass and Plants", "Otları ve bitkileri göster"), ("Show Tree Leaves", "Ağaç yapraklarını göster"),
        ("Display Stained Glass", "Renkli camı göster"), ("Transparent Obsidian Roof", "Saydam obsidyen çatısı"),
        ("Obsidian Roof Y", "Obsidyen çatısı Y yüksekliği"), ("Entity Dot Size", "Varlık nokta boyutu"),
        ("Entity Icon Scale", "Varlık simgesi boyutu"), ("Entity Number", "Varlık sayısı"),
        ("Entity Height Limit", "Varlık yükseklik sınırı"), ("Show Entity Depth", "Varlık derinliğini göster"),
        ("Min Y Distance For Depth Fade", "Derinlik solması için en az Y mesafesi"), ("Display Entity Height", "Varlık yüksekliğini göster"),
        ("Main Entity As", "Ana varlığı şöyle göster"), ("Arrow Scale", "Ok boyutu"), ("Arrow Color", "Ok rengi"),
        ("Arrow Opacity", "Ok opaklığı"), ("Hide Invisible Entities", "Görünmez varlıkları gizle"),
        ("Chunk Grid Line Width", "Chunk ızgara çizgi kalınlığı"), ("Light Overlay Below Level", "Şu seviyenin altında ışık katmanı"),
        ("Server View Distance", "Sunucu görüş mesafesi"), ("Chunk", "Chunk"), ("Weather", "Hava durumu"),
        ("Info Display Background Opacity", "Bilgi arka planı opaklığı"), ("Info Text Alignment", "Bilgi metni hizası"),
        ("Map Sharing Rate", "Harita paylaşım hızı"), ("Server Map Folder", "Sunucu harita klasörü"),
        ("UI Scale", "Arayüz ölçeği"), ("In-World Waypoint Icon Scale", "Dünyadaki işaretçi simge boyutu"),
        ("Waypoint Name Text Scale", "İşaretçi adı yazı boyutu"), ("Waypoint Distance Text Scale", "İşaretçi mesafe yazı boyutu"),
        ("Distance to WP", "İşaretçiye mesafe"), ("Waypoint Distance In Menu", "Menüde işaretçi mesafesi"),
        ("WP Name Above Distance", "İşaretçi adı mesafenin üstünde"), ("WP Dist. Vertic. Angle", "Dikey mesafe açısı"),
        ("WP Dist. Horis. Angle", "Yatay mesafe açısı"), ("Render All Waypoint Sets", "Tüm işaretçi gruplarını göster"),
        ("Deathpoints", "Ölüm noktaları"), ("Keep Old Deathpoints", "Eski ölüm noktalarını tut"),
        ("Delete Reached Deathpoints", "Ulaşılan ölüm noktalarını sil"), ("Overworld Waypoints in Nether", "Nether'da Üst Dünya işaretçileri"),
        ("New Waypoints to Bottom", "Yeni işaretçileri alta ekle"), ("Max WP Render Dist.", "En yüksek işaretçi mesafesi"),
        ("Waypoint Beacon Distance Min", "İşaretçi ışını en az mesafesi"), ("Min WP Render Dist.", "En düşük işaretçi mesafesi"),
        ("Convert Distance to KM at", "Şu mesafeden sonra km kullan"), ("Waypoint Distance Precision", "İşaretçi mesafe hassasiyeti"),
        ("Waypoint Opacity in World", "Dünyada işaretçi opaklığı"), ("Waypoint Opacity on Map", "Haritada işaretçi opaklığı"),
        ("On-Map Waypoint Scale", "Haritadaki işaretçi boyutu"), ("North Compass Color", "Kuzey pusula rengi"),
    ];
    const ES_UI: &[(&str, &str)] = &[
        ("Player List", "Lista de jugadores"), ("Hide When Under F3", "Ocultar bajo F3"), ("No Names", "Sin nombres"),
        ("3x3 Ceiling", "Techo 3x3"), ("1x1 Ceiling", "Techo 1x1"),
        ("Server Name", "Nombre del servidor"), ("Base Domain", "Dominio base"),
        ("Looking At", "Mirando a"), ("Top Left", "Arriba izquierda"), ("Top Right", "Arriba derecha"),
        ("Bottom Left", "Abajo izquierda"), ("Bottom Right", "Abajo derecha"),
        ("Map", "Mapa"), ("Day", "Día"), ("Waypoint", "Punto de ruta"),
        ("Overworld", "Mundo normal"), ("Nether", "Nether"), ("The End", "El End"),
        ("Surface", "Superficie"), ("Cave", "Cueva"), ("Layer", "Capa"), ("All", "Todos"),
        ("<< Prev", "<< Anterior"), ("Next >>", "Siguiente >>"),
        ("Coordinates must be whole numbers", "Las coordenadas deben ser números enteros"),
    ];
    const ZH_UI: &[(&str, &str)] = &[
        ("Player List", "玩家列表"), ("Hide When Under F3", "F3界面打开时隐藏"), ("No Names", "无名称"), ("3x3 Ceiling", "3x3 天花板"),
        ("1x1 Ceiling", "1x1 天花板"), ("Server Name", "服务器名称"), ("Base Domain", "基础域名"),
        ("Looking At", "正在看向"), ("Top Left", "左上"), ("Top Right", "右上"),
        ("Bottom Left", "左下"), ("Bottom Right", "右下"), ("Map", "地图"), ("Day", "第"),
        ("Waypoint", "路径点"), ("Overworld", "主世界"), ("Nether", "下界"), ("The End", "末地"),
        ("Surface", "地表"), ("Cave", "洞穴"), ("Layer", "层"), ("All", "全部"),
        ("<< Prev", "<< 上一页"), ("Next >>", "下一页 >>"),
        ("Coordinates must be whole numbers", "坐标必须是整数"),
    ];
    const RU_UI: &[(&str, &str)] = &[
        ("Player List", "Список игроков"), ("Hide When Under F3", "Скрывать под F3"), ("No Names", "Без имён"), ("3x3 Ceiling", "Потолок 3x3"),
        ("1x1 Ceiling", "Потолок 1x1"), ("Server Name", "Имя сервера"), ("Base Domain", "Основной домен"),
        ("Looking At", "Смотрит на"), ("Top Left", "Сверху слева"), ("Top Right", "Сверху справа"),
        ("Bottom Left", "Снизу слева"), ("Bottom Right", "Снизу справа"), ("Map", "Карта"), ("Day", "День"),
        ("Waypoint", "Метка"), ("Overworld", "Верхний мир"), ("Nether", "Незер"), ("The End", "Энд"),
        ("Surface", "Поверхность"), ("Cave", "Пещера"), ("Layer", "Слой"), ("All", "Все"),
        ("<< Prev", "<< Назад"), ("Next >>", "Далее >>"),
        ("Coordinates must be whole numbers", "Координаты должны быть целыми числами"),
    ];
    const PL_UI: &[(&str, &str)] = &[
        ("Player List", "Lista graczy"), ("Hide When Under F3", "Ukryj pod F3"), ("No Names", "Bez nazw"), ("3x3 Ceiling", "Sufit 3x3"),
        ("1x1 Ceiling", "Sufit 1x1"), ("Server Name", "Nazwa serwera"), ("Base Domain", "Domena bazowa"),
        ("Looking At", "Patrzy na"), ("Top Left", "Lewy górny"), ("Top Right", "Prawy górny"),
        ("Bottom Left", "Lewy dolny"), ("Bottom Right", "Prawy dolny"), ("Map", "Mapa"), ("Day", "Dzień"),
        ("Waypoint", "Punkt trasy"), ("Overworld", "Nadziemie"), ("Nether", "Nether"), ("The End", "Kres"),
        ("Surface", "Powierzchnia"), ("Cave", "Jaskinia"), ("Layer", "Warstwa"), ("All", "Wszystkie"),
        ("<< Prev", "<< Poprzednia"), ("Next >>", "Następna >>"),
        ("Coordinates must be whole numbers", "Współrzędne muszą być liczbami całkowitymi"),
    ];
    const UK_UI: &[(&str, &str)] = &[
        ("Player List", "Список гравців"), ("Hide When Under F3", "Ховати під F3"), ("No Names", "Без імен"), ("3x3 Ceiling", "Стеля 3x3"),
        ("1x1 Ceiling", "Стеля 1x1"), ("Server Name", "Назва сервера"), ("Base Domain", "Базовий домен"),
        ("Looking At", "Дивиться на"), ("Top Left", "Зверху ліворуч"), ("Top Right", "Зверху праворуч"),
        ("Bottom Left", "Знизу ліворуч"), ("Bottom Right", "Знизу праворуч"), ("Map", "Мапа"), ("Day", "День"),
        ("Waypoint", "Точка маршруту"), ("Overworld", "Верхній світ"), ("Nether", "Незер"), ("The End", "Енд"),
        ("Surface", "Поверхня"), ("Cave", "Печера"), ("Layer", "Шар"), ("All", "Усі"),
        ("<< Prev", "<< Попередня"), ("Next >>", "Наступна >>"),
        ("Coordinates must be whole numbers", "Координати мають бути цілими числами"),
    ];
    const TR_UI: &[(&str, &str)] = &[
        ("Player List", "Oyuncu listesi"), ("Hide When Under F3", "F3 altında gizle"), ("No Names", "İsim yok"), ("3x3 Ceiling", "3x3 tavan"),
        ("1x1 Ceiling", "1x1 tavan"), ("Server Name", "Sunucu adı"), ("Base Domain", "Temel etki alanı"),
        ("Looking At", "Bakılan"), ("Top Left", "Sol üst"), ("Top Right", "Sağ üst"),
        ("Bottom Left", "Sol alt"), ("Bottom Right", "Sağ alt"), ("Map", "Harita"), ("Day", "Gün"),
        ("Waypoint", "İşaretçi"), ("Overworld", "Üst Dünya"), ("Nether", "Nether"), ("The End", "Son"),
        ("Surface", "Yüzey"), ("Cave", "Mağara"), ("Layer", "Katman"), ("All", "Tümü"),
        ("<< Prev", "<< Önceki"), ("Next >>", "Sonraki >>"),
        ("Coordinates must be whole numbers", "Koordinatlar tam sayı olmalıdır"),
    ];
    let table = match language {
        "es_es" => ES,
        "zh_cn" => ZH,
        "ru_ru" => RU,
        "pl_pl" => PL,
        "uk_ua" => UK,
        "tr_tr" => TR,
        _ => &[][..],
    };
    let extra = match language {
        "es_es" => ES_EXTRA,
        "zh_cn" => ZH_EXTRA,
        "ru_ru" => RU_EXTRA,
        "pl_pl" => PL_EXTRA,
        "uk_ua" => UK_EXTRA,
        "tr_tr" => TR_EXTRA,
        _ => &[][..],
    };
    let more = match language {
        "es_es" => ES_MORE,
        "zh_cn" => ZH_MORE,
        "ru_ru" => RU_MORE,
        "pl_pl" => PL_MORE,
        "uk_ua" => UK_MORE,
        "tr_tr" => TR_MORE,
        _ => &[][..],
    };
    let ui = match language {
        "es_es" => ES_UI,
        "zh_cn" => ZH_UI,
        "ru_ru" => RU_UI,
        "pl_pl" => PL_UI,
        "uk_ua" => UK_UI,
        "tr_tr" => TR_UI,
        _ => &[][..],
    };
    if let Some((_, translated)) = table.iter().chain(extra.iter()).chain(more.iter()).chain(ui.iter()).find(|(source, _)| *source == text) {
        return (*translated).to_owned();
    }
    if let Some((title, suffix)) = text.split_once(" (") {
        let translated = atlas_localized_text(title, language);
        if translated != title {
            let suffix = suffix.strip_suffix(')').unwrap_or(suffix);
            let suffix = atlas_localized_text(suffix, language);
            return format!("{translated} ({suffix})");
        }
    }
    if let Some((label, value)) = text.split_once(": ")
        && let Some((_, translated)) = table.iter().chain(extra.iter()).chain(more.iter()).chain(ui.iter()).find(|(source, _)| *source == label)
    {
        return format!("{translated}: {}", atlas_localized_text(value, language));
    }
    if let Some(rest) = text.strip_prefix("Waypoint ") {
        return format!("{} {rest}", atlas_localized_text("Waypoint", language));
    }
    if let Some(rest) = text.strip_prefix("Day ") {
        return format!("{} {rest}", atlas_localized_text("Day", language));
    }
    if let Some((above, below)) = text.split_once(" above, ")
        && let Some(below) = below.strip_suffix(" below")
    {
        let (above_label, below_label) = match language {
            "es_es" => ("arriba", "abajo"),
            "zh_cn" => ("上方", "下方"),
            "ru_ru" => ("выше", "ниже"),
            "pl_pl" => ("wyżej", "niżej"),
            "uk_ua" => ("вище", "нижче"),
            "tr_tr" => ("yukarıda", "aşağıda"),
            _ => ("above", "below"),
        };
        return format!("{above} {above_label}, {below} {below_label}");
    }
    if let Some(base) = text.strip_suffix(" (deathpoint)") {
        let suffix = match language {
            "es_es" => " (punto de muerte)",
            "zh_cn" => "（死亡点）",
            "ru_ru" => " (точка смерти)",
            "pl_pl" => " (punkt śmierci)",
            "uk_ua" => " (точка смерті)",
            "tr_tr" => " (ölüm noktası)",
            _ => " (deathpoint)",
        };
        return format!("{base}{suffix}");
    }
    if let Some(base) = text.strip_suffix(" (temporary)") {
        let suffix = match language {
            "es_es" => " (temporal)",
            "zh_cn" => "（临时）",
            "ru_ru" => " (временная)",
            "pl_pl" => " (tymczasowy)",
            "uk_ua" => " (тимчасова)",
            "tr_tr" => " (geçici)",
            _ => " (temporary)",
        };
        return format!("{base}{suffix}");
    }
    if let Some(base) = text.strip_suffix("  (disabled)") {
        let suffix = match language {
            "es_es" => "  (desactivado)",
            "zh_cn" => "  (已禁用)",
            "ru_ru" => "  (отключено)",
            "pl_pl" => "  (wyłączono)",
            "uk_ua" => "  (вимкнено)",
            "tr_tr" => "  (devre dışı)",
            _ => "  (disabled)",
        };
        return format!("{base}{suffix}");
    }
    if let Some(rest) = text.strip_prefix("Click to edit ") {
        let prefix = match language {
            "es_es" => "Editar: ",
            "zh_cn" => "编辑：",
            "ru_ru" => "Изменить: ",
            "pl_pl" => "Edytuj: ",
            "uk_ua" => "Змінити: ",
            "tr_tr" => "Düzenle: ",
            _ => "Click to edit ",
        };
        return format!("{prefix}{rest}");
    }
    text.to_owned()
}

/// Draw a source rectangle of a map sprite into a GUI rectangle.
fn paint_map_image(
    game: &Game<'_>,
    batch: &mut horizon_client::hud::HudBatch,
    name: &str,
    src: [f32; 4],
    dst: [f32; 4],
    tint: u32,
) {
    let Some(mut rect) = game.gui.atlas.sprites.get(name).copied() else {
        return;
    };
    let du = (rect.u1 - rect.u0) / rect.w as f32;
    let dv = (rect.v1 - rect.v0) / rect.h as f32;
    rect.u0 += src[0] * du;
    rect.v0 += src[1] * dv;
    rect.u1 = rect.u0 + src[2] * du;
    rect.v1 = rect.v0 + src[3] * dv;
    let [alpha, red, green, blue] = tint.to_be_bytes();
    batch.rect_uv(
        dst[0],
        dst[1],
        dst[2],
        dst[3],
        rect,
        horizon_client::hud::rgba(red, green, blue, alpha),
    );
}


// API-80 map-sharing implementation. Reuses the bounded, disk-backed
// protocol core and the audited JourneyMap chunk palette/scanner.

/// How a block's colour is tinted, as the game tints its faces (the far
/// terrain's rules).
#[derive(Clone, Copy, PartialEq)]
enum Tint {
    None,
    Grass,
    Foliage,
    Dry,
    Water,
    Constant(u32),
}

/// What the scan knows of a block state: its colour seen from above (its top
/// face's texture averaged, untinted), its tint, and flags.
#[derive(Clone, Copy)]
struct Look {
    rgb: u32,
    /// The map item's colour.
    map_rgb: u32,
    tint: Tint,
    flags: u16,
}
const FLUID: u16 = 3;
const AIR: u16 = 4;
const STURDY_TOP: u16 = 8;
/// It has a map colour: the map item would stop at it.
const MAPPED: u16 = 16;
/// Blocks the settings can see through.
const FLOWER: u16 = 32;
const GLASS: u16 = 64;
const PLANT: u16 = 128;
const LEAVES: u16 = 256;
/// Obsidian: XaeroPlus's see-through roof.
const OBSIDIAN: u16 = 512;

/// The block states' looks, worked out the first time each is met, and
/// every texture's average colour.
struct Palette {
    states: usize,
    texture_layers: u32,
    looks: Vec<Option<Look>>,
    /// Average RGB of each sprite layer, 0 where it is see-through.
    layers: Vec<u32>,
    water: u32,
    lava: u32,
    /// Each state's portal kind (`m::NETHER_PORTAL`...), 0 for the rest.
    portals: Vec<u8>,
}

/// The average colour of each texture layer: alpha-weighted, ignoring the
/// see-through pixels.
fn layer_averages(render: &horizon_client::assets::RenderAssets) -> Vec<u32> {
    let size = render.sprite_size as usize;
    let count = render.texture_layers as usize;
    let pixels = render.pixels.get();
    let per = size * size * 4;
    if per == 0 || pixels.len() < per * count {
        return Vec::new();
    }
    (0..count)
        .map(|layer| {
            let mut sum = [0u64; 3];
            let mut weight = 0u64;
            for px in pixels[layer * per..(layer + 1) * per].chunks_exact(4) {
                let a = u64::from(px[3]);
                if a < 16 {
                    continue;
                }
                for k in 0..3 {
                    sum[k] += u64::from(px[k]) * a;
                }
                weight += a;
            }
            if weight == 0 {
                return 0;
            }
            let c = sum.map(|v| (v / weight) as u32);
            (c[0] << 16 | c[1] << 8 | c[2]).max(1)
        })
        .collect()
}

impl Palette {
    fn new(facts: &BlockFacts, render: &horizon_client::assets::RenderAssets) -> Self {
        let layers = layer_averages(render);
        let sprite = |name: &str| {
            let layer = render
                .sprite_layers
                .get(name)
                .or_else(|| render.sprite_layers.get(&format!("minecraft:{name}")))?;
            layers.get(*layer as usize).copied().filter(|c| *c != 0)
        };
        let water = sprite("block/water_still").unwrap_or(0xB0_B0B0);
        let lava = sprite("block/lava_still").unwrap_or(0xCF_5B13);
        let portals = facts
            .states
            .iter()
            .map(|f| match f.name.strip_prefix("minecraft:").unwrap_or(&f.name) {
                "nether_portal" => m::NETHER_PORTAL,
                "end_portal" => m::END_PORTAL,
                "end_gateway" => m::END_GATEWAY,
                _ => 0,
            })
            .collect();
        Self {
            states: facts.states.len(),
            texture_layers: render.texture_layers,
            looks: vec![None; facts.states.len()],
            layers,
            water,
            lava,
            portals,
        }
    }

    /// State `id`'s look, worked out once.
    fn look(&mut self, id: u32, facts: &BlockFacts, render: &horizon_client::assets::RenderAssets) -> Look {
        let i = id as usize;
        if let Some(Some(look)) = self.looks.get(i) {
            return *look;
        }
        let Some(f) = facts.states.get(i) else {
            return Look { rgb: 0, map_rgb: 0, tint: Tint::None, flags: AIR };
        };
        let flags = state_flags(id, facts);
        let state = horizon_world::registry::BlockStateId(id);
        let name = f.name.strip_prefix("minecraft:").unwrap_or(&f.name);
        let leaves = name.ends_with("_leaves");
        let tinted = match name {
            // The game's own: these don't follow the biome.
            "spruce_leaves" => Tint::Constant(0x61_9961),
            "birch_leaves" => Tint::Constant(0x80_A755),
            "cherry_leaves" | "azalea_leaves" | "flowering_azalea_leaves" | "pale_oak_leaves" => Tint::None,
            "leaf_litter" => Tint::Dry,
            "water" | "bubble_column" => Tint::Water,
            _ if leaves => Tint::Foliage,
            _ => Tint::Grass,
        };
        // Its top face's texture, else the particle texture.
        let models = render
            .model_catalog
            .collect(state, horizon_core::position::BlockPos::new(0, 0, 0))
            .ok();
        let faces = || models.iter().flatten().flat_map(|(_, model)| &model.faces);
        let top = faces()
            .find(|face| face.quad.facing == horizon_assets::model::Direction::Up)
            .or_else(|| faces().next());
        let mut rgb = top
            .and_then(|face| self.layers.get(face.layer as usize).copied())
            .filter(|c| *c != 0)
            .or_else(|| {
                let layer = render.model_catalog.particle(state)?;
                self.layers.get(layer as usize).copied().filter(|c| *c != 0)
            })
            .unwrap_or(0);
        let mut tint = match top {
            Some(face) if face.quad.tint_index >= 0 => tinted,
            _ => Tint::None,
        };
        if name == "water" || name == "bubble_column" {
            rgb = self.water;
            tint = Tint::Water;
        } else if name == "lava" {
            rgb = self.lava;
            tint = Tint::None;
        }
        // Measured from Xaero's map: ice is darker than its texture, and
        // bluer in the dark.
        if matches!(name, "ice" | "frosted_ice") {
            let ch = |s: u32, k: f32| (((rgb >> s & 255) as f32 * k) as u32) << s;
            rgb = ch(16, 0.898) | ch(8, 0.838) | ch(0, 0.761);
        }
        if rgb == 0 {
            // No texture: the map item's colour.
            rgb = MAP_COLORS.get(usize::from(f.map_color)).copied().unwrap_or(0) & 0xFF_FFFF;
        }
        let map_rgb = MAP_COLORS.get(usize::from(f.map_color)).copied().unwrap_or(0) & 0xFF_FFFF;
        let look = Look { rgb, map_rgb, tint, flags };
        if let Some(slot) = self.looks.get_mut(i) {
            *slot = Some(look);
        }
        look
    }
}

/// What the scan and the share need to know of block state `id`: whether
/// it is a fluid, air, sturdy on top, on maps, or something a setting can
/// see through. Facts only (no textures), so a server works it out too.
fn state_flags(id: u32, facts: &BlockFacts) -> u16 {
    let Some(f) = facts.states.get(id as usize) else {
        return AIR;
    };
    let mut flags = match f.fluid {
        Fluid::None => 0,
        Fluid::Water => 1,
        Fluid::Lava => 2,
    };
    let state = horizon_world::registry::BlockStateId(id);
    if facts.is_air(state) {
        flags |= AIR;
    }
    // isFaceSturdy(UP, FULL): Direction.UP's ordinal is 1.
    if f.sturdy_full >> 1 & 1 != 0 {
        flags |= STURDY_TOP;
    }
    if f.map_color != 0 {
        flags |= MAPPED;
    }
    let name = f.name.strip_prefix("minecraft:").unwrap_or(&f.name);
    const FLOWERS: [&str; 15] = [
        "dandelion", "poppy", "blue_orchid", "allium", "azure_bluet", "tulip", "oxeye_daisy",
        "cornflower", "lily_of_the_valley", "wither_rose", "sunflower", "lilac", "rose_bush",
        "peony", "torchflower",
    ];
    if FLOWERS.iter().any(|n| name.ends_with(n)) {
        flags |= FLOWER;
    }
    if name.contains("stained_glass") {
        flags |= GLASS;
    }
    const PLANTS: [&str; 16] = [
        "short_grass", "tall_grass", "fern", "large_fern", "short_dry_grass", "tall_dry_grass",
        "bush", "firefly_bush", "dead_bush", "leaf_litter", "wildflowers", "pink_petals",
        "vine", "glow_lichen", "moss_carpet", "pale_moss_carpet",
    ];
    if PLANTS.contains(&name) {
        flags |= PLANT;
    }
    if name.ends_with("_leaves") {
        flags |= LEAVES;
    }
    if name == "obsidian" || name == "crying_obsidian" {
        flags |= OBSIDIAN;
    }
    flags
}

thread_local! {
    static PALETTE: RefCell<Option<Palette>> = const { RefCell::new(None) };
}

/// The blocks a scan reads: a chunk of the world, or one a server shared.
#[derive(Clone, Copy)]
enum Source<'a> {
    Live(&'a horizon_client::chunk::Chunk),
    /// With the world's air.
    Shared(&'a m::SharedChunk, u32),
}

impl Source<'_> {
    fn get(&self, x: i32, y: i32, z: i32) -> u32 {
        match self {
            Source::Live(c) => c.get(x, y, z),
            Source::Shared(c, air) => c.state(x, y, z, *air),
        }
    }
    fn biome(&self, x: i32, y: i32, z: i32) -> u16 {
        match self {
            Source::Live(c) => c.biome(x, y, z),
            Source::Shared(c, _) => c.biome(x, z),
        }
    }
    fn min_y(&self) -> i32 {
        match self {
            Source::Live(c) => c.min_y(),
            Source::Shared(c, _) => c.min_y,
        }
    }
    fn x(&self) -> i32 {
        match self {
            Source::Live(c) => c.x,
            Source::Shared(c, _) => c.x,
        }
    }
    fn z(&self) -> i32 {
        match self {
            Source::Live(c) => c.z,
            Source::Shared(c, _) => c.z,
        }
    }
    /// The highest block worth scanning from.
    fn top(&self, air: u32) -> i32 {
        match self {
            Source::Live(c) => top_of(c, air),
            Source::Shared(c, _) => c.top(),
        }
    }
}

/// What a scan reads: the chunk, the block looks, the biome colours.
struct Scan<'a> {
    chunk: Source<'a>,
    palette: &'a mut Palette,
    facts: &'a BlockFacts,
    render: &'a horizon_client::assets::RenderAssets,
    biomes: &'a horizon_client::biome::Biomes,
    /// The map item's colours, not the textures'.
    vanilla: bool,
    /// Blocks seen through (`FLOWER`, `GLASS`).
    hide: u16,
    cave_depth: i32,
    /// XaeroPlus's roof: obsidian from this height up is seen through.
    roof_y: Option<i32>,
    /// The bottom shows through water.
    transparency: bool,
    /// The block light at a world position, 0 to 15.
    light: &'a dyn Fn(i32, i32, i32) -> u8,
}

impl Scan<'_> {
    fn look(&mut self, x: i32, y: i32, z: i32) -> Look {
        let id = self.chunk.get(x, y, z);
        self.palette.look(id, self.facts, self.render)
    }

    /// `look`'s colour at block `(x, y, z)` of the chunk, tinted by its biome.
    fn color(&self, look: Look, x: i32, y: i32, z: i32) -> u32 {
        if self.vanilla {
            return look.map_rgb;
        }
        let tint = match look.tint {
            Tint::None => return look.rgb,
            Tint::Constant(c) => c,
            other => {
                let id = self.chunk.biome(x, y, z);
                let b = self.biomes.get(id);
                match other {
                    Tint::Grass => {
                        let (wx, wz) = (self.chunk.x() * 16 + x, self.chunk.z() * 16 + z);
                        self.biomes.grass(id, f64::from(wx), f64::from(wz))
                    }
                    Tint::Foliage => b.foliage,
                    Tint::Dry => b.dry_foliage,
                    _ => b.water,
                }
            }
        };
        let ch = |s: u32| ((look.rgb >> s & 255) * (tint >> s & 255) / 255) << s;
        ch(16) | ch(8) | ch(0)
    }

    /// `MapItem.update` for one column from `y` down: the first block with a
    /// map colour, the water over it unless the block is sturdy on top, and
    /// the water's depth.
    fn column_from(&mut self, x: i32, z: i32, mut y: i32) -> (u32, i16, u8) {
        let bottom = self.chunk.min_y();
        while y > bottom {
            let look = self.look(x, y, z);
            let roof = look.flags & OBSIDIAN != 0 && self.roof_y.is_some_and(|r| y >= r);
            if look.flags & MAPPED == 0 || look.flags & self.hide != 0 || roof {
                y -= 1;
                continue;
            }
            let fluid = look.flags & FLUID;
            if fluid == 0 || look.flags & STURDY_TOP != 0 {
                let kind = if look.flags & LEAVES != 0 { m::LEAF } else { m::LAND };
                return (kind | self.color(look, x, y, z), y as i16, 0);
            }
            let mut depth = 1u8;
            let mut below = y - 1;
            while below > bottom && self.look(x, below, z).flags & FLUID != 0 {
                depth = depth.saturating_add(1);
                below -= 1;
            }
            if fluid == 2 {
                return (m::LAND | self.palette.lava, y as i16, 0);
            }
            let water = Look { rgb: self.palette.water, map_rgb: look.map_rgb, tint: Tint::Water, flags: look.flags };
            let mut rgb = self.color(water, x, y, z);
            if self.transparency {
                // See-through at every depth: the bottom keeps showing
                // under the water, less of it the deeper it is, and the
                // water itself darkens. Fitted to Xaero's map at noon over
                // sand and over dirt, 1 to 10 deep; past 15 it stays.
                let under = self.look(x, below, z);
                let bottom = self.color(under, x, below, z);
                let d = f32::from(depth.clamp(1, 15) - 1);
                let a = 0.716 + 0.0145 * d;
                let dark = 1.0 - 0.0185 * d;
                let ch = |s: u32, k: f32| {
                    let (w, g) = ((rgb >> s & 255) as f32, (bottom >> s & 255) as f32);
                    ((w * k * dark * a + g * (1.0 - a)).round().min(255.0) as u32) << s
                };
                rgb = ch(16, 0.895) | ch(8, 0.874) | ch(0, 0.849);
            }
            return (m::WATER | rgb, y as i16, depth);
        }
        (0, bottom as i16, 0)
    }

    /// One column for `cut`. `top` is the highest block of the chunk.
    fn column(&mut self, x: i32, z: i32, top: i32, cut: m::Cut) -> (u32, i16, u8) {
        let m::Cut::Below(cut_y) = cut else {
            return self.column_from(x, z, top);
        };
        if cut_y > top {
            // Open sky over the cut: the column as it is.
            return self.column_from(x, z, top);
        }
        // Down through what is solid at the cut; solid all the way is a wall.
        let floor = (cut_y - self.cave_depth).max(self.chunk.min_y());
        let mut y = cut_y;
        let mut wall = None;
        while y > floor {
            let look = self.look(x, y, z);
            if look.flags & (AIR | FLUID) != 0 || look.flags & MAPPED == 0 {
                return self.column_from(x, z, y);
            }
            if wall.is_none() {
                wall = Some(self.color(look, x, y, z));
            }
            y -= 1;
        }
        (m::WALL | m::LAND | wall.unwrap_or(0x30_3030), cut_y as i16, 0)
    }
}

/// The highest block of a chunk worth scanning from.
fn top_of(chunk: &horizon_client::chunk::Chunk, air: u32) -> i32 {
    (0..chunk.sections.len())
        .rev()
        .find(|&s| chunk.sections.get(s).is_some_and(|sec| !sec.is_uniform(air)))
        .map_or(chunk.min_y(), |s| chunk.min_y() + s as i32 * 16 + 15)
}

fn scan_tile(scan: &mut Scan<'_>, air: u32, cut: m::Cut) -> m::Tile {
    let top = scan.chunk.top(air);
    let mut tile = m::Tile::blank(scan.chunk.min_y() as i16);
    for z in 0..16 {
        for x in 0..16 {
            let (c, h, d) = scan.column(x, z, top, cut);
            let i = (z * 16 + x) as usize;
            tile.color[i] = c;
            tile.height[i] = h;
            tile.depth[i] = d;
            // What lights the top of it: the block over it (over the water),
            // or its own where it gives light, as lava does.
            if c & m::WALL == 0 && c & m::KIND != 0 {
                let (wx, wz) = (scan.chunk.x() * 16 + x, scan.chunk.z() * 16 + z);
                let at = |y: i32| (scan.light)(wx, y, wz);
                tile.light[i] = at(i32::from(h) + 1).max(at(i32::from(h)));
            }
        }
    }
    tile
}

/// The kinds of portal in a chunk: each section's palette is asked first,
/// so a section without one costs a look at its few palette entries.
fn portals_in(chunk: &horizon_client::chunk::Chunk, kinds: &[u8]) -> u8 {
    let kind = |id: u32| kinds.get(id as usize).copied().unwrap_or(0);
    let mut found = 0;
    for sec in chunk.sections.iter() {
        if !sec.blocks.maybe_has(|id| kind(id) != 0) {
            continue;
        }
        for bit in [m::NETHER_PORTAL, m::END_PORTAL, m::END_GATEWAY] {
            if found & bit == 0 && sec.blocks.has(|id| kind(id) & bit != 0) {
                found |= bit;
            }
        }
    }
    found
}

/// XaeroPlus's new chunks: each chunk that came is checked once, as soon
/// as the budget allows, before block changes reshape its palettes. Only
/// from a server: a world of one's own hands the client its own sections.
fn check_new_chunks(game: &Game<'_>) {
    if game.integrated.is_some() {
        return;
    }
    let started = Instant::now();
    for (key, chunk) in &game.world.chunks {
        if !m::with(|s| s.wants_new_check(*key)) {
            continue;
        }
        let wire: Vec<_> = chunk.sections.iter().map(|sec| sec.blocks.to_wire()).collect();
        let new = m::is_new_chunk(wire.iter().map(|(bits, palette, words)| (*bits, palette.as_slice(), *words)));
        m::with(|s| s.put_new_chunk(*key, new));
        if started.elapsed() >= Duration::from_micros(1000) {
            return;
        }
    }
}

/// Where the player is, for `atlas_mod`.
pub(super) fn here(game: &Game<'_>) -> Option<m::Here> {
    let p = game.native_player()?;
    Some(m::Here {
        pos: [p.x, p.y, p.z],
        dimension: p.dimension.to_owned(),
        yaw: p.yaw,
    })
}

/// The cut the maps show for the player now.
fn current_cut(game: &Game<'_>, settings: &m::Settings) -> Option<m::Cut> {
    let p = game.player.as_ref()?;
    let dimension = game.native_player()?.dimension;
    let head = (p.position.y + f64::from(p.dimensions.eye_height)).floor() as i32;
    let (bx, bz) = (p.position.x.floor() as i32, p.position.z.floor() as i32);
    let sky = |dx: i32, dz: i32| game.world.light(bx + dx, head, bz + dz) >> 4;
    let covered = match settings.auto_cave {
        // All nine columns around the player: one gap doesn't flip the map.
        0 => (-1..=1).all(|dx| (-1..=1).all(|dz| sky(dx, dz) == 0)),
        1 => sky(0, 0) == 0,
        _ => false,
    };
    let ceiling = settings.cave_nether && dimension == m::NETHER;
    Some(m::cut_for(settings.mode, settings.layer_y, head, covered, ceiling))
}

thread_local! {
    /// The server key worked out for (address, folder mode): the server
    /// list is read once a connection, not each frame.
    static SERVER_KEY: RefCell<Option<(String, usize, String)>> = const { RefCell::new(None) };
}

/// A server's key by the folder mode chosen (`m::server_key`), the server
/// list read only when the address or the mode changes.
fn server_key(address: &str, mode: usize) -> String {
    SERVER_KEY.with(|k| {
        let mut k = k.borrow_mut();
        if let Some((a, was, key)) = k.as_ref()
            && a == address
            && *was == mode
        {
            return key.clone();
        }
        let list: Vec<(String, String)> = if mode == m::FOLDER_NAME {
            std::env::current_dir()
                .map(|dir| horizon_protocol::servers::load(&horizon_client::multiplayer::servers_file(&dir.join("saves"))))
                .unwrap_or_default()
                .into_iter()
                .map(|e| (e.name, e.ip))
                .collect()
        } else {
            Vec::new()
        };
        let key = m::server_key(mode, address, &list);
        *k = Some((address.to_owned(), mode, key.clone()));
        key
    })
}

/// The world or server being played, naming its waypoints and maps.
fn world_key(game: &Game<'_>, folder: usize) -> Option<String> {
    let on_server = matches!((&game.integrated, &game.remote), (None, Some(_)));
    if !on_server {
        // Between connections: the list is read again (a server renamed).
        SERVER_KEY.with(|k| *k.borrow_mut() = None);
    }
    game.native_player()?;
    if let (None, Some(remote)) = (&game.integrated, &game.remote) {
        return Some(server_key(&remote.session.address, folder));
    }
    // The single player world's save folder, which the connection keeps
    // (worlds can share a name, never a folder).
    if let Some(folder) = game.remote.as_ref().and_then(|r| r.save_folder.as_deref()) {
        return Some(format!("world-{folder}"));
    }
    if let Some(folder) = game
        .world_icon
        .as_ref()
        .and_then(|icon| icon.path.parent()?.file_name())
    {
        // Else the icon's: the window keeps it from the moment its server
        // starts till the world has one.
        return Some(format!("world-{}", folder.to_string_lossy()));
    }
    // The icon is taken and forgotten: the world stays the one loaded.
    let current = m::with(|s| s.world.clone()).filter(|w| w.starts_with("world-"));
    let named = game.integrated.as_ref().map(|i| format!("world-{}", i.world_name));
    current.or(named).or_else(|| Some("world".into()))
}

/// Once a frame: settings, the world and dimension, the scan of the chunks
/// around the player, the images, and the mod's screen's state.
pub(super) fn frame(game: &mut Game<'_>) {
    let dir = game.native_data_dir(m::ID);
    let settings = {
        let g = &*game;
        m::with(|s| s.settings_with(|k| g.native_setting(m::ID, k)))
    };
    if let Some(changed) = m::with(|s| s.take_changed_settings()) {
        game.native_set_setting(m::ID, m::SETTINGS_FILE, &changed.to_text());
    }
    if let Some(remote) = game.remote.as_mut() {
        chat_tree(&mut remote.chat_tree);
    }
    let key = world_key(game, settings.server_folder);
    let dimension = game.native_player().map(|p| p.dimension.to_owned());
    m::with(|s| {
        s.load_world(key.clone(), dir.clone());
        let maps = match (&key, &dimension) {
            (Some(k), Some(d)) => Some(m::map_dir(&dir, k, d)),
            _ => None,
        };
        s.load_map(dimension.clone(), maps);
    });

    // Teleport (operators): the server checks the permission again.
    let op = game.ui.registries.permission >= 2;
    m::with(|s| s.can_teleport = op);
    if let Some(command) = m::with(|s| s.take_teleport())
        && let Err(e) = game.native_send_chat(&command)
    {
        game.native_chat(&format!("Atlas: can't teleport ({e})"));
    }

    if let Some(line) = m::with(|s| s.take_say())
        && let Err(e) = game.native_send_chat(&line)
    {
        game.native_chat(&format!("Atlas: can't share ({e})"));
    }
    if let Some(here) = here(game) {
        let dead = game.screen == crate::game::Screen::Dead;
        m::with(|s| s.track_death(dead, &here));
    }

    let close = m::with(|s| s.take_close());
    if close {
        game.native_mod_screen_close(m::ID);
    }
    let ours = game.native_mod_screen() == Some(m::ID);
    m::with(|s| s.sync_open(ours));

    if !game.native_on(m::ID) {
        return;
    }
    let Some(cut) = current_cut(game, &settings) else {
        m::with(|s| s.save_now_and_then(10.0));
        return;
    };
    m::with(|s| s.want_cut(cut));
    let cut = m::with(|s| s.cut);
    // Only the overworld's sky turns; elsewhere the maps are lit as by day.
    let overworld = game.native_player().is_some_and(|p| p.dimension == m::OVERWORLD);
    let ticks = game.native_clock().filter(|_| overworld).map(|c| c.day_time);
    m::with(|s| s.set_day_time(ticks));
    // The server's view distance (Login, SetChunkCacheRadius); in a world
    // of one's own, the render distance it is served at.
    let view = game.remote.as_ref().map_or(game.settings.render_distance, |r| r.view_distance);
    m::with(|s| s.view_distance = Some(view));
    scan(game, cut, &settings);
    share_client(game, &settings);
    if settings.new_chunks || settings.old_chunks {
        check_new_chunks(game);
    }
    m::with(|s| s.save_now_and_then(10.0));
    if settings.minimap {
        upload_minimap(game);
        if settings.icons != 0 {
            upload_faces(game);
        }
    }
    if m::with(|s| s.map_visible()) {
        upload_map_tiles(game);
    }
}

/// Scans the loaded chunks around the player, nearest first, for `cut` (and
/// the surface too, so the surface map grows underground), within a budget.
fn scan(game: &Game<'_>, cut: m::Cut, settings: &m::Settings) {
    let Some(p) = game.player.as_ref() else {
        return;
    };
    let facts = game.res.facts();
    let started = Instant::now();
    let budget = Duration::from_micros(2500);
    let (cx, cz) = ((p.position.x.floor() as i32) >> 4, (p.position.z.floor() as i32) >> 4);
    let radius = game.settings.render_distance.clamp(2, 32);
    let revision = game.world.revision;
    let air = game.world.air.0;
    let cuts: &[m::Cut] = if cut == m::Cut::Surface { &[m::Cut::Surface] } else { &[cut, m::Cut::Surface] };
    let world = &game.world;
    let light = |x: i32, y: i32, z: i32| world.light(x, y, z) & 15;
    let context = game.pack.context.clone();
    let render = &*context.render;
    PALETTE.with(|cell| {
        let mut slot = cell.borrow_mut();
        let stale = slot
            .as_ref()
            .is_none_or(|p| p.states != facts.states.len() || p.texture_layers != render.texture_layers);
        if stale {
            *slot = Some(Palette::new(facts, render));
        }
        let Some(palette) = slot.as_mut() else {
            return;
        };
        for ring in 0..=radius {
            for (dx, dz) in m::ring_offsets(ring) {
                let key = (cx + dx, cz + dz);
                let Some(chunk) = game.world.chunks.get(&key) else {
                    continue;
                };
                for &c in cuts {
                    // The surface is refreshed less often when it isn't shown.
                    let every = if c == cut { 1.0 } else { 5.0 };
                    if !m::with(|s| s.wants_scan(c, key, revision, every)) {
                        continue;
                    }
                    let mut scan = Scan {
                        chunk: Source::Live(chunk),
                        palette: &mut *palette,
                        facts,
                        render,
                        biomes: &context.biomes,
                        vanilla: settings.color_mode == 1,
                        hide: u16::from(!settings.flowers) * FLOWER
                            | u16::from(!settings.stained_glass) * GLASS
                            | u16::from(!settings.plants) * PLANT
                            | u16::from(!settings.leaves) * LEAVES,
                        cave_depth: settings.cave_depth,
                        roof_y: settings.obsidian_roof.then_some(settings.roof_y),
                        transparency: settings.transparency,
                        light: &light,
                    };
                    let tile = scan_tile(&mut scan, air, c);
                    m::with(|s| s.put_scan(c, key, revision, tile));
                    // The surface is scanned whenever the chunk changes:
                    // its portals with it.
                    if c == m::Cut::Surface {
                        let kinds = portals_in(chunk, &palette.portals);
                        m::with(|s| s.put_portals(key, kinds));
                    }
                    if started.elapsed() >= budget {
                        return;
                    }
                }
            }
        }
    });
    m::with(|s| s.forget_far_scans((cx, cz), radius + 8));
}

/// The map texture slot for slot key `id`, and whether it was just claimed
/// (blank: upload into it).
/// None when every slot is drawn this frame: try again on the next.
fn slot_for(game: &mut Game<'_>, id: i32) -> Option<(usize, bool)> {
    if let Some(slot) = game.maps.slots.show(&id) {
        return Some((slot, false));
    }
    let (slot, old) = game.maps.slots.claim(id)?;
    if let Some(old) = old {
        m::with(|s| {
            s.images.forget_id(old);
        });
    }
    Some((slot, true))
}

/// Uploads a 128 x 128 image into map texture slot `slot`.
fn upload(game: &mut Game<'_>, slot: usize, rgba: Vec<u8>) -> bool {
    let Some(name) = horizon_client::hud::map_slot_sprite(slot) else {
        return false;
    };
    let Some(rect) = game.gui.atlas.sprites.get(name).copied() else {
        return false;
    };
    let (w, h) = (game.gui.atlas.width as f32, game.gui.atlas.height as f32);
    game.map_patches.push(horizon_client::font::Patch {
        x: (rect.u0 * w).round() as u32,
        y: (rect.v0 * h).round() as u32,
        width: m::MINI as u32,
        height: m::MINI as u32,
        rgba,
    });
    true
}

fn upload_minimap(game: &mut Game<'_>) {
    let Some(p) = game.native_player() else {
        return;
    };
    let (x, z, yaw) = (p.x, p.z, p.yaw);
    if let Some([pw, ph]) = game.native_physical_window_size() {
        let (w, h) = game.gui_size();
        m::with(|s| s.size_image([w, h], [pw as f32, ph as f32]));
    }
    let world = &game.world;
    let light = |x: i32, y: i32, z: i32| world.light(x, y, z) & 15;
    let changed = m::with(|s| s.update_minimap_lit(x, z, yaw, &light));
    // Again now and then: the atlas is replaced when resources reload.
    let due = m::with(|s| s.mini_upload_due());
    if changed || due {
        let (n, image) = m::with(|s| (s.mini_n as u32, std::mem::take(&mut s.mini_image)));
        let done = game.native_mod_image(n, n, &image);
        m::with(|s| {
            s.mini_image = image;
            s.mini_ready = done;
        });
    }
}

/// Composes and uploads the world map's tiles that changed, a few a frame.
fn upload_map_tiles(game: &mut Game<'_>) {
    if let Some([pw, ph]) = game.native_physical_window_size() {
        let (w, h) = game.gui_size();
        m::with(|s| s.set_gui_scale([w, h], [pw as f32, ph as f32]));
    }
    let tiles = m::with(|s| {
        s.begin_map_frame();
        s.map.tiles(s.screen_size, s.map_cut(), s.gui_scale)
    });
    let mut budget = 6;
    // Composing far out reads many columns: a few milliseconds a frame at most.
    let started = Instant::now();
    for (key, _) in tiles {
        let id = m::with(|s| s.images.id(key));
        let Some((slot, fresh)) = slot_for(game, id) else {
            // No slot free this frame: not drawn till one is.
            m::with(|s| s.images.slots.remove(&key));
            continue;
        };
        let (stamp, shown) = m::with(|s| (s.tile_stamp(key), s.images.stamps.get(&key).copied()));
        if !fresh && shown == Some(stamp) {
            m::with(|s| s.images.slots.insert(key, slot));
            continue;
        }
        if budget == 0 || started.elapsed() > Duration::from_millis(4) {
            if fresh {
                m::with(|s| s.images.slots.remove(&key));
            }
            continue;
        }
        budget -= 1;
        let (image, whole) = m::with(|s| s.compose_tile(key));
        if upload(game, slot, image) {
            m::with(|s| {
                // Not whole: made again once the rest of it is read.
                if whole {
                    s.images.stamps.insert(key, stamp);
                } else {
                    s.images.stamps.remove(&key);
                }
                s.images.slots.insert(key, slot);
            });
        }
    }
}

/// Each mob's texture and where its face is on it (`[x, y, w, h]`).
const FACES: &[(&str, &str, [u32; 4])] = &[
    ("zombie", "zombie/zombie", [8, 8, 8, 8]),
    ("husk", "zombie/husk", [8, 8, 8, 8]),
    ("drowned", "zombie/drowned", [8, 8, 8, 8]),
    ("skeleton", "skeleton/skeleton", [8, 8, 8, 8]),
    ("stray", "skeleton/stray", [8, 8, 8, 8]),
    ("wither_skeleton", "skeleton/wither_skeleton", [8, 8, 8, 8]),
    ("creeper", "creeper/creeper", [8, 8, 8, 8]),
    ("enderman", "enderman/enderman", [8, 8, 8, 8]),
    ("spider", "spider/spider", [40, 12, 8, 8]),
    ("cave_spider", "spider/cave_spider", [40, 12, 8, 8]),
    ("pig", "pig/pig_temperate", [8, 8, 8, 8]),
    ("sheep", "sheep/sheep", [8, 8, 6, 6]),
    ("cow", "cow/cow_temperate", [6, 6, 8, 8]),
    ("chicken", "chicken/chicken_temperate", [3, 3, 4, 6]),
    ("villager", "villager/villager", [8, 8, 8, 10]),
    ("witch", "witch", [8, 8, 8, 10]),
    ("wolf", "wolf/wolf", [4, 4, 6, 6]),
    ("iron_golem", "iron_golem/iron_golem", [8, 8, 8, 10]),
    ("cat", "cat/cat_tabby", [5, 5, 5, 4]),
    ("ocelot", "cat/ocelot", [5, 5, 5, 4]),
    ("cod", "fish/cod", [0, 7, 7, 4]),
    ("salmon", "fish/salmon", [0, 8, 8, 5]),
    ("pufferfish", "fish/pufferfish", [8, 8, 8, 8]),
    ("tropical_fish", "fish/tropical_a", [0, 6, 6, 3]),
    ("fox", "fox/fox", [7, 11, 8, 6]),
    ("bee", "bee/bee", [10, 10, 7, 7]),
    ("axolotl", "axolotl/axolotl_lucy", [5, 6, 8, 5]),
    ("panda", "panda/panda", [9, 15, 13, 10]),
    ("polar_bear", "bear/polarbear", [7, 7, 7, 7]),
    ("squid", "squid/squid", [12, 12, 12, 16]),
    ("glow_squid", "squid/glow_squid", [12, 12, 12, 16]),
    ("slime", "slime/slime", [8, 8, 8, 8]),
    ("magma_cube", "slime/magmacube", [8, 8, 8, 8]),
    ("ghast", "ghast/ghast", [32, 32, 32, 32]),
    ("piglin", "piglin/piglin", [8, 8, 10, 8]),
    ("zombified_piglin", "piglin/zombified_piglin", [8, 8, 10, 8]),
    ("piglin_brute", "piglin/piglin_brute", [8, 8, 10, 8]),
    ("hoglin", "hoglin/hoglin", [80, 4, 16, 10]),
    ("zoglin", "hoglin/zoglin", [80, 4, 16, 10]),
    ("strider", "strider/strider", [16, 16, 16, 14]),
    ("guardian", "guardian/guardian", [16, 16, 12, 12]),
    ("elder_guardian", "guardian/guardian_elder", [16, 16, 12, 12]),
    ("pillager", "illager/pillager", [8, 8, 8, 10]),
    ("vindicator", "illager/vindicator", [8, 8, 8, 10]),
    ("evoker", "illager/evoker", [8, 8, 8, 10]),
    ("ravager", "illager/ravager", [16, 16, 16, 20]),
    ("zombie_villager", "zombie_villager/zombie_villager", [8, 8, 8, 10]),
    ("wandering_trader", "wandering_trader/wandering_trader", [8, 8, 8, 10]),
    ("horse", "horse/horse_brown", [0, 16, 10, 8]),
    ("donkey", "horse/donkey", [0, 16, 10, 8]),
    ("mule", "horse/mule", [0, 16, 10, 8]),
    ("llama", "llama/llama_creamy", [9, 9, 4, 4]),
    ("trader_llama", "llama/llama_creamy", [9, 9, 4, 4]),
    ("phantom", "phantom/phantom", [5, 5, 7, 3]),
    ("warden", "warden/warden", [10, 42, 16, 16]),
    ("allay", "allay/allay", [5, 5, 5, 5]),
    ("snow_golem", "snow_golem/snow_golem", [8, 8, 8, 8]),
    ("wither", "wither/wither", [8, 8, 8, 8]),
    ("bogged", "skeleton/bogged", [8, 8, 8, 8]),
    ("breeze", "breeze/breeze", [8, 8, 8, 8]),
    ("dolphin", "dolphin/dolphin", [6, 6, 8, 7]),
    ("mooshroom", "cow/mooshroom_red", [6, 6, 8, 8]),
    ("bat", "bat/bat", [0, 7, 9, 6]),
    ("blaze", "blaze/blaze", [8, 8, 8, 8]),
];

// The sheet is 8 x 8 cells.
const _: () = assert!(FACES.len() <= 64);

/// A PNG as (width, RGBA).
fn read_png(path: &std::path::Path) -> Option<(usize, Vec<u8>)> {
    let bytes = horizon_core::prepared_files::read(path).ok()?;
    let mut decoder = png::Decoder::new(std::io::Cursor::new(bytes));
    decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
    let mut reader = decoder.read_info().ok()?;
    let mut buf = vec![0; reader.output_buffer_size()?];
    let info = reader.next_frame(&mut buf).ok()?;
    let channels = info.color_type.samples();
    let mut rgba = Vec::with_capacity(info.width as usize * info.height as usize * 4);
    for px in buf[..info.buffer_size()].chunks_exact(channels) {
        match channels {
            4 => rgba.extend_from_slice(px),
            3 => rgba.extend_from_slice(&[px[0], px[1], px[2], 255]),
            2 => rgba.extend_from_slice(&[px[0], px[0], px[0], px[1]]),
            _ => rgba.extend_from_slice(&[px[0], px[0], px[0], 255]),
        }
    }
    Some((info.width as usize, rgba))
}

/// Keeps the mob face sheet in a map texture slot: 16 x 16 texel cells.
fn upload_faces(game: &mut Game<'_>) {
    let Some((slot, fresh)) = slot_for(game, m::FACES_SLOT_KEY) else {
        return;
    };
    if !fresh && m::with(|s| s.face_slot == Some(slot)) {
        return;
    }
    let root = game.options.resources.join("assets/minecraft/textures/entity");
    let mut sheet = vec![0u8; m::MINI * m::MINI * 4];
    let mut faces = std::collections::HashMap::new();
    for (i, (mob, file, [fx, fy, fw, fh])) in FACES.iter().enumerate() {
        let Some((width, rgba)) = read_png(&root.join(format!("{file}.png"))) else {
            continue;
        };
        let (cx, cy) = (i % 8 * 16, i / 8 * 16);
        // Faces over 16 texels (a ghast's 32) every k-th texel: a cell's 16.
        let k = (*fw.max(fh)).div_ceil(16) as usize;
        let (w, h) = ((*fw as usize / k).max(1), (*fh as usize / k).max(1));
        for y in 0..h {
            for x in 0..w {
                let from = ((*fy as usize + y * k) * width + *fx as usize + x * k) * 4;
                let to = ((cy + y) * m::MINI + cx + x) * 4;
                if let (Some(px), Some(out)) = (rgba.get(from..from + 4), sheet.get_mut(to..to + 4)) {
                    out.copy_from_slice(px);
                }
            }
        }
        faces.insert(format!("minecraft:{mob}"), [cx as f32, cy as f32, w as f32, h as f32]);
    }
    if upload(game, slot, sheet) {
        m::with(|s| {
            s.faces = faces;
            s.face_slot = Some(slot);
        });
    }
}

/// The entities the minimap's dots stand for, within `reach` blocks, the
/// nearest `limit`. `skins` are the players' skin sprites by UUID.
fn dots(
    game: &Game<'_>,
    here: &m::Here,
    reach: f64,
    settings: &m::Settings,
    skins: &std::collections::HashMap<u128, String>,
) -> Vec<m::Dot> {
    let near = |x: f64, z: f64| (x - here.pos[0]).abs() <= reach && (z - here.pos[2]).abs() <= reach;
    let mut out = Vec::new();
    for mob in game.mobs.iter() {
        if mob.removed || !near(mob.position.x, mob.position.z) {
            continue;
        }
        if settings.hide_invisible && (mob.invisible || mob.has_effect("minecraft:invisibility")) {
            continue;
        }
        let uuid = game.remote_player_uuid(mob.id);
        let player = mob.kind.id == "minecraft:player" || uuid.is_some();
        let kind = if player {
            m::DotKind::Player
        } else if mob.kind.category == "misc" {
            m::DotKind::Other
        } else {
            m::DotKind::Mob
        };
        let icon = match uuid.and_then(|u| skins.get(&u)) {
            Some(skin) => m::Icon::Skin(skin.clone()),
            None if player => m::Icon::None,
            None => m::Icon::Mob(mob.kind.id.clone()),
        };
        let name = game
            .remote_player_name(mob.id)
            .map(str::to_owned)
            .or_else(|| Some(m::biome_label(&mob.kind.id)));
        out.push(m::Dot {
            pos: [mob.position.x, mob.position.y, mob.position.z],
            kind,
            icon,
            name,
        });
    }
    for item in game.dropped.iter() {
        if near(item.position.x, item.position.z) {
            out.push(m::Dot {
                pos: [item.position.x, item.position.y, item.position.z],
                kind: m::DotKind::Item,
                icon: m::Icon::Item(item.stack.item.to_string()),
                name: Some(m::biome_label(&item.stack.item)),
            });
        }
    }
    for other in game.others.iter() {
        if near(other.position.x, other.position.z) {
            out.push(m::Dot {
                pos: [other.position.x, other.position.y, other.position.z],
                kind: m::DotKind::Other,
                icon: m::Icon::None,
                name: Some(m::biome_label(&other.kind)),
            });
        }
    }
    let away = |d: &m::Dot| (d.pos[0] - here.pos[0]).powi(2) + (d.pos[2] - here.pos[2]).powi(2);
    out.sort_by(|a, b| away(a).total_cmp(&away(b)));
    out.truncate(settings.entity_limit.max(0) as usize);
    out
}

/// Draws what `atlas_mod` laid out.
pub(super) fn paint(game: &Game<'_>, batch: &mut horizon_client::hud::HudBatch, draws: Vec<m::Draw>) {
    for draw in draws {
        match draw {
            m::Draw::Fill(rect, argb) => game.native_fill(batch, rect, argb),
            m::Draw::Text(text, at, rgb, shadow) => game.native_text(batch, &text, at, rgb, shadow),
            m::Draw::Quad(points, argb) => game.native_quad(batch, points, argb),
            m::Draw::Item(item, at, size) => {
                game.native_item(batch, &item, at, size);
            }
            m::Draw::Skin(skin, dst) => {
                // The face and the hat over it, on a 64 x 64 skin.
                game.native_sprite(batch, &skin, [8.0, 8.0, 8.0, 8.0], dst);
                game.native_sprite(batch, &skin, [40.0, 8.0, 8.0, 8.0], dst);
            }
            m::Draw::Nine(sprite, rect, argb) => game.native_gui_nine_slice(batch, sprite, rect, argb),
            m::Draw::Label(text, at, argb, scale, shadow) => {
                let start = batch.vertices.len();
                let [a, r, g, b] = argb.to_be_bytes();
                let color = horizon_client::hud::rgba(r, g, b, a);
                let text = horizon_client::text::Text::literal(text);
                batch.text_styled(&game.gui.atlas, &text, at[0], at[1], color, shadow);
                batch.scale_since(start, at[0], at[1], scale, scale);
            }
            m::Draw::ModImage(src, dst, tint) => {
                paint_image(game, batch, horizon_client::hud::MOD_IMAGE_SPRITE, src, dst, tint);
            }
            m::Draw::Image(slot, src, dst, tint) => {
                if let Some(name) = horizon_client::hud::map_slot_sprite(slot) {
                    paint_image(game, batch, name, src, dst, tint);
                }
            }
        }
    }
}

/// Part `src` of sprite `name`, in texels, stretched into `dst`, tinted.
fn paint_image(
    game: &Game<'_>,
    batch: &mut horizon_client::hud::HudBatch,
    name: &str,
    src: [f32; 4],
    dst: [f32; 4],
    tint: u32,
) {
    let Some(mut r) = game.gui.atlas.sprites.get(name).copied() else {
        return;
    };
    let (du, dv) = ((r.u1 - r.u0) / r.w as f32, (r.v1 - r.v0) / r.h as f32);
    r.u0 += src[0] * du;
    r.v0 += src[1] * dv;
    r.u1 = r.u0 + src[2] * du;
    r.v1 = r.v0 + src[3] * dv;
    let [a, red, g, bl] = tint.to_be_bytes();
    batch.rect_uv(dst[0], dst[1], dst[2], dst[3], r, horizon_client::hud::rgba(red, g, bl, a));
}

/// The HUD: the minimap in its corner and the waypoints' labels in the world.
pub(super) fn hud(
    game: &Game<'_>,
    batch: &mut horizon_client::hud::HudBatch,
    corners: &mut horizon_client::extras_hud::Corners,
    skins: &std::collections::HashMap<u128, String>,
) {
    if !game.native_on(m::ID) {
        return;
    }
    let Some(here) = here(game) else {
        return;
    };
    let settings = m::with(|s| s.settings());
    let gui = [batch.width, batch.height];
    let measure = |t: &str| game.native_text_width(t);

    // Labels in the world, seen from the camera the world was drawn from.
    // This frame's camera, kept by the `camera` injection as the game posed
    // it, with the field of view the world is drawn with; the locator bar's,
    // a frame behind, else.
    let partial = game.clock.camera_fraction() as f32;
    let camera = m::with(|s| s.frame_camera)
        .map(|(pos, yaw, pitch)| m::Camera {
            pos,
            yaw,
            pitch,
            fov: game.fov_degrees(partial, pos),
        })
        .or_else(|| game.locator_camera.map(|(pos, yaw, pitch, fov)| m::Camera { pos, yaw, pitch, fov }));
    if let Some(camera) = camera {
        let draws = m::with(|s| s.labels(camera, here.pos, &here.dimension, gui, &measure));
        paint(game, batch, draws);
    }

    // The minimap, unless the world map covers it.
    if !settings.minimap || m::with(|s| s.map_visible()) {
        return;
    }
    if settings.hide_under_screen && !game.native_playing() {
        return;
    }
    let corner = horizon_client::extras::Corner::ALL[settings.corner.min(3)];
    if settings.hide_under_f3 && !game.native_corner_shown(corner) {
        return;
    }
    let p = horizon_core::geometry::Vec3::new(here.pos[0], here.pos[1], here.pos[2]);
    let info = m::MiniInfo {
        biome: game.biome_name_at(p),
        day_time: game.native_clock().map(|c| c.day_time),
        light: Some(game.native_light(here.pos.map(|v| v.floor() as i32))),
        weather: Some(game.native_weather()),
    };
    let reach = m::with(|s| s.mini_reach());
    let dots = if settings.dots {
        let all = dots(game, &here, reach, &settings, skins);
        m::with(|s| s.visible_dots(all, here.pos[1]))
    } else {
        Vec::new()
    };
    let [w, h] = m::with(|s| s.minimap_box(gui, &here, &info, &measure));
    let centered = settings.center_enlarged && m::with(|s| s.enlarged);
    let (x, y) = if centered {
        ((gui[0] - w) / 2.0, (gui[1] - h) / 2.0)
    } else {
        corners.place(corner, w, h)
    };
    let draws = m::with(|s| s.minimap_hud(gui, [x, y], &here, &info, &dots, &measure));
    paint(game, batch, draws);
}

// ---- Map sharing -----------------------------------------------------------
//
// The server's side runs on the server's thread (a dedicated server's, or a
// world of one's own opened to LAN), with state of its own; the client's in
// the window's frame. See `Map sharing` in core.rs.

/// How long the server's thread spends a level tick on looking at chunks.
const SHARE_SCAN_BUDGET: Duration = Duration::from_micros(600);
/// How often a loaded chunk is looked at again for changes.
const SHARE_RESCAN: Duration = Duration::from_secs(30);
/// How long the window spends a frame colouring shared chunks.
const SHARE_APPLY_BUDGET: Duration = Duration::from_micros(1500);

#[derive(Default)]
struct ServerSide {
    share: m::ShareServer,
    dedicated: bool,
    settings: Option<m::Settings>,
    last_text: Option<String>,
    read_at: Option<Instant>,
    pumped_at: Option<Instant>,
    /// Loaded chunks to look at, per dimension, each when it is due: those
    /// just loaded, and those looked at before (each queue in due order).
    queue: std::collections::HashMap<String, std::collections::VecDeque<((i32, i32), Instant)>>,
    again: std::collections::HashMap<String, std::collections::VecDeque<((i32, i32), Instant)>>,
    queued: std::collections::HashSet<(String, (i32, i32))>,
    /// The dimensions whose loaded chunks were queued when sharing began.
    seeded: std::collections::HashSet<String>,
    /// The flags of each block state, worked out once.
    flags: Vec<Option<u16>>,
    told_full: bool,
    /// A share closed without waiting, still writing.
    closing: Option<std::thread::JoinHandle<()>>,
    /// The longest a level tick's share work took, for the log at the stop.
    slowest: Duration,
}

thread_local! {
    static SERVER: RefCell<ServerSide> = RefCell::new(ServerSide::default());
}

/// Who the server shares with, from the setting: Auto is everyone on a
/// dedicated server, nobody from a world of one's own.
fn share_mode(settings: &m::Settings, dedicated: bool) -> usize {
    match settings.share_map {
        m::SHARE_AUTO if dedicated => m::SHARE_ALL,
        m::SHARE_AUTO => m::SHARE_OFF,
        mode => mode,
    }
}

/// The server is starting: whether it is a dedicated one.
pub(super) fn share_server_start(dedicated: bool) {
    SERVER.with(|cell| cell.borrow_mut().dedicated = dedicated);
}

/// The server is stopping: everything is written, then the disk thread stops.
pub(super) fn share_server_stop() {
    SERVER.with(|cell| {
        let mut sv = cell.borrow_mut();
        if sv.share.dir.is_some() {
            eprintln!("Atlas: map sharing took at most {:.2} ms a tick", sv.slowest.as_secs_f64() * 1000.0);
        }
        sv.share.close();
        if let Some(old) = sv.closing.take() {
            let _ = old.join();
        }
        sv.queue.clear();
        sv.again.clear();
        sv.queued.clear();
        sv.seeded.clear();
    });
}

/// A chunk of `dimension` loaded on the server: looked at soon, once its
/// light is there.
pub(super) fn share_chunk_loaded(dimension: &str, chunk: [i32; 2]) {
    SERVER.with(|cell| {
        let mut sv = cell.borrow_mut();
        if sv.share.dir.is_none() {
            return;
        }
        let key = (chunk[0], chunk[1]);
        if sv.queued.insert((dimension.to_owned(), key)) {
            let due = Instant::now() + Duration::from_secs(2);
            sv.queue.entry(dimension.to_owned()).or_default().push_back((key, due));
        }
    });
}

/// A chunk left the server level: remove stale scan tickets so a later
/// reload is queued immediately instead of waiting for the 30-second rescan.
pub(super) fn share_chunk_unloaded(dimension: &str, chunk: [i32; 2]) {
    SERVER.with(|cell| {
        let mut sv = cell.borrow_mut();
        let key = (chunk[0], chunk[1]);
        sv.queued.remove(&(dimension.to_owned(), key));
        let empty_queue = if let Some(queue) = sv.queue.get_mut(dimension) {
            queue.retain(|(queued, _)| *queued != key);
            queue.is_empty()
        } else {
            false
        };
        if empty_queue {
            sv.queue.remove(dimension);
        }
        let empty_again = if let Some(queue) = sv.again.get_mut(dimension) {
            queue.retain(|(queued, _)| *queued != key);
            queue.is_empty()
        } else {
            false
        };
        if empty_again {
            sv.again.remove(dimension);
        }
    });
}

/// A level closed: have its share written.
pub(super) fn share_level_unload() {
    SERVER.with(|cell| cell.borrow().share.flush());
}

/// A player left.
pub(super) fn share_player_left(player: u128) {
    SERVER.with(|cell| cell.borrow_mut().share.leave(player));
}

/// A message from a player's client.
pub(super) fn share_from_client(game: &Game<'_>, player: u128, channel: &str, data: &[u8]) {
    if channel != m::SHARE_CHANNEL {
        return;
    }
    let Some((dimension, since)) = m::decode_hello(data) else {
        return;
    };
    let Some(p) = game.native_server_players().into_iter().find(|p| p.uuid == player) else {
        return;
    };
    // Where they are, or where they are going: the catch-up waits till the
    // server has them in that dimension.
    let at = ((p.position[0].floor() as i32) >> 4, (p.position[2].floor() as i32) >> 4);
    SERVER.with(|cell| cell.borrow_mut().share.hello(player, &dimension, since, at));
}

/// What the share keeps of chunk `key` of the level in place, or None when
/// it isn't loaded.
fn share_extract(game: &Game<'_>, flags: &mut Vec<Option<u16>>, key: (i32, i32)) -> Option<m::SharedChunk> {
    let chunk = game.world.chunks.get(&key)?;
    let facts = game.res.facts();
    if flags.len() != facts.states.len() {
        *flags = vec![None; facts.states.len()];
    }
    let air = game.world.air.0;
    let top = top_of(chunk, air);
    let bottom = chunk.min_y();
    let mut flag = |id: u32| -> u16 {
        match flags.get_mut(id as usize) {
            Some(Some(f)) => *f,
            Some(slot) => *slot.insert(state_flags(id, facts)),
            None => AIR,
        }
    };
    let mut columns = Vec::with_capacity(256);
    for z in 0..16 {
        for x in 0..16 {
            let mut cache: Vec<(u32, u16)> = Vec::new();
            let mut part_of = |s: u32| -> m::Part {
                let f = match cache.iter().find(|c| c.0 == s) {
                    Some(c) => c.1,
                    None => {
                        let f = flag(s);
                        cache.push((s, f));
                        f
                    }
                };
                if f & MAPPED == 0 {
                    m::Part::Skip
                } else if f & FLUID != 0 && f & STURDY_TOP == 0 {
                    m::Part::Fluid
                } else if f & (FLOWER | GLASS | PLANT | LEAVES | OBSIDIAN) != 0 {
                    m::Part::Through
                } else {
                    m::Part::Ground
                }
            };
            let runs = m::share_column(top, bottom, |y| chunk.get(x, y, z), &mut part_of);
            let surface = runs.first().map_or(bottom, |r| r.top);
            let (wx, wz) = (key.0 * 16 + x, key.1 * 16 + z);
            let light = (game.world.light(wx, surface + 1, wz) & 15).max(game.world.light(wx, surface, wz) & 15);
            columns.push(m::SharedColumn { biome: chunk.biome(x, surface, z), light, runs });
        }
    }
    Some(m::SharedChunk { x: key.0, z: key.1, min_y: bottom, columns })
}

/// After each level's tick on the server: reads the settings now and then,
/// opens or closes the share, looks at due chunks of this level within a
/// budget, and once a tick sends what is due.
pub(super) fn share_level_tick(game: &mut Game<'_>, dimension: &str) {
    if game.remote.is_some() {
        return;
    }
    let tick_started = Instant::now();
    let world_dir = game.native_world_dir();
    // Horizon API 80 exposes the integrated host's LAN guests here. A remote
    // dedicated server must run its own compatible server-side implementation
    // before it can offer JourneyMap data to clients.
    let players = game.native_server_players();
    let sends = SERVER.with(|cell| {
        let mut sv = cell.borrow_mut();
        let sv = &mut *sv;
        if sv.read_at.is_none_or(|t| t.elapsed() >= Duration::from_secs(5)) {
            // The window may be writing the file: a read is taken when it is
            // whole, when it is the first, or when it is as it was last time
            // (a file left by hand, or from an older Atlas, short of some
            // lines); a half-written one waits for the next. No file: the
            // defaults.
            let text = game.native_setting(m::ID, m::SETTINGS_FILE);
            match &text {
                None => sv.settings = Some(m::Settings::default()),
                Some(t) => {
                    if let Some(read) = m::Settings::read_whole(t) {
                        sv.settings = Some(read);
                    } else if sv.settings.is_none() || sv.last_text.as_ref() == Some(t) {
                        sv.settings = Some(m::Settings::read(|k| (k == m::SETTINGS_FILE).then(|| t.clone())));
                    }
                }
            }
            sv.last_text = text;
            sv.read_at = Some(Instant::now());
        }
        let settings = sv.settings.unwrap_or_default();
        let mode = share_mode(&settings, sv.dedicated);
        if mode == m::SHARE_OFF || world_dir.is_none() {
            if sv.share.dir.is_some() {
                // Turned off while running: no wait on this thread.
                sv.closing = sv.share.detach();
                sv.queue.clear();
                sv.again.clear();
                sv.queued.clear();
                sv.seeded.clear();
            }
            return Vec::new();
        }
        if let Some(dir) = world_dir {
            if sv.share.dir.is_none() {
                // One closed a moment ago may still be writing the folder.
                if let Some(old) = sv.closing.take() {
                    let _ = old.join();
                }
                eprintln!("Atlas: sharing the map with {}", if mode == m::SHARE_OPS { "operators" } else { "everyone" });
            }
            sv.share.open(dir.join("atlas-share"));
        }
        // The chunks each level had loaded before sharing began, at its
        // first tick since (the level in place is this one).
        if sv.seeded.insert(dimension.to_owned()) {
            let now = Instant::now();
            let q = sv.queue.entry(dimension.to_owned()).or_default();
            for &key in game.world.chunks.keys() {
                if sv.queued.insert((dimension.to_owned(), key)) {
                    q.push_back((key, now));
                }
            }
        }
        // Chunks of this level that are due, within the budget.
        if sv.share.ready() {
            let started = Instant::now();
            let now = Instant::now();
            // The new ones first, then the ones due again; each queue is in
            // due order, so the first not due ends it.
            for again in [false, true] {
                loop {
                    if started.elapsed() >= SHARE_SCAN_BUDGET {
                        break;
                    }
                    let q = if again { sv.again.get_mut(dimension) } else { sv.queue.get_mut(dimension) };
                    let Some(q) = q else {
                        break;
                    };
                    match q.front() {
                        Some(&(_, due)) if due <= now => {}
                        _ => break,
                    }
                    let Some((key, _)) = q.pop_front() else {
                        break;
                    };
                    let Some(chunk) = share_extract(game, &mut sv.flags, key) else {
                        // Unloaded: forgotten till it loads again.
                        sv.queued.remove(&(dimension.to_owned(), key));
                        continue;
                    };
                    sv.share.observe(dimension, &chunk);
                    sv.again.entry(dimension.to_owned()).or_default().push_back((key, now + SHARE_RESCAN));
                }
            }
            if sv.share.full && !sv.told_full {
                sv.told_full = true;
                eprintln!("Atlas: the shared map is full ({} chunks); new chunks aren't shared", m::MAX_SHARED_CHUNKS);
            }
        }
        // Once a tick, whichever level ticks first.
        if sv.pumped_at.is_some_and(|t| t.elapsed() < Duration::from_millis(45)) {
            return Vec::new();
        }
        sv.pumped_at = Some(Instant::now());
        let allowed: Vec<u128> = players
            .iter()
            .filter(|p| mode == m::SHARE_ALL || p.permission >= 2)
            .map(|p| p.uuid)
            .collect();
        let here: std::collections::HashMap<u128, String> =
            players.iter().map(|p| (p.uuid, p.dimension.clone())).collect();
        let mut sends = sv.share.offers(&allowed);
        sends.extend(sv.share.tick(settings.share_rate.max(1) as usize * 1024, &here));
        sends
    });
    for (player, data) in sends {
        // A full tick's worth was already sent: the rest waits (the share
        // sends at most a few a tick).
        let _ = game.native_net_send_to_player(player, m::SHARE_CHANNEL, &data);
    }
    let took = tick_started.elapsed();
    SERVER.with(|cell| {
        let mut sv = cell.borrow_mut();
        sv.slowest = sv.slowest.max(took);
    });
}

/// A message from the server, on the window.
pub(super) fn share_from_server(channel: &str, data: &[u8]) {
    if channel != m::SHARE_CHANNEL {
        return;
    }
    m::with(|s| {
        if m::FromServer::decode(data) == Some(m::FromServer::Offer) {
            // Offered (again): say hello for the map in place.
            s.share_link.offered = true;
            s.share_link.from = s.world.clone();
            s.maps.shared.hello_for = None;
            return;
        }
        // Only what the player said yes to.
        if !s.settings().server_map || !s.share_wanted() {
            return;
        }
        if let Some(dimension) = s.map_dimension.clone() {
            s.maps.shared.receive(&dimension, data);
        }
    });
}

/// The window's side, each frame: the hello once the server offered its map
/// (again for each dimension), and the shared chunks coloured within a
/// budget. The player's own scan of a loaded chunk wins over the server's.
fn share_client(game: &mut Game<'_>, settings: &m::Settings) {
    // Not on a server, or on one's own (single player, a world opened to
    // LAN): an offer is of the next one only; one's own map is already here.
    if game.remote.is_none() || game.integrated.is_some() {
        m::with(|s| s.share_link = m::ShareLink::default());
        return;
    }
    if !settings.server_map {
        // Re-enabling server maps later must issue a fresh hello rather than
        // reusing a request gate from before the setting was disabled.
        m::with(|s| s.maps.shared.hello_for = None);
        return;
    }
    if let Some(hint) = m::with(|s| s.take_share_hint()) {
        game.native_chat(&hint);
    }
    // Downloaded only once the player said so (the world map asks).
    let (offered, dir, hello_for, since, dimension) = m::with(|s| {
        let offered = s.share_link.offered && s.share_wanted();
        (offered, s.maps.dir.clone(), s.maps.shared.hello_for.clone(), s.maps.shared.since, s.map_dimension.clone())
    });
    if offered
        && dir.is_some()
        && hello_for != dir
        && let Some(dimension) = dimension
    {
        // Until the player has joined this fails; it is tried next frame.
        if game.native_net_send_to_server(m::SHARE_CHANNEL, &m::encode_hello(&dimension, since)).is_ok() {
            m::with(|s| s.maps.shared.hello_for = dir);
        }
    }
    if m::with(|s| s.maps.shared.inbox.is_empty()) {
        return;
    }
    let facts = game.res.facts();
    let air = game.world.air.0;
    let context = game.pack.context.clone();
    let render = &*context.render;
    let started = Instant::now();
    PALETTE.with(|cell| {
        let mut slot = cell.borrow_mut();
        let stale = slot
            .as_ref()
            .is_none_or(|p| p.states != facts.states.len() || p.texture_layers != render.texture_layers);
        if stale {
            *slot = Some(Palette::new(facts, render));
        }
        let Some(palette) = slot.as_mut() else {
            return;
        };
        while started.elapsed() < SHARE_APPLY_BUDGET {
            let Some(item) = m::with(|s| s.maps.shared.inbox.pop_front()) else {
                return;
            };
            let chunk = match item {
                m::Shared::Done(upto) => {
                    m::with(|s| s.maps.shared.since = s.maps.shared.since.max(upto));
                    continue;
                }
                m::Shared::Chunk(c) => c,
            };
            let key = (chunk.x, chunk.z);
            // The player's own scan of it wins.
            if m::with(|s| s.scans.contains_key(&(m::Cut::Surface, key))) {
                continue;
            }
            let light = |x: i32, _y: i32, z: i32| chunk.light(x - chunk.x * 16, z - chunk.z * 16);
            let mut scan = Scan {
                chunk: Source::Shared(&chunk, air),
                palette: &mut *palette,
                facts,
                render,
                biomes: &context.biomes,
                vanilla: settings.color_mode == 1,
                hide: u16::from(!settings.flowers) * FLOWER
                    | u16::from(!settings.stained_glass) * GLASS
                    | u16::from(!settings.plants) * PLANT
                    | u16::from(!settings.leaves) * LEAVES,
                cave_depth: settings.cave_depth,
                roof_y: settings.obsidian_roof.then_some(settings.roof_y),
                transparency: settings.transparency,
                light: &light,
            };
            let tile = scan_tile(&mut scan, air, m::Cut::Surface);
            m::with(|s| s.put_shared(key, tile));
        }
    });
}

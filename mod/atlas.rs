// JourneyMap for PavoHorizon: a minimap, a world map and waypoints that share one map of
// the world. Every chunk the player loads is scanned into map columns (the
// map item's colours, heights and water depths) and kept on disk per world or
// server and per dimension, so the world map shows everywhere you have been.
// The minimap scrolls smoothly: its image is laid on a grid fixed to the
// world and shifted by the part of a pixel the player has moved. Waypoints
// show on both maps and in the world; the world map makes them where the
// pointer is. Both maps show the same cut of the world: the surface, or a
// cave or layer cross-section, each kept on disk on its own.
//
// This is the module the Android bundle injects into Horizon's game crate.
// The active-core integration-test target includes this same file as a module,
// so its portable state, storage and rendering logic is tested without a fake
// game implementation; the API-80 bridge is excluded only in that test build.
//
// Built on Waypoints by Nirokx (MIT): the waypoint list, the form, the
// storage and the labels in the world. The map columns, their shading and the
// minimap's look follow Horizon's own minimap (`horizon-client-render`'s
// `minimap.rs`, MIT, Ludovic Marie and the Horizon contributors).
use std::cell::RefCell;
use std::collections::{HashMap, HashSet, VecDeque};
use std::path::PathBuf;
use std::rc::Rc;
use std::time::Instant;

/// The legacy internal id (kept to preserve existing settings and saved maps), display name and version.
pub const ID: &str = "atlas";
pub const NAME: &str = "JourneyMap";
pub const VERSION: &str = "0.3.0";
pub const DESCRIPTION: &str = "JourneyMap: a live minimap, an explored world map, configurable layers and waypoints. M opens the map, B makes a waypoint, U lists them.";
/// Where bugs and ideas go: the last button of Options > Mods > JourneyMap.
pub const ISSUES_URL: &str = "https://github.com/ale5is/pvz-port-c-unity/issues";
const REPORT_LABEL: &str = "Report an Issue";
/// The file the settings are kept in, in the mod's folder.
pub const SETTINGS_FILE: &str = "settings.txt";
/// The settings file's first line (see `Settings::read`).
const SETTINGS_VERSION: &str = "version=4";
/// The keys' names and defaults (`key.atlas.map` in `horizon-mods.txt`).
pub const KEY_SETTINGS: &str = "settings";
pub const DEFAULT_SETTINGS: &str = "key.keyboard.y";
pub const KEY_ENLARGE: &str = "enlarge";
pub const DEFAULT_ENLARGE: &str = "key.keyboard.z";
pub const KEY_ZOOM_IN: &str = "zoom_in";
pub const DEFAULT_ZOOM_IN: &str = "key.keyboard.right.bracket";
pub const KEY_ZOOM_OUT: &str = "zoom_out";
pub const DEFAULT_ZOOM_OUT: &str = "key.keyboard.left.bracket";
/// XaeroPlus's dimension switching from the game: the maps show the next
/// dimension's map (unbound until the player picks a key).
pub const KEY_DIMENSION: &str = "dimension";
pub const DEFAULT_DIMENSION: &str = "key.keyboard.unknown";
pub const KEY_PAN_UP: &str = "pan_up";
pub const DEFAULT_PAN_UP: &str = "key.keyboard.up";
pub const KEY_PAN_DOWN: &str = "pan_down";
pub const DEFAULT_PAN_DOWN: &str = "key.keyboard.down";
pub const KEY_PAN_LEFT: &str = "pan_left";
pub const DEFAULT_PAN_LEFT: &str = "key.keyboard.left";
pub const KEY_PAN_RIGHT: &str = "pan_right";
pub const DEFAULT_PAN_RIGHT: &str = "key.keyboard.right";
pub const KEY_WORLD_ZOOM_IN: &str = "world_zoom_in";
pub const DEFAULT_WORLD_ZOOM_IN: &str = "key.keyboard.equal";
pub const KEY_WORLD_ZOOM_OUT: &str = "world_zoom_out";
pub const DEFAULT_WORLD_ZOOM_OUT: &str = "key.keyboard.minus";
pub const KEY_CENTRE: &str = "centre";
pub const DEFAULT_CENTRE: &str = "key.keyboard.space";
pub const KEY_DRAW: &str = "draw";
pub const DEFAULT_DRAW: &str = "key.keyboard.d";
pub const KEY_UNDO: &str = "undo";
pub const DEFAULT_UNDO: &str = "key.keyboard.z";
pub const KEY_TELEPORT: &str = "teleport";
pub const DEFAULT_TELEPORT: &str = "key.keyboard.t";
pub const KEY_TEMP: &str = "temporary";
pub const DEFAULT_TEMP: &str = "key.keyboard.h";
pub const KEY_MAP: &str = "map";
pub const KEY_CREATE: &str = "create";
pub const KEY_LIST: &str = "list";
pub const DEFAULT_MAP: &str = "key.keyboard.m";
pub const DEFAULT_CREATE: &str = "key.keyboard.b";
pub const DEFAULT_LIST: &str = "key.keyboard.u";

pub const OVERWORLD: &str = "minecraft:overworld";
pub const NETHER: &str = "minecraft:the_nether";
pub const END: &str = "minecraft:the_end";

/// The colours a waypoint can have: Minecraft's text colours and a brown.
pub const PALETTE: [u32; 16] = [
    0xE53935, 0xFB8C00, 0xFDD835, 0x7CB342, 0x43A047, 0x00ACC1, 0x26C6DA, 0x039BE5,
    0x1E88E5, 0x3949AB, 0x5E35B1, 0x8E24AA, 0xD81B60, 0xF06292, 0xECEFF1, 0x8D6E63,
];

const NAME_MAX: usize = 32;
const COORD_MAX: usize = 9;
const LINE: f32 = 10.0;
const ROW: f32 = 24.0;

const INK: u32 = 0xF2F5F8;
const MUTED: u32 = 0xAAB7C4;
const ERROR: u32 = 0xFFFF6B6B;
const SHADE: u32 = 0xA8000000;
const PANEL: u32 = 0xE01B232D;
const PANEL_EDGE: u32 = 0xFF52677D;
const FIELD: u32 = 0xFF18212B;
const FIELD_EDGE: u32 = 0xFF60758A;
const FIELD_FOCUS: u32 = 0xFF4FC3F7;
const ROW_BG: u32 = 0x40303D4B;
const LABEL_BG: u32 = 0xC01A222C;
const UI_ACCENT: u32 = 0xFF4FC3F7;
const UI_FIELD_BG: u32 = 0xFF18212B;
const UI_FIELD_EDGE: u32 = 0xFF52677D;
/// The world map where nothing has been seen, and its bars.
const MAP_VOID: u32 = 0xFF171D26;

/// What sort of waypoint one is.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum WpKind {
    #[default]
    Normal,
    /// Where the player died.
    Death,
    /// Gone when the game closes.
    Temporary,
}

/// The set a waypoint is in unless told otherwise.
pub const DEFAULT_SET: &str = "Default";

/// One waypoint. `pos` is a block position; `color` is `0xRRGGBB`.
#[derive(Clone, Debug, PartialEq)]
pub struct Waypoint {
    pub name: String,
    pub pos: [i32; 3],
    pub dimension: String,
    pub color: u32,
    pub hidden: bool,
    pub set: String,
    pub kind: WpKind,
}

impl Default for Waypoint {
    fn default() -> Self {
        Self {
            name: String::new(),
            pos: [0; 3],
            dimension: OVERWORLD.to_owned(),
            color: 0xFFFFFF,
            hidden: false,
            set: DEFAULT_SET.to_owned(),
            kind: WpKind::Normal,
        }
    }
}

/// Where the player is, as the hooks read it: feet position, dimension and
/// yaw (0 faces south, 90 west).
#[derive(Clone, Debug, PartialEq)]
pub struct Here {
    pub pos: [f64; 3],
    pub dimension: String,
    pub yaw: f32,
}

/// The camera the last frame drew the world from: its position, the view's
/// yaw and pitch (a third person view facing the player already turned
/// round) and the vertical field of view in degrees.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Camera {
    pub pos: [f64; 3],
    pub yaw: f32,
    pub pitch: f32,
    pub fov: f32,
}

/// What the hooks know for the lines under the minimap: the biome the
/// player is in (`minecraft:plains`) and the world's time of day in ticks.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct MiniInfo {
    pub biome: Option<String>,
    pub day_time: Option<i64>,
    /// Block and sky light where the player stands.
    pub light: Option<(u8, u8)>,
    /// Rain and thunder, 0 to 1.
    pub weather: Option<(f32, f32)>,
}

/// What a dot on the minimap stands for.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum DotKind {
    Player,
    #[default]
    Mob,
    Item,
    Other,
}

impl DotKind {
    /// White players, yellow mobs, red items, purple the rest.
    pub fn color(self) -> u32 {
        match self {
            DotKind::Player => 0xFFFF_FFFF,
            DotKind::Mob => 0xFFFF_F050,
            DotKind::Item => 0xFFFF_2020,
            DotKind::Other => 0xFFB8_60FF,
        }
    }
    fn layer(self) -> u8 {
        match self {
            DotKind::Item => 0,
            DotKind::Other => 1,
            DotKind::Mob => 2,
            DotKind::Player => 3,
        }
    }
}

/// What an entity shows as when icons are on.
#[derive(Clone, Debug, Default, PartialEq)]
pub enum Icon {
    #[default]
    None,
    /// An item's icon (`minecraft:apple`).
    Item(String),
    /// A player's face: their skin sprite.
    Skin(String),
    /// A mob's face in the face sheet (`minecraft:zombie`).
    Mob(String),
}

/// An entity near the player, as a dot.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Dot {
    pub pos: [f64; 3],
    pub kind: DotKind,
    pub icon: Icon,
    pub name: Option<String>,
}

/// What a hook draws, in GUI pixels: a filled `[x, y, w, h]` in ARGB, a
/// line of text at its top left in RGB with or without a shadow, part `src`
/// (`[x, y, w, h]` in texels) of the image in map texture slot `slot`
/// stretched into `dst` and tinted ARGB, or a four-cornered shape in ARGB.
#[derive(Clone, Debug, PartialEq)]
pub enum Draw {
    Fill([f32; 4], u32),
    Text(String, [f32; 2], u32, bool),
    Image(usize, [f32; 4], [f32; 4], u32),
    /// The same of the mod's image (Horizon's `native_mod_image`).
    ModImage([f32; 4], [f32; 4], u32),
    Quad([[f32; 2]; 4], u32),
    /// An item's icon with its top left at the point, the size square.
    Item(String, [f32; 2], f32),
    /// A player's face from their skin sprite, into `[x, y, w, h]`.
    Skin(String, [f32; 4]),
    /// A vanilla GUI sprite (`gui/sprites/widget/button`) nine-sliced into a
    /// rectangle, tinted ARGB.
    Nine(&'static str, [f32; 4], u32),
    /// Text at its top left, ARGB (it can be see-through), scaled by the
    /// factor (1 is the GUI's font size), with or without a shadow.
    Label(String, [f32; 2], u32, f32, bool),
}

/// An arrow at `at`, `len` pixels from tip to tail, pointing `degrees`
/// clockwise from up: an `argb` head over a dark outline.
pub fn arrow(draws: &mut Vec<Draw>, at: [f32; 2], degrees: f32, len: f32, argb: u32) {
    let (s, c) = degrees.to_radians().sin_cos();
    let turn = |x: f32, y: f32| [at[0] + x * c - y * s, at[1] + x * s + y * c];
    let shape = |k: f32| {
        let (h, w) = (len * 0.5 * k, len * 0.4 * k);
        [turn(0.0, -h), turn(w, h), turn(0.0, h * 0.4), turn(-w, h)]
    };
    draws.push(Draw::Quad(shape(1.35), 0xFF10_1010));
    draws.push(Draw::Quad(shape(1.0), argb));
}

/// How near in height an entity `dy` blocks above (or below) the player
/// is: 1 up to `from` blocks away, falling to 0 over 32 blocks more.
pub fn height_fade(dy: f64, from: f32) -> f32 {
    (1.0 - (dy.abs() as f32 - from) / 32.0).clamp(0.0, 1.0)
}

/// `argb` with its colour times `light` and its alpha faded to 30% at
/// `near` 0.
pub fn fade(argb: u32, light: f32, near: f32) -> u32 {
    let [a, r, g, b] = argb.to_be_bytes();
    let alpha = (f32::from(a) * (0.3 + 0.7 * near)).round() as u32;
    let ch = |c: u8| (f32::from(c) * light).round().clamp(0.0, 255.0) as u32;
    alpha << 24 | ch(r) << 16 | ch(g) << 8 | ch(b)
}

/// A diamond `r` from the middle to each point.
pub fn diamond(draws: &mut Vec<Draw>, at: [f32; 2], r: f32, argb: u32) {
    let [x, y] = at;
    draws.push(Draw::Quad([[x, y - r], [x + r, y], [x, y + r], [x - r, y]], argb));
}

/// A round dot of radius `r` at `at` (an octagon: three quads).
pub fn disc(draws: &mut Vec<Draw>, at: [f32; 2], r: f32, argb: u32) {
    let a = r * 0.414;
    let p = |x: f32, y: f32| [at[0] + x, at[1] + y];
    draws.push(Draw::Quad([p(-a, -r), p(a, -r), p(r, -a), p(-r, -a)], argb));
    draws.push(Draw::Quad([p(-r, -a), p(r, -a), p(r, a), p(-r, a)], argb));
    draws.push(Draw::Quad([p(-r, a), p(r, a), p(a, r), p(-a, r)], argb));
}

/// Text in `rgb` with a black outline, as Xaero's compass letters.
pub fn outlined(draws: &mut Vec<Draw>, text: &str, at: [f32; 2], rgb: u32, scale: f32) {
    for (dx, dy) in [(-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0)] {
        let p = [at[0] + dx * scale, at[1] + dy * scale];
        draws.push(Draw::Label(text.into(), p, 0xFF10_1010, scale, false));
    }
    draws.push(Draw::Label(text.into(), at, 0xFF00_0000 | rgb, scale, false));
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Filter {
    All,
    Overworld,
    Nether,
    End,
}

impl Filter {
    pub const ALL: [Filter; 4] = [Filter::All, Filter::Overworld, Filter::Nether, Filter::End];

    pub fn label(self) -> &'static str {
        match self {
            Filter::All => "All",
            Filter::Overworld => "Overworld",
            Filter::Nether => "Nether",
            Filter::End => "End",
        }
    }

    pub fn matches(self, dimension: &str) -> bool {
        match self {
            Filter::All => true,
            Filter::Overworld => dimension == OVERWORLD,
            Filter::Nether => dimension == NETHER,
            Filter::End => dimension == END,
        }
    }
}

/// The editor's text fields.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Field {
    Name,
    X,
    Y,
    Z,
}

impl Field {
    const ORDER: [Field; 4] = [Field::Name, Field::X, Field::Y, Field::Z];

    fn step(self, back: bool) -> Field {
        let at = Field::ORDER.iter().position(|&f| f == self).unwrap_or(0);
        let n = Field::ORDER.len();
        Field::ORDER[if back { (at + n - 1) % n } else { (at + 1) % n }]
    }
}

/// Where Cancel and Save on the form go: the game, the list or the map.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Back {
    Game,
    List,
    Map,
}

/// The create / edit form. `index` is the waypoint being edited, None for a
/// new one.
#[derive(Clone, Debug, PartialEq)]
pub struct Editor {
    pub index: Option<usize>,
    pub name: String,
    pub coords: [String; 3],
    pub dimension: String,
    pub color: u32,
    pub hidden: bool,
    pub focus: Field,
    pub back: Back,
    pub error: Option<String>,
    /// The name is the suggested one, untouched: typing replaces it.
    pub suggested: bool,
}

impl Editor {
    fn field(&mut self, field: Field) -> &mut String {
        match field {
            Field::Name => &mut self.name,
            Field::X => &mut self.coords[0],
            Field::Y => &mut self.coords[1],
            Field::Z => &mut self.coords[2],
        }
    }
}

/// Where the settings screen is.
#[derive(Clone, Debug, PartialEq)]
pub struct SettingsView {
    pub page: Page,
    /// Which of the page's screens of buttons shows.
    pub sub: usize,
    pub search: String,
    pub searching: bool,
}

/// A button of the settings screen.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Item {
    Opt(usize),
    Link(Page),
    List,
}

/// The settings on `view`'s screen: what the search finds, else its page.
fn settings_items(view: &SettingsView) -> Vec<Item> {
    let wanted = view.search.trim().to_lowercase();
    if !wanted.is_empty() {
        return (0..OPTS.len())
            .filter(|&i| OPTS[i].label.to_lowercase().contains(&wanted))
            .map(Item::Opt)
            .collect();
    }
    let mut items: Vec<Item> = (0..OPTS.len())
        .filter(|&i| OPTS[i].page == view.page)
        .map(Item::Opt)
        .collect();
    if view.page == Page::Main {
        items.extend(
            [Page::View, Page::BlockMap, Page::Layers, Page::Radar, Page::Overlay, Page::Info, Page::Waypoints]
                .into_iter()
                .map(Item::Link),
        );
        items.push(Item::Link(Page::Misc));
        items.push(Item::List);
    }
    items
}

#[derive(Clone, Debug, PartialEq)]
pub enum Mode {
    Closed,
    List,
    Edit(Editor),
    Map,
    Settings(SettingsView),
}

/// What a click on the screen does.
#[derive(Clone, Debug, PartialEq)]
pub enum Action {
    Toggle(usize),
    Delete(usize),
    Focus(Field),
    /// Remove the last character from the currently focused editor field.
    EraseChar,
    /// Clear the name field without deleting the waypoint.
    ClearName,
    Color(u32),
    CycleDimension,
    ToggleHidden,
    Here,
    Save,
    Cancel,
    Close,
    ListBack,
    PauseMenu,
    /// The list, from the map.
    OpenList,
    /// The map follows the player again.
    Centre,
    /// Zoom the world map around its centre.
    ZoomIn,
    ZoomOut,
    /// A waypoint's marker on the world map: edit it.
    MapWaypoint(usize),
    /// A settings button: the next value of option `i`.
    Opt(usize),
    /// A settings slider and its rectangle: its value at the pointer.
    Slide(usize, [f32; 4]),
    GoPage(Page),
    /// Next (1) or previous (-1) screen of the page.
    SubPage(i32),
    SettingsBack,
    FocusSearch,
    /// The next dimension filter of the list.
    CycleFilter,
    /// The next waypoint set.
    CycleSet,
    /// A new set, named after the filter text.
    NewSet,
    /// Delete every waypoint of the set (click twice).
    ClearSet,
    FocusFilter,
    /// Edit the picked waypoint, else a new one.
    AddEdit,
    /// Create a waypoint at the world map pointer.
    CreateAtPointer,
    /// Say a waypoint in chat.
    Share(usize),
    /// A row of the list: pick that waypoint.
    Select(usize),
    /// Teleport to a waypoint (operators).
    Teleport(usize),
    /// The next map mode (Auto, Cave, Layer).
    CycleMapMode,
    /// The world map shows the next dimension's map.
    CycleMapDimension,
    /// Every waypoint of the set off, or all on again when none is on.
    ToggleAll,
    /// The Layer mode's height up or down a block (16 with Shift).
    LayerStep(i32),
    /// The server's map offer: download it (and from now on), not now, never.
    ShareDownload,
    ShareLater,
    ShareNever,
    /// The drawing tool on or off.
    ToggleDraw,
    /// The drawing tool's next pen.
    DrawColor,
    /// The last line drawn here off again.
    UndoStroke,
}

/// A clickable rectangle `[x, y, w, h]` of the screen drawn this frame.
#[derive(Clone, Debug, PartialEq)]
pub struct Widget {
    pub rect: [f32; 4],
    pub action: Action,
}

// ---- Map columns -------------------------------------------------------------

/// A column's colour is `kind | 0xRRGGBB`: what it is in the top byte, the
/// colour the player would see from above (the block's top texture, tinted
/// by its biome) in the rest. A kind of 0 is a column with nothing in it.
pub const LAND: u32 = 1 << 24;
pub const WATER: u32 = 2 << 24;
/// Tree tops: land, with their own edges.
pub const LEAF: u32 = 3 << 24;
/// Marks a column the map cuts through (solid at the cut's height).
pub const WALL: u32 = 0x80 << 24;
pub const KIND: u32 = 0x7F << 24;
pub const RGB: u32 = 0xFF_FFFF;
/// Columns that have been seen but have no colour show this, unseen ones
/// nothing.
const UNKNOWN: [u8; 4] = [20, 20, 20, 200];

/// What the maps show: the top of every column, or the floor under a
/// height (caves, the Nether, under a roof). Both maps always show the same
/// one, and each is kept in its own folder.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Cut {
    /// The top block, as map items show it.
    Surface,
    /// A cross-section: from this height down. A column that is solid for
    /// `CUT_DEPTH` blocks from it is a wall (`| WALL`); else the first floor
    /// under the air below it shows.
    Below(i32),
}

/// How deep a cut looks for air before the column counts as a wall.
pub const CUT_DEPTH: i32 = 16;

impl Cut {
    /// Its folder in a dimension's map folder.
    pub fn folder(self) -> String {
        match self {
            Cut::Surface => "surface".into(),
            Cut::Below(y) => format!("below{y}"),
        }
    }
    pub fn label(self) -> String {
        match self {
            Cut::Surface => "Surface".into(),
            Cut::Below(y) => format!("Below Y {y}"),
        }
    }
}

/// How the maps choose their cut (Options > Mods > JourneyMap, `/atlas mode`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MapMode {
    /// One continuous top-down surface map, regardless of player height.
    Auto,
    /// Always the cave around the player.
    Cave,
    /// Always the cut at a height the player chose.
    Layer,
}

impl MapMode {
    pub const ALL: [MapMode; 3] = [MapMode::Auto, MapMode::Cave, MapMode::Layer];
    pub fn label(self) -> &'static str {
        match self {
            MapMode::Auto => "Auto",
            MapMode::Cave => "Cave",
            MapMode::Layer => "Layer",
        }
    }
}

/// The top of the 16-block band a height is in: caves are cut there, so
/// walking up and down a few blocks keeps the same map.
pub fn band_top(y: i32) -> i32 {
    y.div_euclid(CUT_DEPTH) * CUT_DEPTH + CUT_DEPTH - 1
}

/// JourneyMap-style automatic map selection: surface above ground, a
/// persistent 16-block cave slice under a roof, and explicit manual modes.
pub fn cut_for(mode: MapMode, layer_y: i32, head: i32, covered: bool, ceiling: bool) -> Cut {
    match mode {
        MapMode::Auto if !covered && !ceiling => Cut::Surface,
        MapMode::Auto | MapMode::Cave => Cut::Below(band_top(head)),
        MapMode::Layer => Cut::Below(layer_y),
    }
}

/// Cartography cuts worth scanning for one loaded chunk. The active cut is
/// always included; background surface/cave slices are opt-in settings.
pub fn cuts_for_chunk(
    min_y: i32,
    top: i32,
    active: Cut,
    always_map_caves: bool,
    always_map_surface: bool,
) -> Vec<Cut> {
    // The active view is always mapped. The two JourneyMap cartography
    // switches control background mapping of the other map families.
    let mut cuts = vec![active];
    if always_map_surface || active == Cut::Surface {
        if !cuts.contains(&Cut::Surface) {
            cuts.push(Cut::Surface);
        }
    }
    if always_map_caves {
        let mut y = band_top(min_y);
        let last = band_top(top.max(min_y));
        while y <= last {
            let cut = Cut::Below(y);
            if !cuts.contains(&cut) {
                cuts.push(cut);
            }
            y += CUT_DEPTH;
        }
    }
    cuts
}

/// One chunk's map columns (`z * 16 + x`): the colour (`LAND`, `WATER`,
/// `| WALL`, with RGB), the height of the block that gave it, the depth of
/// the water over it, and the block light over it (0 to 15).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Tile {
    pub color: [u32; 256],
    pub height: [i16; 256],
    pub depth: [u8; 256],
    pub light: [u8; 256],
}

/// A column: colour, height, water depth, block light.
pub type Column = (u32, i16, u8, u8);

impl Tile {
    pub fn blank(min_y: i16) -> Self {
        Self {
            color: [0; 256],
            height: [min_y; 256],
            depth: [0; 256],
            light: [0; 256],
        }
    }
    #[inline]
    pub fn column(&self, x: i32, z: i32) -> Column {
        let i = ((z & 15) * 16 + (x & 15)) as usize;
        (self.color[i], self.height[i], self.depth[i], self.light[i])
    }
}

/// Independent biome data for one explored chunk, separate from terrain.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct BiomeTile {
    pub biome: [u16; 256],
    pub grass: [u32; 256],
    pub foliage: [u32; 256],
    pub dry_foliage: [u32; 256],
    pub water: [u32; 256],
}

impl Default for BiomeTile {
    fn default() -> Self {
        Self {
            biome: [0; 256],
            grass: [0; 256],
            foliage: [0; 256],
            dry_foliage: [0; 256],
            water: [0; 256],
        }
    }
}
const BIOME_TILE_RAW_BYTES: usize = 256 * 18;

fn encode_biome_tile(tile: &BiomeTile) -> Vec<u8> {
    let mut raw = Vec::with_capacity(BIOME_TILE_RAW_BYTES);
    for i in 0..256 {
        raw.extend_from_slice(&tile.biome[i].to_le_bytes());
        for colour in [tile.grass[i], tile.foliage[i], tile.dry_foliage[i], tile.water[i]] {
            raw.extend_from_slice(&colour.to_le_bytes());
        }
    }
    let mut out = b"JMB1".to_vec();
    out.extend(pack(&raw));
    out
}

fn decode_biome_tile(bytes: &[u8]) -> Option<BiomeTile> {
    if bytes.get(..4)? != b"JMB1" { return None; }
    let raw = unpack(bytes.get(4..)?, BIOME_TILE_RAW_BYTES)?;
    if raw.len() != BIOME_TILE_RAW_BYTES { return None; }
    let mut tile = BiomeTile::default();
    let mut at = 0;
    for i in 0..256 {
        tile.biome[i] = u16::from_le_bytes(raw.get(at..at + 2)?.try_into().ok()?);
        at += 2;
        tile.grass[i] = u32::from_le_bytes(raw.get(at..at + 4)?.try_into().ok()?);
        at += 4;
        tile.foliage[i] = u32::from_le_bytes(raw.get(at..at + 4)?.try_into().ok()?);
        at += 4;
        tile.dry_foliage[i] = u32::from_le_bytes(raw.get(at..at + 4)?.try_into().ok()?);
        at += 4;
        tile.water[i] = u32::from_le_bytes(raw.get(at..at + 4)?.try_into().ok()?);
        at += 4;
    }
    Some(tile)
}

/// Lazy per-chunk biome persistence. These files do not overlap the ATL
/// terrain regions and can be loaded, saved and recomposed independently.
#[derive(Debug, Default)]
pub struct BiomeStore {
    pub dir: Option<PathBuf>,
    chunks: HashMap<(i32, i32), Box<BiomeTile>>,
    missing: HashSet<(i32, i32)>,
    /// A failed read is not evidence that a saved biome tile is absent.
    unreadable: HashSet<(i32, i32)>,
    dirty: HashSet<(i32, i32)>,
    used: HashMap<(i32, i32), u64>,
    clock: u64,
    pub revision: u64,
}
const fn map_cache_limits(android: bool) -> (usize, usize, usize) {
    // Resident LRU caches only: full exploration remains persisted on disk.
    // Android's smaller cache does not cap render distance or map range.
    if android { (16, 512, 128) } else { (160, 4096, 512) }
}
const MAP_CACHE_LIMITS: (usize, usize, usize) = map_cache_limits(cfg!(target_os = "android"));
const MAX_BIOME_TILES: usize = MAP_CACHE_LIMITS.2;

impl BiomeStore {
    fn touch(&mut self, chunk: (i32, i32)) {
        self.clock = self.clock.wrapping_add(1);
        self.used.insert(chunk, self.clock);
    }

    /// Keep the mobile cache bounded. Dirty entries are written before they
    /// can be evicted; a failed write leaves the tile resident and dirty.
    /// Admission control for background scans: don't accumulate unbounded
    /// dirty tiles if the device cannot write their cache to disk.
    fn can_put(&mut self, chunk: (i32, i32)) -> bool {
        if self.chunks.contains_key(&chunk) { return true; }
        self.load(chunk);
        if self.unreadable.contains(&chunk) { return false; }
        if self.chunks.contains_key(&chunk) { return true; }
        while self.chunks.len() >= MAX_BIOME_TILES {
            let oldest = self.used.iter()
                .filter(|(key, _)| !self.dirty.contains(*key))
                .min_by_key(|(_, used)| **used)
                .map(|(key, _)| *key)
                .or_else(|| self.used.iter().min_by_key(|(_, used)| **used).map(|(key, _)| *key));
            let Some(oldest) = oldest else { break; };
            if self.dirty.contains(&oldest) {
                if self.write(oldest).is_err() { return false; }
                self.dirty.remove(&oldest);
            }
            self.chunks.remove(&oldest);
            self.used.remove(&oldest);
        }
        self.chunks.len() < MAX_BIOME_TILES
    }

    fn trim(&mut self) {
        while self.chunks.len() > MAX_BIOME_TILES {
            let oldest = self.used.iter()
                .filter(|(chunk, _)| !self.dirty.contains(*chunk))
                .min_by_key(|(_, used)| **used)
                .map(|(chunk, _)| *chunk)
                .or_else(|| self.used.iter().min_by_key(|(_, used)| **used).map(|(chunk, _)| *chunk));
            let Some(chunk) = oldest else { break; };
            if self.dirty.contains(&chunk) {
                if self.write(chunk).is_err() { break; }
                self.dirty.remove(&chunk);
            }
            self.chunks.remove(&chunk);
            self.used.remove(&chunk);
        }
    }
    fn path(&self, chunk: (i32, i32)) -> Option<PathBuf> {
        Some(self.dir.as_ref()?.join(format!("c.{}.{}.jmb", chunk.0, chunk.1)))
    }
    fn load(&mut self, chunk: (i32, i32)) {
        if self.chunks.contains_key(&chunk) {
            self.touch(chunk);
            return;
        }
        if self.missing.contains(&chunk) { return; }
        let Some(path) = self.path(chunk) else {
            self.missing.insert(chunk);
            return;
        };
        let bytes = match std::fs::read(path) {
            Ok(bytes) => {
                self.unreadable.remove(&chunk);
                bytes
            }
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
                self.unreadable.remove(&chunk);
                self.missing.insert(chunk);
                return;
            }
            // A transient permission/device error is not proof that this
            // explored chunk is absent. Leave it retryable and block writes
            // until a later read succeeds, avoiding replacement by an empty tile.
            Err(_) => {
                self.unreadable.insert(chunk);
                return;
            }
        };
        if let Some(tile) = decode_biome_tile(&bytes) {
            self.unreadable.remove(&chunk);
            self.chunks.insert(chunk, Box::new(tile));
            self.touch(chunk);
            self.trim();
        } else {
            // Corrupt/unknown files are skipped once rather than reread for
            // every map pixel; a fresh scan replaces the missing entry.
            self.missing.insert(chunk);
        }
    }
    pub fn get(&mut self, chunk: (i32, i32)) -> Option<BiomeTile> {
        self.load(chunk);
        self.chunks.get(&chunk).map(|tile| (**tile).clone())
    }

    /// The biome's real grass tint at a world block coordinate. Avoids
    /// cloning the 256-column tile for every map pixel.
    pub fn colour_at(&mut self, x: i32, z: i32, kind: u8) -> Option<u32> {
        let chunk = (x.div_euclid(16), z.div_euclid(16));
        self.load(chunk);
        if !self.chunks.contains_key(&chunk) { return None; }
        self.touch(chunk);
        let index = (z.rem_euclid(16) * 16 + x.rem_euclid(16)) as usize;
        let tile = self.chunks.get(&chunk)?;
        let colour = match kind {
            2 => tile.water[index],
            3 => tile.foliage[index],
            _ => tile.grass[index],
        };
        Some(colour & RGB)
    }
    pub fn put(&mut self, chunk: (i32, i32), tile: BiomeTile) -> bool {
        self.load(chunk);
        if self.unreadable.contains(&chunk) { return false; }
        if self.chunks.get(&chunk).is_some_and(|old| **old == tile) { return false; }
        self.missing.remove(&chunk);
        self.unreadable.remove(&chunk);
        self.chunks.insert(chunk, Box::new(tile));
        self.dirty.insert(chunk);
        self.touch(chunk);
        self.revision = self.revision.wrapping_add(1);
        self.trim();
        true
    }
    fn write(&self, chunk: (i32, i32)) -> std::io::Result<()> {
        let Some(path) = self.path(chunk) else { return Ok(()); };
        let Some(tile) = self.chunks.get(&chunk) else { return Ok(()); };
        if let Some(dir) = path.parent() { std::fs::create_dir_all(dir)?; }
        let tmp = path.with_extension("jmb.tmp");
        let result = std::fs::write(&tmp, encode_biome_tile(tile))
            .and_then(|()| std::fs::rename(&tmp, &path));
        if result.is_err() { let _ = std::fs::remove_file(&tmp); }
        result
    }
    pub fn save(&mut self) -> bool {
        if self.dir.is_none() { self.dirty.clear(); return true; }
        let dirty: Vec<_> = self.dirty.iter().copied().collect();
        let mut all = true;
        for chunk in dirty {
            if self.write(chunk).is_ok() { self.dirty.remove(&chunk); }
            else { all = false; }
        }
        self.trim();
        all
    }
}

/// How columns are shaded (Block Map Settings).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Shading {
    /// 0 flat, 1 normal, 2 strong.
    pub slopes: usize,
    /// Higher land is lighter, lower land darker.
    pub terrain_depth: bool,
    /// Deep water is darker.
    pub transparency: bool,
    /// Lit as Xaero's: by the sky and the block light.
    pub lighting: bool,
    /// The sky's light now, 0 (midnight) to 15 (day).
    pub sky: f32,
    /// Render elevation bands and contour lines instead of block colours.
    pub topography: bool,
}

impl Default for Shading {
    fn default() -> Self {
        Self {
            slopes: 2,
            terrain_depth: true,
            transparency: true,
            lighting: true,
            sky: 15.0,
            topography: false,
        }
    }
}

/// A chunk's 256 columns as the maps show them, all zero where unseen.
#[derive(Clone, Debug)]
pub struct ShadedChunk {
    pub rgba: [[u8; 4]; 256],
    pub kind: [u8; 256],
    /// Captured packed sky/block light, shared by both map compositors.
    pub light: [u8; 256],
}

/// Chunk `chunk` of `store`, shaded with its surface kind retained.
fn shade_chunk(store: &mut Store, chunk: (i32, i32), how: Shading) -> Rc<ShadedChunk> {
    let mut out = ShadedChunk { rgba: [[0u8; 4]; 256], kind: [0u8; 256], light: [0u8; 256] };
    let mut column = |x: i32, z: i32| store.column(x, z);
    for z in 0..16 {
        for x in 0..16 {
            let wx = chunk.0 * 16 + x;
            let wz = chunk.1 * 16 + z;
            let index = (z * 16 + x) as usize;
            if let Some(rgba) = shaded(&mut column, wx, wz, 1, how) {
                out.rgba[index] = rgba;
                if let Some(c) = column(wx, wz) {
                    out.kind[index] = ((c.0 & KIND) >> 24) as u8;
                    out.light[index] = c.3;
                }
            }
        }
    }
    Rc::new(out)
}

/// A column as the maps show it: land lit by its slope against the
/// columns `step` blocks north and north west of it (lighter facing north,
/// darker facing away) and darker below sea level; water as blended when
/// read; cut walls dark; all of it lit by the sky or the block light `light`
/// over it, whichever is more.
#[allow(clippy::too_many_arguments)]
pub fn shade(
    color: u32,
    height: i16,
    north: Option<i16>,
    north_west: Option<i16>,
    step: i32,
    light: u8,
    how: Shading,
) -> [u8; 4] {
    let rgb = color & RGB;
    let shadow = slope_light(height, north, north_west, step);
    let k = [0.0, 0.5, 1.0][how.slopes.min(2)];
    let slope = 1.0 + (shadow - 1.0) * k;
    let f = if color & WALL != 0 {
        [0.38; 3]
    } else if color & KIND == WATER {
        // `height` is the bottom's here: its relief shows through. Xaero's
        // shades the bottom under the water's tint, so red the most, blue
        // the least: measured at the edges of pools 1 to 10 deep (more over
        // sand, less over dirt, less the deeper). How deep it is was blended
        // in when the column was read.
        if how.transparency { [0.58, 0.38, 0.19].map(|k| 1.0 + (slope - 1.0) * k) } else { [1.0; 3] }
    } else {
        // Measured from Xaero's map at noon: land is one colour from sea
        // level up, and a little darker for each block below it.
        let below = (63 - i32::from(height)).max(0) as f32;
        let deep = if how.terrain_depth { (1.0 - below * 0.0145).max(0.7) } else { 1.0 };
        [slope * deep; 3]
    };
    // The colour grade from the blocks' texture averages to Xaero's,
    // measured on eighteen blocks of a test scene at noon: each channel
    // lands within 4 of Xaero's. Water is graded the same, its blend having
    // been fitted to it.
    let [r, g, b] = if how.topography {
        topography_rgb(height).map(f32::from)
    } else {
        let [_, r, g, b] = rgb.to_be_bytes();
        [f32::from(r), f32::from(g), f32::from(b)]
    };
    let grade = [1.072, 1.102, 1.163];
    // Measured from Xaero's map at midnight, at dusk and at noon: each level
    // of light, sky or block, is a 24th, from 9 24ths in the dark, over the
    // colour as it is by day (white snow stays an even grey).
    // The stored byte keeps propagated sky light in its high nibble and
    // emitted block light in its low nibble. Scale propagated skylight by
    // the current day/night brightness; block light remains independent.
    let captured_sky = f32::from((light >> 4) & 15) * how.sky / 15.0;
    let block_light = f32::from(light & 15);
    let lit = if how.lighting {
        (9.0 + captured_sky.max(block_light)) / 24.0
    } else {
        1.0
    };
    let ch = |c: f32, i: usize| ((c * grade[i] * f[i]).min(255.0) * lit).round().clamp(0.0, 255.0) as u8;
    [ch(r, 0), ch(g, 1), ch(b, 2), 255]
}

/// How a column `height` high is lit by its slope, 1 on the flat: Xaero's
/// "3D" terrain slopes, measured from its map. The surface's normal comes
/// from the columns `step` blocks north and north west of it (the same
/// height where unknown); the light comes from the north, 42.5 degrees up,
/// over an ambient 0.58. Within 0.035 of Xaero's over steps and ramps of 1
/// to 32 blocks.
pub fn slope_light(height: i16, north: Option<i16>, north_west: Option<i16>, step: i32) -> f32 {
    const AMBIENT: f32 = 0.58;
    const UP: f32 = 42.5 * std::f32::consts::PI / 180.0;
    let step = step.max(1) as f32;
    let v = f32::from(height - north.unwrap_or(height)) / step;
    let d = f32::from(height - north_west.unwrap_or(height)) / step;
    // The normal (v - d, 1, -v) against the light (0, cos UP, -sin UP).
    let along = (UP.cos() + v * UP.sin()) / ((v - d) * (v - d) + 1.0 + v * v).sqrt();
    AMBIENT + (1.0 - AMBIENT) * along.max(0.0) / UP.cos()
}

/// The colour of column `(x, z)` from `column`, shaded against the columns
/// `step` blocks north and north west of it, or None where nothing was seen.
fn shaded(
    column: &mut dyn FnMut(i32, i32) -> Option<Column>,
    x: i32,
    z: i32,
    step: i32,
    how: Shading,
) -> Option<[u8; 4]> {
    let (color, height, depth, light) = column(x, z)?;
    if color & KIND == 0 {
        return Some(UNKNOWN);
    }
    // Against land and water alike, water by the height of its bottom: as
    // Xaero's, where the shore is a step down to the bottom.
    let like = |c: &Column| c.0 & WALL == 0 && c.0 & KIND != 0;
    let level = |c: Column| if c.0 & KIND == WATER { c.1 - i16::from(c.2) } else { c.1 };
    let north = column(x, z - step).filter(like).map(level);
    let north_west = column(x - step, z - step).filter(like).map(level);
    Some(shade(color, level((color, height, depth, light)), north, north_west, step, light, how))
}

/// Chunk offsets at Chebyshev distance `ring`.
pub fn ring_offsets(ring: i32) -> impl Iterator<Item = (i32, i32)> {
    (-ring..=ring).flat_map(move |dz| {
        (-ring..=ring)
            .filter(move |&dx| dx.abs() == ring || dz.abs() == ring)
            .map(move |dx| (dx, dz))
    })
}

// ---- The store: map columns kept on disk ---------------------------------------

/// A region is 32 x 32 chunks, one file.
pub const REGION: i32 = 32;
const REGION_CHUNKS: usize = (REGION * REGION) as usize;
/// Resident terrain regions per cut. Android uses a smaller write-through LRU.
const MAX_REGIONS: usize = MAP_CACHE_LIMITS.0;
/// Resident 8 KB region overviews per cut; evicted summaries are rebuilt from disk.
const MAX_OVERVIEWS: usize = MAP_CACHE_LIMITS.1;
/// Region files the world map may read in a frame (about 0.6 MB each).
pub const MAP_READS: u32 = 8;
/// From this level on (16 blocks a texel), the world map draws from the
/// regions' overviews, so zoomed out it needn't hold every region shown.
pub const OVERVIEW_LEVEL: u8 = 4;
/// A stamp's part for a region not read yet: it changes once it is.
const NOT_READ: u64 = u64::MAX;

/// A region seen from afar: each chunk's centre column, kept after the
/// region itself is let go.
#[derive(Debug)]
struct Overview {
    columns: Vec<Column>,
    /// Which chunks were seen, a bit each.
    seen: [u64; REGION_CHUNKS / 64],
    /// Exact summaries for aligned 8x8 chunk areas (one per map texel at
    /// the farthest zoom). This keeps sparse explored chunks visible without
    /// 64 hash lookups for every world-map pixel.
    coarse8: [Option<Column>; 16],
    revision: u64,
    used: u64,
}

impl Overview {
    fn of(region: &Region) -> Self {
        let mut o = Self {
            columns: vec![(0, 0, 0, 0); REGION_CHUNKS],
            seen: [0; REGION_CHUNKS / 64],
            coarse8: [None; 16],
            revision: region.revision,
            used: 0,
        };
        for (i, chunk) in region.chunks.iter().enumerate() {
            if let Some(t) = chunk {
                o.columns[i] = t.column(8, 8);
                o.seen[i / 64] |= 1 << (i % 64);
            }
        }
        o.rebuild_coarse8();
        o
    }

    fn set(&mut self, i: usize, column: Column) {
        self.columns[i] = column;
        self.seen[i / 64] |= 1 << (i % 64);
        let x = (i % REGION as usize) / 8 * 8;
        let z = (i / REGION as usize) / 8 * 8;
        let index = (z / 8) * 4 + x / 8;
        let summary = self.aggregate8(x, z);
        self.coarse8[index] = summary;
    }

    fn get(&self, i: usize) -> Option<Column> {
        (self.seen[i / 64] >> (i % 64) & 1 == 1).then(|| self.columns[i])
    }

    fn get8(&self, x: i32, z: i32) -> Option<Column> {
        if x < 0 || z < 0 || x >= REGION || z >= REGION || x % 8 != 0 || z % 8 != 0 {
            return None;
        }
        self.coarse8[((z / 8) * 4 + x / 8) as usize]
    }

    fn aggregate8(&self, x: usize, z: usize) -> Option<Column> {
        let mut columns = [(0, 0, 0, 0); 64];
        let mut len = 0;
        for dz in 0..8 {
            for dx in 0..8 {
                let i = (z + dz) * REGION as usize + x + dx;
                if let Some(column) = self.get(i) {
                    columns[len] = column;
                    len += 1;
                }
            }
        }
        aggregate_columns(columns[..len].iter().copied())
    }

    fn rebuild_coarse8(&mut self) {
        for z in (0..REGION as usize).step_by(8) {
            for x in (0..REGION as usize).step_by(8) {
                let index = (z / 8) * 4 + x / 8;
                let summary = self.aggregate8(x, z);
                self.coarse8[index] = summary;
            }
        }
    }
}

fn aggregate_columns(columns: impl IntoIterator<Item = Column>) -> Option<Column> {
    let mut seen = 0u32;
    let mut kinds = [0u32; 128];
    let mut walls = 0u32;
    let mut rgb = [0u64; 3];
    let mut height = 0i64;
    let mut depth = 0u64;
    let mut sky_light = 0u64;
    let mut block_light = 0u64;

    for column in columns {
        seen += 1;
        let kind = ((column.0 & KIND) >> 24) as usize;
        if kind == 0 {
            continue;
        }
        kinds[kind] += 1;
        let [_, red, green, blue] = column.0.to_be_bytes();
        rgb[0] += u64::from(red);
        rgb[1] += u64::from(green);
        rgb[2] += u64::from(blue);
        height += i64::from(column.1);
        depth += u64::from(column.2);
        sky_light += u64::from((column.3 >> 4) & 15);
        block_light += u64::from(column.3 & 15);
        walls += if column.0 & WALL != 0 { 1 } else { 0 };
    }

    if seen == 0 {
        return None;
    }
    let count: u32 = kinds.iter().sum();
    if count == 0 {
        return Some((0, 0, 0, 0));
    }
    let kind = kinds.iter().enumerate().max_by_key(|(_, n)| *n).map_or(0, |(k, _)| k as u32);
    let average = |sum: u64| ((sum + u64::from(count / 2)) / u64::from(count)) as u32;
    let color = (kind << 24)
        | (average(rgb[0]) << 16)
        | (average(rgb[1]) << 8)
        | average(rgb[2])
        | if walls * 2 >= count { WALL } else { 0 };
    Some((
        color,
        (height / i64::from(count)) as i16,
        (depth / u64::from(count)) as u8,
        average_packed_light(sky_light, block_light, count),
    ))
}
const MAGIC: &[u8; 4] = b"ATL4";
/// The previous format with block light only, still read.
const MAGIC_3: &[u8; 4] = b"ATL3";
const MAGIC_2: &[u8; 4] = b"ATL2";
/// A chunk's bytes in a region file: colours, heights, depths, lights.
const TILE_BYTES: usize = 256 * 4 + 256 * 2 + 256 + 256;
const TILE_BYTES_3: usize = 256 * 4 + 256 * 2 + 256 + 256;
const TILE_BYTES_2: usize = 256 * 4 + 256 * 2 + 256;

#[derive(Debug)]
pub struct Region {
    pub chunks: Vec<Option<Box<Tile>>>,
    pub dirty: bool,
    /// Changes whenever a chunk of it changes (or it is read again).
    pub revision: u64,
    used: u64,
}

impl Region {
    fn new(revision: u64) -> Self {
        Self {
            chunks: (0..REGION_CHUNKS).map(|_| None).collect(),
            dirty: false,
            revision,
            used: 0,
        }
    }
}

fn region_of(chunk: i32) -> i32 {
    chunk.div_euclid(REGION)
}

fn region_index(cx: i32, cz: i32) -> usize {
    (cz.rem_euclid(REGION) * REGION + cx.rem_euclid(REGION)) as usize
}

/// PackBits: runs of a byte as (-(n - 1), byte), other bytes as (n - 1, bytes).
pub fn pack(data: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(data.len() / 4 + 16);
    let mut i = 0;
    while i < data.len() {
        let mut run = 1;
        while i + run < data.len() && run < 128 && data[i + run] == data[i] {
            run += 1;
        }
        if run >= 3 {
            out.push((1 - run as i32) as i8 as u8);
            out.push(data[i]);
            i += run;
            continue;
        }
        let start = i;
        let mut len = 0;
        while i < data.len() && len < 128 {
            if i + 2 < data.len() && data[i] == data[i + 1] && data[i] == data[i + 2] {
                break;
            }
            i += 1;
            len += 1;
        }
        out.push((len - 1) as u8);
        out.extend_from_slice(&data[start..start + len]);
    }
    out
}

/// What `pack` wrote; None when it is cut short.
pub fn unpack(data: &[u8], expected: usize) -> Option<Vec<u8>> {
    let mut out = Vec::with_capacity(expected);
    let mut i = 0;
    while i < data.len() {
        let n = data[i] as i8;
        i += 1;
        if n >= 0 {
            let len = n as usize + 1;
            out.extend_from_slice(data.get(i..i + len)?);
            i += len;
        } else if n != -128 {
            let len = (1 - i32::from(n)) as usize;
            let b = *data.get(i)?;
            i += 1;
            out.extend(std::iter::repeat_n(b, len));
        }
    }
    Some(out)
}

/// A region as its file holds it: the magic, then packed bytes of a bitmap
/// of the chunks it has and each chunk's colours, heights (little endian)
/// and depths.
pub fn encode_region(region: &Region) -> Vec<u8> {
    let mut raw = vec![0u8; REGION_CHUNKS / 8];
    for (i, c) in region.chunks.iter().enumerate() {
        if c.is_some() {
            raw[i / 8] |= 1 << (i % 8);
        }
    }
    for tile in region.chunks.iter().flatten() {
        for c in tile.color {
            raw.extend_from_slice(&c.to_le_bytes());
        }
        for h in tile.height {
            raw.extend_from_slice(&h.to_le_bytes());
        }
        raw.extend_from_slice(&tile.depth);
        raw.extend_from_slice(&tile.light);
    }
    let mut out = MAGIC.to_vec();
    out.extend_from_slice(&(raw.len() as u32).to_le_bytes());
    out.extend(pack(&raw));
    out
}

pub fn decode_region(bytes: &[u8], revision: u64) -> Option<Region> {
    let size = match bytes.get(..4)? {
        m if m == MAGIC => TILE_BYTES,
        m if m == MAGIC_3 => TILE_BYTES_3,
        m if m == MAGIC_2 => TILE_BYTES_2,
        _ => return None,
    };
    let len = u32::from_le_bytes(bytes.get(4..8)?.try_into().ok()?) as usize;
    let raw = unpack(bytes.get(8..)?, len)?;
    if raw.len() != len || len < REGION_CHUNKS / 8 {
        return None;
    }
    let mut region = Region::new(revision);
    let mut at = REGION_CHUNKS / 8;
    for i in 0..REGION_CHUNKS {
        if raw[i / 8] >> (i % 8) & 1 == 0 {
            continue;
        }
        let body = raw.get(at..at + size)?;
        at += size;
        let mut tile = Tile::blank(0);
        for (j, c) in tile.color.iter_mut().enumerate() {
            *c = u32::from_le_bytes(body[j * 4..j * 4 + 4].try_into().ok()?);
        }
        for (j, h) in tile.height.iter_mut().enumerate() {
            *h = i16::from_le_bytes([body[1024 + j * 2], body[1025 + j * 2]]);
        }
        tile.depth.copy_from_slice(&body[1536..1792]);
        if size == TILE_BYTES || size == TILE_BYTES_3 {
            tile.light.copy_from_slice(&body[1792..2048]);
        }
        region.chunks[i] = Some(Box::new(tile));
    }
    Some(region)
}

/// The map columns of one world (or server) and dimension, read from and
/// written to `dir` a region at a time.
#[derive(Debug, Default)]
pub struct Store {
    pub dir: Option<PathBuf>,
    regions: HashMap<(i32, i32), Region>,
    /// Regions with no file, so they aren't looked for again.
    missing: HashSet<(i32, i32)>,
    /// Existing region files that could not be read yet; never replace them
    /// with an empty region until a later read succeeds.
    unreadable: HashSet<(i32, i32)>,
    clock: u64,
    next_revision: u64,
    overviews: HashMap<(i32, i32), Overview>,
    /// Region files the world map may still read this frame; None: no limit.
    pub view_budget: Option<u32>,
    /// A region the world map asked for was left to read on a later frame.
    pub view_short: bool,
    /// The regions with a file, listed once: zoomed far out, the thousands
    /// never explored are known at once instead of each costing a read.
    files: Option<HashSet<(i32, i32)>>,
}

impl Store {
    /// Switches to `dir` (None: nothing is kept), writing what changed first.
    #[cfg(test)]
    pub fn open(&mut self, dir: Option<PathBuf>) {
        if self.dir == dir {
            return;
        }
        self.save();
        *self = Store {
            dir,
            next_revision: self.next_revision,
            ..Store::default()
        };
    }

    fn revision(&mut self) -> u64 {
        self.next_revision += 1;
        self.next_revision
    }

    fn path(&self, r: (i32, i32)) -> Option<PathBuf> {
        Some(self.dir.as_ref()?.join(format!("r.{}.{}.atl", r.0, r.1)))
    }

    /// Region `r`, read from its file the first time; None when it has none.
    fn region(&mut self, r: (i32, i32)) -> Option<&mut Region> {
        self.clock += 1;
        if !self.regions.contains_key(&r) {
            if self.missing.contains(&r) {
                return None;
            }
            let revision = self.revision();
            let path = self.path(r);
            let bytes = match path {
                Some(path) => match std::fs::read(path) {
                    Ok(bytes) => bytes,
                    Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
                        self.unreadable.remove(&r);
                        self.missing.insert(r);
                        return None;
                    }
                    // Device/permission errors are retryable. Keep the region
                    // distinct from a genuinely absent file so put() cannot
                    // replace an existing region with an empty one.
                    Err(_) => {
                        self.unreadable.insert(r);
                        return None;
                    }
                },
                None => {
                    self.missing.insert(r);
                    return None;
                }
            };
            let Some(region) = decode_region(&bytes, revision) else {
                self.unreadable.remove(&r);
                self.missing.insert(r);
                return None;
            };
            self.unreadable.remove(&r);
            self.missing.remove(&r);
            self.trim();
            let mut region = region;
            match self.overviews.get(&r) {
                // Read again after it was let go (written first): the same
                // columns, so the same revision, and no image made again.
                Some(o) => region.revision = o.revision,
                None => self.keep_overview(r, Overview::of(&region)),
            }
            self.regions.insert(r, region);
        }
        let clock = self.clock;
        let region = self.regions.get_mut(&r)?;
        region.used = clock;
        Some(region)
    }

    /// Keeps chunk `(cx, cz)`'s tile; true when it changed.
    /// Whether another scanned chunk can be retained without exceeding the
    /// region cache while preserving dirty data when storage is unavailable.
    fn can_put(&mut self, cx: i32, cz: i32) -> bool {
        let r = (region_of(cx), region_of(cz));
        if self.region(r).is_some() { return true; }
        if self.unreadable.contains(&r) { return false; }
        self.trim();
        self.regions.len() < MAX_REGIONS
    }

    pub fn put(&mut self, cx: i32, cz: i32, tile: Tile) -> bool {
        let r = (region_of(cx), region_of(cz));
        if self.region(r).is_none() {
            // A temporary read failure on an existing region must never be
            // interpreted as a new empty region: doing so would overwrite all
            // the other explored chunks when this region is next saved.
            if self.unreadable.contains(&r) {
                return false;
            }
            self.missing.remove(&r);
            self.trim();
            let revision = self.revision();
            self.regions.insert(r, Region::new(revision));
        }
        let revision = self.revision();
        let Some(region) = self.region(r) else {
            return false;
        };
        let slot = &mut region.chunks[region_index(cx, cz)];
        if slot.as_deref() == Some(&tile) {
            return false;
        }
        let centre = tile.column(8, 8);
        *slot = Some(Box::new(tile));
        region.dirty = true;
        region.revision = revision;
        match self.overviews.get_mut(&r) {
            Some(o) => {
                o.set(region_index(cx, cz), centre);
                o.revision = revision;
            }
            None => {
                let o = self.regions.get(&r).map(Overview::of);
                if let Some(o) = o {
                    self.keep_overview(r, o);
                }
            }
        }
        true
    }

    /// Keeps region `r`'s overview, the least recently used let go past
    /// `MAX_OVERVIEWS`.
    fn keep_overview(&mut self, r: (i32, i32), mut overview: Overview) {
        if !self.overviews.contains_key(&r) && self.overviews.len() >= MAX_OVERVIEWS {
            let oldest = self.overviews.iter().min_by_key(|(_, o)| o.used).map(|(k, _)| *k);
            if let Some(oldest) = oldest {
                self.overviews.remove(&oldest);
            }
        }
        overview.used = self.clock;
        self.overviews.insert(r, overview);
    }

    /// Whether region `r` can be had for the world map this frame: in
    /// memory, known to have no file, or one of the frame's reads left.
    fn view_ready(&mut self, r: (i32, i32)) -> bool {
        if self.regions.contains_key(&r) || self.missing.contains(&r) {
            return true;
        }
        match self.has_file(r) {
            Some(false) => {
                self.missing.insert(r);
                return true;
            }
            None => {
                self.view_short = true;
                return false;
            }
            Some(true) => {}
        }
        match &mut self.view_budget {
            None => true,
            Some(0) => {
                self.view_short = true;
                false
            }
            Some(n) => {
                *n -= 1;
                true
            }
        }
    }

    /// Whether region `r` has a file (the folder listed the first time).
    fn has_file(&mut self, r: (i32, i32)) -> Option<bool> {
        if self.files.is_none() {
            let Some(dir) = self.dir.clone() else {
                self.files = Some(HashSet::new());
                return Some(false);
            };
            let entries = match std::fs::read_dir(dir) {
                Ok(entries) => entries,
                Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
                    self.files = Some(HashSet::new());
                    return Some(false);
                }
                // A transient directory read error is not an empty directory.
                Err(_) => return None,
            };
            self.files = Some(entries
                .filter_map(|e| {
                    let name = e.ok()?.file_name();
                    let mut parts = name.to_str()?.strip_prefix("r.")?.strip_suffix(".atl")?.split('.');
                    Some((parts.next()?.parse().ok()?, parts.next()?.parse().ok()?))
                })
                .collect());
        }
        Some(self.files.as_ref().is_some_and(|files| files.contains(&r)))
    }

    /// Column `(x, z)` for the world map: None also where its region is
    /// left to read on a later frame.
    pub fn view_column(&mut self, x: i32, z: i32) -> Option<Column> {
        let r = (region_of(x >> 4), region_of(z >> 4));
        if !self.view_ready(r) {
            return None;
        }
        self.column(x, z)
    }

    /// The centre column of the chunk at `(x, z)`, from its region's
    /// overview (the region read for it once, when the frame allows).
    pub fn overview_column(&mut self, x: i32, z: i32) -> Option<Column> {
        let (cx, cz) = (x >> 4, z >> 4);
        let r = (region_of(cx), region_of(cz));
        self.overview(r)?.get(region_index(cx, cz))
    }

    /// A zoomed-out texel represents an area, not just the one chunk at its
    /// centre. Blend every explored chunk overview covered by that texel so
    /// distant paths and explored terrain remain visible at every zoom.
    pub fn overview_area_column(&mut self, x: i32, z: i32, step: i32) -> Option<Column> {
        // The map's maximum level is 7 (128 blocks per texel).
        let step = step.clamp(16, 128);
        let x0 = x - step / 2;
        let z0 = z - step / 2;
        let x1 = x0 + step - 1;
        let z1 = z0 + step - 1;
        let first_cx = x0.div_euclid(16);
        let first_cz = z0.div_euclid(16);

        // At the farthest zoom a texel is exactly an aligned 8x8 chunk
        // square. Use its pre-aggregated region summary so a single explored
        // chunk anywhere in that square remains visible at O(1) per texel.
        if step == 128 {
            let local_x = first_cx.rem_euclid(REGION);
            let local_z = first_cz.rem_euclid(REGION);
            if local_x % 8 == 0 && local_z % 8 == 0 {
                let region = (region_of(first_cx), region_of(first_cz));
                return self.overview(region).and_then(|o| o.get8(local_x, local_z));
            }
        }

        // Closer zooms cover at most 4x4 chunks per texel, so sample every
        // covered chunk exactly rather than approximating with a grid.
        let chunks_x = (x1.div_euclid(16) - first_cx + 1).max(1);
        let chunks_z = (z1.div_euclid(16) - first_cz + 1).max(1);
        let mut columns = [(0, 0, 0, 0); 64];
        let mut len = 0;
        for cz in 0..chunks_z {
            for cx in 0..chunks_x {
                let chunk_x = first_cx + cx;
                let chunk_z = first_cz + cz;
                let region = (region_of(chunk_x), region_of(chunk_z));
                if let Some(column) = self.overview(region).and_then(|o| o.get(region_index(chunk_x, chunk_z))) {
                    columns[len] = column;
                    len += 1;
                }
            }
        }
        aggregate_columns(columns[..len].iter().copied())
    }

    /// Region `r`'s overview: kept, else made from it in memory or read.
    fn overview(&mut self, r: (i32, i32)) -> Option<&mut Overview> {
        self.clock += 1;
        if !self.overviews.contains_key(&r) {
            if !self.view_ready(r) {
                return None;
            }
            let made = self.region(r).map(|region| Overview::of(region));
            // Read just now: kept by `region`; else made from memory here.
            if !self.overviews.contains_key(&r) {
                self.keep_overview(r, made?);
            }
        }
        let clock = self.clock;
        let o = self.overviews.get_mut(&r)?;
        o.used = clock;
        Some(o)
    }

    /// [`Store::stamp`] for the world map, by the regions' overviews, and
    /// changing once a region left to read is.
    pub fn view_stamp(&mut self, x0: i32, z0: i32, x1: i32, z1: i32) -> u64 {
        let mut stamp = 0u64;
        for rz in region_of(z0 >> 4)..=region_of(z1 >> 4) {
            for rx in region_of(x0 >> 4)..=region_of(x1 >> 4) {
                let r = (rx, rz);
                // By the overviews at every level: they follow every change
                // and outlast the regions, so a screen of any size needn't
                // hold all it shows.
                let rev = if self.missing.contains(&r) {
                    0
                } else {
                    match self.overview(r).map(|o| o.revision) {
                        Some(rev) => rev,
                        // Read and found to have no file, else left for later.
                        None if self.missing.contains(&r) => 0,
                        None => NOT_READ,
                    }
                };
                stamp = stamp.wrapping_mul(0x100_0000_01B3).wrapping_add(rev);
            }
        }
        stamp
    }

    #[cfg(test)]
    pub fn has(&mut self, cx: i32, cz: i32) -> bool {
        self.region((region_of(cx), region_of(cz)))
            .is_some_and(|r| r.chunks[region_index(cx, cz)].is_some())
    }

    /// Column `(x, z)`, if its chunk was ever seen.
    pub fn column(&mut self, x: i32, z: i32) -> Option<Column> {
        let (cx, cz) = (x >> 4, z >> 4);
        let region = self.region((region_of(cx), region_of(cz)))?;
        region.chunks[region_index(cx, cz)]
            .as_ref()
            .map(|t| t.column(x, z))
    }

    /// A number that changes when any of the regions over blocks
    /// `x0..=x1`, `z0..=z1` does.
    pub fn stamp(&mut self, x0: i32, z0: i32, x1: i32, z1: i32) -> u64 {
        let mut stamp = 0u64;
        for rz in region_of(z0 >> 4)..=region_of(z1 >> 4) {
            for rx in region_of(x0 >> 4)..=region_of(x1 >> 4) {
                let rev = self.region((rx, rz)).map_or(0, |r| r.revision);
                stamp = stamp.wrapping_mul(0x100_0000_01B3).wrapping_add(rev);
            }
        }
        stamp
    }

    /// Writes the regions that changed: true when all of them were. One
    /// that couldn't be written stays changed, so the next save tries again.
    pub fn save(&mut self) -> bool {
        let dirty: Vec<(i32, i32)> = self
            .regions
            .iter()
            .filter(|(_, r)| r.dirty)
            .map(|(k, _)| *k)
            .collect();
        let mut all = true;
        for r in dirty {
            all &= self.write(r).is_ok();
        }
        all
    }

    /// Writes region `r` to its file, and only then counts it as saved.
    /// Without a folder nothing is kept, so there is nothing to fail.
    fn write(&mut self, r: (i32, i32)) -> std::io::Result<()> {
        let Some(path) = self.path(r) else {
            if let Some(region) = self.regions.get_mut(&r) {
                region.dirty = false;
            }
            return Ok(());
        };
        let Some(region) = self.regions.get_mut(&r) else {
            return Ok(());
        };
        let bytes = encode_region(region);
        if let Some(dir) = path.parent() {
            std::fs::create_dir_all(dir)?;
        }
        // Whole files only: a new file, then renamed over the old one.
        let tmp = path.with_extension("atl.tmp");
        let done = std::fs::write(&tmp, bytes).and_then(|()| std::fs::rename(&tmp, &path));
        if done.is_err() {
            let _ = std::fs::remove_file(&tmp);
        }
        done?;
        region.dirty = false;
        if let Some(files) = &mut self.files {
            files.insert(r);
        }
        Ok(())
    }

    /// Forgets the least recently used regions past `MAX_REGIONS`. A
    /// changed region is written first and kept if that fails, so no map is
    /// lost; then the store grows instead.
    fn trim(&mut self) {
        let mut unsaved = HashSet::new();
        while self.regions.len() >= MAX_REGIONS {
            let Some(oldest) = self
                .regions
                .iter()
                .filter(|(k, _)| !unsaved.contains(*k))
                .min_by_key(|(_, r)| r.used)
                .map(|(k, _)| *k)
            else {
                return;
            };
            if self.regions[&oldest].dirty && self.write(oldest).is_err() {
                unsaved.insert(oldest);
                continue;
            }
            self.regions.remove(&oldest);
        }
    }

    #[cfg(test)]
    pub fn regions_loaded(&self) -> usize {
        self.regions.len()
    }
}

// ---- The minimap ----------------------------------------------------------------

/// The side of a map texture slot in texels (the world map's images), and
/// the minimap's image until the screen's size is known.
pub const MINI: usize = 128;
/// The minimap's image at most: Horizon's mod image is 1024 square.
pub const MINI_MAX: usize = 1024;
/// A block on the minimap at zoom 1, in screen pixels, as Xaero draws it.
pub const PIXELS_PER_BLOCK: f32 = 1.0;

/// How the minimap's edge looks.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Style {
    /// A thin dark rim.
    Thin,
    /// A thicker two-tone frame.
    Frame,
    /// No rim at all.
    Bare,
}

/// The pages of the settings screen, as Xaero's Minimap groups them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Page {
    Main,
    View,
    BlockMap,
    Layers,
    Radar,
    Overlay,
    Info,
    Waypoints,
    Misc,
}

impl Page {
    pub fn title(self) -> &'static str {
        match self {
            Page::Main => "Minimap Settings",
            Page::View => "View Settings",
            Page::BlockMap => "Block Map Settings",
            Page::Layers => "Map Layers",
            Page::Radar => "Entity Radar Settings",
            Page::Overlay => "Overlay Settings",
            Page::Info => "Information Settings",
            Page::Waypoints => "Waypoint Settings",
            Page::Misc => "Miscellaneous Settings",
        }
    }
}

/// What a setting's button is, and how its value reads. Values are whole
/// numbers: an index for `Choice`, `value / div` units for the others.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Kind {
    Toggle,
    /// (stored name, label) per value.
    Choice(&'static [(&'static str, &'static str)]),
    /// `zero` names one value (`Auto`, `OFF`).
    Slider {
        min: i32,
        max: i32,
        div: i32,
        unit: &'static str,
        zero: Option<(i32, &'static str)>,
    },
    /// A button stepping through `steps`; `/atlas` takes any value from the
    /// first to the last.
    Steps {
        steps: &'static [i32],
        div: i32,
        unit: &'static str,
    },
}

/// One setting of the table.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Opt {
    /// Its name in the settings file and after `/atlas`.
    pub key: &'static str,
    pub label: &'static str,
    pub page: Page,
    pub kind: Kind,
}

/// A setting's field as the table's whole number.
trait Val: Copy {
    fn raw(self) -> i32;
    fn cook(v: i32) -> Self;
}
impl Val for bool {
    fn raw(self) -> i32 {
        i32::from(self)
    }
    fn cook(v: i32) -> Self {
        v != 0
    }
}
impl Val for i32 {
    fn raw(self) -> i32 {
        self
    }
    fn cook(v: i32) -> Self {
        v
    }
}
impl Val for usize {
    fn raw(self) -> i32 {
        self as i32
    }
    fn cook(v: i32) -> Self {
        v.max(0) as usize
    }
}
/// Hundredths.
impl Val for f32 {
    fn raw(self) -> i32 {
        (self * 100.0).round() as i32
    }
    fn cook(v: i32) -> Self {
        v as f32 / 100.0
    }
}
impl Val for Style {
    fn raw(self) -> i32 {
        match self {
            Style::Frame => 0,
            Style::Thin => 1,
            Style::Bare => 2,
        }
    }
    fn cook(v: i32) -> Self {
        match v {
            1 => Style::Thin,
            2 => Style::Bare,
            _ => Style::Frame,
        }
    }
}
impl Val for MapMode {
    fn raw(self) -> i32 {
        MapMode::ALL.iter().position(|m| *m == self).unwrap_or(0) as i32
    }
    fn cook(v: i32) -> Self {
        MapMode::ALL[(v.max(0) as usize).min(MapMode::ALL.len() - 1)]
    }
}

/// Declares the settings: the struct, its defaults and the table, from one
/// line each.
macro_rules! settings {
    ($($field:ident: $ty:ty = $default:expr, $key:literal, $label:literal, $page:ident, $kind:expr;)*) => {
        /// Everything the settings screen and `/atlas` set, kept in one file
        /// in the mod's folder.
        #[derive(Clone, Copy, Debug, PartialEq)]
        pub struct Settings {
            $(pub $field: $ty,)*
        }
        impl Default for Settings {
            fn default() -> Self {
                Self { $($field: $default,)* }
            }
        }
        pub const OPTS: &[Opt] = &[
            $(Opt { key: $key, label: $label, page: Page::$page, kind: $kind },)*
        ];
        impl Settings {
            /// Option `i`'s value.
            pub fn raw(&self, i: usize) -> i32 {
                let mut n = 0;
                $(
                    if n == i {
                        return Val::raw(self.$field);
                    }
                    n += 1;
                )*
                let _ = n;
                0
            }
            /// Sets option `i`.
            pub fn put(&mut self, i: usize, v: i32) {
                let mut n = 0;
                $(
                    if n == i {
                        self.$field = Val::cook(v);
                        return;
                    }
                    n += 1;
                )*
                let _ = n;
            }
        }
    };
}

const SHAPES: &[(&str, &str)] = &[("square", "Square"), ("round", "Round")];
const STYLES: &[(&str, &str)] = &[("frame", "Default"), ("thin", "Thin"), ("none", "None")];
const ENLARGED_ZOOMS: &[(&str, &str)] = &[
    ("auto", "Auto"),
    ("0.5", "0.5"),
    ("1", "1"),
    ("2", "2"),
    ("4", "4"),
    ("8", "8"),
];
const FRAME_COLORS: &[(&str, &str)] = &[
    ("default", "Default"),
    ("black", "Black"),
    ("white", "White"),
    ("red", "Red"),
    ("green", "Green"),
    ("blue", "Blue"),
    ("gold", "Gold"),
    ("purple", "Purple"),
];
/// The frame's bands in colour `i` of `FRAME_COLORS`: middle, light, dark.
fn frame_bands(i: usize) -> (u32, u32, u32) {
    let c: u32 = [0x9C9C9C, 0x2A2A2A, 0xF0F0F0, 0xC03030, 0x30A040, 0x3050D0, 0xD0A020, 0x9040C0]
        .get(i)
        .copied()
        .unwrap_or(0x9C9C9C);
    let mix = |t: u32, k: f32| {
        let ch = |s: u32| {
            let v = (c >> s & 255) as f32;
            let w = (t >> s & 255) as f32;
            ((v + (w - v) * k).round() as u32) << s
        };
        0xFF00_0000 | ch(16) | ch(8) | ch(0)
    };
    (0xFF00_0000 | c, mix(0xFFFFFF, 0.55), mix(0x000000, 0.45))
}

const ICON_MODES: &[(&str, &str)] = &[("off", "OFF"), ("tab", "Player List"), ("always", "Always")];
const NAME_MODES: &[(&str, &str)] = &[("none", "No Names"), ("players", "Players"), ("all", "All")];
const MAIN_ENTITY: &[(&str, &str)] = &[("arrow", "Arrow"), ("crosshair", "Crosshair"), ("dot", "Dot")];
const MAIN_ARROW: usize = 0;
const ARROW_COLORS: &[(&str, &str)] = &[
    ("red", "Red"),
    ("white", "White"),
    ("yellow", "Yellow"),
    ("green", "Green"),
    ("blue", "Blue"),
];
const ARROW_RGB: [u32; 5] = [0xE03030, 0xF0F0F0, 0xFFD030, 0x40D050, 0x4080F0];
const COLOR_MODES: &[(&str, &str)] = &[("accurate", "Accurate"), ("vanilla", "Vanilla")];
const AUTO_CAVE: &[(&str, &str)] = &[("ceiling3", "3x3 Ceiling"), ("ceiling1", "1x1 Ceiling"), ("off", "OFF")];
// Full is Xaero's (the names stored stay as they were).
const SLOPES: &[(&str, &str)] = &[("off", "OFF"), ("normal", "Soft"), ("strong", "Full")];
const MAP_LIGHT_MODES: &[(&str, &str)] = &[("auto", "Automatic"), ("day", "Day"), ("night", "Night")];

/// Elevation palette with a darker contour every eight blocks.
pub fn topography_rgb(height: i16) -> [u8; 3] {
    let y = i32::from(height);
    let base = if y < 0 { [38, 83, 150] }
        else if y < 32 { [55, 133, 82] }
        else if y < 64 { [116, 164, 83] }
        else if y < 96 { [190, 177, 91] }
        else if y < 128 { [177, 130, 82] }
        else if y < 192 { [139, 112, 100] }
        else if y < 256 { [177, 177, 169] }
        else { [232, 232, 225] };
    if y.rem_euclid(8) == 0 { base.map(|c| (u16::from(c) * 3 / 4) as u8) } else { base }
}
const GRID_COLORS: &[(&str, &str)] = &[("off", "OFF"), ("black", "Black"), ("white", "White"), ("red", "Red")];
const GRID_RGB: [[u16; 3]; 4] = [[0, 0, 0], [0, 0, 0], [255, 255, 255], [230, 40, 40]];
/// Who a server shares its map with. Auto: everyone on a dedicated
/// server, nobody from a world of one's own (opened to LAN).
const SHARE_MODES: &[(&str, &str)] = &[("auto", "Auto"), ("off", "OFF"), ("ops", "Operators"), ("all", "Everyone")];
pub const SHARE_AUTO: usize = 0;
pub const SHARE_OFF: usize = 1;
pub const SHARE_OPS: usize = 2;
pub const SHARE_ALL: usize = 3;
/// What a server's maps and waypoints are kept under, as XaeroPlus's
/// data folder modes: the address typed, the name in the server list, or
/// the address's base domain (so `connect.example.net` and
/// `example.net` keep one map).
const SERVER_FOLDERS: &[(&str, &str)] = &[("address", "Address"), ("name", "Server Name"), ("domain", "Base Domain")];
pub const FOLDER_NAME: usize = 1;
pub const FOLDER_DOMAIN: usize = 2;
const ALIGNMENTS: &[(&str, &str)] = &[("center", "Center"), ("left", "Left"), ("right", "Right")];
const NORTH_COLORS: &[(&str, &str)] = &[("default", "Default"), ("red", "Red"), ("yellow", "Yellow"), ("blue", "Blue")];
const NORTH_RGB: [u32; 4] = [INK, 0xFF5555, 0xFFFF55, 0x5599FF];
const DISTANCE_MODES: &[(&str, &str)] = &[("off", "OFF"), ("looking", "Looking At"), ("always", "Always")];
const MODES: &[(&str, &str)] = &[("auto", "Auto"), ("cave", "Cave"), ("layer", "Layer")];
const CORNER_CHOICES: &[(&str, &str)] = &[
    ("top_left", "Top Left"),
    ("top_right", "Top Right"),
    ("bottom_left", "Bottom Left"),
    ("bottom_right", "Bottom Right"),
];

settings! {
    minimap: bool = true, "minimap", "Minimap", Main, Kind::Toggle;
    corner: usize = 0, "corner", "Position", Main, Kind::Choice(CORNER_CHOICES);

    size: i32 = 25, "size", "Size", View,
        Kind::Slider { min: 10, max: 60, div: 1, unit: "%", zero: None };
    round: bool = false, "shape", "Shape", View, Kind::Choice(SHAPES);
    rotate: bool = false, "rotate", "Rotate With Player", View, Kind::Toggle;
    zoom: f32 = 1.0, "zoom", "Blocks per Pixel", View,
        Kind::Steps { steps: &[25, 50, 100, 200, 400, 800, 1600], div: 100, unit: "" };
    lighting: bool = true, "lighting", "Lighting", View, Kind::Toggle;
    cave_zoom: i32 = 2, "cave_zoom", "Cave Mode Zoom In", View,
        Kind::Slider { min: 1, max: 4, div: 1, unit: "x", zero: None };
    enlarged_zoom: usize = 0, "enlarged_zoom", "Zoom Level When Enlarged", View, Kind::Choice(ENLARGED_ZOOMS);
    opacity: i32 = 100, "opacity", "Opacity", View,
        Kind::Slider { min: 10, max: 100, div: 1, unit: "", zero: None };
    undiscovered: i32 = 50, "undiscovered", "Undiscovered Opacity", View,
        Kind::Slider { min: 0, max: 100, div: 1, unit: "", zero: None };
    style: Style = Style::Frame, "style", "Frame Style", View, Kind::Choice(STYLES);
    frame_color: usize = 0, "frame_color", "Frame Color", View, Kind::Choice(FRAME_COLORS);
    center_enlarged: bool = false, "center_enlarged", "Center When Enlarged", View, Kind::Toggle;
    keep_rotation: bool = false, "keep_rotation", "Keep Rotation When Enlarged", View, Kind::Toggle;
    toggle_enlarged: bool = false, "toggle_enlarged", "Toggled Enlarged Minimap", View, Kind::Toggle;
    hide_under_screen: bool = true, "hide_under_screen", "Hide When Under Screen", View, Kind::Toggle;
    hide_under_f3: bool = true, "hide_under_f3", "Hide When Under F3", View, Kind::Toggle;
    fps_limiter: bool = false, "fps_limiter", "Minimap FPS Limiter", View, Kind::Toggle;
    mini_follows: bool = true, "mini_dimension", "Minimap Shows the Map's Dimension", View, Kind::Toggle;
    fps_limit: i32 = 60, "fps_limit", "Minimap FPS Limit", View,
        Kind::Slider { min: 5, max: 240, div: 1, unit: "", zero: None };

    mode: MapMode = MapMode::Auto, "mode", "Map Mode", BlockMap, Kind::Choice(MODES);
    map_light: usize = 0, "map_light", "Surface Lighting", Layers, Kind::Choice(MAP_LIGHT_MODES);
    topography: bool = false, "topography", "Map Topography", Layers, Kind::Toggle;
    biome_map: bool = false, "biome_map", "Surface Biome Colour Map", Layers, Kind::Toggle;
    cave_biome_map: bool = false, "cave_biome_map", "Cave Biome Colour Map", Layers, Kind::Toggle;
    show_water: bool = true, "show_water", "Water Layer", Layers, Kind::Toggle;
    always_map_caves: bool = true, "always_map_caves", "Always Map Height Layers", BlockMap, Kind::Toggle;
    always_map_surface: bool = true, "always_map_surface", "Always Map Surface", BlockMap, Kind::Toggle;
    surface_above_caves: bool = true, "surface_above_caves", "Show Surface Above Caves", BlockMap, Kind::Toggle;
    layer_y: i32 = 64, "layer", "Layer Mode Height", BlockMap,
        Kind::Slider { min: -64, max: 320, div: 1, unit: "", zero: None };
    color_mode: usize = 0, "color_mode", "Block Color Mode", BlockMap, Kind::Choice(COLOR_MODES);
    blend_grass: bool = true, "blend_grass", "Blend Grass", BlockMap, Kind::Toggle;
    blend_foliage: bool = true, "blend_foliage", "Blend Foliage", BlockMap, Kind::Toggle;
    blend_water: bool = true, "blend_water", "Blend Water", BlockMap, Kind::Toggle;
    show_crops: bool = true, "show_crops", "Show Crops", BlockMap, Kind::Toggle;
    auto_cave: usize = 0, "auto_cave", "Auto Cave Mode", BlockMap, Kind::Choice(AUTO_CAVE);
    cave_nether: bool = true, "cave_nether", "Cave Mode in the Nether", BlockMap, Kind::Toggle;
    cave_depth: i32 = 30, "cave_depth", "Cave Mode Depth", BlockMap,
        Kind::Slider { min: 8, max: 64, div: 1, unit: "", zero: None };
    cave_timer: i32 = 1000, "cave_timer", "Cave Mode Toggle Timer", BlockMap,
        Kind::Slider { min: 0, max: 5000, div: 1, unit: " ms", zero: None };
    slopes: usize = 2, "slopes", "Terrain Slopes", Layers, Kind::Choice(SLOPES);
    terrain_depth: bool = true, "terrain_depth", "Terrain Depth", Layers, Kind::Toggle;
    transparency: bool = true, "transparency", "Block Transparency", Layers, Kind::Toggle;
    flowers: bool = true, "flowers", "Show Flowers", BlockMap, Kind::Toggle;
    plants: bool = false, "plants", "Show Grass and Plants", BlockMap, Kind::Toggle;
    leaves: bool = true, "leaves", "Show Tree Leaves", BlockMap, Kind::Toggle;
    stained_glass: bool = true, "stained_glass", "Display Stained Glass", BlockMap, Kind::Toggle;
    obsidian_roof: bool = false, "obsidian_roof", "Transparent Obsidian Roof", BlockMap, Kind::Toggle;
    roof_y: i32 = 250, "roof_y", "Obsidian Roof Y", BlockMap,
        Kind::Slider { min: -64, max: 320, div: 1, unit: "", zero: None };

    dots: bool = true, "dots", "Display Radar", Radar, Kind::Toggle;
    show_players: bool = true, "show_players", "Players", Radar, Kind::Toggle;
    show_mobs: bool = true, "show_mobs", "Mobs", Radar, Kind::Toggle;
    show_items: bool = true, "show_items", "Dropped Items", Radar, Kind::Toggle;
    show_others: bool = true, "show_others", "Other Entities", Radar, Kind::Toggle;
    dot_size: i32 = 2, "dot_size", "Entity Dot Size", Radar,
        Kind::Slider { min: 1, max: 6, div: 1, unit: "", zero: None };
    icons: usize = 1, "icons", "Display Icons", Radar, Kind::Choice(ICON_MODES);
    icon_size: f32 = 1.0, "icon_size", "Entity Icon Scale", Radar,
        Kind::Slider { min: 50, max: 300, div: 100, unit: "x", zero: None };
    names: usize = 0, "names", "Display Names", Radar, Kind::Choice(NAME_MODES);
    entity_limit: i32 = 1000, "entity_limit", "Entity Number", Radar,
        Kind::Slider { min: 10, max: 1000, div: 1, unit: "", zero: None };
    height_limit: i32 = 20, "height_limit", "Entity Height Limit", Radar,
        Kind::Slider { min: 0, max: 256, div: 1, unit: "", zero: Some((0, "OFF")) };
    depth_fade: bool = true, "depth_fade", "Show Entity Depth", Radar, Kind::Toggle;
    fade_from: i32 = 8, "fade_from", "Min Y Distance For Depth Fade", Radar,
        Kind::Slider { min: 0, max: 64, div: 1, unit: "", zero: None };
    entity_height: bool = false, "entity_height", "Display Entity Height", Radar, Kind::Toggle;
    main_entity: usize = 1, "main_entity", "Main Entity As", Radar, Kind::Choice(MAIN_ENTITY);
    arrow_scale: f32 = 1.5, "arrow_scale", "Arrow Scale", Radar,
        Kind::Slider { min: 50, max: 300, div: 100, unit: "x", zero: None };
    arrow_color: usize = 0, "arrow_color", "Arrow Color", Radar, Kind::Choice(ARROW_COLORS);
    arrow_opacity: i32 = 100, "arrow_opacity", "Arrow Opacity", Radar,
        Kind::Slider { min: 10, max: 100, div: 1, unit: "", zero: None };
    hide_invisible: bool = true, "hide_invisible", "Hide Invisible Entities", Radar, Kind::Toggle;

    chunk_grid: usize = 0, "chunk_grid", "Chunk Grid", Overlay, Kind::Choice(GRID_COLORS);
    grid_width: i32 = 1, "grid_width", "Chunk Grid Line Width", Overlay,
        Kind::Slider { min: 1, max: 4, div: 1, unit: "", zero: None };
    light_overlay: bool = false, "light_overlay", "Light Overlay", Layers, Kind::Toggle;
    light_level: i32 = 1, "light_level", "Light Overlay Below Level", Layers,
        Kind::Slider { min: 1, max: 15, div: 1, unit: "", zero: None };
    slime: bool = false, "slime", "Slime Chunks", Overlay, Kind::Toggle;
    portals: bool = false, "portals", "Portal Highlights", Overlay, Kind::Toggle;
    view_square: bool = false, "view_distance", "Server View Distance", Overlay, Kind::Toggle;
    new_chunks: bool = false, "new_chunks", "New Chunks", Overlay, Kind::Toggle;
    old_chunks: bool = false, "old_chunks", "Old Chunks", Overlay, Kind::Toggle;

    coords: bool = true, "coords", "Coordinates", Info, Kind::Toggle;
    biome: bool = false, "biome", "Biome", Info, Kind::Toggle;
    time: bool = false, "time", "Time of Day", Info, Kind::Toggle;
    facing: bool = false, "facing", "Facing", Info, Kind::Toggle;
    dimension_line: bool = false, "dimension", "Dimension", Info, Kind::Toggle;
    chunk_line: bool = false, "chunk", "Chunk", Info, Kind::Toggle;
    light_line: bool = false, "light", "Light Level", Info, Kind::Toggle;
    weather_line: bool = false, "weather", "Weather", Info, Kind::Toggle;
    info_bg: i32 = 0, "info_bg", "Info Display Background Opacity", Info,
        Kind::Slider { min: 0, max: 100, div: 1, unit: "", zero: None };
    info_align: usize = 0, "info_align", "Info Text Alignment", Info, Kind::Choice(ALIGNMENTS);

    share_map: usize = 0, "share_map", "Share Map with Players", Misc, Kind::Choice(SHARE_MODES);
    share_rate: i32 = 256, "share_rate", "Map Sharing Rate", Misc,
        Kind::Slider { min: 32, max: 4096, div: 1, unit: " KB/s", zero: None };
    server_map: bool = true, "server_map", "Use the Server's Map", Misc, Kind::Toggle;
    server_folder: usize = 0, "server_folder", "Server Map Folder", Misc, Kind::Choice(SERVER_FOLDERS);
    info_scale: f32 = 0.7, "ui_scale", "UI Scale", Misc,
        Kind::Slider { min: 40, max: 150, div: 100, unit: "x", zero: None };

    on_map: bool = true, "on_map", "On-Map Waypoints", Waypoints, Kind::Toggle;
    labels: bool = true, "labels", "In-World Waypoints", Waypoints, Kind::Toggle;
    icon_scale: f32 = 1.0, "icon_scale", "In-World Waypoint Icon Scale", Waypoints,
        Kind::Slider { min: 50, max: 300, div: 100, unit: "x", zero: None };
    name_scale: f32 = 0.7, "name_scale", "Waypoint Name Text Scale", Waypoints,
        Kind::Slider { min: 30, max: 200, div: 100, unit: "x", zero: None };
    distance_scale: f32 = 0.7, "distance_scale", "Waypoint Distance Text Scale", Waypoints,
        Kind::Slider { min: 30, max: 200, div: 100, unit: "x", zero: None };
    distance_mode: usize = 1, "distance_mode", "Distance to WP", Waypoints, Kind::Choice(DISTANCE_MODES);
    list_distance: bool = true, "list_distance", "Waypoint Distance In Menu", Waypoints, Kind::Toggle;
    name_above: bool = true, "name_above", "WP Name Above Distance", Waypoints, Kind::Toggle;
    angle_v: i32 = 180, "angle_v", "WP Dist. Vertic. Angle", Waypoints,
        Kind::Slider { min: 1, max: 180, div: 1, unit: "", zero: None };
    angle_h: i32 = 10, "angle_h", "WP Dist. Horis. Angle", Waypoints,
        Kind::Slider { min: 1, max: 180, div: 1, unit: "", zero: None };
    render_all_sets: bool = false, "render_all_sets", "Render All Waypoint Sets", Waypoints, Kind::Toggle;
    deathpoints: bool = true, "deathpoints", "Deathpoints", Waypoints, Kind::Toggle;
    keep_deathpoints: bool = true, "keep_deathpoints", "Keep Old Deathpoints", Waypoints, Kind::Toggle;
    delete_reached: bool = true, "delete_reached", "Delete Reached Deathpoints", Waypoints, Kind::Toggle;
    cross_dim_tp: bool = true, "cross_dim_tp", "Cross-Dimensional TP", Waypoints, Kind::Toggle;
    ow_in_nether: bool = false, "ow_in_nether", "Overworld Waypoints in Nether", Waypoints, Kind::Toggle;
    new_to_bottom: bool = false, "new_to_bottom", "New Waypoints to Bottom", Waypoints, Kind::Toggle;
    hide_coords: bool = false, "hide_coords", "Hide Waypoint Coordinates", Waypoints, Kind::Toggle;
    max_render: i32 = 0, "max_render", "Max WP Render Dist.", Waypoints,
        Kind::Slider { min: 0, max: 10000, div: 1, unit: "m", zero: Some((0, "Unlimited")) };
    beacons: bool = false, "beacons", "Waypoint Beacons", Waypoints, Kind::Toggle;
    beacon_min: i32 = 0, "beacon_min", "Waypoint Beacon Distance Min", Waypoints,
        Kind::Slider { min: 0, max: 512, div: 1, unit: "", zero: Some((0, "OFF")) };
    min_render: i32 = 0, "min_render", "Min WP Render Dist.", Waypoints,
        Kind::Slider { min: 0, max: 500, div: 1, unit: "m", zero: Some((0, "OFF")) };
    km_at: i32 = 10000, "km_at", "Convert Distance to KM at", Waypoints,
        Kind::Slider { min: 100, max: 100000, div: 1, unit: "m", zero: None };
    precision: i32 = 1, "precision", "Waypoint Distance Precision", Waypoints,
        Kind::Slider { min: 0, max: 3, div: 1, unit: "", zero: None };
    world_opacity: i32 = 80, "world_opacity", "Waypoint Opacity in World", Waypoints,
        Kind::Slider { min: 10, max: 100, div: 1, unit: "", zero: None };
    map_opacity: i32 = 90, "map_opacity", "Waypoint Opacity on Map", Waypoints,
        Kind::Slider { min: 10, max: 100, div: 1, unit: "", zero: None };
    map_scale: f32 = 1.0, "map_scale", "On-Map Waypoint Scale", Waypoints,
        Kind::Slider { min: 50, max: 300, div: 100, unit: "x", zero: None };
    compass: bool = true, "compass", "Compass", Waypoints, Kind::Toggle;
    compass_scale: f32 = 1.0, "compass_scale", "Compass Scale", Waypoints,
        Kind::Slider { min: 50, max: 200, div: 100, unit: "x", zero: None };
    north_color: usize = 0, "north_color", "North Compass Color", Waypoints, Kind::Choice(NORTH_COLORS);
}

/// Whether biome tint is enabled for this exact vertical map cut. Surface
/// and cave/height maps are independent; each uses its own persisted samples.
fn biome_layer_enabled(settings: &Settings, cut: Cut) -> bool {
    match cut {
        Cut::Surface => settings.biome_map,
        Cut::Below(_) => settings.cave_biome_map,
    }
}

/// What Options > Mods > JourneyMap shows: the main switches. The rest are on the
/// settings screen.
const QUICK: [&str; 5] = ["minimap", "mode", "dots", "labels", "rotate"];

fn on_off(b: bool) -> &'static str {
    if b { "ON" } else { "OFF" }
}

fn parse_flag(v: &str) -> Option<bool> {
    match v.trim().to_ascii_lowercase().as_str() {
        "on" | "true" | "yes" | "1" => Some(true),
        "off" | "false" | "no" | "0" => Some(false),
        _ => None,
    }
}

/// `v / div` without needless decimals.
fn number_text(v: i32, div: i32) -> String {
    if div <= 1 {
        return v.to_string();
    }
    let n = f64::from(v) / f64::from(div);
    let text = format!("{n:.2}");
    text.trim_end_matches('0').trim_end_matches('.').to_owned()
}

/// The settings pages by the word `/atlas help` takes.
pub const HELP_PAGES: [(&str, Page); 9] = [
    ("minimap", Page::Main),
    ("view", Page::View),
    ("blockmap", Page::BlockMap),
    ("layers", Page::Layers),
    ("radar", Page::Radar),
    ("overlay", Page::Overlay),
    ("info", Page::Info),
    ("waypoints", Page::Waypoints),
    ("misc", Page::Misc),
];

/// What the chat box suggests after `/atlas <key>`: the words it takes, and
/// the range of a number it takes (whole or not).
#[derive(Clone, Debug, PartialEq)]
pub struct CommandWord {
    pub key: &'static str,
    pub values: Vec<String>,
    pub number: Option<(f64, f64, bool)>,
}

/// Every setting as the chat box completes it.
pub fn command_words() -> Vec<CommandWord> {
    OPTS.iter()
        .map(|o| {
            let (values, number) = match o.kind {
                Kind::Toggle => (vec!["on".to_owned(), "off".to_owned()], None),
                Kind::Choice(names) => (names.iter().map(|n| n.0.to_owned()).collect(), None),
                Kind::Slider { min, max, div, zero, .. } => {
                    let named = zero.map(|(_, name)| name.to_ascii_lowercase()).into_iter().collect();
                    (named, Some((f64::from(min) / f64::from(div), f64::from(max) / f64::from(div), div <= 1)))
                }
                Kind::Steps { steps, div, .. } => {
                    // Any value from the first to the last, the steps suggested.
                    let range = (f64::from(steps[0]) / f64::from(div), f64::from(steps[steps.len() - 1]) / f64::from(div), div <= 1);
                    (steps.iter().map(|&s| number_text(s, div)).collect(), Some(range))
                }
            };
            CommandWord { key: o.key, values, number }
        })
        .collect()
}

impl Opt {
    /// What it takes, in words: `on or off`, `a, b or c`, `0 to 100%`.
    pub fn takes(&self) -> String {
        let or = |words: Vec<String>| match words.split_last() {
            Some((last, rest)) if !rest.is_empty() => format!("{} or {last}", rest.join(", ")),
            _ => words.concat(),
        };
        match self.kind {
            Kind::Toggle => "on or off".into(),
            Kind::Choice(names) => or(names.iter().map(|n| n.0.to_owned()).collect()),
            Kind::Slider { min, max, div, unit, zero } => {
                let range = format!("{} to {}{}", number_text(min, div), number_text(max, div), unit.trim());
                match zero {
                    Some((_, name)) => format!("{range}, or {}", name.to_ascii_lowercase()),
                    None => range,
                }
            }
            Kind::Steps { steps, div, unit } => {
                format!("{}{}", or(steps.iter().map(|&s| number_text(s, div)).collect()), unit.trim())
            }
        }
    }

    /// The table's index of setting `key`.
    pub fn index(key: &str) -> Option<usize> {
        OPTS.iter().position(|o| o.key == key)
    }

    /// Value `v` as the button shows it.
    pub fn shown(&self, v: i32) -> String {
        match self.kind {
            Kind::Toggle => on_off(v != 0).to_owned(),
            Kind::Choice(names) => names.get(v.max(0) as usize).map_or("?", |n| n.1).to_owned(),
            Kind::Slider { zero: Some((at, name)), .. } if at == v => name.to_owned(),
            Kind::Slider { div, unit, .. } | Kind::Steps { div, unit, .. } => {
                format!("{}{unit}", number_text(v, div))
            }
        }
    }

    /// The button's whole label.
    pub fn text(&self, v: i32) -> String {
        format!("{}: {}", self.label, self.shown(v))
    }

    /// Value `v` as the settings file and `/atlas` write it.
    pub fn stored(&self, v: i32) -> String {
        match self.kind {
            Kind::Toggle => on_off(v != 0).to_ascii_lowercase(),
            Kind::Choice(names) => names.get(v.max(0) as usize).map_or("", |n| n.0).to_owned(),
            Kind::Slider { div, .. } | Kind::Steps { div, .. } => number_text(v, div),
        }
    }

    /// What `text` stands for, or what this setting takes.
    pub fn parse(&self, text: &str) -> Result<i32, String> {
        let text = text.trim().trim_end_matches('%');
        let number = |min: i32, max: i32, div: i32| {
            let takes = format!(
                "{} takes {} to {}",
                self.key,
                number_text(min, div),
                number_text(max, div)
            );
            let v: f64 = text.parse().map_err(|_| takes.clone())?;
            let v = (v * f64::from(div)).round();
            if v < f64::from(min) || v > f64::from(max) {
                return Err(takes);
            }
            Ok(v as i32)
        };
        match self.kind {
            Kind::Toggle => parse_flag(text)
                .map(i32::from)
                .ok_or_else(|| format!("{} takes on or off", self.key)),
            Kind::Choice(names) => names
                .iter()
                .position(|n| n.0 == text.to_ascii_lowercase())
                .map(|i| i as i32)
                .ok_or_else(|| {
                    let all: Vec<&str> = names.iter().map(|n| n.0).collect();
                    format!("{} takes {}", self.key, all.join(", "))
                }),
            Kind::Slider { min, max, div, zero, .. } => {
                if let Some((at, name)) = zero
                    && name.eq_ignore_ascii_case(text)
                {
                    return Ok(at);
                }
                number(min, max, div)
            }
            Kind::Steps { steps, div, .. } => {
                number(steps[0], steps[steps.len() - 1], div)
            }
        }
    }

    /// The next value a click gives.
    pub fn next(&self, v: i32) -> i32 {
        match self.kind {
            Kind::Toggle => i32::from(v == 0),
            Kind::Choice(names) => (v + 1) % names.len() as i32,
            Kind::Slider { min, max, .. } => {
                if v >= max {
                    min
                } else {
                    v + 1
                }
            }
            Kind::Steps { steps, .. } => steps.iter().copied().find(|&s| s > v).unwrap_or(steps[0]),
        }
    }
}

impl Settings {
    /// From the settings file `get` reads; the defaults for what is missing
    /// or broken.
    pub fn read(get: impl Fn(&str) -> Option<String>) -> Self {
        let mut s = Settings::default();
        let text = get(SETTINGS_FILE).unwrap_or_default();
        for line in text.lines() {
            if let Some((key, value)) = line.split_once('=') {
                let _ = s.set(key.trim(), value.trim());
            }
        }
        // Files from before version 2 kept the arrow scale where 1.0 was
        // today's 1.5x (Xaero's default): keep their arrows the same size.
        if !text.is_empty() && !text.lines().any(|l| matches!(l.trim(), "version=3" | SETTINGS_VERSION)) {
            s.arrow_scale = (s.arrow_scale * 1.5).min(3.0);
        }
        s
    }

    /// The settings from a file's text when it is whole: every setting has
    /// its line (one read while the game was writing it is cut short).
    pub fn read_whole(text: &str) -> Option<Self> {
        let keys: HashSet<&str> = text.lines().filter_map(|l| l.split_once('=')).map(|(k, _)| k.trim()).collect();
        OPTS.iter()
            .all(|o| keys.contains(o.key))
            .then(|| Self::read(|k| (k == SETTINGS_FILE).then(|| text.to_owned())))
    }

    /// The player marker's size: Xaero's default 1.5x draws it at the size
    /// measured from Xaero's map.
    pub fn arrow_size(&self) -> f32 {
        self.arrow_scale / 1.5
    }

    /// The settings file's text: `key=value` lines.
    pub fn to_text(&self) -> String {
        let mut out = format!("{SETTINGS_VERSION}\n");
        for (i, o) in OPTS.iter().enumerate() {
            out.push_str(&format!("{}={}\n", o.key, o.stored(self.raw(i))));
        }
        out
    }

    /// Sets `key` from text; the error says what it takes.
    pub fn set(&mut self, key: &str, v: &str) -> Result<(), String> {
        let i = Opt::index(key).ok_or_else(|| format!("no setting {key}"))?;
        let v = OPTS[i].parse(v)?;
        self.put(i, v);
        Ok(())
    }

    /// The buttons of Options > Mods > JourneyMap.
    pub fn labels(&self) -> Vec<String> {
        let mut out = vec!["All settings: press Y in the game".to_owned()];
        for key in QUICK {
            if let Some(i) = Opt::index(key) {
                out.push(OPTS[i].text(self.raw(i)));
            }
        }
        out.push(REPORT_LABEL.to_owned());
        out
    }

    /// Whether button `i` of `labels` is Report an Issue.
    pub fn is_report(i: usize) -> bool {
        i == QUICK.len() + 1
    }

    /// Button `i` of `labels` clicked.
    pub fn click(&mut self, i: usize) {
        let Some(at) = i.checked_sub(1).and_then(|k| QUICK.get(k)).and_then(|k| Opt::index(k)) else {
            return;
        };
        self.put(at, OPTS[at].next(self.raw(at)));
    }

    /// `/atlas <words>`: what to say back, and whether a setting changed.
    pub fn command(&mut self, args: &str) -> (String, bool) {
        let words: Vec<&str> = args.split_whitespace().collect();
        match words.as_slice() {
            [] | ["help"] => {
                let pages: Vec<&str> = HELP_PAGES.iter().map(|p| p.0).collect();
                let lines = [
                    "JourneyMap commands (Tab completes them):".to_owned(),
                    "  /atlas <setting>: what it is and what it takes".to_owned(),
                    "  /atlas <setting> <value>: change it, e.g. /atlas zoom 2".to_owned(),
                    "  /atlas mode layer <y>: the maps at one height".to_owned(),
                    "  /atlas seed <seed> (or off): slime chunks on a server".to_owned(),
                    "  /atlas dimension: both maps show the next dimension".to_owned(),
                    "  /atlas download (or download never): this server's map".to_owned(),
                    format!("  /atlas help <page>: a page's settings ({})", pages.join(", ")),
                    "All settings are also on the settings screen (Y).".to_owned(),
                ];
                (lines.join("\n"), false)
            }
            ["help", page] => match HELP_PAGES.iter().find(|p| p.0.eq_ignore_ascii_case(page)) {
                Some(&(_, page)) => {
                    let mut lines = vec![format!("{}:", page.title())];
                    for (i, o) in OPTS.iter().enumerate().filter(|(_, o)| o.page == page) {
                        lines.push(format!("  {} = {} ({}): {}", o.key, o.stored(self.raw(i)), o.label, o.takes()));
                    }
                    (lines.join("\n"), false)
                }
                None => {
                    let pages: Vec<&str> = HELP_PAGES.iter().map(|p| p.0).collect();
                    (format!("JourneyMap: no page {page}; pages: {}", pages.join(", ")), false)
                }
            },
            ["mode", m, y] => {
                let before = *self;
                match self.set("mode", m).and_then(|()| self.set("layer", y)) {
                    Ok(()) => (format!("JourneyMap: mode {m}, layer Y {y}"), true),
                    Err(e) => {
                        *self = before;
                        (format!("JourneyMap: {e}"), false)
                    }
                }
            }
            [key, value] => match self.set(key, value) {
                Ok(()) => (format!("JourneyMap: {key} {value}"), true),
                Err(e) => (format!("JourneyMap: {e}"), false),
            },
            [key] => match Opt::index(key) {
                Some(i) => {
                    let o = OPTS[i];
                    (format!("JourneyMap: {key} ({}) is {}; it takes {}", o.label, o.stored(self.raw(i)), o.takes()), false)
                }
                None => (format!("JourneyMap: no setting {key} (/atlas help)"), false),
            },
            _ => ("JourneyMap: /atlas help lists the settings".into(), false),
        }
    }

    /// How the maps shade columns.
    pub fn shading(&self) -> Shading {
        Shading {
            slopes: self.slopes,
            terrain_depth: self.terrain_depth,
            transparency: self.transparency,
            lighting: self.lighting,
            topography: self.topography,
            ..Shading::default()
        }
    }

    /// The player's arrow, ARGB.
    pub fn arrow_argb(&self) -> u32 {
        let alpha = self.arrow_opacity.clamp(0, 100) as u32 * 255 / 100;
        alpha << 24 | ARROW_RGB[self.arrow_color.min(ARROW_RGB.len() - 1)]
    }

    /// The minimap turns with the player.
    pub fn rotate(&self) -> bool {
        self.rotate
    }
}

/// Whether a block is omitted from terrain-map sampling by the current
/// Block Map settings. Filtered blocks are treated like air, revealing the
/// first enabled block beneath them.
fn scan_has_class<C: AsRef<str>>(classes: &[C], needle: &str) -> bool {
    classes.iter().any(|class| class.as_ref().contains(needle))
}

pub fn scan_block_is_filtered<C: AsRef<str>>(
    name: &str,
    classes: &[C],
    y: i32,
    settings: &Settings,
) -> bool {
    let flower = scan_has_class(classes, "FlowerBlock")
        || scan_has_class(classes, "TallFlowerBlock")
        || scan_has_class(classes, "PinkPetalsBlock")
        || [
            ":dandelion", ":poppy", ":blue_orchid", ":allium", ":azure_bluet",
            ":red_tulip", ":orange_tulip", ":white_tulip", ":pink_tulip",
            ":oxeye_daisy", ":cornflower", ":lily_of_the_valley", ":wither_rose",
            ":sunflower", ":lilac", ":rose_bush", ":peony", ":torchflower",
        ].iter().any(|id| name.ends_with(id));
    let crop = scan_has_class(classes, "CropBlock")
        || scan_has_class(classes, "StemBlock")
        || scan_has_class(classes, "NetherWartBlock")
        || name.ends_with("_wheat")
        || name.ends_with("_carrots")
        || name.ends_with("_potatoes")
        || name.ends_with("_beetroots")
        || name.ends_with("_melon_stem")
        || name.ends_with("_pumpkin_stem")
        || name.ends_with("_nether_wart");
    let plant = scan_has_class(classes, "BushBlock")
        || scan_has_class(classes, "GrowingPlantBlock")
        || scan_has_class(classes, "SaplingBlock")
        || scan_has_class(classes, "CactusBlock")
        || scan_has_class(classes, "SugarCaneBlock")
        || scan_has_class(classes, "Bamboo")
        || scan_has_class(classes, "KelpBlock")
        || scan_has_class(classes, "SeagrassBlock")
        || scan_has_class(classes, "DeadBushBlock")
        || scan_has_class(classes, "RootsBlock")
        || scan_has_class(classes, "FungusBlock")
        || scan_has_class(classes, "MushroomBlock")
        || scan_has_class(classes, "VineBlock")
        || scan_has_class(classes, "CocoaBlock")
        || scan_has_class(classes, "PetalsBlock")
        || scan_has_class(classes, "AzaleaBlock")
        || name.ends_with("_sapling")
        || name.contains("sugar_cane")
        || name.contains("bamboo")
        || name.contains("cactus")
        || name.contains("kelp")
        || name.contains("seagrass")
        || name.contains("mushroom")
        || name.contains("roots")
        || name.contains("vines");
    let leaves = scan_has_class(classes, "LeavesBlock") || name.ends_with("_leaves");
    let stained_glass = name.contains("stained_glass")
        || scan_has_class(classes, "StainedGlass");
    let obsidian_roof = settings.obsidian_roof
        && y >= settings.roof_y
        && name.ends_with(":obsidian");

    (!settings.flowers && flower)
        || (!settings.show_crops && crop)
        || (!settings.plants && plant && !flower && !crop)
        || (!settings.leaves && leaves)
        || (!settings.stained_glass && stained_glass)
        || obsidian_roof
}

/// A readable map tint for stained glass, whose vanilla map colour is
/// transparent. Keep this separate from the biome tint path: glass colour is
/// fixed by its dye and must also be available in Vanilla colour mode.
fn stained_glass_rgb(name: &str) -> Option<u32> {
    const DYES: [(&str, u32); 16] = [
        ("white", 0xF0F0F0),
        ("orange", 0xF9801D),
        ("magenta", 0xC74EBD),
        ("light_blue", 0x3AB3DA),
        ("yellow", 0xFED83D),
        ("lime", 0x80C71F),
        ("pink", 0xF38BAA),
        ("gray", 0x474F52),
        ("light_gray", 0x9D9D97),
        ("cyan", 0x169C9C),
        ("purple", 0x8932B8),
        ("blue", 0x3C44AA),
        ("brown", 0x835432),
        ("green", 0x5E7C16),
        ("red", 0xB02E26),
        ("black", 0x1D1D21),
    ];
    let id = name.rsplit(':').next().unwrap_or(name);
    let dye = id
        .strip_suffix("_stained_glass")
        .or_else(|| id.strip_suffix("_stained_glass_pane"))?;
    DYES.iter()
        .find_map(|(candidate, color)| (*candidate == dye).then_some(*color))
}

/// Resolve a block's base map colour. Accurate mode applies the biome's
/// grass, foliage and water tints; Vanilla mode keeps the native map palette.
pub fn scan_block_color<C: AsRef<str>>(
    name: &str,
    classes: &[C],
    vanilla: u32,
    water: bool,
    biome_grass: u32,
    biome_foliage: u32,
    biome_water: u32,
    settings: &Settings,
) -> u32 {
    let vanilla = vanilla & 0x00FF_FFFF;
    if vanilla == 0 {
        return if settings.stained_glass {
            stained_glass_rgb(name).unwrap_or(0)
        } else {
            0
        };
    }
    if settings.color_mode != 0 {
        return vanilla;
    }
    let grass_tinted = name == "minecraft:grass_block"
        || scan_has_class(classes, "GrassBlock")
        || [
            "minecraft:short_grass",
            "minecraft:tall_grass",
            "minecraft:fern",
            "minecraft:large_fern",
        ].contains(&name);
    let foliage_tinted = scan_has_class(classes, "LeavesBlock")
        || scan_has_class(classes, "VineBlock")
        || scan_has_class(classes, "AzaleaBlock")
        || name == "minecraft:vine"
        || name.starts_with("minecraft:cave_vines");
    let color = if grass_tinted && settings.blend_grass && biome_grass != 0 {
        biome_grass
    } else if foliage_tinted && settings.blend_foliage && biome_foliage != 0 {
        biome_foliage
    } else if water && settings.blend_water && biome_water != 0 {
        biome_water
    } else {
        vanilla
    };
    color & 0x00FF_FFFF
}

/// The world's directions (x, z) that point right and down on the minimap:
/// east and south north up, else turned so that where the player looks is up.
pub fn mini_axes(rotate: bool, yaw: f32) -> ([f64; 2], [f64; 2]) {
    if !rotate {
        return ([1.0, 0.0], [0.0, 1.0]);
    }
    let (s, c) = f64::from(yaw).to_radians().sin_cos();
    // Forward is (-sin, cos); right of it, seen from above, is (-cos, -sin).
    ([-c, -s], [s, -c])
}

/// Where the minimap's texels lie: the texel grid is fixed to the world in
/// the map's turned frame, `origin` is the grid cell of texel (0, 0) and
/// `shift` how far into texel space the shown area starts, so the player
/// stays in the middle of what shows (`shift + (n - 1) / 2`). The image is
/// `n` texels square, one a screen pixel, one more than it shows so a
/// fraction of a texel can scroll into view.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MiniGrid {
    pub right: [f64; 2],
    pub down: [f64; 2],
    pub bpp: f64,
    pub origin: [i64; 2],
    pub shift: [f32; 2],
    pub n: usize,
}

/// The grid of an `n` texel image (`n` is even), `bpp` blocks a texel.
pub fn mini_grid(x: f64, z: f64, yaw: f32, rotate: bool, bpp: f32, n: usize) -> MiniGrid {
    let (right, down) = mini_axes(rotate, yaw);
    let bpp = f64::from(bpp);
    let a = (x * right[0] + z * right[1]) / bpp - 0.5;
    let b = (x * down[0] + z * down[1]) / bpp - 0.5;
    let (fa, fb) = (a.floor(), b.floor());
    let back = (n / 2) as i64 - 1;
    MiniGrid {
        right,
        down,
        bpp,
        origin: [fa as i64 - back, fb as i64 - back],
        shift: [(a - fa) as f32, (b - fb) as f32],
        n,
    }
}

impl MiniGrid {
    /// The texels that show across.
    pub fn shown(&self) -> f32 {
        self.n as f32 - 1.0
    }
    /// The block under texel `(i, j)`'s centre.
    pub fn block(&self, i: usize, j: usize) -> (i32, i32) {
        let la = (self.origin[0] + i as i64) as f64 + 0.5;
        let lb = (self.origin[1] + j as i64) as f64 + 0.5;
        let wx = (la * self.right[0] + lb * self.down[0]) * self.bpp;
        let wz = (la * self.right[1] + lb * self.down[1]) * self.bpp;
        (wx.floor() as i32, wz.floor() as i32)
    }
    /// A world offset from the player as GUI pixels from the minimap's
    /// centre, for a minimap `size` pixels wide.
    pub fn to_screen(&self, dx: f64, dz: f64, size: f32) -> [f32; 2] {
        let scale = f64::from(size / self.shown()) / self.bpp;
        [
            ((dx * self.right[0] + dz * self.right[1]) * scale) as f32,
            ((dx * self.down[0] + dz * self.down[1]) * scale) as f32,
        ]
    }
}

/// The minimap's image for `grid` into `out` (`n` x `n` RGBA), round or
/// square; `pixel` gives a block's colour, None where nothing was seen.
pub fn compose_minimap(
    grid: &MiniGrid,
    round: bool,
    undiscovered: i32,
    pixel: &mut dyn FnMut(i32, i32) -> Option<[u8; 4]>,
    out: &mut Vec<u8>,
) {
    let n = grid.n;
    out.resize(n * n * 4, 0);
    let unseen = [UNKNOWN[0], UNKNOWN[1], UNKNOWN[2], (undiscovered.clamp(0, 100) * 255 / 100) as u8];
    let half = f64::from(grid.shown()) / 2.0;
    let centre = [f64::from(grid.shift[0]) + half, f64::from(grid.shift[1]) + half];
    for j in 0..n {
        for i in 0..n {
            let o = (j * n + i) * 4;
            if round {
                let (u, v) = (i as f64 + 0.5 - centre[0], j as f64 + 0.5 - centre[1]);
                if (u * u + v * v).sqrt() > half {
                    out[o..o + 4].copy_from_slice(&[0; 4]);
                    continue;
                }
            }
            let (x, z) = grid.block(i, j);
            out[o..o + 4].copy_from_slice(&pixel(x, z).unwrap_or(unseen));
        }
    }
}

/// Whether chunk `(cx, cz)` of a world with seed `seed` is a slime chunk
/// (`WorldgenRandom.seedSlimeChunk(x, z, seed, 987234911).nextInt(10) == 0`).
pub fn is_slime_chunk(seed: i64, cx: i32, cz: i32) -> bool {
    let mixed = seed
        .wrapping_add(i64::from(cx.wrapping_mul(cx).wrapping_mul(4_987_142)))
        .wrapping_add(i64::from(cx.wrapping_mul(5_947_611)))
        .wrapping_add(i64::from(cz.wrapping_mul(cz)).wrapping_mul(4_392_871))
        .wrapping_add(i64::from(cz.wrapping_mul(389_711)))
        ^ 987_234_911;
    // java.util.Random: setSeed, then nextInt(10).
    const MUL: i64 = 0x5_DEEC_E66D;
    const MASK: i64 = (1 << 48) - 1;
    let mut state = (mixed ^ MUL) & MASK;
    let mut next31 = || {
        state = (state.wrapping_mul(MUL).wrapping_add(0xB)) & MASK;
        (state >> 17) as i32
    };
    let bound = 10;
    let mut u = next31();
    let mut r = u % bound;
    while u.wrapping_sub(r).wrapping_add(bound - 1) < 0 {
        u = next31();
        r = u % bound;
    }
    r == 0
}

/// Greens the slime chunks on a composed minimap image.
pub fn tint_slime(grid: &MiniGrid, round: bool, seed: i64, image: &mut [u8]) {
    let _ = round;
    let mut known: HashMap<(i32, i32), bool> = HashMap::new();
    let n = grid.n;
    for j in 0..n {
        for i in 0..n {
            let o = (j * n + i) * 4;
            if image.len() < o + 4 || image[o + 3] == 0 {
                continue;
            }
            let (x, z) = grid.block(i, j);
            let chunk = (x >> 4, z >> 4);
            if !*known.entry(chunk).or_insert_with(|| is_slime_chunk(seed, chunk.0, chunk.1)) {
                continue;
            }
            tint(image, o, [40, 200, 60]);
        }
    }
}

/// A portal highlight's colour: purple for a Nether portal (XaeroPlus's
/// default), teal for an End portal or gateway.
pub fn portal_rgb(kinds: u8) -> u32 {
    if kinds & NETHER_PORTAL != 0 { 0xA0_40FF } else { 0x30_E0C0 }
}

/// A new chunk red, an old one green, as XaeroPlus's.
pub fn new_chunk_rgb(mark: u8) -> u32 {
    if mark == NEW_CHUNK { 0xFF_0000 } else { 0x00_FF00 }
}

/// Tints each chunk `rgb` gives a colour on a composed minimap image.
pub fn tint_chunks(grid: &MiniGrid, image: &mut [u8], rgb: impl Fn((i32, i32)) -> Option<u32>) {
    let n = grid.n;
    for j in 0..n {
        for i in 0..n {
            let o = (j * n + i) * 4;
            if image.len() < o + 4 || image[o + 3] == 0 {
                continue;
            }
            let (x, z) = grid.block(i, j);
            if let Some(c) = rgb((x >> 4, z >> 4)) {
                tint(image, o, [(c >> 16) as u16, (c >> 8 & 255) as u16, (c & 255) as u16]);
            }
        }
    }
}

/// Tints the chunks holding portals on a composed minimap image.
pub fn tint_portals(grid: &MiniGrid, portals: &HashMap<(i32, i32), u8>, image: &mut [u8]) {
    tint_chunks(grid, image, |c| portals.get(&c).map(|k| portal_rgb(*k)));
}

/// Draws the edge of the square of chunks `radius` around chunk `centre`
/// (the server's view distance) on a composed minimap image.
pub fn tint_square(grid: &MiniGrid, centre: (i32, i32), radius: i32, image: &mut [u8]) {
    let (x0, z0) = ((centre.0 - radius) * 16, (centre.1 - radius) * 16);
    let (x1, z1) = ((centre.0 + radius + 1) * 16 - 1, (centre.1 + radius + 1) * 16 - 1);
    let w = (grid.bpp.ceil() as i32).clamp(1, 8);
    let n = grid.n;
    for j in 0..n {
        for i in 0..n {
            let o = (j * n + i) * 4;
            if image.len() < o + 4 || image[o + 3] == 0 {
                continue;
            }
            let (x, z) = grid.block(i, j);
            let inside = x >= x0 && x <= x1 && z >= z0 && z <= z1;
            let edge = x < x0 + w || x > x1 - w || z < z0 + w || z > z1 - w;
            if inside && edge {
                for k in 0..3 {
                    image[o + k] = 255;
                }
            }
        }
    }
}

/// Mixes `rgb` two fifths into texel `o` of an image.
fn tint(image: &mut [u8], o: usize, rgb: [u16; 3]) {
    for (k, c) in rgb.into_iter().enumerate() {
        image[o + k] = ((u16::from(image[o + k]) * 3 + c * 2) / 5) as u8;
    }
}

/// The same light-level rule is used by the minimap and the explored map.
#[inline]
fn light_overlay_dark(color: u32, packed_light: u8, level: i32) -> bool {
    color & KIND == LAND && color & WALL == 0 && i32::from(packed_light) < level
}

/// Average the packed light channels independently; averaging the byte as a
/// whole would let the block-light low nibble carry into the sky-light high
/// nibble and produce a false brightness value.
/// Choose a unique, evenly spaced representative chunk for a distant
/// overview sample. Half-stride rounding duplicated edge samples whenever
/// the chunk count was not divisible by four, biasing the aggregate.
#[inline]
fn average_packed_light(sky_sum: u64, block_sum: u64, count: u32) -> u8 {
    let count = u64::from(count.max(1));
    let sky = ((sky_sum + count / 2) / count).min(15) as u8;
    let block = ((block_sum + count / 2) / count).min(15) as u8;
    (sky << 4) | block
}

/// Draws the chunk borders on a composed minimap image, `width` texels wide
/// in colour `GRID_RGB[color]`.
pub fn tint_grid(grid: &MiniGrid, color: usize, width: i32, image: &mut [u8]) {
    let rgb = GRID_RGB[color.min(GRID_RGB.len() - 1)];
    let blocks = ((f64::from(width) * grid.bpp).ceil() as i32).clamp(1, 8);
    let n = grid.n;
    for j in 0..n {
        for i in 0..n {
            let o = (j * n + i) * 4;
            if image.len() < o + 4 || image[o + 3] == 0 {
                continue;
            }
            let (x, z) = grid.block(i, j);
            if (x & 15) < blocks || (z & 15) < blocks {
                tint(image, o, rgb);
            }
        }
    }
}

/// What the minimap's image was composed for, to skip composing it again.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MiniKey {
    /// Of another dimension's maps.
    pub other: bool,
    /// Visibility and opacity affect the uploaded native HUD texture.
    pub minimap: bool,
    pub opacity: i32,
    pub origin: [i64; 2],
    pub yaw_bits: u32,
    pub bpp_bits: u32,
    pub round: bool,
    pub rotate: bool,
    /// Independent Water Layer visibility, part of the minimap image cache key.
    pub show_water: bool,
    pub cut: Cut,
    /// The store's stamp over what the image shows.
    pub stamp: u64,
    /// Biome data revision, only when biome colours are displayed.
    pub biome_revision: Option<u64>,
    /// The seed slime chunks were shown for.
    pub slime: Option<i64>,
    pub undiscovered: i32,
    pub n: usize,
    pub grid: (usize, i32),
    pub light: Option<i32>,
    /// The portals' revision, when they show.
    pub portals: Option<u64>,
    /// The new chunks' revision and which show (new, old).
    pub new_chunks: Option<(u64, bool, bool)>,
    /// The view distance square: the player's chunk and the radius.
    pub square: Option<(i32, i32, i32)>,
}

// ---- The world map -----------------------------------------------------------------

/// A world map image: 128 x 128 texels of `1 << level` blocks each, the
/// `x`-th and `z`-th of its level.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct TileKey {
    pub cut: Cut,
    pub level: u8,
    pub x: i32,
    pub z: i32,
}

pub const MAP_TEXELS: i32 = 128;
/// The deepest level: 128 blocks a texel.
pub const MAX_LEVEL: u8 = 7;
/// Blocks per GUI pixel, zoomed in and out the most.
pub const MIN_BPP: f64 = 1.0 / 8.0;
pub const MAX_BPP: f64 = 64.0;
/// The most images the world map shows at once (of the game's 256 map
/// texture slots): past it, the next level's fewer, coarser ones.
pub const MAX_TILES: usize = 180;

impl TileKey {
    /// The blocks `[x0, z0, x1, z1]` (inclusive) the image covers.
    pub fn blocks(self) -> [i32; 4] {
        let span = MAP_TEXELS << self.level;
        let (x0, z0) = (self.x * span, self.z * span);
        [x0, z0, x0 + span - 1, z0 + span - 1]
    }
}

/// The level whose texels show at a pixel or more at `bpp` blocks a
/// pixel (a screen pixel: blocks a GUI pixel over the GUI scale).
pub fn map_level(bpp: f64) -> u8 {
    if bpp <= 1.0 {
        return 0;
    }
    (bpp.log2().ceil() as u8).min(MAX_LEVEL)
}

/// The world map image `key` from `store` into `out` (RGBA, transparent where
/// nothing was seen). Each texel shows the block at its centre.
pub fn compose_map_tile(store: &mut Store, key: TileKey, how: Shading, out: &mut Vec<u8>) {
    compose_map_tile_with_kinds(store, key, how, out, None);
}

/// Also returns each texel's terrain kind for selecting biome tint.
fn compose_map_tile_with_kinds(
    store: &mut Store,
    key: TileKey,
    how: Shading,
    out: &mut Vec<u8>,
    mut kinds: Option<&mut Vec<u8>>,
) {
    let n = 1i32 << key.level;
    let [x0, z0, ..] = key.blocks();
    out.clear();
    out.resize((MAP_TEXELS * MAP_TEXELS * 4) as usize, 0);
    if let Some(kinds) = kinds.as_deref_mut() {
        kinds.clear();
        kinds.resize((MAP_TEXELS * MAP_TEXELS) as usize, 0);
    }
    let far = key.level >= OVERVIEW_LEVEL;
    let mut column = |x: i32, z: i32| {
        if far {
            store.overview_area_column(x, z, n)
        } else {
            store.view_column(x, z)
        }
    };
    for j in 0..MAP_TEXELS {
        for i in 0..MAP_TEXELS {
            let (x, z) = (x0 + i * n + n / 2, z0 + j * n + n / 2);
            if let Some(rgba) = shaded(&mut column, x, z, n, how) {
                let pixel = (j * MAP_TEXELS + i) as usize;
                let o = pixel * 4;
                out[o..o + 4].copy_from_slice(&rgba);
                if let Some(kinds) = kinds.as_deref_mut() {
                    kinds[pixel] = column(x, z).map_or(0, |c| ((c.0 & KIND) >> 24) as u8);
                }
            }
        }
    }
}

/// Where the world map looks: the block at the screen's centre and the
/// blocks per GUI pixel. It follows the player until dragged.
#[derive(Clone, Debug, PartialEq)]
pub struct MapView {
    pub centre: [f64; 2],
    pub bpp: f64,
    pub follow: bool,
    /// A left drag in progress, and whether it moved (so a click on a
    /// waypoint isn't a drag).
    pub dragging: bool,
    pub dragged: f32,
}

impl Default for MapView {
    fn default() -> Self {
        Self {
            centre: [0.0, 0.0],
            bpp: 1.0,
            follow: true,
            dragging: false,
            dragged: 0.0,
        }
    }
}

impl MapView {
    /// The block under GUI pixel `at` of a `size` screen.
    pub fn world(&self, at: [f32; 2], size: [f32; 2]) -> [f64; 2] {
        [
            self.centre[0] + f64::from(at[0] - size[0] / 2.0) * self.bpp,
            self.centre[1] + f64::from(at[1] - size[1] / 2.0) * self.bpp,
        ]
    }
    /// The GUI pixel of world point `(x, z)`.
    pub fn screen(&self, x: f64, z: f64, size: [f32; 2]) -> [f32; 2] {
        [
            size[0] / 2.0 + ((x - self.centre[0]) / self.bpp) as f32,
            size[1] / 2.0 + ((z - self.centre[1]) / self.bpp) as f32,
        ]
    }
    /// Zooms by `steps` wheel notches (up zooms in), keeping the block under
    /// `at` where it is.
    pub fn zoom(&mut self, steps: f64, at: [f32; 2], size: [f32; 2]) {
        let before = self.world(at, size);
        // Powers of two: every block a whole number of screen pixels.
        let notch = if steps > 0.0 { 0.5 } else { 2.0 };
        self.bpp = (self.bpp * notch).clamp(MIN_BPP, MAX_BPP);
        let after = self.world(at, size);
        self.centre[0] += before[0] - after[0];
        self.centre[1] += before[1] - after[1];
    }
    pub fn pan(&mut self, delta: [f32; 2]) {
        self.centre[0] -= f64::from(delta[0]) * self.bpp;
        self.centre[1] -= f64::from(delta[1]) * self.bpp;
        self.follow = false;
    }
    /// The images a `size` screen at GUI `scale` shows, with where each
    /// goes: a texel a screen pixel, or coarser past `MAX_TILES` images.
    pub fn tiles(&self, size: [f32; 2], cut: Cut, scale: f32) -> Vec<(TileKey, [f32; 4])> {
        let [x0, z0] = self.world([0.0, 0.0], size);
        let [x1, z1] = self.world(size, size);
        let count = |level: u8| {
            let span = f64::from(MAP_TEXELS << level);
            let n = |a: f64, b: f64| ((b / span).floor() - (a / span).floor() + 1.0).max(1.0);
            (n(x0, x1) * n(z0, z1)) as usize
        };
        let mut level = map_level(self.bpp / f64::from(scale.max(1.0)));
        while level < MAX_LEVEL && count(level) > MAX_TILES {
            level += 1;
        }
        let span = f64::from(MAP_TEXELS << level);
        let mut out = Vec::new();
        for tz in (z0 / span).floor() as i32..=(z1 / span).floor() as i32 {
            for tx in (x0 / span).floor() as i32..=(x1 / span).floor() as i32 {
                let key = TileKey { cut, level, x: tx, z: tz };
                // Edges rounded the same way for both neighbours: no seams.
                let a = self.screen(f64::from(tx) * span, f64::from(tz) * span, size).map(f32::round);
                let b = self
                    .screen(f64::from(tx + 1) * span, f64::from(tz + 1) * span, size)
                    .map(f32::round);
                out.push((key, [a[0], a[1], b[0] - a[0], b[1] - a[1]]));
            }
        }
        out
    }
}

/// The world map's images in the game's map texture slots: which slot key
/// each was given (negative, so they never meet a real map's id), what of
/// the store it showed, and the slot it is in once uploaded.
#[derive(Debug, Default)]
pub struct MapImages {
    ids: HashMap<TileKey, i32>,
    next: i32,
    pub stamps: HashMap<TileKey, u64>,
    pub slots: HashMap<TileKey, usize>,
}

/// The mob face sheet's slot key: far below the world map's.
pub const FACES_SLOT_KEY: i32 = i32::MIN + 8;

impl MapImages {
    pub fn clear(&mut self) {
        let next = self.next;
        *self = MapImages {
            next,
            ..MapImages::default()
        };
    }
    /// The map slot key image `key` uses.
    pub fn id(&mut self, key: TileKey) -> i32 {
        if let Some(&id) = self.ids.get(&key) {
            return id;
        }
        self.next = self.next.checked_sub(1).filter(|n| *n > i32::MIN + 1024).unwrap_or(-1);
        let id = self.next;
        // A key whose id was handed out again loses it.
        self.forget_id(id);
        self.ids.insert(key, id);
        id
    }
    /// The image with slot key `id` lost its slot (another image took it).
    pub fn forget_id(&mut self, id: i32) {
        let gone: Vec<TileKey> = self.ids.iter().filter(|(_, v)| **v == id).map(|(k, _)| *k).collect();
        for k in gone {
            self.ids.remove(&k);
            self.stamps.remove(&k);
            self.slots.remove(&k);
        }
    }
}

/// Kinds of portal a chunk holds (`Maps::portals`), a bit each.
pub const NETHER_PORTAL: u8 = 1;
pub const END_PORTAL: u8 = 2;
pub const END_GATEWAY: u8 = 4;

/// A chunk's mark in `Maps::new_chunks`: generated when it came (its
/// palettes as the generator left them), or loaded from the server's saves.
pub const NEW_CHUNK: u8 = 1;
pub const OLD_CHUNK: u8 = 2;

/// Whether a section's block palette is as the generator left it, never
/// saved by the server (XaeroPlus's PaletteNewChunks, MIT, rfresh2; the idea
/// from etianl's Trouser-Streak). A server saving a chunk rebuilds each
/// palette from the blocks present, in the order they are met; a new chunk
/// is sent before it is saved. So a small (linear, up to 4 bits) palette
/// out of that order, or a larger (hash map) one with entries no block
/// uses, was never saved. `bits`, `palette` and `words` are as sent.
pub fn fresh_palette(bits: u8, palette: &[u32], words: &[u64]) -> bool {
    if bits == 0 || palette.len() < 2 || bits > 8 {
        return false;
    }
    let per = 64 / usize::from(bits);
    let mask = (1u64 << bits) - 1;
    let index = |i: usize| words.get(i / per).map_or(0, |w| (w >> ((i % per) * usize::from(bits)) & mask) as usize);
    let mut seen = vec![false; palette.len()];
    if bits <= 4 {
        // Linear: entries first met in palette order, else fresh.
        let mut next = 0;
        for i in 0..4096 {
            let v = index(i);
            if v >= seen.len() || seen[v] {
                continue;
            }
            if v != next {
                return true;
            }
            seen[v] = true;
            next += 1;
            if next == seen.len() {
                return false;
            }
        }
        return false;
    }
    // Hash map: an entry nothing uses.
    let mut used = 0;
    for i in 0..4096 {
        let v = index(i);
        if v < seen.len() && !seen[v] {
            seen[v] = true;
            used += 1;
            if used == seen.len() {
                return false;
            }
        }
    }
    true
}

/// Whether a chunk was new when it came, from its sections' block palettes
/// as sent (`bits`, palette, words): three fresh sections at least, as
/// XaeroPlus counts (a server may tick a chunk before sending it, which
/// can leave one section looking fresh).
pub fn is_new_chunk<'a>(sections: impl IntoIterator<Item = (u8, &'a [u32], &'a [u64])>) -> bool {
    sections
        .into_iter()
        .filter(|(bits, palette, words)| fresh_palette(*bits, palette, words))
        .nth(2)
        .is_some()
}

/// Marks on chunks, a byte each: the portals seen in them (kinds of
/// portal), or whether they were new when they came. Kept per dimension in
/// its map folder, as XaeroPlus's highlights are.
#[derive(Debug, Default)]
pub struct ChunkMarks {
    pub chunks: HashMap<(i32, i32), u8>,
    /// Changes when a chunk is added or dropped.
    pub revision: u64,
    dirty: bool,
}

const PORTALS_FILE: &str = "portals.txt";
const NEW_CHUNKS_FILE: &str = "newchunks.txt";

impl ChunkMarks {
    /// `cx cz kinds` a line.
    pub fn decode(text: &str) -> Self {
        let chunks = text
            .lines()
            .filter_map(|l| {
                let mut f = l.split_whitespace().map(str::parse::<i32>);
                let (cx, cz, k) = (f.next()?.ok()?, f.next()?.ok()?, f.next()?.ok()?);
                let k = u8::try_from(k).ok().filter(|k| *k != 0)?;
                Some(((cx, cz), k))
            })
            .collect();
        ChunkMarks { chunks, ..ChunkMarks::default() }
    }

    pub fn encode(&self) -> String {
        let mut rows: Vec<_> = self.chunks.iter().collect();
        rows.sort();
        rows.iter().map(|((x, z), k)| format!("{x} {z} {k}\n")).collect()
    }

    /// Writes them to `file` in `dir` when they changed: false when that
    /// failed (they stay changed, to be tried again).
    fn save(&mut self, dir: &std::path::Path, file: &str) -> bool {
        if !self.dirty {
            return true;
        }
        let tmp = dir.join(format!("{file}.tmp"));
        let done = std::fs::create_dir_all(dir)
            .and_then(|()| std::fs::write(&tmp, self.encode()))
            .and_then(|()| std::fs::rename(&tmp, dir.join(file)));
        if done.is_err() {
            let _ = std::fs::remove_file(&tmp);
            return false;
        }
        self.dirty = false;
        true
    }

    /// Chunk `chunk` was scanned and holds `kinds` (0: none): true when that
    /// changed what is known.
    pub fn put(&mut self, chunk: (i32, i32), kinds: u8) -> bool {
        let before = self.chunks.get(&chunk).copied().unwrap_or(0);
        if before == kinds {
            return false;
        }
        if kinds == 0 {
            self.chunks.remove(&chunk);
        } else {
            self.chunks.insert(chunk, kinds);
        }
        self.revision += 1;
        self.dirty = true;
        true
    }
}

/// The map columns of every cut of one world's dimension, each cut in its
/// own folder under `dir`, and the portals seen there.
#[derive(Debug, Default)]
pub struct Maps {
    pub dir: Option<PathBuf>,
    stores: HashMap<Cut, Store>,
    next_revision: u64,
    pub portals: ChunkMarks,
    /// New (`NEW_CHUNK`) and old (`OLD_CHUNK`) chunks.
    pub new_chunks: ChunkMarks,
    /// Folders switched away from while some of their changes couldn't be
    /// written: saved again with the rest until they are, or taken back.
    left: Vec<Left>,
    /// Biome IDs and resolved colours, independently persisted for each map cut.
    pub biomes: HashMap<Cut, BiomeStore>,
    /// What the server shares of this map.
    pub shared: ShareClient,
    shared_saved: u64,
    cut_used: HashMap<Cut, u64>,
    cut_clock: u64,
    biome_used: HashMap<Cut, u64>,
    biome_clock: u64,
}

/// What `Maps` held of a folder it left before all of it was written.
#[derive(Debug)]
struct Left {
    dir: PathBuf,
    stores: HashMap<Cut, Store>,
    biomes: HashMap<Cut, BiomeStore>,
    cut_used: HashMap<Cut, u64>,
    cut_clock: u64,
    biome_used: HashMap<Cut, u64>,
    biome_clock: u64,
    portals: ChunkMarks,
    new_chunks: ChunkMarks,
}

impl Left {
    /// Writes what is still changed: true when all of it was.
    fn save(&mut self) -> bool {
        let mut all = true;
        for st in self.stores.values_mut() {
            all &= st.save();
        }
        for biome in self.biomes.values_mut() { all &= biome.save(); }
        for (marks, file) in [(&mut self.portals, PORTALS_FILE), (&mut self.new_chunks, NEW_CHUNKS_FILE)] {
            all &= marks.save(&self.dir, file);
        }
        all
    }
}

/// Normal resident-cut target. Unsaved cuts may exceed it if every write fails.
const MAX_CUTS: usize = 4;

impl Maps {
    /// Switches to `dir` (None: nothing is kept), writing what changed first.
    pub fn open(&mut self, dir: Option<PathBuf>) {
        if self.dir == dir {
            return;
        }
        let saved = self.save();
        let stores = std::mem::take(&mut self.stores);
        let biomes = std::mem::take(&mut self.biomes);
        for st in stores.values() {
            self.next_revision = self.next_revision.max(st.next_revision);
        }
        let (portals_revision, new_chunks_revision) = (self.portals.revision, self.new_chunks.revision);
        if !saved && let Some(old) = self.dir.take() {
            // Kept, not dropped: the next saves try again once the storage is back.
            self.left.push(Left {
                dir: old,
                stores,
                biomes,
                cut_used: std::mem::take(&mut self.cut_used),
                cut_clock: std::mem::replace(&mut self.cut_clock, 0),
                biome_used: std::mem::take(&mut self.biome_used),
                biome_clock: std::mem::replace(&mut self.biome_clock, 0),
                portals: std::mem::take(&mut self.portals),
                new_chunks: std::mem::take(&mut self.new_chunks),
            });
        }
        if let Some(d) = &dir
            && let Some(i) = self.left.iter().position(|l| &l.dir == d)
        {
            // Back to a folder whose newest changes never reached the disk: carry on from them.
            let l = self.left.swap_remove(i);
            self.stores = l.stores;
            self.biomes = l.biomes;
            self.cut_used = l.cut_used;
            self.cut_clock = l.cut_clock;
            self.biome_used = l.biome_used;
            self.biome_clock = l.biome_clock;
            for st in self.stores.values_mut() {
                st.next_revision = st.next_revision.max(self.next_revision);
            }
            self.portals = l.portals;
            self.portals.revision = self.portals.revision.max(portals_revision) + 1;
            self.new_chunks = l.new_chunks;
            self.new_chunks.revision = self.new_chunks.revision.max(new_chunks_revision) + 1;
            self.shared.open(Some(d));
            self.shared_saved = self.shared.since;
            self.dir = dir;
            return;
        }
        self.biomes = HashMap::from([(Cut::Surface, BiomeStore {
            // Preserve the original surface biome directory for existing maps.
            dir: dir.as_ref().map(|d| d.join("biomes")),
            ..BiomeStore::default()
        })]);
        self.cut_used.clear();
        self.cut_clock = 0;
        self.biome_used.clear();
        self.biome_clock = 1;
        self.biome_used.insert(Cut::Surface, self.biome_clock);
        let read = |file: &str, revision: u64| {
            let mut marks = dir
                .as_ref()
                .and_then(|d| std::fs::read_to_string(d.join(file)).ok())
                .map(|t| ChunkMarks::decode(&t))
                .unwrap_or_default();
            // Never the same revision as before: what is drawn follows.
            marks.revision = revision + 1;
            marks
        };
        self.portals = read(PORTALS_FILE, portals_revision);
        self.new_chunks = read(NEW_CHUNKS_FILE, new_chunks_revision);
        self.shared.open(dir.as_deref());
        self.shared_saved = self.shared.since;
        self.dir = dir;
    }

    /// The cut folder of this dimension holding the most map, else the
    /// surface: what a map of a dimension the player isn't in shows.
    pub fn fullest_cut(&self) -> Cut {
        let Some(dir) = &self.dir else {
            return Cut::Surface;
        };
        let Ok(entries) = std::fs::read_dir(dir) else {
            return Cut::Surface;
        };
        entries
            .flatten()
            .filter_map(|e| {
                let name = e.file_name().to_string_lossy().into_owned();
                let cut = if name == "surface" {
                    Cut::Surface
                } else {
                    Cut::Below(name.strip_prefix("below")?.parse().ok()?)
                };
                let size: u64 = std::fs::read_dir(e.path()).ok()?.flatten().filter_map(|f| f.metadata().ok()).map(|m| m.len()).sum();
                Some((size, cut))
            })
            .max_by_key(|(size, cut)| (*size, *cut == Cut::Surface))
            .map_or(Cut::Surface, |(_, cut)| cut)
    }
    /// The store of `cut`, opened the first time.
    pub fn store(&mut self, cut: Cut) -> &mut Store {
        if !self.stores.contains_key(&cut) {
            if self.stores.len() >= MAX_CUTS {
                // Evict the least recently used cleanly saved cut. Failed
                // writes remain resident: preserving explored terrain wins
                // over enforcing a hard memory cap during storage failure.
                let mut candidates: Vec<_> = self.stores.keys()
                    .copied()
                    .filter(|candidate| *candidate != cut)
                    .collect();
                candidates.sort_by_key(|candidate| self.cut_used.get(candidate).copied().unwrap_or(0));
                for other in candidates {
                    if self.stores.get_mut(&other).is_some_and(Store::save) {
                        if let Some(st) = self.stores.remove(&other) {
                            self.cut_used.remove(&other);
                            self.next_revision = self.next_revision.max(st.next_revision);
                        }
                        break;
                    }
                }
            }
            let mut st = Store {
                next_revision: self.next_revision,
                ..Store::default()
            };
            st.dir = self.dir.as_ref().map(|d| d.join(cut.folder()));
            self.stores.insert(cut, st);
        }
        self.cut_clock = self.cut_clock.wrapping_add(1);
        self.cut_used.insert(cut, self.cut_clock);
        let st = self.stores.get_mut(&cut).expect("just inserted");
        // Revisions keep growing across cuts, so a stamp never repeats.
        self.next_revision = self.next_revision.max(st.next_revision);
        st
    }
    /// Store biome data in the same vertical cut as the terrain it colours.
    pub fn can_put_biome(&mut self, cut: Cut, chunk: (i32, i32)) -> bool {
        self.biome_store(cut).can_put(chunk)
    }

    pub fn put_biome(&mut self, cut: Cut, chunk: (i32, i32), tile: BiomeTile) -> bool {
        self.biome_store(cut).put(chunk, tile)
    }

    /// Lazily open a biome store. Surface retains the legacy `biomes/` path;
    /// cave slices live beside their terrain in `belowY/biomes/`.
    fn biome_store(&mut self, cut: Cut) -> &mut BiomeStore {
        if !self.biomes.contains_key(&cut) {
            if self.biomes.len() >= MAX_CUTS {
                // Evict the least recently used biome cut. If persistence
                // fails, keep its dirty data resident rather than lose it.
                let mut candidates: Vec<_> = self.biomes.keys()
                    .copied()
                    .filter(|candidate| *candidate != cut)
                    .collect();
                candidates.sort_by_key(|candidate| self.biome_used.get(candidate).copied().unwrap_or(0));
                for other in candidates {
                    if self.biomes.get_mut(&other).is_some_and(BiomeStore::save) {
                        self.biomes.remove(&other);
                        self.biome_used.remove(&other);
                        break;
                    }
                }
            }
            let dir = self.dir.as_ref().map(|d| d.join(cut.folder()).join("biomes"));
            self.biomes.insert(cut, BiomeStore { dir, ..BiomeStore::default() });
        }
        self.biome_clock = self.biome_clock.wrapping_add(1);
        self.biome_used.insert(cut, self.biome_clock);
        self.biomes.get_mut(&cut).expect("biome store was just inserted")
    }

    pub fn biome_revision(&self, cut: Cut) -> u64 {
        self.biomes.get(&cut).map_or(0, |store| store.revision)
    }

    pub fn biome_colour_at(&mut self, cut: Cut, x: i32, z: i32, kind: u8) -> Option<u32> {
        self.biome_store(cut).colour_at(x, z, kind)
    }

    /// Loads an explored biome tile independently from the terrain store.
    pub fn biome_tile(&mut self, cut: Cut, chunk: (i32, i32)) -> Option<BiomeTile> {
        self.biome_store(cut).get(chunk)
    }

    /// Height represented by this map column; biome tint must come from that
    /// exact floor/surface rather than always sampling the world's surface.
    pub fn biome_sample_y(&mut self, cut: Cut, x: i32, z: i32) -> Option<i32> {
        self.store(cut).column(x, z).map(|c| i32::from(c.1))
    }

    /// Heights for all 256 columns, fetched under one state lock per chunk.
    pub fn biome_sample_heights(&mut self, cut: Cut, chunk: (i32, i32)) -> Option<[i32; 256]> {
        let store = self.store(cut);
        let mut heights = [0; 256];
        for z in 0..16 {
            for x in 0..16 {
                let column = store.column(chunk.0 * 16 + x, chunk.1 * 16 + z)?;
                heights[(z * 16 + x) as usize] = i32::from(column.1);
            }
        }
        Some(heights)
    }

    /// Writes what changed of every cut, and the portals: true when all of
    /// it was.
    pub fn save(&mut self) -> bool {
        let mut all = true;
        for st in self.stores.values_mut() {
            all &= st.save();
        }
        for biome in self.biomes.values_mut() { all &= biome.save(); }
        if let Some(dir) = &self.dir {
            for (marks, file) in [(&mut self.portals, PORTALS_FILE), (&mut self.new_chunks, NEW_CHUNKS_FILE)] {
                all &= marks.save(dir, file);
            }
            // Only once the map it covers is written.
            if all && self.shared.since != self.shared_saved {
                if self.shared.save(dir) {
                    self.shared_saved = self.shared.since;
                } else {
                    all = false;
                }
            }
        }
        self.left.retain_mut(|l| !l.save());
        all
    }
}

// ---- Drawings ---------------------------------------------------------------------

/// The pens of the world map's drawing tool (as XaeroPlus's), ARGB.
pub const DRAW_COLORS: [(u32, &str); 8] = [
    (0xFFF2F5F8, "White"),
    (0xFFE53935, "Red"),
    (0xFFFDD835, "Yellow"),
    (0xFF43A047, "Green"),
    (0xFF00ACC1, "Cyan"),
    (0xFF1E88E5, "Blue"),
    (0xFF8E24AA, "Purple"),
    (0xFF263238, "Dark"),
];
/// Beside a dimension's map.
pub const DRAWINGS_FILE: &str = "drawings.txt";
/// A line's points, and a dimension's lines, at most: what one drag or a
/// file can hold stays small to keep and to draw.
const STROKE_POINTS: usize = 4096;
const STROKES_MAX: usize = 2000;
/// How far apart (GUI pixels) a line's points are taken, how thick it
/// draws, and how near the eraser takes a line.
const POINT_STEP: f32 = 2.0;
const LINE_WIDTH: f32 = 2.0;
const ERASE_REACH: f32 = 5.0;

/// A line drawn on the world map, its points the blocks it went through.
#[derive(Clone, Debug, PartialEq)]
pub struct Stroke {
    pub color: u32,
    pub points: Vec<[i32; 2]>,
}

/// A dimension's lines as text: a line each, its colour then its points.
pub fn encode_drawings(strokes: &[Stroke]) -> String {
    let mut out = String::new();
    for s in strokes {
        out += &format!("{:08x}", s.color);
        for [x, z] in &s.points {
            out += &format!(" {x},{z}");
        }
        out.push('\n');
    }
    out
}

/// [`encode_drawings`]'s lines back, those it can read, as many as are kept.
pub fn decode_drawings(text: &str) -> Vec<Stroke> {
    text.lines()
        .filter_map(|line| {
            let mut words = line.split_whitespace();
            let color = u32::from_str_radix(words.next()?, 16).ok()?;
            let points: Vec<[i32; 2]> = words
                .take(STROKE_POINTS)
                .filter_map(|w| {
                    let (x, z) = w.split_once(',')?;
                    Some([x.parse().ok()?, z.parse().ok()?])
                })
                .collect();
            (!points.is_empty()).then_some(Stroke { color, points })
        })
        .take(STROKES_MAX)
        .collect()
}

/// GUI distance from `p` to the segment `a`-`b`.
fn segment_distance(p: [f32; 2], a: [f32; 2], b: [f32; 2]) -> f32 {
    let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
    let len = dx * dx + dy * dy;
    let t = if len > 0.0 { (((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len).clamp(0.0, 1.0) } else { 0.0 };
    let (cx, cy) = (a[0] + t * dx - p[0], a[1] + t * dy - p[1]);
    (cx * cx + cy * cy).sqrt()
}

/// The drawing tool: on or off, its pen, the line being drawn, and each
/// dimension's lines by their map folder (read once, written on a change).
#[derive(Debug, Default)]
pub struct Drawing {
    pub on: bool,
    pub color: usize,
    pub stroke: Option<Stroke>,
    pub erasing: bool,
    pub sheets: HashMap<PathBuf, Vec<Stroke>>,
}

// ---- State -----------------------------------------------------------------------

/// Everything the mod keeps, on the window's thread.
#[derive(Debug)]
pub struct State {
    /// The world or server the waypoints and maps belong to, and the folder
    /// the waypoints are kept in.
    pub world: Option<String>,
    pub dir: Option<PathBuf>,
    pub waypoints: Vec<Waypoint>,
    /// The world's seed, as the player typed it (`/atlas seed`), for slime
    /// chunks: a server never sends it.
    pub seed: Option<i64>,
    pub mode: Mode,
    pub filter: Filter,
    pub scroll: usize,
    /// The waypoint picked in the list, whose buttons show below it.
    pub selected: Option<usize>,
    /// The row whose Delete was clicked once and asks to be clicked again.
    pub confirm_delete: Option<usize>,
    /// The character of the key that opened the screen, which arrives right
    /// after the screen opened and must not be typed into it.
    pub skip_char: Option<char>,
    pub close_requested: bool,
    pub pause_menu_requested: bool,
    pub list_back_to: Back,
    pub settings_back_to: Back,
    /// Options > Mods > JourneyMap and `/atlas`, read once.
    pub settings: Option<Settings>,
    /// Changed on the mod's own screen, not written yet.
    pub settings_changed: bool,
    /// The slider being dragged: its option and rectangle.
    pub slider: Option<(usize, [f32; 4])>,
    /// Whether the player may teleport (an operator), as the game last said.
    pub can_teleport: bool,
    /// A teleport asked for: the dimension and block, sent by the next frame.
    pub teleport: Option<(String, [i32; 3])>,
    /// A chat line asked for (Share), sent by the next frame.
    pub say: Option<String>,
    /// The set shown and new waypoints go in.
    pub set: String,
    /// The list's filter text, and whether typing goes there.
    pub list_filter: String,
    pub filter_focus: bool,
    pub confirm_clear: bool,
    /// The player was dead last frame.
    pub was_dead: bool,
    /// Map columns of every cut seen, kept on disk.
    pub maps: Maps,
    /// When each loaded chunk was last scanned for a cut, and the world's
    /// revision then.
    pub scans: HashMap<(Cut, (i32, i32)), (u64, Instant)>,
    /// Portal discovery is independent of terrain cuts and also remembers
    /// chunks with no portal, so enabling the overlay does not rescan them
    /// every frame. The revision refreshes marks after block changes.
    pub portal_scans: HashMap<(i32, i32), (u64, Instant)>,
    /// Partial terrain tiles are private until all 256 columns are scanned.
    scan_progress: HashMap<(Cut, (i32, i32)), (u64, usize, Tile)>,
    /// Biome scans are tracked independently of terrain cuts.
    pub biome_scans: HashMap<(Cut, (i32, i32)), (u64, Instant)>,
    /// Partial biome scans survive frame budgets; only complete tiles are published.
    biome_progress: HashMap<(Cut, (i32, i32)), (u64, usize, BiomeTile)>,
    /// The dimension the maps and the scans are of.
    pub map_dimension: Option<String>,
    /// Whether the server shares its map.
    pub share_link: ShareLink,
    /// Whether to download this server's map when it offers it: asked on
    /// the world map, kept per server; None until answered.
    pub share_answer: Option<bool>,
    /// Not now: asked again on the next connection.
    pub share_later: bool,
    /// The chat was told of the offer.
    pub share_told: bool,
    /// A line for this player's own chat (never sent), once.
    pub tell: Option<String>,
    /// What both maps show now.
    pub cut: Cut,
    /// A change of cut waiting for the toggle timer.
    pub pending_cut: Option<(Cut, Instant)>,
    pub mini_key: Option<MiniKey>,
    pub mini_grid: Option<MiniGrid>,
    pub mini_image: Vec<u8>,
    /// The image's side in texels: the minimap's in screen pixels, plus one.
    pub mini_n: usize,
    /// Screen pixels a GUI pixel.
    pub gui_scale: f32,
    /// The image has been uploaded.
    pub mini_ready: bool,
    pub mini_uploaded: Option<Instant>,
    /// When the minimap's image was last composed (the FPS limiter).
    pub mini_composed: Option<Instant>,
    /// Shaded chunks of `shade_cut`, for composing the image every frame.
    pub shade_cache: HashMap<(i32, i32), Rc<ShadedChunk>>,
    /// With whether it is of the other dimension's maps.
    pub shade_cut: Option<(Cut, bool)>,
    /// The sky's light the maps are shaded for (`sky_light`).
    pub sky: f32,
    /// The enlarge key is held, or toggled on.
    pub enlarged: bool,
    /// The player list key is held: icons show.
    pub tab_held: bool,
    /// Where each mob's face is in the face sheet, and its texture slot.
    pub faces: HashMap<String, [f32; 4]>,
    pub face_slot: Option<usize>,
    pub map: MapView,
    pub images: MapImages,
    /// The size the mod's screen was last drawn at, and the pointer then.
    pub screen_size: [f32; 2],
    pub mouse: [f32; 2],
    /// Mouse buttons whose press Atlas cancelled on its modal screen.
    pub pointer_buttons: std::collections::HashSet<i32>,
    pub last_save: Option<Instant>,
    /// The camera this frame is drawn from: position, yaw, pitch.
    pub frame_camera: Option<([f64; 3], f32, f32)>,
    /// The dimension the world map shows when it isn't the player's, its
    /// maps (only read), and the cut shown of them.
    pub map_shown: Option<String>,
    pub other_maps: Maps,
    pub other_cut: Cut,
    /// The server's view distance in chunks, as it last said.
    pub view_distance: Option<i32>,
    pub draw: Drawing,
}

impl Default for State {
    fn default() -> Self {
        Self {
            world: None,
            dir: None,
            waypoints: Vec::new(),
            seed: None,
            mode: Mode::Closed,
            filter: Filter::All,
            scroll: 0,
            selected: None,
            confirm_delete: None,
            skip_char: None,
            close_requested: false,
            pause_menu_requested: false,
            list_back_to: Back::Game,
            settings_back_to: Back::Game,
            settings: None,
            settings_changed: false,
            slider: None,
            can_teleport: false,
            teleport: None,
            say: None,
            set: DEFAULT_SET.to_owned(),
            list_filter: String::new(),
            filter_focus: false,
            confirm_clear: false,
            was_dead: false,
            maps: Maps::default(),
            scans: HashMap::new(),
            portal_scans: HashMap::new(),
            scan_progress: HashMap::new(),
            biome_scans: HashMap::new(),
            biome_progress: HashMap::new(),
            map_dimension: None,
            share_link: ShareLink::default(),
            share_answer: None,
            share_later: false,
            share_told: false,
            tell: None,
            cut: Cut::Surface,
            pending_cut: None,
            mini_key: None,
            mini_grid: None,
            mini_image: Vec::new(),
            mini_n: MINI,
            gui_scale: 2.0,
            mini_ready: false,
            mini_uploaded: None,
            mini_composed: None,
            shade_cache: HashMap::new(),
            shade_cut: None,
            sky: 15.0,
            enlarged: false,
            tab_held: false,
            faces: HashMap::new(),
            face_slot: None,
            map: MapView::default(),
            images: MapImages::default(),
            screen_size: [480.0, 270.0],
            mouse: [0.0; 2],
            pointer_buttons: std::collections::HashSet::new(),
            last_save: None,
            frame_camera: None,
            map_shown: None,
            other_maps: Maps::default(),
            other_cut: Cut::Surface,
            view_distance: None,
            draw: Drawing::default(),
        }
    }
}

thread_local! {
    static STATE: RefCell<State> = RefCell::new(State::default());
}

/// Runs `f` on the mod's state. Hooks call it without calling back into the
/// game inside, so it is never borrowed twice.
pub fn with<R>(f: impl FnOnce(&mut State) -> R) -> R {
    STATE.with(|s| f(&mut s.borrow_mut()))
}

/// Whether Atlas currently owns the paused screen. Horizon's Android touch
/// HUD uses this to avoid drawing or hit-testing its generic menu Back button.
pub fn screen_open() -> bool {
    with(|state| !matches!(&state.mode, Mode::Closed))
}

/// The letter a key name types (`key.keyboard.n` types `n`), if it is one.
pub fn key_char(key: &str) -> Option<char> {
    let last = key.strip_prefix("key.keyboard.")?;
    let mut chars = last.chars();
    let c = chars.next()?;
    chars.next().is_none().then_some(c)
}

// ---- Storage ---------------------------------------------------------------

fn escape(s: &str) -> String {
    s.replace('\\', "\\\\")
        .replace('\t', "\\t")
        .replace('\n', "\\n")
}

fn unescape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut chars = s.chars();
    while let Some(c) = chars.next() {
        if c != '\\' {
            out.push(c);
            continue;
        }
        match chars.next() {
            Some('t') => out.push('\t'),
            Some('n') => out.push('\n'),
            Some(other) => out.push(other),
            None => {}
        }
    }
    out
}

/// One line per waypoint: name, x, y, z, dimension, colour, hidden, set and
/// kind. Temporary waypoints aren't kept.
pub fn encode(list: &[Waypoint]) -> String {
    let mut out = String::from("# waypoints 1\n");
    for w in list.iter().filter(|w| w.kind != WpKind::Temporary) {
        out.push_str(&format!(
            "{}\t{}\t{}\t{}\t{}\t{:06X}\t{}\t{}\t{}\n",
            escape(&w.name),
            w.pos[0],
            w.pos[1],
            w.pos[2],
            w.dimension,
            w.color & 0xFF_FFFF,
            u8::from(w.hidden),
            escape(&w.set),
            if w.kind == WpKind::Death { "d" } else { "w" }
        ));
    }
    out
}

/// What `encode` wrote; broken lines are skipped.
pub fn decode(text: &str) -> Vec<Waypoint> {
    text.lines()
        .filter(|l| !l.starts_with('#') && !l.trim().is_empty())
        .filter_map(|line| {
            let f: Vec<&str> = line.split('\t').collect();
            if f.len() < 7 {
                return None;
            }
            Some(Waypoint {
                name: unescape(f[0]),
                pos: [f[1].parse().ok()?, f[2].parse().ok()?, f[3].parse().ok()?],
                dimension: f[4].to_owned(),
                color: u32::from_str_radix(f[5], 16).ok()? & 0xFF_FFFF,
                hidden: f[6].trim() == "1",
                set: f.get(7).map_or(DEFAULT_SET.to_owned(), |t| unescape(t.trim())),
                kind: if f.get(8).is_some_and(|k| k.trim() == "d") { WpKind::Death } else { WpKind::Normal },
            })
        })
        .collect()
}

/// Writes `path` whole: a new file beside it, renamed over it, so a crash
/// or a full disk half way leaves the old one as it was.
pub fn write_whole(path: &std::path::Path, bytes: &[u8]) -> std::io::Result<()> {
    let mut tmp = path.as_os_str().to_owned();
    tmp.push(".tmp");
    let tmp = PathBuf::from(tmp);
    let done = std::fs::write(&tmp, bytes).and_then(|()| std::fs::rename(&tmp, path));
    if done.is_err() {
        let _ = std::fs::remove_file(&tmp);
    }
    done
}

/// A key or id as a plain file name.
pub fn safe_name(key: &str) -> String {
    key.chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || c == '-' || c == '.' {
                c
            } else {
                '_'
            }
        })
        .collect()
}

/// The key a server's maps and waypoints are kept under: by `mode` (a
/// `SERVER_FOLDERS` choice), from the address joined and the server list's
/// (name, address) entries. A server not in the list, or listed without a
/// name, keeps its address.
pub fn server_key(mode: usize, address: &str, list: &[(String, String)]) -> String {
    let address = address.trim().to_lowercase();
    match mode {
        FOLDER_NAME => {
            let named = list
                .iter()
                .find(|(_, ip)| ip.trim().to_lowercase() == address)
                .map(|(name, _)| name.trim())
                .filter(|name| !name.is_empty());
            if let Some(name) = named {
                return format!("server-name-{name}");
            }
        }
        FOLDER_DOMAIN => return format!("server-{}", base_domain(&address)),
        _ => {}
    }
    format!("server-{address}")
}

/// An address's host cut to its last two labels (an IP address stays
/// whole), with its port unless it's the default one.
fn base_domain(address: &str) -> String {
    let (host, port) = match address.rsplit_once(':') {
        // Not an IPv6 address's colon.
        Some((h, p)) if !h.contains(':') && p.chars().all(|c| c.is_ascii_digit()) => (h, Some(p)),
        _ => (address, None),
    };
    let host = host.trim_end_matches('.');
    let base = if host.parse::<std::net::IpAddr>().is_ok() || host.trim_matches(['[', ']']).contains(':') {
        host.to_owned()
    } else {
        let labels: Vec<&str> = host.split('.').collect();
        labels[labels.len().saturating_sub(2)..].join(".")
    };
    match port {
        Some(p) if !p.is_empty() && p != "25565" => format!("{base}:{p}"),
        _ => base,
    }
}

/// The file a world's waypoints are kept in, named after its key.
pub fn world_file(key: &str) -> String {
    format!("{}.txt", safe_name(key))
}

/// The file whether to download a server's map is kept in.
pub fn download_file(key: &str) -> String {
    format!("{}.download", safe_name(key))
}

/// The file a world's seed is kept in.
pub fn seed_file(key: &str) -> String {
    format!("{}.seed", safe_name(key))
}

/// A seed as the create-world screen reads it: a number, else the text's
/// `String.hashCode()`.
pub fn parse_seed(text: &str) -> Option<i64> {
    let t = text.trim();
    if t.is_empty() {
        return None;
    }
    if let Ok(n) = t.parse::<i64>() {
        return Some(n);
    }
    let hash = t.encode_utf16().fold(0i32, |h, c| h.wrapping_mul(31).wrapping_add(i32::from(c)));
    Some(i64::from(hash))
}

/// The folder a world's map of `dimension` is kept in, under the mod's.
pub fn map_dir(data: &std::path::Path, key: &str, dimension: &str) -> PathBuf {
    data.join("maps").join(safe_name(key)).join(safe_name(dimension))
}

// ---- Words -----------------------------------------------------------------

pub fn dimension_label(id: &str) -> String {
    match id {
        OVERWORLD => "Overworld".into(),
        NETHER => "Nether".into(),
        END => "The End".into(),
        other => other.rsplit(':').next().unwrap_or(other).replace('_', " "),
    }
}

pub fn dimension_color(id: &str) -> u32 {
    match id {
        OVERWORLD => 0x55FF55,
        NETHER => 0xFF5555,
        END => 0xD27BFF,
        _ => MUTED,
    }
}

fn next_dimension(id: &str) -> &'static str {
    match id {
        OVERWORLD => NETHER,
        NETHER => END,
        _ => OVERWORLD,
    }
}

/// Where yaw `yaw` looks: `South`, `North West`.
pub fn facing_text(yaw: f32) -> String {
    let names = ["South", "South West", "West", "North West", "North", "North East", "East", "South East"];
    let i = ((yaw.rem_euclid(360.0) + 22.5) / 45.0) as usize % 8;
    names[i].to_owned()
}

/// The sky's light at day time `ticks`, 0 at midnight to 15 by day, in
/// half levels: the game's sky curve, which Xaero's map follows (measured
/// at noon, dusk and midnight; at time 12500 Xaero's is half a level
/// darker than this).
pub fn sky_light(ticks: i64) -> f32 {
    use std::f32::consts::PI;
    let f = (ticks.rem_euclid(24_000) as f32 / 24_000.0 - 0.25).rem_euclid(1.0);
    let angle = (f * 2.0 + (0.5 - (f * PI).cos() / 2.0)) / 3.0;
    let s = ((angle * 2.0 * PI).cos() * 2.0 + 0.2).clamp(0.0, 1.0);
    (s * 30.0).round() / 2.0
}

/// `minecraft:dark_forest` as `Dark Forest`.
pub fn biome_label(id: &str) -> String {
    let name = id.rsplit(':').next().unwrap_or(id);
    name.split('_')
        .filter(|w| !w.is_empty())
        .map(|w| {
            let mut c = w.chars();
            c.next().map(|f| f.to_uppercase().chain(c).collect::<String>()).unwrap_or_default()
        })
        .collect::<Vec<_>>()
        .join(" ")
}

/// The world's time of day `ticks` as `Day 3, 14:30` (tick 0 is 6:00 of day 1).
pub fn time_text(ticks: i64) -> String {
    let day = ticks.div_euclid(24_000) + 1;
    let t = ticks.rem_euclid(24_000);
    let hours = (t / 1000 + 6) % 24;
    let minutes = t % 1000 * 60 / 1000;
    format!("Day {day}, {hours:02}:{minutes:02}")
}

/// `52.3m`, in kilometres from `km_at` metres on, to `precision` decimals.
pub fn distance_text(d: f64, km_at: i32, precision: i32) -> String {
    let p = precision.clamp(0, 3) as usize;
    if d >= f64::from(km_at) {
        format!("{:.p$}km", d / 1000.0)
    } else {
        format!("{d:.p$}m")
    }
}

/// The top of a dimension's world, where a beacon beam ends: the Nether's
/// roof, the End's and the Overworld's build limits.
fn world_top(dimension: &str) -> f64 {
    match dimension {
        NETHER => 128.0,
        END => 256.0,
        _ => 320.0,
    }
}

fn distance(a: [f64; 3], b: [f64; 3]) -> f64 {
    let d = sub(a, b);
    dot(d, d).sqrt()
}

/// The waypoint's block centre.
fn centre(w: &Waypoint) -> [f64; 3] {
    [
        f64::from(w.pos[0]) + 0.5,
        f64::from(w.pos[1]) + 0.5,
        f64::from(w.pos[2]) + 0.5,
    ]
}

/// Blocks of `to` a block of `from` spans across: 8 from the Overworld to
/// the Nether, 1/8 back, None between the End and the rest.
fn dimension_scale(from: &str, to: &str) -> Option<f64> {
    match (from, to) {
        _ if from == to => Some(1.0),
        (OVERWORLD, NETHER) => Some(1.0 / 8.0),
        (NETHER, OVERWORLD) => Some(8.0),
        // JourneyMap keeps End coordinates at the same X/Z instead of
        // applying the Overworld/Nether 8:1 scale.
        (OVERWORLD, END) | (NETHER, END) | (END, OVERWORLD) | (END, NETHER) => Some(1.0),
        _ => None,
    }
}

/// Where a point `at` of dimension `from` is in dimension `to` (x and z
/// scaled, y kept), if it has a place there.
pub fn convert(at: [f64; 3], from: &str, to: &str) -> Option<[f64; 3]> {
    let k = dimension_scale(from, to)?;
    Some([at[0] * k, at[1], at[2] * k])
}


// ---- Projection ------------------------------------------------------------

fn sub(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

/// Where the player looks: yaw 0 faces south (+Z), 90 west; pitch 90 down.
pub fn forward(yaw: f32, pitch: f32) -> [f64; 3] {
    let (y, p) = (f64::from(yaw).to_radians(), f64::from(pitch).to_radians());
    [-y.sin() * p.cos(), -p.sin(), y.cos() * p.cos()]
}

/// The camera's forward, right and up. Right comes from the yaw alone, so
/// looking straight up or down still has one.
fn basis(yaw: f32, pitch: f32) -> ([f64; 3], [f64; 3], [f64; 3]) {
    let f = forward(yaw, pitch);
    let y = f64::from(yaw).to_radians();
    let r = [-y.cos(), 0.0, -y.sin()];
    (f, r, cross(r, f))
}

/// `point` on a `size` screen, as the world's perspective projection draws
/// it (vertical `fov`, the screen's aspect); None behind the camera.
pub fn project(
    camera: [f64; 3],
    view: ([f64; 3], [f64; 3], [f64; 3]),
    fov: f32,
    point: [f64; 3],
    size: [f32; 2],
) -> Option<[f32; 2]> {
    let (f, r, u) = view;
    let d = sub(point, camera);
    let z = dot(d, f);
    if z < 0.05 || size[1] <= 0.0 {
        return None;
    }
    let t = (f64::from(fov).to_radians() / 2.0).tan();
    let aspect = f64::from(size[0]) / f64::from(size[1]);
    let nx = dot(d, r) / (z * t * aspect);
    let ny = dot(d, u) / (z * t);
    Some([
        ((nx + 1.0) / 2.0 * f64::from(size[0])) as f32,
        ((1.0 - ny) / 2.0 * f64::from(size[1])) as f32,
    ])
}

// ---- Drawing helpers -------------------------------------------------------

struct Out<'a> {
    draws: Vec<Draw>,
    widgets: Vec<Widget>,
    mouse: [f32; 2],
    measure: &'a dyn Fn(&str) -> f32,
}

fn inside(rect: [f32; 4], at: [f32; 2]) -> bool {
    at[0] >= rect[0] && at[0] < rect[0] + rect[2] && at[1] >= rect[1] && at[1] < rect[1] + rect[3]
}

impl Out<'_> {
    fn fill(&mut self, rect: [f32; 4], argb: u32) {
        self.draws.push(Draw::Fill(rect, argb));
    }

    fn text(&mut self, text: &str, at: [f32; 2], rgb: u32) {
        self.draws.push(Draw::Text(text.to_owned(), at, rgb, true));
    }

    fn width(&self, text: &str) -> f32 {
        (self.measure)(text)
    }

    /// A 1 pixel frame round `rect`, filled with `inner`.
    fn boxed(&mut self, rect: [f32; 4], edge: u32, inner: u32) {
        let [x, y, w, h] = rect;
        self.fill(rect, edge);
        self.fill([x + 1.0, y + 1.0, w - 2.0, h - 2.0], inner);
    }

    /// `text` cut to `max` pixels with an ellipsis.
    fn fit(&self, text: &str, max: f32) -> String {
        if max <= 0.0 {
            return String::new();
        }
        if self.width(text) <= max {
            return text.to_owned();
        }
        let mut cut = text.to_owned();
        while !cut.is_empty() && self.width(&format!("{cut}...")) > max {
            cut.pop();
        }
        if self.width("...") <= max {
            format!("{cut}...")
        } else if self.width("..") <= max {
            "..".to_owned()
        } else if self.width(".") <= max {
            ".".to_owned()
        } else {
            String::new()
        }
    }

    fn button(&mut self, rect: [f32; 4], label: &str, action: Action, on: bool) {
        let hover = inside(rect, self.mouse);
        let sprite = if hover { "gui/sprites/widget/button_highlighted" } else { "gui/sprites/widget/button" };
        let tint = if on {
            0xFF8BCBEE
        } else if hover {
            0xFFB9DDF5
        } else {
            0xFFD5DDE6
        };
        self.draws.push(Draw::Nine(sprite, rect, tint));
        let label = self.fit(label, rect[2] - 6.0);
        let w = self.width(&label);
        let at = [(rect[0] + (rect[2] - w) / 2.0).round(), (rect[1] + (rect[3] - 8.0) / 2.0).round()];
        self.text(&label, at, INK);
        self.widgets.push(Widget { rect, action });
    }

    /// A button as wide as its label.
    fn button_auto(&mut self, x: f32, y: f32, label: &str, action: Action, on: bool) -> f32 {
        let w = self.width(label) + 8.0;
        self.button([x, y, w, 12.0], label, action, on);
        w
    }
}

/// `2`, `0.5`, `1.3`: a number with at most one decimal.
fn trim_float(v: f64) -> String {
    let r = (v * 10.0).round() / 10.0;
    if r.fract() == 0.0 { format!("{}", r as i64) } else { format!("{r}") }
}

/// A compass rose centred on `at`: two crossed diagonal lines and N E S W.
fn compass_rose(out: &mut Out<'_>, at: [f32; 2], r: f32) {
    let line = |out: &mut Out<'_>, a: [f32; 2], b: [f32; 2], w: f32, argb: u32| {
        let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
        let len = (dx * dx + dy * dy).sqrt().max(1e-6);
        let (nx, ny) = (-dy / len * w / 2.0, dx / len * w / 2.0);
        out.draws.push(Draw::Quad(
            [[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny], [b[0] - nx, b[1] - ny], [a[0] - nx, a[1] - ny]],
            argb,
        ));
    };
    let d = r * 0.7;
    for (a, b) in [([-d, -d], [d, d]), ([d, -d], [-d, d])] {
        let pa = [at[0] + a[0], at[1] + a[1]];
        let pb = [at[0] + b[0], at[1] + b[1]];
        line(out, pa, pb, 2.2, 0xFF10_1010);
        line(out, pa, pb, 1.0, 0xFFFF_FFFF);
    }
    for (letter, [dx, dy]) in [("N", [0.0, -1.0]), ("E", [1.0, 0.0]), ("S", [0.0, 1.0]), ("W", [-1.0, 0.0])] {
        let w = out.width(letter);
        let p = [(at[0] + dx * r - w / 2.0 + 0.5).round(), (at[1] + dy * r - 3.5).round()];
        outlined(&mut out.draws, letter, p, INK, 1.0);
    }
}

/// A ring round `mid`, `radius` to its middle and `width` thick.
fn ring(draws: &mut Vec<Draw>, mid: [f32; 2], radius: f32, width: f32, argb: u32) {
    let n = 48;
    let (r0, r1) = (radius - width / 2.0, radius + width / 2.0);
    let at = |i: usize, r: f32| {
        let a = i as f32 / n as f32 * std::f32::consts::TAU;
        [mid[0] + a.cos() * r, mid[1] + a.sin() * r]
    };
    for i in 0..n {
        draws.push(Draw::Quad([at(i, r0), at(i, r1), at(i + 1, r1), at(i + 1, r0)], argb));
    }
}

/// The letter a waypoint shows as: the first of its name.
pub fn initial(name: &str) -> String {
    name.trim()
        .chars()
        .next()
        .map(|c| c.to_uppercase().collect())
        .unwrap_or_else(|| "?".into())
}

/// Black or white, whichever reads better on `rgb`.
fn ink_on(rgb: u32) -> u32 {
    let [_, r, g, b] = rgb.to_be_bytes();
    let light = u32::from(r) * 299 + u32::from(g) * 587 + u32::from(b) * 114;
    if light > 140_000 { 0x10_1010 } else { 0xFF_FFFF }
}

/// A waypoint on a map: its initial on a square of its colour, ringed in
/// black (white when `hot`), `half` pixels from the middle to the side, its
/// opacity `alpha` of 255.
fn letter_marker(
    draws: &mut Vec<Draw>,
    at: [f32; 2],
    w: &Waypoint,
    half: f32,
    hot: bool,
    alpha: u32,
    measure: &dyn Fn(&str) -> f32,
) {
    let [x, y] = [at[0].round(), at[1].round()];
    let ring = if hot { 0xFF_FFFF } else { 0 };
    let color = if w.hidden { 0x77_7777 } else { w.color & RGB };
    let a = alpha << 24;
    draws.push(Draw::Fill([x - half - 1.0, y - half - 1.0, half * 2.0 + 2.0, half * 2.0 + 2.0], a | ring));
    draws.push(Draw::Fill([x - half, y - half, half * 2.0, half * 2.0], a | color));
    if half >= 3.5 {
        let letter = initial(&w.name);
        let available = (half * 2.0 - 2.0).max(1.0);
        let scale = (half / 4.5)
            .min(available / measure(&letter).max(1.0))
            .min(available / 8.0);
        let width = measure(&letter) * scale;
        draws.push(Draw::Label(
            letter,
            [x - width / 2.0, y - 4.0 * scale],
            a | ink_on(color),
            scale,
            false,
        ));
    }
}

// ---- The mod's behaviour ---------------------------------------------------

impl State {
    /// Back to nothing open (a screen closed by the game, or refused).
    pub fn reset(&mut self) {
        self.pause_menu_requested = false;
        self.mode = Mode::Closed;
        self.confirm_delete = None;
        self.skip_char = None;
        self.map.dragging = false;
        // A screen can close before the platform delivers the matching
        // pointer-up (Back, Escape, teleport or a screen transition). Do not
        // let a stale slider drag or captured button affect the next screen.
        self.slider = None;
        self.pointer_buttons.clear();
        self.end_stroke();
        self.draw.on = false;
        self.draw.erasing = false;
    }

    /// Switches to world `key`'s waypoints, read from `dir`, when it changed.
    pub fn load_world(&mut self, key: Option<String>, dir: PathBuf) {
        if self.world == key {
            return;
        }
        // A line being drawn belongs to the world it was drawn on.
        self.draw.stroke = None;
        self.set = DEFAULT_SET.to_owned();
        self.selected = None;
        self.waypoints = key
            .as_deref()
            .and_then(|k| std::fs::read_to_string(dir.join(world_file(k))).ok())
            .map(|t| decode(&t))
            .unwrap_or_default();
        self.seed = key
            .as_deref()
            .and_then(|k| std::fs::read_to_string(dir.join(seed_file(k))).ok())
            .and_then(|t| t.trim().parse().ok());
        self.share_answer = key
            .as_deref()
            .and_then(|k| std::fs::read_to_string(dir.join(download_file(k))).ok())
            .and_then(|t| parse_flag(t.trim()));
        self.share_later = false;
        self.share_told = false;
        // A server offer belongs to the old connection/world. Never carry it
        // into a different server or accidentally request a map it did not offer.
        self.share_link = ShareLink::default();
        // Do not retain the previous world's GPU-upload source while the
        // next world's first chunks are still being discovered.
        self.mini_key = None;
        self.mini_grid = None;
        self.mini_image.clear();
        self.shade_cache.clear();
        self.shade_cut = None;
        // Keep the configured texture side: the next world must be able to
        // compose a fresh frame immediately after its first player tick.
        self.mini_ready = false;
        self.mini_uploaded = None;
        self.mini_composed = None;
        self.world = key;
        self.dir = Some(dir);
        self.scroll = 0;
        self.map = MapView {
            bpp: self.map.bpp,
            ..MapView::default()
        };
        self.reset();
    }

    /// The settings, read with `get` the first time.
    pub fn settings_with(&mut self, get: impl Fn(&str) -> Option<String>) -> Settings {
        let settings = self.settings.get_or_insert_with(|| Settings::read(get));
        // Older/manual settings files may have both colour palettes enabled.
        // Keep the stored configuration deterministic when first loaded.
        let normalized = (settings.biome_map || settings.cave_biome_map) && settings.topography;
        if normalized {
            settings.topography = false;
            self.settings_changed = true;
        }
        *settings
    }

    /// The settings (the defaults before they were read).
    pub fn settings(&self) -> Settings {
        self.settings.unwrap_or_default()
    }

    /// Switches the maps to `dimension` of the current world, kept in `dir`.
    pub fn load_map(&mut self, dimension: Option<String>, dir: Option<PathBuf>) {
        if self.map_dimension == dimension && self.maps.dir == dir {
            return;
        }
        self.maps.open(dir);
        self.map_dimension = dimension;
        self.map_shown = None;
        self.other_maps.open(None);
        // A dimension owns a separate map and minimap grid. Never leave the
        // previous dimension's pixels or player-centred grid visible while
        // the first chunks of the new dimension are being discovered.
        self.mini_key = None;
        self.mini_grid = None;
        self.mini_image.clear();
        self.mini_ready = false;
        self.mini_uploaded = None;
        self.mini_composed = None;
        self.shade_cache.clear();
        self.shade_cut = None;
        self.scans.clear();
        self.portal_scans.clear();
        self.scan_progress.clear();
        self.biome_scans.clear();
        self.biome_progress.clear();
        self.shade_cache.clear();
        self.images.clear();
        self.mini_key = None;
        self.map.follow = true;
    }

    /// `/atlas <args>`: the seed is this world's, the rest are settings.
    /// What to say back.
    pub fn command(&mut self, args: &str) -> String {
        let words: Vec<&str> = args.split_whitespace().collect();
        match words.as_slice() {
            ["download"] => return self.answer_share(true),
            ["download", "never" | "no" | "off"] => return self.answer_share(false),
            _ => {}
        }
        if words.first() == Some(&"seed") {
            let rest = args.trim_start().strip_prefix("seed").unwrap_or("").trim();
            return self.set_seed(rest);
        }
        let mut st = self.settings();
        let (said, changed) = st.command(args);
        if changed {
            self.change_settings(st);
        }
        said
    }

    /// Sets (or with `off`, forgets) this world's seed and keeps it.
    pub fn set_seed(&mut self, text: &str) -> String {
        let (Some(dir), Some(key)) = (self.dir.clone(), self.world.clone()) else {
            return "JourneyMap: join a world first".into();
        };
        let path = dir.join(seed_file(&key));
        if text.is_empty() {
            return match self.seed {
                Some(seed) => format!("JourneyMap: this world's seed is {seed}"),
                None => "JourneyMap: no seed set (/atlas seed <seed>)".into(),
            };
        }
        self.mini_key = None;
        if text == "off" {
            self.seed = None;
            let _ = std::fs::remove_file(path);
            return "JourneyMap: seed forgotten".into();
        }
        let Some(seed) = parse_seed(text) else {
            return "JourneyMap: /atlas seed <seed>".into();
        };
        self.seed = Some(seed);
        let _ = std::fs::create_dir_all(&dir).and_then(|()| write_whole(&path, seed.to_string().as_bytes()));
        let hint = if self.settings().slime { "" } else { " (turn on with /atlas slime on)" };
        format!("JourneyMap: seed {seed} for slime chunks{hint}")
    }

    /// New settings, to be written by the next hook that can.
    pub fn change_settings(&mut self, mut st: Settings) {
        let old = self.settings();
        // Commands and settings screens share this path. If both palettes
        // were requested together, prefer the one newly enabled; on a
        // conflicting imported configuration, biome takes precedence.
        if (st.biome_map || st.cave_biome_map) && st.topography {
            if st.biome_map != old.biome_map || st.cave_biome_map != old.cave_biome_map {
                st.topography = false;
            } else {
                st.biome_map = false;
                st.cave_biome_map = false;
            }
        }
        // What the scan reads: the loaded chunks are scanned again.
        let scan = |s: &Settings| {
            (
                (s.color_mode, s.flowers, s.plants, s.leaves, s.stained_glass, s.cave_depth, s.transparency),
                (s.obsidian_roof, s.roof_y),
            )
        };
        if scan(&old) != scan(&st) {
            self.scans.clear();
            self.scan_progress.clear();
            // Biome heights come from the matching terrain cut. A change to
            // cave depth/roof or map-colour scanning can replace those columns,
            // so neither completed nor partial biome samples remain valid.
            self.biome_scans.clear();
            self.biome_progress.clear();
        }
        // map_light changes the effective sky brightness in State::shading,
        // but is intentionally not part of Settings::shading (which is the
        // static palette/relief configuration). The minimap reuses shaded
        // chunks, so invalidate that cache explicitly for Auto/Day/Night.
        if old.shading() != st.shading() || old.map_light != st.map_light {
            self.shade_cache.clear();
        }
        self.settings = Some(st);
        self.settings_changed = true;
        self.mini_key = None;
        // The world map's images are composed again.
        self.images.stamps.clear();
    }

    /// The settings to write, once, when they changed.
    pub fn take_changed_settings(&mut self) -> Option<Settings> {
        std::mem::take(&mut self.settings_changed).then(|| self.settings())
    }

    /// What both maps show from now on.
    pub fn set_cut(&mut self, cut: Cut) {
        if self.cut != cut {
            self.cut = cut;
            self.mini_key = None;
        }
    }

    /// Apply the selected map cut. Surface mode never changes with height;
    /// Cave and Layer are explicit user-selected alternatives.
    pub fn want_cut(&mut self, cut: Cut) {
        let st = self.settings();
        if cut == self.cut || st.mode != MapMode::Auto || st.cave_timer == 0 {
            self.pending_cut = None;
            self.set_cut(cut);
            return;
        }
        match self.pending_cut {
            Some((c, since)) if c == cut => {
                if since.elapsed().as_millis() >= st.cave_timer as u128 {
                    self.pending_cut = None;
                    self.set_cut(cut);
                }
            }
            _ => self.pending_cut = Some((cut, Instant::now())),
        }
    }

    /// Whether loaded chunk `chunk` wants scanning for `cut`: never scanned,
    /// or the world changed since and the last scan is `every` seconds old.
    pub fn wants_scan(&self, cut: Cut, chunk: (i32, i32), revision: u64, every: f64) -> bool {
        match self.scans.get(&(cut, chunk)) {
            None => true,
            Some(&(rev, at)) => rev != revision && at.elapsed().as_secs_f64() >= every,
        }
    }

    /// Chunk `chunk` was scanned for `cut` at world revision `revision`.
    pub fn can_scan(&mut self, cut: Cut, chunk: (i32, i32)) -> bool {
        self.maps.store(cut).can_put(chunk.0, chunk.1)
    }

    pub fn can_biome_scan(&mut self, cut: Cut, chunk: (i32, i32)) -> bool {
        self.maps.can_put_biome(cut, chunk)
    }

    pub fn put_scan(&mut self, cut: Cut, chunk: (i32, i32), revision: u64, tile: Tile) -> bool {
        if !self.can_scan(cut, chunk) { return false; }
        self.scans.insert((cut, chunk), (revision, Instant::now()));
        if self.maps.store(cut).put(chunk.0, chunk.1, tile) && self.shade_cut == Some((cut, false)) {
            // Its columns, and those shaded against them to the south and east.
            for c in [chunk, (chunk.0 + 1, chunk.1), (chunk.0, chunk.1 + 1)] {
                self.shade_cache.remove(&c);
            }
        }
        true
    }

    /// Takes an unfinished terrain scan only when its world revision still matches.
    /// Moving the tile avoids cloning its 3 KiB of column data each frame.
    pub fn take_scan_progress(&mut self, cut: Cut, chunk: (i32, i32), revision: u64, min_y: i16) -> (usize, Tile) {
        match self.scan_progress.remove(&(cut, chunk)) {
            Some((saved_revision, next, tile)) if saved_revision == revision => (next, tile),
            _ => (0, Tile::blank(min_y)),
        }
    }

    /// Retains a partial tile or atomically publishes all 256 scanned columns.
    pub fn put_scan_progress(&mut self, cut: Cut, chunk: (i32, i32), revision: u64, next: usize, tile: Tile) {
        if next >= 256 {
            if self.can_scan(cut, chunk) {
                self.put_scan(cut, chunk, revision, tile);
                self.scan_progress.remove(&(cut, chunk));
            } else {
                // Keep the completed tile pending; retry after a cache slot
                // becomes writable rather than marking it scanned and losing it.
                self.scan_progress.insert((cut, chunk), (revision, 256, tile));
            }
        } else {
            self.scan_progress.insert((cut, chunk), (revision, next, tile));
        }
    }

    /// Whether loaded chunk coordinates need a biome refresh.
    pub fn wants_biome_scan(&self, cut: Cut, chunk: (i32, i32), revision: u64, every: f64) -> bool {
        match self.biome_scans.get(&(cut, chunk)) {
            None => true,
            Some(&(rev, at)) => rev != revision && at.elapsed().as_secs_f64() >= every,
        }
    }

    /// Takes a partial biome scan if it belongs to the same world revision.
    /// The tile is moved out and back, avoiding a 5 KiB clone on every frame.
    pub fn take_biome_progress(&mut self, cut: Cut, chunk: (i32, i32), revision: u64) -> (usize, BiomeTile) {
        match self.biome_progress.remove(&(cut, chunk)) {
            Some((saved_revision, next, tile)) if saved_revision == revision => (next, tile),
            _ => (0, BiomeTile::default()),
        }
    }

    /// Keeps an incomplete scan for the next frame, or publishes it atomically.
    pub fn put_biome_progress(&mut self, cut: Cut, chunk: (i32, i32), revision: u64, next: usize, tile: BiomeTile) {
        if next >= 256 {
            if self.maps.can_put_biome(cut, chunk) {
                self.put_biome_scan(cut, chunk, revision, tile);
                self.biome_progress.remove(&(cut, chunk));
            } else {
                self.biome_progress.insert((cut, chunk), (revision, 256, tile));
            }
        } else {
            self.biome_progress.insert((cut, chunk), (revision, next, tile));
        }
    }

    /// Stores biome data and its independent world revision. If all resident
    /// tiles are dirty and writes fail, leave this chunk eligible for retry.
    pub fn put_biome_scan(&mut self, cut: Cut, chunk: (i32, i32), revision: u64, tile: BiomeTile) -> bool {
        if !self.maps.can_put_biome(cut, chunk) { return false; }
        self.maps.put_biome(cut, chunk, tile);
        self.biome_progress.remove(&(cut, chunk));
        self.biome_scans.insert((cut, chunk), (revision, Instant::now()));
        true
    }

    pub fn biome_sample_y(&mut self, cut: Cut, x: i32, z: i32) -> Option<i32> {
        self.maps.biome_sample_y(cut, x, z)
    }

    pub fn biome_sample_heights(&mut self, cut: Cut, chunk: (i32, i32)) -> Option<[i32; 256]> {
        self.maps.biome_sample_heights(cut, chunk)
    }

    /// Bound scan bookkeeping as the player travels; the persistent tiles are
    /// not removed, only their in-memory "last scanned" entries.
    pub fn forget_far_biome_scans(&mut self, centre: (i32, i32), radius: i32) {
        if self.biome_scans.len() >= 4096 {
            self.biome_scans.retain(|(_, (x, z)), _| {
                (x - centre.0).abs() <= radius && (z - centre.1).abs() <= radius
            });
        }
        // Partial tiles must be pruned even before completed scan bookkeeping
        // reaches its larger threshold: they carry several KiB each.
        self.biome_progress.retain(|(_, (x, z)), _| {
            (x - centre.0).abs() <= radius && (z - centre.1).abs() <= radius
        });
    }

    /// A chunk the server shared, coloured: kept unless the player's own
    /// scan has it now (the bridge checks it isn't loaded).
    pub fn put_shared(&mut self, chunk: (i32, i32), tile: Tile) {
        if self.maps.store(Cut::Surface).put(chunk.0, chunk.1, tile) && self.shade_cut == Some((Cut::Surface, false)) {
            for c in [chunk, (chunk.0 + 1, chunk.1), (chunk.0, chunk.1 + 1)] {
                self.shade_cache.remove(&c);
            }
        }
    }

    /// Forgets the scans of chunks more than `radius` chunks from `centre`
    /// (they are rescanned when they load again).
    /// Whether chunk `chunk` of the player's dimension still needs its
    /// new-or-old check (each chunk is checked once, the first time it comes).
    pub fn wants_new_check(&self, chunk: (i32, i32)) -> bool {
        !self.maps.new_chunks.chunks.contains_key(&chunk)
    }

    /// Chunk `chunk` came new (true) or old.
    pub fn put_new_chunk(&mut self, chunk: (i32, i32), new: bool) {
        self.maps.new_chunks.put(chunk, if new { NEW_CHUNK } else { OLD_CHUNK });
    }

    /// Whether the loaded chunk needs a portal scan: new, or its world
    /// revision changed and the refresh interval elapsed.
    pub fn wants_portal_scan(&self, chunk: (i32, i32), revision: u64, every: f64) -> bool {
        match self.portal_scans.get(&chunk) {
            None => true,
            Some(&(rev, at)) => rev != revision && at.elapsed().as_secs_f64() >= every,
        }
    }

    /// Records a completed portal scan, including chunks that contain none.
    pub fn mark_portal_scan(&mut self, chunk: (i32, i32), revision: u64) {
        self.portal_scans.insert(chunk, (revision, Instant::now()));
    }

    /// Chunk `chunk` of the player's dimension holds portals of `kinds`
    /// (0: none).
    pub fn put_portals(&mut self, chunk: (i32, i32), kinds: u8) {
        self.maps.portals.put(chunk, kinds);
    }

    pub fn forget_far_scans(&mut self, centre: (i32, i32), radius: i32) {
        if self.scans.len() >= 4096 {
            self.scans
                .retain(|(_, (x, z)), _| (x - centre.0).abs() <= radius && (z - centre.1).abs() <= radius);
        }
        self.portal_scans
            .retain(|(x, z), _| (x - centre.0).abs() <= radius && (z - centre.1).abs() <= radius);
        self.scan_progress
            .retain(|(_, (x, z)), _| (x - centre.0).abs() <= radius && (z - centre.1).abs() <= radius);
    }

    /// Writes what changed of the map, at most every `every` seconds.
    pub fn save_now_and_then(&mut self, every: f64) {
        let due = self
            .last_save
            .is_none_or(|t| t.elapsed().as_secs_f64() >= every);
        if due {
            self.maps.save();
            self.last_save = Some(Instant::now());
        }
    }

    /// Lays the minimap's grid over the player at `(x, z)` facing `yaw` and
    /// recomposes its image when what it shows changed: true when it did
    /// (upload `mini_image` then).
    #[cfg(test)]
    pub fn update_minimap(&mut self, x: f64, z: f64, yaw: f32) -> bool {
        self.update_minimap_lit(x, z, yaw, &|_, _, _| 15)
    }

    /// Compatibility entry point for the old live-light callback. Light
    /// overlay samples now come from the same persisted packed-light columns
    /// as the world map, so both views remain consistent across unloaded areas.
    pub fn update_minimap_lit(&mut self, x: f64, z: f64, yaw: f32, _light: &dyn Fn(i32, i32, i32) -> u8) -> bool {
        let seed = self.seed;
        let st = self.settings();
        // Another dimension's map (switched on the world map): where the
        // player would be there, of its fullest cut, without what only the
        // player's own dimension has (light, the server's view square).
        let own = self.map_dimension.clone().unwrap_or_else(|| OVERWORLD.to_owned());
        let other = self.mini_here(&Here { pos: [x, 64.0, z], dimension: own, yaw });
        let (x, z) = other.as_ref().map_or((x, z), |h| (h.pos[0], h.pos[2]));
        let is_other = other.is_some();
        let seed = seed.filter(|_| other.as_ref().is_none_or(|h| h.dimension == OVERWORLD));
        let bpp = self.mini_zoom() / PIXELS_PER_BLOCK;
        let turning = self.turning();
        let n = self.mini_n;
        let grid = mini_grid(x, z, yaw, turning, bpp, n);
        let slime = seed.filter(|_| st.slime);
        // The blocks the image can reach.
        let reach = (n as f64 * grid.bpp * std::f64::consts::SQRT_2 / 2.0).ceil() as i32 + 2;
        let (bx, bz) = (x.floor() as i32, z.floor() as i32);
        let cut = if is_other { self.other_cut } else { self.cut };
        let biome_enabled = biome_layer_enabled(&st, cut);
        let how = self.shading(cut);
        let view_square = self.view_distance.filter(|_| st.view_square && !is_other);
        let maps = if is_other { &mut self.other_maps } else { &mut self.maps };
        let stamp = maps.store(cut).stamp(bx - reach, bz - reach, bx + reach, bz + reach);
        let key = MiniKey {
            other: is_other,
            minimap: st.minimap,
            opacity: st.opacity,
            origin: grid.origin,
            yaw_bits: if turning { yaw.to_bits() } else { 0 },
            bpp_bits: (bpp).to_bits(),
            n,
            round: st.round,
            rotate: turning,
            show_water: st.show_water,
            cut,
            stamp,
            biome_revision: biome_enabled.then_some(maps.biome_revision(cut)),
            slime,
            undiscovered: st.undiscovered,
            grid: (st.chunk_grid, st.grid_width),
            light: st.light_overlay.then_some(st.light_level),
            portals: st.portals.then_some(maps.portals.revision),
            new_chunks: (st.new_chunks || st.old_chunks).then_some((maps.new_chunks.revision, st.new_chunks, st.old_chunks)),
            square: view_square.map(|vd| (bx >> 4, bz >> 4, vd)),
        };
        if self.mini_key == Some(key) && !self.mini_image.is_empty() {
            self.mini_grid = Some(grid);
            return false;
        }
        // XaeroPlus's limiter: a new image at most `fps_limit` times a
        // second; till then the last one stays where it was drawn.
        if st.fps_limiter
            && !self.mini_image.is_empty()
            && self.mini_grid.is_some_and(|g| g.n == n)
            && self.mini_composed.is_some_and(|t| t.elapsed().as_secs_f64() < 1.0 / f64::from(st.fps_limit.max(1)))
        {
            return false;
        }
        self.mini_grid = Some(grid);
        self.mini_composed = Some(Instant::now());
        if self.shade_cut != Some((cut, is_other)) || self.shade_cache.len() > 8192 {
            self.shade_cache.clear();
            self.shade_cut = Some((cut, is_other));
        }
        // Xaero's minimap is coloured as its world map, block for block
        // (measured at noon and at midnight).
        let maps = if is_other { &mut self.other_maps } else { &mut self.maps };
        maps.store(cut);
        let Maps { stores, biomes, .. } = maps;
        let store = stores.get_mut(&cut).expect("cut store was just opened");
        let cache = &mut self.shade_cache;
        // Rows of texels stay in one chunk for a while: remember the last.
        let mut last: Option<((i32, i32), Rc<ShadedChunk>)> = None;
        let mut pixel = |x: i32, z: i32| {
            let chunk = (x >> 4, z >> 4);
            if last.as_ref().is_none_or(|l| l.0 != chunk) {
                let shaded = cache.entry(chunk).or_insert_with(|| shade_chunk(store, chunk, how));
                last = Some((chunk, shaded.clone()));
            }
            let index = ((z & 15) * 16 + (x & 15)) as usize;
            let mut rgba = last.as_ref().map_or([0; 4], |l| l.1.rgba[index]);
            let kind = last.as_ref().map_or(0, |l| l.1.kind[index]);
            if !st.show_water && kind == 2 {
                rgba = [0; 4];
            }
            if rgba != [0; 4] && biome_enabled {
                if let Some(colour) = biomes.get_mut(&cut).and_then(|store| store.colour_at(x, z, kind)) {
                    let luma = (u16::from(rgba[0]) * 54 + u16::from(rgba[1]) * 183 + u16::from(rgba[2]) * 19) / 256;
                    let shade = (luma as f32 / 144.0).clamp(0.38, 1.35);
                    rgba[0] = (f32::from((colour >> 16) as u8) * shade).clamp(0.0, 255.0) as u8;
                    rgba[1] = (f32::from((colour >> 8) as u8) * shade).clamp(0.0, 255.0) as u8;
                    rgba[2] = (f32::from(colour as u8) * shade).clamp(0.0, 255.0) as u8;
                }
            }
            (rgba != [0; 4]).then_some(rgba)
        };
        compose_minimap(&grid, st.round, st.undiscovered, &mut pixel, &mut self.mini_image);
        if let Some(seed) = slime {
            tint_slime(&grid, st.round, seed, &mut self.mini_image);
        }
        if st.chunk_grid > 0 {
            tint_grid(&grid, st.chunk_grid, st.grid_width, &mut self.mini_image);
        }
        if st.new_chunks || st.old_chunks {
            let shown = |m: u8| (m == NEW_CHUNK && st.new_chunks) || (m == OLD_CHUNK && st.old_chunks);
            let marks = if is_other { &self.other_maps.new_chunks } else { &self.maps.new_chunks };
            tint_chunks(&grid, &mut self.mini_image, |c| marks.chunks.get(&c).copied().filter(|m| shown(*m)).map(new_chunk_rgb));
        }
        if st.portals {
            let portals = if is_other { &self.other_maps.portals } else { &self.maps.portals };
            tint_portals(&grid, &portals.chunks, &mut self.mini_image);
        }
        if let Some((cx, cz, vd)) = key.square {
            tint_square(&grid, (cx, cz), vd, &mut self.mini_image);
        }
        if st.light_overlay && !is_other {
            let store = self.maps.store(cut);
            for j in 0..n {
                for i in 0..n {
                    let o = (j * n + i) * 4;
                    let (x, z) = grid.block(i, j);
                    let Some((c, _, ..)) = store.column(x, z) else {
                        continue;
                    };
                    let packed_light = last.as_ref().map_or(0, |l| l.1.light[((z & 15) * 16 + (x & 15)) as usize]);
                    if light_overlay_dark(c, packed_light, st.light_level) {
                        tint(&mut self.mini_image, o, [230, 30, 30]);
                    }
                }
            }
        }
        self.mini_key = Some(key);
        true
    }

    /// Writes the current world's waypoints.
    pub fn persist(&self) {
        let (Some(dir), Some(key)) = (&self.dir, &self.world) else {
            return;
        };
        let _ = std::fs::create_dir_all(dir).and_then(|()| write_whole(&dir.join(world_file(key)), encode(&self.waypoints).as_bytes()));
    }

    fn default_name(&self) -> String {
        let mut n = self.waypoints.len() + 1;
        while self.waypoints.iter().any(|w| w.name == format!("Waypoint {n}")) {
            n += 1;
        }
        format!("Waypoint {n}")
    }

    /// The create form, filled in with block `block` of `dimension`.
    pub fn open_create_at(&mut self, block: [i32; 3], dimension: &str, back: Back, skip: Option<char>) {
        let (block, dimension) = self.new_home(block, dimension);
        self.mode = Mode::Edit(Editor {
            index: None,
            name: self.default_name(),
            coords: block.map(|v| v.to_string()),
            dimension,
            color: PALETTE[self.waypoints.len() % PALETTE.len()],
            hidden: false,
            focus: Field::Name,
            back,
            error: None,
            suggested: true,
        });
        self.skip_char = skip;
    }

    /// The create form, filled in with where the player stands.
    pub fn open_create(&mut self, here: &Here, back: Back, skip: Option<char>) {
        let block = here.pos.map(|v| v.floor() as i32);
        self.open_create_at(block, &here.dimension, back, skip);
    }

    pub fn open_list(&mut self, skip: Option<char>) {
        self.list_back_to = match &self.mode {
            Mode::Map => Back::Map,
            Mode::List => self.list_back_to,
            _ => Back::Game,
        };
        self.mode = Mode::List;
        self.filter_focus = false;
        self.confirm_clear = false;
        self.confirm_delete = None;
        self.skip_char = skip;
    }

    /// The settings screen, at `page`.
    pub fn open_settings(&mut self, page: Page) {
        self.settings_back_to = match &self.mode {
            Mode::Map => Back::Map,
            Mode::List => Back::List,
            Mode::Settings(_) => self.settings_back_to,
            _ => Back::Game,
        };
        self.slider = None;
        self.mode = Mode::Settings(SettingsView {
            page,
            sub: 0,
            search: String::new(),
            searching: false,
        });
    }

    fn leave_list(&mut self) {
        match self.list_back_to {
            Back::Map => self.mode = Mode::Map,
            Back::List => self.mode = Mode::List,
            Back::Game => self.close(),
        }
    }

    /// Back a page: return to the screen that opened settings from its main page.
    fn settings_back(&mut self) {
        let (search_empty, page) = match &self.mode {
            Mode::Settings(view) => (view.search.is_empty(), view.page),
            _ => return,
        };
        if !search_empty {
            if let Mode::Settings(view) = &mut self.mode {
                view.search.clear();
                view.searching = false;
                view.sub = 0;
            }
        } else if page == Page::Main {
            match self.settings_back_to {
                Back::Map => self.mode = Mode::Map,
                Back::List => self.mode = Mode::List,
                Back::Game => self.close(),
            }
        } else {
            self.open_settings(Page::Main);
        }
    }

    /// The dragged slider's value at the pointer.
    fn slide(&mut self) {
        let Some((i, rect)) = self.slider else {
            return;
        };
        let Kind::Slider { min, max, .. } = OPTS[i].kind else {
            return;
        };
        let t = ((self.mouse[0] - rect[0] - 4.0) / (rect[2] - 8.0)).clamp(0.0, 1.0);
        let v = min + ((max - min) as f32 * t).round() as i32;
        let mut st = self.settings();
        if st.raw(i) != v {
            st.put(i, v);
            self.change_settings(st);
        }
    }

    /// The world map, on the player when it follows them.
    pub fn open_map(&mut self, here: Option<&Here>, skip: Option<char>) {
        self.mode = Mode::Map;
        self.skip_char = skip;
        self.map.dragging = false;
        if let Some(h) = here
            && self.map.follow
        {
            self.centre_on(h);
        }
    }

    fn open_edit(&mut self, index: usize, back: Back) {
        let Some(w) = self.waypoints.get(index) else {
            return;
        };
        self.mode = Mode::Edit(Editor {
            index: Some(index),
            name: w.name.clone(),
            coords: w.pos.map(|v| v.to_string()),
            dimension: w.dimension.clone(),
            color: w.color,
            hidden: w.hidden,
            focus: Field::Name,
            back,
            error: None,
            suggested: false,
        });
    }

    fn close(&mut self) {
        self.reset();
        self.close_requested = true;
    }

    pub fn close_to_pause_menu(&mut self) {
        self.reset();
        self.close_requested = true;
        self.pause_menu_requested = true;
    }

    pub fn take_pause_menu_request(&mut self) -> bool {
        std::mem::take(&mut self.pause_menu_requested)
    }

    /// Whether the game should close the screen now (once).
    pub fn take_close(&mut self) -> bool {
        std::mem::take(&mut self.close_requested)
    }

    /// The game's screen is (`ours`) or isn't the mod's: forget an open
    /// screen the game closed (Escape, another screen).
    pub fn sync_open(&mut self, ours: bool) {
        self.skip_char = None;
        if !ours && self.mode != Mode::Closed {
            self.reset();
        }
    }

    /// Leaves the editor: back to where it was opened from.
    fn leave_editor(&mut self, back: Back) {
        match back {
            Back::List => self.mode = Mode::List,
            Back::Map => self.mode = Mode::Map,
            Back::Game => self.close(),
        }
    }

    /// Saves the form, or says what is wrong with it.
    fn save(&mut self) {
        let Mode::Edit(editor) = &mut self.mode else {
            return;
        };
        let parsed: Vec<Option<i32>> = editor
            .coords
            .iter()
            .map(|c| c.trim().parse::<i32>().ok())
            .collect();
        let [Some(x), Some(y), Some(z)] = parsed[..] else {
            editor.error = Some("Coordinates must be whole numbers".into());
            return;
        };
        let name = editor.name.trim().to_owned();
        let waypoint = Waypoint {
            name,
            pos: [x, y, z],
            dimension: editor.dimension.clone(),
            color: editor.color,
            hidden: editor.hidden,
            ..Waypoint::default()
        };
        let (index, back) = (editor.index, editor.back);
        let waypoint = if waypoint.name.is_empty() {
            Waypoint {
                name: self.default_name(),
                ..waypoint
            }
        } else {
            waypoint
        };
        match index.filter(|&i| i < self.waypoints.len()) {
            Some(i) => {
                let old = &self.waypoints[i];
                let waypoint = Waypoint { set: old.set.clone(), kind: old.kind, ..waypoint };
                self.waypoints[i] = waypoint;
            }
            None => self.add_waypoint(Waypoint { set: self.set.clone(), ..waypoint }),
        }
        self.persist();
        self.leave_editor(back);
    }

    /// Adds a waypoint at the top of the list, or the bottom if so set.
    fn add_waypoint(&mut self, w: Waypoint) {
        if self.settings().new_to_bottom {
            self.waypoints.push(w);
        } else {
            self.waypoints.insert(0, w);
            self.selected = self.selected.map(|i| i + 1);
        }
    }

    /// Where waypoint `w` shows in `dimension`: its block centre there, or
    /// None. With Overworld Waypoints in Nether, the Overworld's show in the
    /// Nether too, at an eighth of their coordinates.
    fn spot(&self, w: &Waypoint, dimension: &str) -> Option<[f64; 3]> {
        if w.dimension == dimension {
            return Some(centre(w));
        }
        let crossed = self.settings().ow_in_nether && w.dimension == OVERWORLD && dimension == NETHER;
        crossed.then(|| convert(centre(w), OVERWORLD, NETHER)).flatten()
    }

    /// Where a new waypoint at `block` of `dimension` goes: with Overworld
    /// Waypoints in Nether, one made in the Nether is the Overworld's, at
    /// eight times its coordinates.
    fn new_home(&self, block: [i32; 3], dimension: &str) -> ([i32; 3], String) {
        if self.settings().ow_in_nether && dimension == NETHER {
            return ([block[0] * 8, block[1], block[2] * 8], OVERWORLD.to_owned());
        }
        (block, dimension.to_owned())
    }

    /// Whether a waypoint shows on the maps and in the world.
    fn shows(&self, w: &Waypoint) -> bool {
        let st = self.settings();
        !w.hidden && (st.render_all_sets || w.set == self.set) && (w.kind != WpKind::Death || st.deathpoints)
    }

    /// The sets there are, the default one first.
    pub fn sets(&self) -> Vec<String> {
        let mut sets = vec![DEFAULT_SET.to_owned()];
        for w in &self.waypoints {
            if !sets.contains(&w.set) {
                sets.push(w.set.clone());
            }
        }
        if !sets.contains(&self.set) {
            sets.push(self.set.clone());
        }
        sets
    }

    /// A temporary waypoint where the player stands.
    pub fn add_temporary(&mut self, here: &Here) {
        let n = self.waypoints.iter().filter(|w| w.kind == WpKind::Temporary).count() + 1;
        let (pos, dimension) = self.new_home(here.pos.map(|v| v.floor() as i32), &here.dimension);
        self.add_waypoint(Waypoint {
            name: format!("Temp {n}"),
            pos,
            dimension,
            color: 0xFFFF55,
            set: self.set.clone(),
            kind: WpKind::Temporary,
            ..Waypoint::default()
        });
    }

    /// The player is (not) dead, last seen at `here`: a deathpoint where
    /// they died, and old ones go when they reach them.
    pub fn track_death(&mut self, dead: bool, here: &Here) {
        let st = self.settings();
        if dead && !self.was_dead && st.deathpoints {
            if !st.keep_deathpoints {
                self.waypoints.retain(|w| w.kind != WpKind::Death);
                self.selected = None;
            }
            self.add_waypoint(Waypoint {
                name: "Death".to_owned(),
                pos: here.pos.map(|v| v.floor() as i32),
                dimension: here.dimension.clone(),
                color: 0xFF5555,
                set: self.set.clone(),
                kind: WpKind::Death,
                ..Waypoint::default()
            });
            self.persist();
        }
        self.was_dead = dead;
        if !dead && st.delete_reached {
            let near = |w: &Waypoint| {
                w.kind == WpKind::Death && w.dimension == here.dimension && distance(here.pos, centre(w)) < 3.0
            };
            if self.waypoints.iter().any(near) {
                self.waypoints.retain(|w| !near(w));
                self.selected = None;
                self.persist();
            }
        }
    }

    fn delete(&mut self, index: usize) {
        if self.confirm_delete != Some(index) {
            self.confirm_delete = Some(index);
            return;
        }
        self.confirm_delete = None;
        if index < self.waypoints.len() {
            self.waypoints.remove(index);
            self.persist();
        }
        self.selected = match self.selected {
            Some(s) if s == index => None,
            Some(s) if s > index => Some(s - 1),
            other => other,
        };
        // A form open on it from the map goes back there.
        if let Mode::Edit(e) = &self.mode
            && e.index == Some(index)
        {
            let back = e.back;
            self.leave_editor(back);
        }
    }

    /// Does what a click on `action` does.
    pub fn act(&mut self, action: Action, here: Option<&Here>) {
        if !matches!(action, Action::Delete(_)) {
            self.confirm_delete = None;
        }
        match action {
            Action::Opt(i) => {
                let mut st = self.settings();
                let next = OPTS[i].next(st.raw(i));
                st.put(i, next);
                // Biome colours and elevation palette are alternative map
                // colour layers. Keep their selection exclusive so the
                // toolbar never reports two competing active layers.
                if next == 1 && matches!(OPTS[i].key, "biome_map" | "cave_biome_map") {
                    if let Some(topo) = OPTS.iter().position(|opt| opt.key == "topography") {
                        st.put(topo, 0);
                    }
                } else if next == 1 && OPTS[i].key == "topography" {
                    for key in ["biome_map", "cave_biome_map"] {
                        if let Some(biome) = OPTS.iter().position(|opt| opt.key == key) {
                            st.put(biome, 0);
                        }
                    }
                }
                self.change_settings(st);
            }
            Action::Slide(i, rect) => {
                self.slider = Some((i, rect));
                self.slide();
            }
            Action::GoPage(page) => self.open_settings(page),
            Action::SubPage(n) => {
                if let Mode::Settings(v) = &mut self.mode {
                    v.sub = v.sub.saturating_add_signed(n as isize);
                }
            }
            Action::SettingsBack => self.settings_back(),
            Action::FocusSearch => {
                if let Mode::Settings(v) = &mut self.mode {
                    v.searching = true;
                }
            }
            Action::Select(i) => {
                self.selected = (self.selected != Some(i)).then_some(i);
            }
            Action::Teleport(i) => {
                if let Some(w) = self.waypoints.get(i)
                    && self.can_teleport
                {
                    let same = here.is_none_or(|h| h.dimension == w.dimension);
                    if self.settings().cross_dim_tp || same {
                        self.teleport = Some((w.dimension.clone(), w.pos));
                        self.close();
                    }
                }
            }
            Action::CycleFilter => {
                let at = Filter::ALL.iter().position(|f| *f == self.filter).unwrap_or(0);
                self.filter = Filter::ALL[(at + 1) % Filter::ALL.len()];
                self.scroll = 0;
            }
            Action::CycleSet => {
                let sets = self.sets();
                let at = sets.iter().position(|n| *n == self.set).unwrap_or(0);
                self.set = sets[(at + 1) % sets.len()].clone();
                self.selected = None;
                self.confirm_clear = false;
            }
            Action::NewSet => {
                let name = self.list_filter.trim().to_owned();
                self.set = if name.is_empty() { format!("Set {}", self.sets().len() + 1) } else { name };
                self.list_filter.clear();
                self.selected = None;
            }
            Action::ClearSet => {
                if std::mem::take(&mut self.confirm_clear) {
                    let set = self.set.clone();
                    self.waypoints.retain(|w| w.set != set);
                    self.selected = None;
                    self.persist();
                } else {
                    self.confirm_clear = true;
                }
            }
            Action::FocusFilter => self.filter_focus = true,
            Action::CycleMapDimension => {
                let next = next_dimension(&self.shown_dimension());
                self.show_dimension(next, here);
            }
            Action::ToggleAll => {
                let set = self.set.clone();
                let hide = self.waypoints.iter().any(|w| w.set == set && !w.hidden);
                for w in self.waypoints.iter_mut().filter(|w| w.set == set) {
                    w.hidden = hide;
                }
                self.persist();
            }
            Action::AddEdit => match self.selected {
                Some(i) => self.open_edit(i, Back::List),
                None => {
                    if let Some(here) = here {
                        self.open_create(here, Back::List, None);
                    }
                }
            },
            Action::CreateAtPointer => {
                let mouse = self.mouse;
                self.create_at_pointer(mouse, here, None);
            }
            Action::Share(i) => {
                if let Some(w) = self.waypoints.get(i) {
                    let [x, y, z] = w.pos;
                    self.say = Some(format!("[Waypoint] {} at {x} {y} {z} ({})", w.name, dimension_label(&w.dimension)));
                }
            }
            Action::Toggle(i) => {
                if let Some(w) = self.waypoints.get_mut(i) {
                    w.hidden = !w.hidden;
                    self.persist();
                }
            }
            Action::MapWaypoint(i) => self.open_edit(i, Back::Map),
            Action::Delete(i) => self.delete(i),
            Action::Close => self.close(),
            Action::ListBack => self.leave_list(),
            Action::PauseMenu => self.close_to_pause_menu(),
            Action::Save => self.save(),
            Action::Cancel => {
                if let Mode::Edit(e) = &self.mode {
                    let back = e.back;
                    self.leave_editor(back);
                }
            }
            Action::Focus(field) => {
                if let Mode::Edit(e) = &mut self.mode {
                    e.focus = field;
                }
            }
            Action::EraseChar => {
                if let Mode::Edit(e) = &mut self.mode {
                    let focus = e.focus;
                    if focus == Field::Name && e.suggested {
                        e.name.clear();
                    } else {
                        e.field(focus).pop();
                    }
                    e.suggested = false;
                    e.error = None;
                }
            }
            Action::ClearName => {
                if let Mode::Edit(e) = &mut self.mode {
                    e.name.clear();
                    e.focus = Field::Name;
                    e.suggested = false;
                    e.error = None;
                }
            }
            Action::Color(color) => {
                if let Mode::Edit(e) = &mut self.mode {
                    e.color = color;
                }
            }
            Action::CycleDimension => {
                if let Mode::Edit(e) = &mut self.mode {
                    e.dimension = next_dimension(&e.dimension).to_owned();
                }
            }
            Action::ToggleHidden => {
                if let Mode::Edit(e) = &mut self.mode {
                    e.hidden = !e.hidden;
                }
            }
            Action::Here => {
                if let (Mode::Edit(e), Some(here)) = (&mut self.mode, here) {
                    e.coords = here.pos.map(|v| (v.floor() as i32).to_string());
                    e.dimension = here.dimension.clone();
                    e.error = None;
                }
            }
            Action::OpenList => self.open_list(None),
            Action::CycleMapMode => {
                let mut st = self.settings();
                let at = MapMode::ALL.iter().position(|m| *m == st.mode).unwrap_or(0);
                st.mode = MapMode::ALL[(at + 1) % MapMode::ALL.len()];
                self.change_settings(st);
            }
            Action::LayerStep(n) => {
                let mut st = self.settings();
                st.layer_y = (st.layer_y + n).clamp(-2048, 2048);
                self.change_settings(st);
            }
            Action::Centre => {
                self.map.follow = true;
                if let Some(h) = here {
                    self.centre_on(h);
                }
            }
            Action::ZoomIn => {
                let size = self.screen_size;
                self.map.zoom(1.0, [size[0] / 2.0, size[1] / 2.0], size);
            }
            Action::ZoomOut => {
                let size = self.screen_size;
                self.map.zoom(-1.0, [size[0] / 2.0, size[1] / 2.0], size);
            }
            Action::ShareDownload => self.tell = Some(self.answer_share(true)),
            Action::ShareNever => self.tell = Some(self.answer_share(false)),
            Action::ShareLater => self.share_later = true,
            Action::ToggleDraw => {
                self.end_stroke();
                self.draw.on = !self.draw.on;
            }
            Action::DrawColor => self.draw.color = (self.draw.color + 1) % DRAW_COLORS.len(),
            Action::UndoStroke => {
                if self.sheet().and_then(Vec::pop).is_some() {
                    self.save_sheet();
                }
            }
        }
    }

    /// Whether this server's map is to be downloaded (asked first).
    pub fn share_wanted(&self) -> bool {
        self.share_answer == Some(true)
    }

    /// Whether the world map asks about the server's offer now.
    pub fn share_asks(&self) -> bool {
        self.share_link.offered && self.share_answer.is_none() && !self.share_later && self.settings().server_map
    }

    /// Download this server's map (or never), kept for the next time.
    /// What to say back.
    pub fn answer_share(&mut self, yes: bool) -> String {
        let (Some(dir), Some(key)) = (self.dir.clone(), self.world.clone()) else {
            return "JourneyMap: join a server first".into();
        };
        self.share_answer = Some(yes);
        // A changed answer starts a fresh request. In particular, refusing
        // and later accepting again must not leave hello_for latched to the
        // previous session and silently prevent a new catch-up.
        self.maps.shared.hello_for = None;
        if !yes {
            // What already came is kept; what was on its way isn't taken.
            self.maps.shared.inbox.clear();
        }
        let text = if yes { "on" } else { "off" };
        let _ = std::fs::create_dir_all(&dir).and_then(|()| write_whole(&dir.join(download_file(&key)), text.as_bytes()));
        if yes {
            "JourneyMap: downloading this server's map (/atlas download never to stop)".into()
        } else {
            "JourneyMap: this server's map won't be downloaded (/atlas download to change that)".into()
        }
    }

    /// A line for the player's own chat: an answer's, else once an offer
    /// the one pointing to the world map's question.
    pub fn take_share_hint(&mut self) -> Option<String> {
        if let Some(line) = self.tell.take() {
            return Some(line);
        }
        if !self.share_asks() || std::mem::replace(&mut self.share_told, true) {
            return None;
        }
        Some("JourneyMap: this server shares its map. Open the world map (M) to download it.".into())
    }

    /// The world map's question about the server's map, centred near the top.
    fn draw_share_ask(&self, out: &mut Out<'_>, size: [f32; 2]) {
        let line = "This server shares its map. Download it into yours?";
        let w = (out.width(line) + 16.0).max(240.0).min(size[0] - 8.0);
        let (x, y) = (((size[0] - w) / 2.0).round(), 28.0);
        out.boxed([x, y, w, 40.0], PANEL_EDGE, PANEL);
        let tw = out.width(line);
        out.text(line, [(size[0] - tw) / 2.0, y + 5.0], INK);
        let buttons = [("Download", Action::ShareDownload), ("Not now", Action::ShareLater), ("Never", Action::ShareNever)];
        let widths: Vec<f32> = buttons.iter().map(|(l, _)| out.width(l) + 12.0).collect();
        let total: f32 = widths.iter().sum::<f32>() + 6.0 * (buttons.len() - 1) as f32;
        let mut bx = ((size[0] - total) / 2.0).round();
        for ((label, action), bw) in buttons.into_iter().zip(widths) {
            out.button([bx, y + 20.0, bw, 14.0], label, action, false);
            bx += bw + 6.0;
        }
    }

    /// The map folder of the dimension the world map shows.
    fn shown_dir(&self) -> Option<PathBuf> {
        Some(map_dir(self.dir.as_ref()?, self.world.as_ref()?, &self.shown_dimension()))
    }

    /// The lines of the dimension the world map shows, read the first time.
    fn sheet(&mut self) -> Option<&mut Vec<Stroke>> {
        let dir = self.shown_dir()?;
        let sheet = self.draw.sheets.entry(dir).or_insert_with_key(|dir| {
            std::fs::read_to_string(dir.join(DRAWINGS_FILE)).map(|t| decode_drawings(&t)).unwrap_or_default()
        });
        Some(sheet)
    }

    /// The shown dimension's lines written whole (none left: no file).
    fn save_sheet(&mut self) {
        let Some(dir) = self.shown_dir() else {
            return;
        };
        let Some(sheet) = self.draw.sheets.get(&dir) else {
            return;
        };
        let file = dir.join(DRAWINGS_FILE);
        if sheet.is_empty() {
            let _ = std::fs::remove_file(file);
        } else if std::fs::create_dir_all(&dir).is_ok() {
            let _ = write_whole(&file, encode_drawings(sheet).as_bytes());
        }
    }

    /// The block under the pointer goes on the line being drawn, when it's
    /// far enough on from the last.
    fn extend_stroke(&mut self) {
        let size = self.screen_size;
        let [x, z] = self.map.world(self.mouse, size);
        let block = [x.floor() as i32, z.floor() as i32];
        let Some(stroke) = &mut self.draw.stroke else {
            return;
        };
        if let Some(&[lx, lz]) = stroke.points.last() {
            let last = self.map.screen(f64::from(lx) + 0.5, f64::from(lz) + 0.5, size);
            let far = (last[0] - self.mouse[0]).hypot(last[1] - self.mouse[1]);
            if [lx, lz] == block || far < POINT_STEP || stroke.points.len() >= STROKE_POINTS {
                return;
            }
        }
        stroke.points.push(block);
    }

    /// The line being drawn is done: kept with the rest and written.
    fn end_stroke(&mut self) {
        let Some(stroke) = self.draw.stroke.take() else {
            return;
        };
        let Some(sheet) = self.sheet() else {
            return;
        };
        if sheet.len() >= STROKES_MAX {
            sheet.remove(0);
        }
        sheet.push(stroke);
        self.save_sheet();
    }

    /// The lines under the pointer off.
    fn erase_at_pointer(&mut self) {
        let (size, mouse, map) = (self.screen_size, self.mouse, self.map.clone());
        let Some(sheet) = self.sheet() else {
            return;
        };
        let before = sheet.len();
        let at = |p: &[i32; 2]| map.screen(f64::from(p[0]) + 0.5, f64::from(p[1]) + 0.5, size);
        sheet.retain(|s| {
            let first = at(&s.points[0]);
            let near = s.points.len() == 1 && (first[0] - mouse[0]).hypot(first[1] - mouse[1]) <= ERASE_REACH;
            !(near || s.points.windows(2).any(|w| segment_distance(mouse, at(&w[0]), at(&w[1])) <= ERASE_REACH))
        });
        if sheet.len() != before {
            self.save_sheet();
        }
    }

    /// The shown dimension's lines and the one being drawn, over the map.
    fn draw_lines(&mut self, out: &mut Out<'_>, size: [f32; 2]) {
        let map = self.map.clone();
        let current = self.draw.stroke.clone();
        let Some(sheet) = self.sheet() else {
            return;
        };
        let half = LINE_WIDTH / 2.0;
        for stroke in sheet.iter().chain(current.as_ref()) {
            let mut last: Option<[f32; 2]> = None;
            for p in &stroke.points {
                let at = map.screen(f64::from(p[0]) + 0.5, f64::from(p[1]) + 0.5, size);
                match last {
                    // Points closer than a pixel are drawn as one.
                    Some(l) if (at[0] - l[0]).abs() + (at[1] - l[1]).abs() < 1.0 => continue,
                    Some(l) => {
                        let off = |q: [f32; 2]| q[0] < -8.0 || q[1] < -8.0 || q[0] > size[0] + 8.0 || q[1] > size[1] + 8.0;
                        if !(off(l) && off(at)) {
                            let len = (at[0] - l[0]).hypot(at[1] - l[1]);
                            let n = [-(at[1] - l[1]) / len * half, (at[0] - l[0]) / len * half];
                            out.draws.push(Draw::Quad(
                                [[l[0] + n[0], l[1] + n[1]], [at[0] + n[0], at[1] + n[1]], [at[0] - n[0], at[1] - n[1]], [l[0] - n[0], l[1] - n[1]]],
                                stroke.color,
                            ));
                            // The joint, so turns have no gaps.
                            out.fill([at[0] - half, at[1] - half, LINE_WIDTH, LINE_WIDTH], stroke.color);
                        }
                    }
                    None => out.fill([at[0] - half, at[1] - half, LINE_WIDTH, LINE_WIDTH], stroke.color),
                }
                last = Some(at);
            }
        }
    }

    /// A key pressed over the mod's screen (all of them are the mod's).
    /// `keys` are the player's map, create, list and settings keys.
    pub fn key(&mut self, key: &str, shift: bool, here: Option<&Here>, keys: [&str; 4]) {
        self.key_with_controls(key, shift, here, keys, [DEFAULT_PAN_UP, DEFAULT_PAN_DOWN, DEFAULT_PAN_LEFT, DEFAULT_PAN_RIGHT, DEFAULT_WORLD_ZOOM_IN, DEFAULT_WORLD_ZOOM_OUT, DEFAULT_CENTRE, DEFAULT_DRAW, DEFAULT_UNDO, DEFAULT_TELEPORT]);
    }

    pub fn key_with_controls(&mut self, key: &str, shift: bool, here: Option<&Here>, keys: [&str; 4], controls: [&str; 10]) {
        let [map_key, create_key, list_key, settings_key] = keys;
        let [pan_up, pan_down, pan_left, pan_right, world_zoom_in, world_zoom_out, centre_key, draw_key, undo_key, teleport_key] = controls;
        match &mut self.mode {
            Mode::Closed => {}
            Mode::Settings(v) => match key {
                "key.keyboard.escape" => self.settings_back(),
                "key.keyboard.backspace" if v.searching => {
                    v.search.pop();
                    v.sub = 0;
                }
                k if k == settings_key && !v.searching => self.settings_back(),
                _ => {}
            },
            Mode::List if self.filter_focus => match key {
                "key.keyboard.escape" | "key.keyboard.enter" => self.filter_focus = false,
                "key.keyboard.backspace" => {
                    self.list_filter.pop();
                }
                _ => {}
            },
            Mode::List => match key {
                "key.keyboard.escape" => self.leave_list(),
                k if k == teleport_key => {
                    if let Some(i) = self.selected {
                        self.act(Action::Teleport(i), here);
                    }
                }
                k if k == pan_up => self.scroll = self.scroll.saturating_sub(1),
                k if k == pan_down => self.scroll += 1,
                k if k == list_key => self.leave_list(),
                k if k == map_key => self.open_map(here, key_char(k)),
                k if k == create_key => {
                    if let Some(here) = here {
                        self.open_create(here, Back::List, key_char(k));
                    }
                }
                _ => {}
            },
            Mode::Map => {
                let size = self.screen_size;
                let pan = 32.0;
                match key {
                    "key.keyboard.escape" => self.close_to_pause_menu(),
                    k if k == pan_up => self.map.pan([0.0, pan]),
                    k if k == pan_down => self.map.pan([0.0, -pan]),
                    k if k == pan_left => self.map.pan([pan, 0.0]),
                    k if k == pan_right => self.map.pan([-pan, 0.0]),
                    k if k == world_zoom_in => {
                        self.map.zoom(1.0, [size[0] / 2.0, size[1] / 2.0], size);
                    }
                    k if k == world_zoom_out => {
                        self.map.zoom(-1.0, [size[0] / 2.0, size[1] / 2.0], size);
                    }
                    k if k == centre_key => self.act(Action::Centre, here),
                    k if k == map_key => self.close(),
                    k if k == list_key => self.open_list(key_char(k)),
                    // A new waypoint where the pointer is.
                    k if k == create_key => {
                        let mouse = self.mouse;
                        self.create_at_pointer(mouse, here, key_char(k));
                    }
                    k if k == draw_key => self.act(Action::ToggleDraw, here),
                    k if k == undo_key && self.draw.on => self.act(Action::UndoStroke, here),
                    _ => {}
                }
            }
            Mode::Edit(editor) => match key {
                "key.keyboard.escape" => {
                    let back = editor.back;
                    self.leave_editor(back);
                }
                "key.keyboard.enter" | "key.keyboard.keypad.enter" => self.save(),
                "key.keyboard.tab" => editor.focus = editor.focus.step(shift),
                "key.keyboard.up" => editor.focus = editor.focus.step(true),
                "key.keyboard.down" => editor.focus = editor.focus.step(false),
                "key.keyboard.backspace" => {
                    let focus = editor.focus;
                    if focus == Field::Name && editor.suggested {
                        editor.name.clear();
                    } else {
                        editor.field(focus).pop();
                    }
                    editor.suggested = false;
                    editor.error = None;
                }
                "key.keyboard.delete" => {
                    let focus = editor.focus;
                    editor.field(focus).clear();
                    editor.error = None;
                }
                _ => {}
            },
        }
    }

    /// A character typed over the mod's screen.
    pub fn char_typed(&mut self, c: char) {
        if let Some(skip) = self.skip_char.take()
            && skip.eq_ignore_ascii_case(&c)
        {
            return;
        }
        if self.mode == Mode::List {
            if self.filter_focus && !c.is_control() && self.list_filter.chars().count() < NAME_MAX {
                self.list_filter.push(c);
                self.scroll = 0;
            }
            return;
        }
        if let Mode::Settings(v) = &mut self.mode {
            if v.searching && !c.is_control() && v.search.chars().count() < NAME_MAX {
                v.search.push(c);
                v.sub = 0;
            }
            return;
        }
        let Mode::Edit(editor) = &mut self.mode else {
            return;
        };
        let focus = editor.focus;
        if focus == Field::Name && std::mem::take(&mut editor.suggested) {
            editor.name.clear();
        }
        let field = editor.field(focus);
        let ok = match focus {
            Field::Name => field.chars().count() < NAME_MAX && !c.is_control(),
            _ => {
                field.len() < COORD_MAX && (c.is_ascii_digit() || (c == '-' && field.is_empty()))
            }
        };
        if ok {
            field.push(c);
            editor.error = None;
        }
    }

    /// The wheel over the mod's screen: the list scrolls a row a notch, the
    /// map zooms round the pointer.
    pub fn scroll_by(&mut self, steps: f64, mouse: [f32; 2]) {
        if self.mode == Mode::Map {
            let size = self.screen_size;
            self.map.zoom(steps, mouse, size);
            return;
        }
        if matches!(self.mode, Mode::Settings(_)) {
            self.act(Action::SubPage(if steps > 0.0 { -1 } else { 1 }), None);
            return;
        }
        if steps > 0.0 {
            self.scroll = self.scroll.saturating_sub(1);
        } else if steps < 0.0 {
            self.scroll += 1;
        }
    }

    /// A mouse button went down on the mod's screen at `mouse`, over
    /// `widgets` (this frame's).
    pub fn press(&mut self, button: i32, mouse: [f32; 2], widgets: &[Widget], here: Option<&Here>) {
        self.mouse = mouse;
        // Drawing goes over waypoints' markers.
        let hit = hit(widgets, mouse).filter(|a| !(self.draw.on && matches!(a, Action::MapWaypoint(_))));
        if let Some(action) = hit {
            if button == 0 {
                self.act(action, here);
            }
            return;
        }
        if self.mode != Mode::Map {
            return;
        }
        if self.draw.on {
            match button {
                0 => {
                    let color = DRAW_COLORS[self.draw.color % DRAW_COLORS.len()].0;
                    self.draw.stroke = Some(Stroke { color, points: Vec::new() });
                    self.extend_stroke();
                }
                1 => {
                    self.draw.erasing = true;
                    self.erase_at_pointer();
                }
                _ => {}
            }
            return;
        }
        match button {
            0 => {
                self.map.dragging = true;
                self.map.dragged = 0.0;
            }
            1 => self.create_at_pointer(mouse, here, None),
            _ => {}
        }
    }

    /// The chat line asked for, once.
    pub fn take_say(&mut self) -> Option<String> {
        self.say.take()
    }

    /// The teleport asked for, once: `/execute in <dimension> run tp @s x y z`.
    pub fn take_teleport(&mut self) -> Option<String> {
        let (dimension, [x, y, z]) = self.teleport.take()?;
        Some(format!("/execute in {dimension} run tp @s {x}.5 {y} {z}.5"))
    }

    /// The dots on the level the maps show: on the surface, entities no
    /// more than a few blocks under the ground the map shows where they
    /// are; in a cut, those inside its band.
    pub fn visible_dots(&mut self, dots: Vec<Dot>, player_y: f64) -> Vec<Dot> {
        let st = self.settings();
        let cut = self.cut;
        let store = self.maps.store(cut);
        dots.into_iter()
            .filter(|d| match d.kind {
                DotKind::Player => st.show_players,
                DotKind::Mob => st.show_mobs,
                DotKind::Item => st.show_items,
                DotKind::Other => st.show_others,
            })
            .filter(|d| st.height_limit == 0 || (d.pos[1] - player_y).abs() <= f64::from(st.height_limit))
            .filter(|d| {
                let y = d.pos[1];
                match cut {
                    Cut::Below(top) => {
                        let top = f64::from(top);
                        y <= top + 2.0 && y >= top - f64::from(st.cave_depth) - 8.0
                    }
                    Cut::Surface => match store.column(d.pos[0].floor() as i32, d.pos[2].floor() as i32) {
                        Some((c, h, ..)) if c & KIND != 0 => y >= f64::from(h) - 3.0,
                        _ => (y - player_y).abs() <= 24.0,
                    },
                }
            })
            .collect()
    }

    /// Whether the world map shows (alone, or under a form opened from it).
    pub fn map_visible(&self) -> bool {
        match &self.mode {
            Mode::Map => true,
            Mode::Edit(e) => e.back == Back::Map,
            _ => false,
        }
    }

    /// The world map's centre on the player, where they would be in the
    /// dimension it shows (the End and the rest: where it already looks).
    fn centre_on(&mut self, h: &Here) {
        if let Some(at) = convert(h.pos, &h.dimension, &self.shown_dimension()) {
            self.map.centre = [at[0], at[2]];
        }
    }

    /// Where the minimap is: the player, or where they would be in the
    /// other dimension the world map shows (XaeroPlus's switching), when it
    /// follows the map.
    pub fn mini_here(&self, here: &Here) -> Option<Here> {
        let to = self.map_shown.as_ref().filter(|_| self.settings().mini_follows)?;
        // The End and the rest aren't scaled: the same place.
        // Do not display the player's coordinates in an unrelated dimension
        // when no safe coordinate transform is known.
        let pos = convert(here.pos, &here.dimension, to)?;
        Some(Here { pos, dimension: to.clone(), yaw: here.yaw })
    }

    /// The dimension key: both maps go on to the next dimension's map (the
    /// player's own follows them again). What to say.
    pub fn switch_dimension(&mut self, here: &Here) -> String {
        let to = next_dimension(&self.shown_dimension());
        self.show_dimension(to, Some(here));
        self.mini_key = None;
        format!("JourneyMap: the maps show {}", dimension_label(&self.shown_dimension()))
    }

    /// The dimension the world map shows.
    pub fn shown_dimension(&self) -> String {
        self.map_shown.clone().or_else(|| self.map_dimension.clone()).unwrap_or_else(|| OVERWORLD.to_owned())
    }

    /// The cut the world map shows: the player's, or the other
    /// dimension's fullest.
    pub fn map_cut(&self) -> Cut {
        if self.map_shown.is_some() { self.other_cut } else { self.cut }
    }

    /// The maps of the dimension the world map shows.
    fn view_maps(&mut self) -> &mut Maps {
        if self.map_shown.is_some() { &mut self.other_maps } else { &mut self.maps }
    }

    /// The world map shows dimension `to` (the player's own: follows them
    /// again), centred where the player would be there.
    pub fn show_dimension(&mut self, to: &str, here: Option<&Here>) {
        let own = self.map_dimension.clone().unwrap_or_else(|| OVERWORLD.to_owned());
        let from = self.shown_dimension();
        if to == from {
            return;
        }
        if to == own {
            self.map_shown = None;
            self.other_maps.open(None);
            self.map.follow = true;
        } else {
            let dir = match (&self.dir, &self.world) {
                (Some(d), Some(w)) => Some(map_dir(d, w, to)),
                _ => None,
            };
            self.other_maps.open(dir);
            self.other_cut = self.other_maps.fullest_cut();
            self.map_shown = Some(to.to_owned());
            self.map.follow = false;
            let player = here.map_or([self.map.centre[0], 64.0, self.map.centre[1]], |h| h.pos);
            // Unsupported dimension conversions must not silently jump the
            // map to world origin. Keep its last meaningful centre instead.
            if let Some(at) = convert(player, &own, to) {
                self.map.centre = [at[0], at[2]];
            }
        }
        // Images are keyed by cut and place, not dimension.
        self.images.clear();
    }

    /// A number that changes when what world map image `key` shows does.
    pub fn tile_stamp(&mut self, key: TileKey) -> u64 {
        let [x0, z0, x1, z1] = key.blocks();
        let sky = self.shading(key.cut).sky.to_bits();
        let store = self.view_maps().store(key.cut);
        // Looking up a stamp must never spend the frame's region-read budget.
        // Otherwise the stamp pass loads the regions first and leaves no reads
        // for compose_tile, so distant tiles stay partial and are redrawn blank.
        let budget = store.view_budget.take();
        store.view_budget = Some(0);
        let stamp = store.view_stamp(x0, z0, x1, z1);
        store.view_budget = budget;
        let settings = self.settings();
        let biome_enabled = biome_layer_enabled(&settings, key.cut);
        let biome_revision = if biome_enabled {
            self.view_maps().biome_revision(key.cut)
        } else {
            0
        };
        stamp ^ (u64::from(sky) << 40) ^ biome_revision.rotate_left(17) ^ u64::from(biome_enabled)
    }

    /// The day time `ticks` now, None where there is no sky (or no clock):
    /// the maps are shaded again when the sky's light changes.
    pub fn set_day_time(&mut self, ticks: Option<i64>) {
        let sky = ticks.map_or(15.0, sky_light);
        if sky != self.sky {
            self.sky = sky;
            self.shade_cache.clear();
            self.mini_key = None;
        }
    }

    /// Current sky brightness for every map cut. Captured per-column sky
    /// propagation determines how much of this reaches caves and overhangs.
    pub fn shading(&self, cut: Cut) -> Shading {
        let settings = self.settings();
        // Forced Day/Night applies to the surface palette only. Cave and
        // height cuts retain the live world brightness so their captured
        // per-column skylight can still distinguish open shafts from sealed
        // underground terrain.
        let sky = if cut == Cut::Surface {
            match settings.map_light { 1 => 15.0, 2 => 0.0, _ => self.sky }
        } else {
            self.sky
        };
        Shading { sky, ..settings.shading() }
    }

    /// A new frame of the world map's images: its few region reads again.
    pub fn begin_map_frame(&mut self) {
        let cut = self.map_cut();
        self.view_maps().store(cut).view_budget = Some(MAP_READS);
    }

    /// World map image `key`, 128 x 128 RGBA, and whether it is whole (no
    /// region of it left to read on a later frame: it is made again then).
    pub fn compose_tile(&mut self, key: TileKey) -> (Vec<u8>, bool) {
        let mut out = Vec::new();
        let mut kinds = Vec::new();
        let how = self.shading(key.cut);
        let settings = self.settings();
        let biome_map = biome_layer_enabled(&settings, key.cut);
        let base_complete = {
            let store = self.view_maps().store(key.cut);
            store.view_short = false;
            // Retain the surface kind even when biome colours are disabled:
            // the independent Water Layer must not trigger another world scan.
            compose_map_tile_with_kinds(store, key, how, &mut out, Some(&mut kinds));
            !std::mem::take(&mut store.view_short)
        };
        if biome_map {
            let n = 1i32 << key.level;
            let [x0, z0, ..] = key.blocks();
            let biomes = self.view_maps();
            // A 128 px map tile normally touches at most 8x8 biome chunks.
            // Load/touch each 256-column biome tile once, not once per pixel.
            let mut biome_tiles: HashMap<(i32, i32), Option<BiomeTile>> = HashMap::new();
            for j in 0..MAP_TEXELS {
                for i in 0..MAP_TEXELS {
                    let pixel = (j * MAP_TEXELS + i) as usize;
                    let offset = pixel * 4;
                    if out[offset + 3] == 0 { continue; }
                    let x = x0 + i * n + n / 2;
                    let z = z0 + j * n + n / 2;
                    let chunk = (x.div_euclid(16), z.div_euclid(16));
                    if !biome_tiles.contains_key(&chunk) {
                        let tile = biomes.biome_tile(key.cut, chunk);
                        biome_tiles.insert(chunk, tile);
                    }
                    let Some(tile) = biome_tiles.get(&chunk).and_then(Option::as_ref) else { continue; };
                    let index = (z.rem_euclid(16) * 16 + x.rem_euclid(16)) as usize;
                    let colour = match kinds[pixel] {
                        2 => tile.water[index],
                        3 => tile.foliage[index],
                        _ => tile.grass[index],
                    };
                    let [r, g, b] = [(colour >> 16) as u8, (colour >> 8) as u8, colour as u8];
                    // Preserve the terrain's existing light/relief contrast
                    // while replacing its hue with the world's biome tint.
                    let old_luma = (u16::from(out[offset]) * 54
                        + u16::from(out[offset + 1]) * 183
                        + u16::from(out[offset + 2]) * 19) / 256;
                    let shade = (old_luma as f32 / 144.0).clamp(0.38, 1.35);
                    out[offset] = (f32::from(r) * shade).clamp(0.0, 255.0) as u8;
                    out[offset + 1] = (f32::from(g) * shade).clamp(0.0, 255.0) as u8;
                    out[offset + 2] = (f32::from(b) * shade).clamp(0.0, 255.0) as u8;
                }
            }
        }
        if self.settings().light_overlay {
            let level = self.settings().light_level;
            let n = 1i32 << key.level;
            let [x0, z0, ..] = key.blocks();
            let store = self.view_maps().store(key.cut);
            let far = key.level >= OVERVIEW_LEVEL;
            for j in 0..MAP_TEXELS {
                for i in 0..MAP_TEXELS {
                    let offset = ((j * MAP_TEXELS + i) * 4) as usize;
                    if out[offset + 3] == 0 { continue; }
                    let (x, z) = (x0 + i * n + n / 2, z0 + j * n + n / 2);
                    let column = if far {
                        store.overview_area_column(x, z, n)
                    } else {
                        store.view_column(x, z)
                    };
                    let Some((color, _, _, packed_light)) = column else { continue; };
                    if light_overlay_dark(color, packed_light, level) {
                        tint(&mut out, offset, [230, 30, 30]);
                    }
                }
            }
        }
        // Water is an independently switchable map layer. Its kind is already
        // present in the terrain tile, so toggling it never re-scans chunks.
        if !settings.show_water {
            for (pixel, kind) in kinds.iter().enumerate() {
                if *kind == 2 {
                    let alpha = pixel * 4 + 3;
                    if alpha < out.len() { out[alpha] = 0; }
                }
            }
        }
        // Layer reads above can consume the remaining per-frame region budget.
        // Do not cache a partially overlaid image as complete: the next frame
        // must retry it after the missing regions become available.
        let overlays_complete = {
            let store = self.view_maps().store(key.cut);
            !std::mem::take(&mut store.view_short)
        };
        (out, base_complete && overlays_complete)
    }

    /// The block under the world map's GUI pixel `at`: x, the height the
    /// map shows there (a block above its floor), z.
    pub fn map_block(&mut self, at: [f32; 2], here: Option<&Here>) -> [i32; 3] {
        let [x, z] = self.map.world(at, self.screen_size);
        let (x, z) = (x.floor() as i32, z.floor() as i32);
        let cut = self.map_cut();
        let y = self
            .view_maps()
            .store(cut)
            .column(x, z)
            .filter(|c| c.0 & KIND != 0)
            .map(|c| i32::from(c.1) + 1)
            .or_else(|| here.map(|h| h.pos[1].floor() as i32))
            .unwrap_or(64);
        [x, y, z]
    }

    /// The create form for the block under the world map's pointer.
    fn create_at_pointer(&mut self, at: [f32; 2], here: Option<&Here>, skip: Option<char>) {
        if here.is_none() {
            return;
        }
        let dimension = self.shown_dimension();
        let block = self.map_block(at, here);
        self.open_create_at(block, &dimension, Back::Map, skip);
    }

    pub fn release(&mut self, button: i32) {
        if button == 0 {
            self.map.dragging = false;
            self.slider = None;
            self.end_stroke();
        }
        if button == 1 {
            self.draw.erasing = false;
        }
    }

    /// The pointer moved `delta` with a button held, to `mouse`.
    pub fn drag(&mut self, button: i32, delta: [f32; 2], mouse: [f32; 2]) -> bool {
        if button == 0 && self.slider.is_some() {
            self.mouse[0] += delta[0];
            self.mouse[1] += delta[1];
            self.slide();
            return true;
        }
        if self.mode == Mode::Map && ((button == 0 && self.draw.stroke.is_some()) || (button == 1 && self.draw.erasing)) {
            self.mouse = mouse;
            if button == 0 {
                self.extend_stroke();
            } else {
                self.erase_at_pointer();
            }
            return true;
        }
        if self.mode != Mode::Map || button != 0 || !self.map.dragging {
            return false;
        }
        self.mouse = mouse;
        self.map.dragged += delta[0].abs() + delta[1].abs();
        self.map.pan(delta);
        true
    }

    /// The labels of this dimension's visible waypoints, far ones first so
    /// near ones draw over them.
    /// Distances are from the player's feet (`player`), as the list shows them.
    pub fn labels(
        &self,
        camera: Camera,
        player: [f64; 3],
        dimension: &str,
        size: [f32; 2],
        measure: &dyn Fn(&str) -> f32,
    ) -> Vec<Draw> {
        let st = self.settings();
        if !st.labels {
            return Vec::new();
        }
        let view = basis(camera.yaw, camera.pitch);
        let mut shown: Vec<(f64, [f32; 2], &Waypoint, [f64; 3])> = self
            .waypoints
            .iter()
            .filter(|w| self.shows(w))
            .filter_map(|w| {
                let spot = self.spot(w, dimension)?;
                let d = distance(player, spot);
                if d < f64::from(st.min_render) || (st.max_render > 0 && d > f64::from(st.max_render)) {
                    return None;
                }
                let at = project(camera.pos, view, camera.fov, spot, size)?;
                let on_screen = at[0] >= 0.0 && at[0] <= size[0] && at[1] >= 0.0 && at[1] <= size[1];
                on_screen.then_some((d, at, w, spot))
            })
            .collect();
        shown.sort_by(|a, b| b.0.total_cmp(&a.0));
        let mut draws = self.beacons(camera, view, player, dimension, size);
        for (d, [x, y], w, spot) in shown {
            // As Xaero's: a see-through square of its colour with its
            // letter, its name small under it, and its distance while it is
            // looked at, placed to the sub-pixel so they glide as the view
            // turns.
            let alpha = st.world_opacity.clamp(0, 100) as u32 * 255 / 100;
            let a = |v: u32| (v * alpha / 255) << 24;
            let half = 4.5 * st.icon_scale;
            let color = w.color & RGB;
            draws.push(Draw::Fill([x - half - 0.5, y - half - 0.5, half * 2.0 + 1.0, half * 2.0 + 1.0], a(0x70)));
            draws.push(Draw::Fill([x - half, y - half, half * 2.0, half * 2.0], a(0xD0) | color));
            let letter = initial(&w.name);
            let ls = st.icon_scale * 0.9;
            let lw = measure(&letter) * ls;
            draws.push(Draw::Label(letter, [x - lw / 2.0 + 0.4, y - 3.6 * ls], a(0xFF) | ink_on(color), ls, false));

            let looking = {
                let to = sub(spot, camera.pos);
                let flat = (to[0] * to[0] + to[2] * to[2]).sqrt().max(1e-6);
                let yaw_to = (-to[0]).atan2(to[2]).to_degrees();
                let pitch_to = (-to[1]).atan2(flat).to_degrees();
                let dy = (yaw_to - f64::from(camera.yaw) + 540.0).rem_euclid(360.0) - 180.0;
                let dp = pitch_to - f64::from(camera.pitch);
                dy.abs() <= f64::from(st.angle_h) && dp.abs() <= f64::from(st.angle_v)
            };
            let show_distance = st.distance_mode == 2 || (st.distance_mode == 1 && looking);
            let mut lines = vec![(w.name.clone(), st.name_scale)];
            if show_distance {
                lines.push((distance_text(d, st.km_at, st.precision), st.distance_scale));
                if !st.name_above {
                    lines.reverse();
                }
            }
            let mut top = y + half + 2.0;
            for (line, scale) in lines {
                let tw = measure(&line) * scale;
                let h = 8.0 * scale + 2.0;
                draws.push(Draw::Fill([x - tw / 2.0 - 2.0, top - 1.0, tw + 4.0, h], a(0x50)));
                draws.push(Draw::Label(line, [x - tw / 2.0, top], a(0xF0) | 0xFF_FFFF, scale, false));
                top += h + 0.5;
            }
        }
        draws
    }

    /// XaeroPlus's waypoint beacons: a beam of each waypoint's colour from
    /// it up to the top of the world, far ones first, seen through walls as
    /// the labels are. They keep at least a pixel and a half across, so a
    /// far one still shows.
    fn beacons(
        &self,
        camera: Camera,
        view: ([f64; 3], [f64; 3], [f64; 3]),
        player: [f64; 3],
        dimension: &str,
        size: [f32; 2],
    ) -> Vec<Draw> {
        let st = self.settings();
        let mut draws = Vec::new();
        if !st.beacons || size[1] <= 0.0 {
            return draws;
        }
        let top = world_top(dimension);
        let mut beams: Vec<(f64, [f64; 3], u32)> = self
            .waypoints
            .iter()
            .filter(|w| self.shows(w))
            .filter_map(|w| {
                let spot = self.spot(w, dimension)?;
                let flat = ((spot[0] - player[0]).powi(2) + (spot[2] - player[2]).powi(2)).sqrt();
                let far = distance(player, spot);
                let shown = far >= f64::from(st.beacon_min)
                    && far >= f64::from(st.min_render)
                    && (st.max_render == 0 || far <= f64::from(st.max_render));
                (shown && spot[1] < top).then_some((flat, spot, w.color & RGB))
            })
            .collect();
        beams.sort_by(|a, b| b.0.total_cmp(&a.0));
        let (f, _, _) = view;
        let px_per = f64::from(size[1]) / 2.0 / (f64::from(camera.fov).to_radians() / 2.0).tan();
        let alpha = st.world_opacity.clamp(0, 100) as u32;
        for (_, spot, color) in beams {
            // The beam's middle line, clipped to what is in front of the camera.
            let mut a = [spot[0], spot[1], spot[2]];
            let mut b = [spot[0], top, spot[2]];
            let (za, zb) = (dot(sub(a, camera.pos), f), dot(sub(b, camera.pos), f));
            const NEAR: f64 = 0.1;
            if za < NEAR && zb < NEAR {
                continue;
            }
            let cut = |p: [f64; 3], q: [f64; 3], zp: f64, zq: f64| {
                let t = (NEAR - zp) / (zq - zp);
                [p[0], p[1] + (q[1] - p[1]) * t, p[2]]
            };
            if za < NEAR {
                a = cut(a, b, za, zb);
            } else if zb < NEAR {
                b = cut(b, a, zb, za);
            }
            let (Some(pa), Some(pb)) = (project(camera.pos, view, camera.fov, a, size), project(camera.pos, view, camera.fov, b, size))
            else {
                continue;
            };
            let along = [pb[0] - pa[0], pb[1] - pa[1]];
            let len = (along[0] * along[0] + along[1] * along[1]).sqrt();
            if len < 0.5 {
                continue;
            }
            let side = [-along[1] / len, along[0] / len];
            let width = |p: [f64; 3]| (0.2 * px_per / dot(sub(p, camera.pos), f).max(NEAR)) as f32;
            for (k, opacity) in [(1.0, 0x40), (0.4, 0x90)] {
                let wa = (width(a) * k).max(0.75 * k + 0.25);
                let wb = (width(b) * k).max(0.75 * k + 0.25);
                let argb = (opacity * alpha / 100) << 24 | color;
                draws.push(Draw::Quad(
                    [
                        [pa[0] - side[0] * wa, pa[1] - side[1] * wa],
                        [pa[0] + side[0] * wa, pa[1] + side[1] * wa],
                        [pb[0] + side[0] * wb, pb[1] + side[1] * wb],
                        [pb[0] - side[0] * wb, pb[1] - side[1] * wb],
                    ],
                    argb,
                ));
            }
        }
        draws
    }

    /// The lines under the minimap.
    fn info_lines(&self, here: &Here, info: &MiniInfo) -> Vec<String> {
        let st = self.settings();
        let mut lines = Vec::new();
        if st.coords {
            let b = here.pos.map(|v| v.floor() as i64);
            lines.push(format!("{}, {}, {}", b[0], b[1], b[2]));
        }
        if st.biome
            && let Some(biome) = &info.biome
        {
            lines.push(biome_label(biome));
        }
        if st.time
            && let Some(t) = info.day_time
        {
            lines.push(time_text(t));
        }
        if st.facing {
            lines.push(facing_text(here.yaw));
        }
        if st.dimension_line {
            lines.push(dimension_label(&here.dimension));
        }
        if st.chunk_line {
            let (cx, cz) = ((here.pos[0].floor() as i64) >> 4, (here.pos[2].floor() as i64) >> 4);
            lines.push(format!("Chunk {cx}, {cz}"));
        }
        if st.light_line
            && let Some((block, sky)) = info.light
        {
            lines.push(format!("Light {block} ({sky} sky)"));
        }
        if st.weather_line
            && let Some((rain, thunder)) = info.weather
        {
            let w = if thunder > 0.5 {
                "Thunder"
            } else if rain > 0.2 {
                "Rain"
            } else {
                "Clear"
            };
            lines.push(w.to_owned());
        }
        if self.cut != Cut::Surface {
            lines.push(self.cut.label());
        }
        // The minimap shows another dimension's map: say which.
        if let Some(h) = self.mini_here(here) {
            lines.push(format!("Map: {}", dimension_label(&h.dimension)));
        }
        lines
    }

    /// The minimap's side on a `gui` sized screen: the share of its height
    /// chosen (never wider than 45% of it, never under 24 pixels).
    pub fn mini_side(&self, gui: [f32; 2]) -> f32 {
        if self.enlarged {
            return (gui[1] * 0.7).min(gui[0] * 0.7).floor();
        }
        let share = self.settings().size as f32 / 100.0;
        (gui[1] * share).min(gui[0] * 0.45).max(24.0).floor()
    }

    /// The GUI scale of a `gui` screen of `physical` pixels, kept.
    pub fn set_gui_scale(&mut self, gui: [f32; 2], physical: [f32; 2]) -> f32 {
        let scale = if gui[1] > 0.0 { physical[1] / gui[1] } else { 1.0 };
        self.gui_scale = scale.max(1.0);
        scale
    }

    /// Sizes the minimap's image for a `gui` screen of `physical` pixels:
    /// a texel a screen pixel, so nothing is stretched.
    pub fn size_image(&mut self, gui: [f32; 2], physical: [f32; 2]) {
        let scale = self.set_gui_scale(gui, physical);
        let n = (self.mini_side(gui) * scale).round() as usize + 1;
        // Even, so the player sits on the grid.
        self.mini_n = (n + n % 2).clamp(32, MINI_MAX);
    }

    /// Whether the image should be uploaded though it didn't change.
    pub fn mini_upload_due(&mut self) -> bool {
        let due = self.mini_uploaded.is_none_or(|t| t.elapsed().as_secs() >= 2);
        if due {
            self.mini_uploaded = Some(Instant::now());
        }
        due
    }

    /// The lines' size in GUI units: the UI Scale is of a font pixel at GUI
    /// scale 2, so they keep their size on screen at any GUI scale.
    fn info_scale(&self) -> f32 {
        (self.settings().info_scale * 2.0 / self.gui_scale).max(0.3)
    }

    /// How far the minimap reaches from the player, in blocks.
    pub fn mini_reach(&self) -> f64 {
        self.mini_n as f64 * f64::from(self.mini_zoom() / PIXELS_PER_BLOCK)
    }

    /// Whether the minimap turns with the player now.
    pub fn turning(&self) -> bool {
        let st = self.settings();
        st.rotate() && (!self.enlarged || st.keep_rotation)
    }

    /// Blocks per minimap pixel now: closer in caves, as set when enlarged.
    pub fn mini_zoom(&self) -> f32 {
        let st = self.settings();
        if self.enlarged && st.enlarged_zoom > 0 {
            return [0.5, 1.0, 2.0, 4.0, 8.0][(st.enlarged_zoom - 1).min(4)];
        }
        if self.cut == Cut::Surface { st.zoom } else { st.zoom / st.cave_zoom.max(1) as f32 }
    }

    /// The selected zoom is shared by the minimap image and its radar.
    /// Do not clamp it to render distance: that made several consecutive
    /// zoom steps collapse to the same value at ordinary view distances.
    /// Unloaded terrain can remain blank at the edge, as in Atlas itself.
    pub fn mini_zoom_for_render_distance(&self, _render_distance: i32, _rotate: bool) -> f32 {
        self.mini_zoom()
    }

    /// The enlarge key went down or up.
    pub fn enlarge_key(&mut self, pressed: bool) {
        if self.settings().toggle_enlarged {
            if pressed {
                self.enlarged = !self.enlarged;
            }
        } else {
            self.enlarged = pressed;
        }
        self.mini_key = None;
    }

    /// The zoom keys: `steps` towards more detail or less.
    pub fn zoom_key(&mut self, closer: bool) {
        let mut st = self.settings();
        let i = Opt::index("zoom").unwrap_or(0);
        let Kind::Steps { steps, .. } = OPTS[i].kind else {
            return;
        };
        let now = st.raw(i);
        let at = steps.iter().position(|&v| v >= now).unwrap_or(steps.len() - 1);
        let to = if closer { at.saturating_sub(1) } else { (at + 1).min(steps.len() - 1) };
        st.put(i, steps[to]);
        self.change_settings(st);
    }

    /// How far the frame reaches out of the map on each side.
    fn frame_width(&self) -> f32 {
        match self.settings().style {
            Style::Frame => 2.0,
            Style::Thin => 1.0,
            Style::Bare => 0.0,
        }
    }

    /// The minimap's box, `[w, h]` in GUI pixels: the map, its frame and
    /// the lines under it.
    pub fn minimap_box(&self, gui: [f32; 2], here: &Here, info: &MiniInfo, measure: &dyn Fn(&str) -> f32) -> [f32; 2] {
        let side = self.mini_side(gui) + self.frame_width() * 2.0;
        let lines = self.info_lines(here, info);
        let scale = self.info_scale();
        let widest = lines.iter().map(|l| measure(l) * scale + 4.0).fold(side, f32::max);
        let below = if lines.is_empty() { 0.0 } else { lines.len() as f32 * LINE * scale + 4.0 };
        [widest, side + below]
    }

    /// The minimap with its box's top left at `at` (as `minimap_box` sized
    /// it), as Xaero's minimap looks: the map in a grey bevelled frame (or a
    /// ring), N E S W on the frame, round dots for `dots`, waypoints as
    /// letters, a red arrow for the player and the lines under it.
    pub fn minimap_hud(
        &self,
        gui: [f32; 2],
        at: [f32; 2],
        real: &Here,
        info: &MiniInfo,
        dots: &[Dot],
        measure: &dyn Fn(&str) -> f32,
    ) -> Vec<Draw> {
        let st = self.settings();
        if !st.minimap {
            return Vec::new();
        }
        // Another dimension's map: placed where the player would be there,
        // with its waypoints and none of this dimension's entities.
        let shown = self.mini_here(real);
        let here = shown.as_ref().unwrap_or(real);
        let dots = if shown.is_some() { &[][..] } else { dots };
        let mut draws = Vec::new();
        let Some(grid) = self.mini_grid.filter(|_| self.mini_ready) else {
            return draws;
        };
        let [bw, bh] = self.minimap_box(gui, real, info, measure);
        let side = self.mini_side(gui);
        let fw = self.frame_width();
        // The selected corner is applied to the whole minimap box, not just
        // the radar marks. When enlarged, the optional centre mode takes
        // precedence over the corner placement.
        let at = if self.enlarged && st.center_enlarged {
            [(gui[0] - bw) / 2.0, (gui[1] - bh) / 2.0]
        } else {
            // The host anchor remains the top-left reference; other corners
            // mirror that anchor across the GUI edges.
            match st.corner.min(3) {
                0 => at,
                1 => [gui[0] - bw - at[0], at[1]],
                2 => [at[0], gui[1] - bh - at[1]],
                _ => [gui[0] - bw - at[0], gui[1] - bh - at[1]],
            }
        };
        let x = (at[0] + (bw - side) / 2.0).round();
        let y = at[1] + fw;
        let half = side / 2.0;
        let mid = [x + half, y + half];

        // The frame, under the map.
        let (band, light, dark) = frame_bands(st.frame_color);
        if st.round {
            match st.style {
                Style::Frame => {
                    ring(&mut draws, mid, half + 1.0, 2.5, 0xFF10_1010);
                    ring(&mut draws, mid, half + 1.0, 1.5, band);
                    ring(&mut draws, mid, half + 0.8, 0.5, light);
                }
                Style::Thin => ring(&mut draws, mid, half + 0.5, 1.0, 0xFF10_1010),
                Style::Bare => {}
            }
        } else {
            let r = |d: f32| [x - d, y - d, side + d * 2.0, side + d * 2.0];
            match st.style {
                Style::Frame => {
                    draws.push(Draw::Fill(r(2.0), 0xFF10_1010));
                    draws.push(Draw::Fill(r(1.5), band));
                    draws.push(Draw::Fill(r(1.0), light));
                    draws.push(Draw::Fill(r(0.5), dark));
                }
                Style::Thin => draws.push(Draw::Fill(r(1.0), 0xFF10_1010)),
                Style::Bare => {}
            }
        }
        // As see-through as set; the light is in the image.
        let alpha = st.opacity.clamp(0, 100) as u32 * 255 / 100;
        draws.push(Draw::ModImage(
            [grid.shift[0], grid.shift[1], grid.shown(), grid.shown()],
            [x, y, side, side],
            alpha << 24 | 0xFF_FFFF,
        ));

        // Where a world point lands, pulled onto the edge when past it.
        let reach = half - 1.0;
        let place = |dx: f64, dz: f64, pull: bool| -> Option<([f32; 2], bool)> {
            let [mut sx, mut sy] = grid.to_screen(dx, dz, side);
            let past = if st.round {
                let r = (sx * sx + sy * sy).sqrt();
                if r > reach {
                    if !pull {
                        return None;
                    }
                    sx *= reach / r;
                    sy *= reach / r;
                }
                r > reach
            } else {
                let past = sx.abs() > reach || sy.abs() > reach;
                if past && !pull {
                    return None;
                }
                sx = sx.clamp(-reach, reach);
                sy = sy.clamp(-reach, reach);
                past
            };
            Some(([mid[0] + sx, mid[1] + sy], past))
        };

        // Dots a little under 1/40 of the map across, as Xaero's, or icons.
        let dot = (side / 100.0).clamp(0.5, 2.0) * st.dot_size as f32 / 2.0;
        let icons = st.icons == 2 || (st.icons == 1 && self.tab_held);
        let icon = (side / 20.0).clamp(3.5, 7.5) * st.icon_size;
        if st.dots {
            let mut sorted: Vec<&Dot> = dots.iter().collect();
            sorted.sort_by_key(|d| d.kind.layer());
            for d in sorted {
                let Some((p, _)) = place(d.pos[0] - here.pos[0], d.pos[2] - here.pos[2], false) else {
                    continue;
                };
                let dy = d.pos[1] - here.pos[1];
                // Darker and fainter the further from the player's height.
                let near = if st.depth_fade { height_fade(dy, st.fade_from as f32) } else { 1.0 };
                let box_at = [p[0] - icon / 2.0, p[1] - icon / 2.0, icon, icon];
                let face = self.faces.get(match &d.icon {
                    Icon::Mob(id) => id.as_str(),
                    _ => "",
                });
                match (&d.icon, face, self.face_slot) {
                    (Icon::Item(item), ..) if icons => draws.push(Draw::Item(item.clone(), [box_at[0], box_at[1]], icon)),
                    (Icon::Skin(skin), ..) if icons => draws.push(Draw::Skin(skin.clone(), box_at)),
                    (Icon::Mob(_), Some(src), Some(slot)) if icons => {
                        let alpha = ((0.3 + 0.7 * near) * 255.0) as u32;
                        // As wide as the face is, as tall as it is.
                        let h = icon * src[3] / src[2];
                        let dst = [box_at[0], p[1] - h / 2.0, icon, h];
                        draws.push(Draw::Image(slot, *src, dst, alpha << 24 | 0xFF_FFFF));
                    }
                    _ => {
                        let r = if d.kind == DotKind::Player { dot * 1.3 } else { dot };
                        // A diamond with a black outline, as Xaero's.
                        let light = 0.35 + 0.65 * near;
                        diamond(&mut draws, p, r + 0.4, fade(0xFF00_0000, 1.0, near));
                        diamond(&mut draws, p, r, fade(d.kind.color(), light, near));
                    }
                }
                let wanted = st.names == 2 || (st.names == 1 && d.kind == DotKind::Player);
                if let Some(name) = d.name.as_ref().filter(|_| wanted) {
                    let tw = measure(name) * 0.5;
                    draws.push(Draw::Label(name.clone(), [p[0] - tw / 2.0, p[1] + 3.0], 0xE0FF_FFFF, 0.5, true));
                }
                if st.entity_height {
                    let text = format!("{:+}", dy.round() as i32);
                    draws.push(Draw::Label(text, [p[0] + 3.0, p[1] - 2.0], 0xE0FF_FFFF, 0.5, true));
                }
            }
        }

        // Waypoints: their letter on their colour, on the edge when far.
        let marks = self
            .waypoints
            .iter()
            .filter(|w| st.on_map && self.shows(w))
            .filter_map(|w| Some((w, self.spot(w, &here.dimension)?)));
        let map_alpha = st.map_opacity.clamp(0, 100) as u32 * 255 / 100;
        for (w, c) in marks {
            if let Some((p, _)) = place(c[0] - here.pos[0], c[2] - here.pos[2], true) {
                letter_marker(&mut draws, p, w, 4.0 * st.map_scale, false, map_alpha, measure);
            }
        }

        // The player: a red arrow as Xaero's, a crosshair or a dot.
        let facing = if self.turning() { 0.0 } else { 180.0 + here.yaw };
        let color = st.arrow_argb();
        let len = (side / 18.0).clamp(4.0, 7.0) * st.arrow_size();
        match st.main_entity {
            MAIN_ARROW => arrow(&mut draws, mid, facing, len, color),
            1 => {
                // As Xaero's: 2.5% of the map across, arms 0.7% thick, white
                // with a faint edge.
                let l = (side * 0.0105).max(1.0) * st.arrow_size();
                let w = (side * 0.0036).max(0.35) * st.arrow_size();
                let alpha = color & 0xFF00_0000;
                let edge = (alpha >> 25) << 24 | 0x30_3040;
                draws.push(Draw::Fill([mid[0] - l - 0.3, mid[1] - w - 0.3, l * 2.0 + 0.6, w * 2.0 + 0.6], edge));
                draws.push(Draw::Fill([mid[0] - w - 0.3, mid[1] - l - 0.3, w * 2.0 + 0.6, l * 2.0 + 0.6], edge));
                let white = alpha | 0xFF_FFFF;
                draws.push(Draw::Fill([mid[0] - l, mid[1] - w, l * 2.0, w * 2.0], white));
                draws.push(Draw::Fill([mid[0] - w, mid[1] - l, w * 2.0, l * 2.0], white));
            }
            _ => {
                disc(&mut draws, mid, len / 3.0 + 0.6, 0xFF10_1010);
                disc(&mut draws, mid, len / 3.0, color);
            }
        }

        // N E S W on the frame.
        if st.compass {
            for (letter, dir) in [("N", [0.0, -1.0]), ("E", [1.0, 0.0]), ("S", [0.0, 1.0]), ("W", [-1.0, 0.0])] {
                let [sx, sy] = grid.to_screen(dir[0], dir[1], 1.0);
                let len = (sx * sx + sy * sy).sqrt().max(1e-6);
                let (ux, uy) = (sx / len, sy / len);
                // A tiny blue tag just inside the edge, as Xaero's.
                let k = (side / 280.0).max(0.2) * st.compass_scale;
                let tag = 4.5 * k;
                let edge = half - tag - 1.0;
                let t = if st.round { edge } else { edge / ux.abs().max(uy.abs()) };
                let at = [mid[0] + ux * t, mid[1] + uy * t];
                draws.push(Draw::Fill([at[0] - tag, at[1] - tag, tag * 2.0, tag * 2.0], 0xB020_38A0));
                let lw = measure(letter) * k;
                let ink = if letter == "N" { NORTH_RGB[st.north_color.min(3)] } else { INK };
                draws.push(Draw::Label(letter.into(), [at[0] - lw / 2.0 + 0.3 * k, at[1] - 3.5 * k], 0xFF00_0000 | ink, k, false));
            }
        }

        // The lines under it.
        let lines = self.info_lines(real, info);
        let top = y + side + fw + 2.0;
        let scale = self.info_scale();
        let row = LINE * scale;
        for (i, line) in lines.iter().enumerate() {
            let lw = measure(line) * scale;
            let tx = match st.info_align {
                1 => x - fw,
                2 => x + side + fw - lw,
                _ => x + half - lw / 2.0,
            };
            let ty = top + i as f32 * row;
            if st.info_bg > 0 {
                let alpha = st.info_bg.clamp(0, 100) as u32 * 255 / 100;
                draws.push(Draw::Fill([tx - 1.0, ty - 1.0, lw + 2.0, row], alpha << 24));
            }
            draws.push(Draw::Label(line.clone(), [tx, ty], 0xFFFF_FFFF, scale, true));
        }
        draws
    }

    /// The open screen's drawing and clickable areas, for a `size` GUI.
    pub fn screen(
        &mut self,
        size: [f32; 2],
        mouse: [f32; 2],
        here: Option<&Here>,
        measure: &dyn Fn(&str) -> f32,
    ) -> (Vec<Draw>, Vec<Widget>) {
        self.screen_size = size;
        self.mouse = mouse;
        let mut out = Out {
            draws: Vec::new(),
            widgets: Vec::new(),
            mouse,
            measure,
        };
        match self.mode.clone() {
            Mode::Closed => {}
            Mode::List => {
                out.fill([0.0, 0.0, size[0], size[1]], SHADE);
                self.draw_list(&mut out, size, here);
            }
            Mode::Edit(editor) => {
                if editor.back == Back::Map {
                    self.draw_map(&mut out, size, here, false);
                }
                out.fill([0.0, 0.0, size[0], size[1]], SHADE);
                draw_editor(&mut out, size, &editor);
            }
            Mode::Map => self.draw_map(&mut out, size, here, true),
            Mode::Settings(view) => {
                out.fill([0.0, 0.0, size[0], size[1]], SHADE);
                self.draw_settings(&mut out, size, &view);
            }
        }
        (out.draws, out.widgets)
    }

    /// The world map, as Xaero's world map looks: what has been seen of
    /// this dimension on black, edge to edge, the scale top left, the
    /// pointer's block top centre, a compass rose top right, the player as
    /// a red arrow, waypoints as letters with their names, and a few
    /// buttons bottom right.
    fn draw_map(&mut self, out: &mut Out<'_>, size: [f32; 2], here: Option<&Here>, live: bool) {
        if let Some(h) = here
            && self.map.follow
        {
            self.centre_on(h);
        }
        out.fill([0.0, 0.0, size[0], size[1]], MAP_VOID);
        let active_cut = self.map_cut();
        // JourneyMap's "Show Surface Above Caves": render the saved surface
        // first as a low-opacity reference, then the selected cave slice.
        if active_cut != Cut::Surface && self.settings().surface_above_caves {
            for (key, dst) in self.map.tiles(size, Cut::Surface, self.gui_scale) {
                if let Some(&slot) = self.images.slots.get(&key) {
                    let t = MAP_TEXELS as f32;
                    out.draws.push(Draw::Image(slot, [0.0, 0.0, t, t], dst, 0x65FF_FFFF));
                }
            }
        }
        for (key, dst) in self.map.tiles(size, active_cut, self.gui_scale) {
            if let Some(&slot) = self.images.slots.get(&key) {
                let t = MAP_TEXELS as f32;
                out.draws.push(Draw::Image(slot, [0.0, 0.0, t, t], dst, 0xFFFF_FFFF));
            }
        }
        let dimension = self.shown_dimension();
        // The player, where they would be in the dimension shown.
        let player = here.and_then(|h| Some((convert(h.pos, &h.dimension, &dimension)?, h.yaw)));
        self.draw_map_overlays(out, size, player.map(|p| p.0));
        self.draw_lines(out, size);

        // Waypoints: their letter, and their name over it.
        let mut hot = None;
        for (i, w) in self.waypoints.iter().enumerate() {
            if (w.hidden && !live) || !(w.hidden || self.shows(w)) {
                continue;
            }
            let Some(c) = self.spot(w, &dimension) else {
                continue;
            };
            let at = self.map.screen(c[0], c[2], size);
            if at[0] < -40.0 || at[1] < -20.0 || at[0] > size[0] + 40.0 || at[1] > size[1] + 20.0 {
                continue;
            }
            let rect = [at[0] - 6.0, at[1] - 6.0, 12.0, 12.0];
            let over = live && inside(rect, out.mouse);
            if over {
                hot = Some(i);
            }
            letter_marker(&mut out.draws, at, w, 5.0, over, 255, out.measure);
            let name_w = out.width(&w.name);
            let top = at[1] - 16.0;
            out.fill([at[0] - name_w / 2.0 - 2.0, top - 1.0, name_w + 4.0, 10.0], LABEL_BG);
            out.text(&w.name, [at[0] - name_w / 2.0, top], if w.hidden { MUTED } else { INK });
            if live {
                out.widgets.push(Widget {
                    rect,
                    action: Action::MapWaypoint(i),
                });
            }
        }

        if let Some((pos, yaw)) = player {
            let at = self.map.screen(pos[0], pos[2], size);
            let st = self.settings();
            arrow(&mut out.draws, at, 180.0 + yaw, 10.0 * st.arrow_size(), st.arrow_argb());
        }

        // Top left: the scale (pixels a block).
        let scale = if self.map.bpp > 1.0 {
            format!("Scale: 1/{}x", trim_float(self.map.bpp))
        } else {
            format!("Scale: {}x", trim_float(1.0 / self.map.bpp))
        };
        out.text(&scale, [34.0, 29.0], INK);

        // Top centre: the block under the pointer.
        if live {
            let [bx, by, bz] = self.map_block(out.mouse, here);
            let mut at = format!("X: {bx}  Y: {by}  Z: {bz}");
            // The same place in the paired dimension, as XaeroPlus's.
            let other = match dimension.as_str() {
                OVERWORLD => Some(("Nether", bx.div_euclid(8), bz.div_euclid(8))),
                NETHER => Some(("Overworld", bx * 8, bz * 8)),
                _ => None,
            };
            if let Some((name, x, z)) = other {
                at += &format!("   {name}: {x}, {z}");
            }
            let w = out.width(&at);
            out.text(&at, [((size[0] - w) / 2.0).round(), 29.0], INK);
        }
        let cut = self.map_cut();
        let mut under = Vec::new();
        if self.map_shown.is_some() {
            under.push(dimension_label(&dimension));
        }
        if cut != Cut::Surface {
            under.push(cut.label());
        }
        if !under.is_empty() {
            let line = under.join(", ");
            let w = out.width(&line);
            out.text(&line, [((size[0] - w) / 2.0).round(), 40.0], MUTED);
        }

        // Top right: the compass rose and touch-friendly zoom controls.
        compass_rose(out, [size[0] - 24.0, 60.0], 14.0);

        let hint = match hot {
            Some(i) => format!("Click to edit {}", self.waypoints[i].name),
            None if self.draw.on => "Drag to draw, right drag to erase, Z to undo, D to stop drawing".into(),
            None => "Drag to move, tap +/- or [ / ] to zoom, B for a waypoint here, Space to centre, D to draw".into(),
        };
        let hint = out.fit(&hint, (size[0] - 40.0).max(1.0));
        // Keep the hint completely above the opaque bottom toolbar.
        out.text(&hint, [34.0, (size[1] - 36.0).max(27.0)], MUTED);
        if live && self.share_asks() {
            self.draw_share_ask(out, size);
        }
        self.draw_map_sidebar(out, size, &dimension, live);
    }

    /// JourneyMap-style edge toolbars: map modes and overlays above,
    /// search/follow/zoom down the left, waypoint and settings tools below.
    fn draw_map_sidebar(
        &self,
        out: &mut Out<'_>,
        size: [f32; 2],
        _dimension: &str,
        live: bool,
    ) {
        let width = size[0];
        let height = size[1];
        let settings = self.settings();

        // Top edge: map presentation, dimensions, overlays and close.
        // Opaque edge bars: the pause screen is rendered before this hook.
        // Translucent bars let its Back button and labels bleed through JourneyMap.
        out.fill([0.0, 0.0, width, 25.0], 0xFF101722);
        out.fill([0.0, height - 25.0, width, 25.0], 0xFF101722);
        out.fill([0.0, 25.0, width, 1.0], 0x8052677D);
        out.fill([0.0, height - 26.0, width, 1.0], 0x8052677D);
        // The title and the compact touch toolbar compete for the same
        // pixels on phone-sized GUI layouts. Keep the title on wider screens;
        // on narrow screens give the entire top edge to independent controls.
        if width >= 480.0 {
            out.text("JOURNEYMAP", [6.0, 8.0], INK);
        }

        let mode_label = settings.mode.label();
        let buttons = [
            ("Light", Action::Opt(Opt::index("lighting").expect("lighting setting is registered")), settings.lighting),
            (mode_label, Action::CycleMapMode, settings.mode != MapMode::Auto),
            ("Biome", Action::Opt(OPTS.iter().position(|opt| opt.key == "biome_map").unwrap_or(0)), settings.biome_map),
            ("Cave Biome", Action::Opt(OPTS.iter().position(|opt| opt.key == "cave_biome_map").unwrap_or(0)), settings.cave_biome_map),
            ("Topo", Action::Opt(OPTS.iter().position(|opt| opt.key == "topography").unwrap_or(0)), settings.topography),
            ("Dim", Action::CycleMapDimension, false),
            // These are quick layer switches, not links to settings pages:
            // tapping the active control immediately changes the map overlay.
            ("Radar", Action::Opt(Opt::index("dots").expect("radar setting is registered")), settings.dots),
            ("Grid", Action::Opt(Opt::index("chunk_grid").expect("chunk grid setting is registered")), settings.chunk_grid != 0),
            ("Info", Action::Opt(Opt::index("time").expect("time setting is registered")), settings.time),
            // A direct route to the full JourneyMap layer controls; this is
            // deliberately separate from the quick Light/Biome/Topo toggles.
            ("Layers", Action::GoPage(Page::Layers), false),
        ];
        let gap = 2.0;
        // Reserve a dedicated close target at the far right. There are ten
        // map controls (including Layers), so calculate nine gaps and divide
        // the remaining width across all ten controls. The old /9 formula
        // accidentally made the last two controls overlap on phone layouts.
        let left = 48.0_f32.min((width * 0.12).max(24.0));
        let close_w = 20.0_f32.min((width - 4.0).max(12.0));
        let close_x = (width - close_w - 3.0).max(left);
        let controls_right = (close_x - 4.0).max(left);
        let control_count = buttons.len() as f32;
        let button_w = ((controls_right - left - gap * (control_count - 1.0))
            / control_count)
            .max(12.0);
        let mut x = left;
        for (label, action, active) in buttons {
            Self::atlas_map_button(
                out,
                [x, 3.0, button_w, 19.0],
                label,
                live.then_some(action),
                active,
            );
            x += button_w + gap;
        }
        Self::atlas_map_button(
            out,
            [close_x, 3.0, close_w, 19.0],
            "X",
            live.then_some(Action::Close),
            false,
        );

        // Left edge: waypoint manager, follow, zoom in and zoom out.
        let left_buttons = [
            ("Me", Action::Centre, self.map.follow),
            ("+", Action::ZoomIn, false),
            ("−", Action::ZoomOut, false),
        ];
        let left_x = 4.0;
        for (i, (label, action, active)) in left_buttons.into_iter().enumerate() {
            let y = 34.0 + i as f32 * 24.0;
            Self::atlas_map_button(
                out,
                [left_x, y, 38.0, 20.0],
                label,
                live.then_some(action),
                active,
            );
        }

        // Bottom edge: the two main managers plus drawing history/tools.
        let bottom_buttons = [
            ("Ptos", Action::OpenList, false),
            ("+", Action::CreateAtPointer, false),
            ("Options", Action::GoPage(Page::Main), false),
            ("Undo", Action::UndoStroke, false),
            ("Draw", Action::ToggleDraw, self.draw.on),
        ];
        let gap = 3.0;
        let count = bottom_buttons.len() as f32;
        let button_w = ((width - 16.0 - gap * (count - 1.0)) / count).min(100.0);
        let total = button_w * count + gap * (count - 1.0);
        let mut bx = ((width - total) / 2.0).max(6.0);
        for (label, action, active) in bottom_buttons {
            Self::atlas_map_button(
                out,
                [bx, height - 22.0, button_w, 19.0],
                label,
                live.then_some(action),
                active,
            );
            bx += button_w + gap;
        }
    }

fn atlas_map_button(
    out: &mut Out<'_>,
    rect: [f32; 4],
    label: &str,
    action: Option<Action>,
    active: bool,
) {
    let hovered = inside(rect, out.mouse);
    out.fill(rect, 0xFF09111C);
    out.fill(
        [rect[0] + 1.0, rect[1] + 1.0, rect[2] - 2.0, rect[3] - 2.0],
        if active {
            0xFF315D94
        } else if hovered {
            0xFF355B88
        } else {
            0xFF1B2D45
        },
    );
    // JourneyMap can run at very small GUI scales (especially on Android).
    // Prefer a complete short caption over an ellipsized word that looks
    // clipped inside the narrow toolbar buttons.
    let available = (rect[2] - 8.0).max(0.0);
    let compact: &[&str] = match label {
        "Light" => &["Luz", "L"],
        "Biome" => &["Biome", "Bio", "B"],
        "Cave Biome" => &["Cave", "CB", "C"],
        "Topo" => &["Topo", "Top", "T"],
        "Auto" => &["Auto", "A"],
        "Surface" => &["Surf", "S"],
        "Cave" => &["Cave", "C"],
        "Layer" => &["Layer", "L"],
        "Dim" => &["Dim", "D"],
        "Radar" => &["Radar", "Rad", "R"],
        "Grid" => &["Grid", "G"],
        "Info" => &["Info", "I"],
        "Layers" => &["Layers", "Layer", "Lay", "L"],
        "Ptos" => &["WP", "P"],
        "Options" => &["Opts", "Opt", "O"],
        "Undo" => &["Undo", "U"],
        "Draw" => &["Draw", "D"],
        "Me" => &["Me", "M"],
        _ => &[],
    };
    let shown = compact
        .iter()
        .copied()
        .find(|candidate| out.width(candidate) <= available)
        .map(str::to_owned)
        .unwrap_or_else(|| out.fit(label, available));
    let text_width = out.width(&shown);
    out.text(
        &shown,
        [
            (rect[0] + (rect[2] - text_width) / 2.0).round(),
            rect[1] + ((rect[3] - 8.0) / 2.0).round(),
        ],
        0xFFFF_FFFF,
    );
    if let Some(action) = action {
        out.widgets.push(Widget { rect, action });
    }
}

    /// The world map's portal highlights and the server's view distance
    /// around `player` (where they are in the dimension shown).
    fn draw_map_overlays(&mut self, out: &mut Out<'_>, size: [f32; 2], player: Option<[f64; 3]>) {
        let st = self.settings();
        let chunk_rect = |map: &MapView, x0: i32, z0: i32, x1: i32, z1: i32| {
            let a = map.screen(f64::from(x0) * 16.0, f64::from(z0) * 16.0, size);
            let b = map.screen(f64::from(x1 + 1) * 16.0, f64::from(z1 + 1) * 16.0, size);
            [a[0], a[1], b[0] - a[0], b[1] - a[1]]
        };
        let [x0, z0] = self.map.world([0.0, 0.0], size);
        let [x1, z1] = self.map.world(size, size);
        let (cx0, cz0, cx1, cz1) = ((x0 as i32 >> 4) - 1, (z0 as i32 >> 4) - 1, (x1 as i32 >> 4) + 1, (z1 as i32 >> 4) + 1);
        let map = self.map.clone();
        let on_screen = |&(&(cx, cz), _): &(&(i32, i32), &u8)| cx >= cx0 && cx <= cx1 && cz >= cz0 && cz <= cz1;
        if st.new_chunks || st.old_chunks {
            for (&(cx, cz), &mark) in self.view_maps().new_chunks.chunks.iter().filter(on_screen) {
                if (mark == NEW_CHUNK && st.new_chunks) || (mark == OLD_CHUNK && st.old_chunks) {
                    // As XaeroPlus's: 100 of 255 opaque.
                    out.fill(chunk_rect(&map, cx, cz, cx, cz), 0x6400_0000 | new_chunk_rgb(mark));
                }
            }
        }
        if st.portals {
            for (&(cx, cz), &kinds) in self.view_maps().portals.chunks.iter().filter(on_screen) {
                let mut r = chunk_rect(&map, cx, cz, cx, cz);
                // At least 3 pixels, so they show zoomed far out.
                for k in 0..2 {
                    if r[k + 2] < 3.0 {
                        r[k] -= (3.0 - r[k + 2]) / 2.0;
                        r[k + 2] = 3.0;
                    }
                }
                out.fill(r, 0x9000_0000 | portal_rgb(kinds));
            }
        }
        if st.view_square
            && let (Some(p), Some(vd)) = (player, self.view_distance)
            && self.map_shown.is_none()
        {
            let (cx, cz) = ((p[0].floor() as i32) >> 4, (p[2].floor() as i32) >> 4);
            let r = chunk_rect(&self.map, cx - vd, cz - vd, cx + vd, cz + vd);
            let w = 1.0;
            let c = 0xC0FF_FFFF;
            out.fill([r[0], r[1], r[2], w], c);
            out.fill([r[0], r[1] + r[3] - w, r[2], w], c);
            out.fill([r[0], r[1], w, r[3]], c);
            out.fill([r[0] + r[2] - w, r[1], w, r[3]], c);
        }
    }

    /// The settings screen, laid out as Xaero's: the title and page number,
    /// the search box, two columns of buttons and sliders, Prev, Back, Next.
    fn draw_settings(&mut self, out: &mut Out<'_>, size: [f32; 2], view: &SettingsView) {
        let st = self.settings();
        let items = settings_items(view);
        let gap = 8.0;
        let bw = ((size[0] - 24.0 - gap) / 2.0).min(200.0).floor();
        let left = ((size[0] - bw * 2.0 - gap) / 2.0).floor();
        let top = 46.0;
        let bottom = size[1] - 30.0;
        let rows = (((bottom - top) / 24.0).floor() as usize).clamp(1, 6);
        let pages = items.len().div_ceil(rows * 2).max(1);
        let sub = view.sub.min(pages - 1);
        if let Mode::Settings(v) = &mut self.mode {
            v.sub = sub;
        }

        let title = if view.search.trim().is_empty() {
            format!("{} ({}/{pages})", view.page.title(), sub + 1)
        } else {
            format!("Search ({}/{pages})", sub + 1)
        };
        let tw = out.width(&title);
        out.text(&title, [((size[0] - tw) / 2.0).round(), 8.0], INK);

        // The search box, top right.
        let rect = [left + bw + gap, 22.0, bw, 16.0];
        out.draws.push(Draw::Fill(rect, if view.searching { UI_ACCENT } else { UI_FIELD_EDGE }));
        out.draws.push(Draw::Fill([rect[0] + 1.0, rect[1] + 1.0, rect[2] - 2.0, rect[3] - 2.0], UI_FIELD_BG));
        let shown = if view.searching { format!("{}_", view.search) } else { view.search.clone() };
        if shown.is_empty() {
            out.text("Search...", [rect[0] + 4.0, rect[1] + 4.0], MUTED);
        } else {
            out.text(&shown, [rect[0] + 4.0, rect[1] + 4.0], INK);
        }
        out.widgets.push(Widget { rect, action: Action::FocusSearch });

        for (n, item) in items.iter().skip(sub * rows * 2).take(rows * 2).enumerate() {
            let x = left + (n % 2) as f32 * (bw + gap);
            let y = top + (n / 2) as f32 * 24.0;
            let rect = [x, y, bw, 20.0];
            match *item {
                Item::Opt(i) => {
                    let o = &OPTS[i];
                    let label = o.text(st.raw(i));
                    if let Kind::Slider { min, max, .. } = o.kind {
                        let t = (st.raw(i) - min) as f32 / (max - min).max(1) as f32;
                        mc_slider(out, rect, &label, t.clamp(0.0, 1.0), Action::Slide(i, rect));
                    } else {
                        mc_button(out, rect, &label, Some(Action::Opt(i)));
                    }
                }
                Item::Link(page) => {
                    let label = page.title().replace("Minimap ", "");
                    mc_button(out, rect, &label, Some(Action::GoPage(page)));
                }
                Item::List => mc_button(out, rect, "Waypoints", Some(Action::OpenList)),
            }
        }

        // Keep navigation reachable with touch: Prev / Back / Next.
        // Back returns to the parent settings page, or to JourneyMap map from Main.
        let y = size[1] - 26.0;
        let pw = 74.0_f32.min((bw - 4.0).max(44.0));
        let prev = (sub > 0).then_some(Action::SubPage(-1));
        let next = (sub + 1 < pages).then_some(Action::SubPage(1));
        mc_button(out, [left, y, pw, 20.0], "<< Prev", prev);
        mc_button(
            out,
            [((size[0] - pw) / 2.0).round(), y, pw, 20.0],
            "Back",
            Some(Action::SettingsBack),
        );
        mc_button(out, [left + bw * 2.0 + gap - pw, y, pw, 20.0], "Next >>", next);
    }

    /// The waypoint screen, as Xaero's: the world and dimension on top, the
    /// set with its buttons, the filter, the list, and a row of buttons for
    /// the picked waypoint.
    fn draw_list(&mut self, out: &mut Out<'_>, size: [f32; 2], here: Option<&Here>) {
        let st = self.settings();
        let w = (size[0] - 16.0).min(400.0).floor();
        let left = ((size[0] - w) / 2.0).floor();
        let half = ((w - 4.0) / 2.0).floor();
        let boxed = |out: &mut Out<'_>, rect: [f32; 4], text: &str| {
            out.boxed(rect, PANEL_EDGE, PANEL);
            let t = out.fit(text, rect[2] - 6.0);
            let tw = out.width(&t);
            out.text(&t, [(rect[0] + (rect[2] - tw) / 2.0).round(), rect[1] + 2.0], INK);
        };

        // World and dimension.
        let world = self.world.as_deref().unwrap_or("?");
        let world = world.strip_prefix("world-").or(world.strip_prefix("server-name-")).or(world.strip_prefix("server-")).unwrap_or(world).to_owned();
        for (x, label) in [(left, "World/Server"), (left + half + 4.0, "Sub-World/Dimension")] {
            let tw = out.width(label);
            out.text(label, [(x + (half - tw) / 2.0).round(), 3.0], MUTED);
        }
        boxed(out, [left, 13.0, half, 12.0], &world);
        let dim_rect = [left + half + 4.0, 13.0, half, 12.0];
        boxed(out, dim_rect, self.filter.label());
        out.widgets.push(Widget { rect: dim_rect, action: Action::CycleFilter });

        // Options, the set, Clear Set.
        let side = 64.0;
        mc_button(out, [left, 28.0, side, 16.0], "Options", Some(Action::GoPage(Page::Waypoints)));
        let clear = if self.confirm_clear { "Sure?" } else { "Clear Set" };
        mc_button(out, [left + w - side, 28.0, side, 16.0], clear, Some(Action::ClearSet));
        let set_w = w - side * 2.0 - 8.0 - 20.0;
        let set_rect = [left + side + 4.0, 30.0, set_w, 12.0];
        boxed(out, set_rect, &self.set.clone());
        out.widgets.push(Widget { rect: set_rect, action: Action::CycleSet });
        mc_button(out, [left + side + 6.0 + set_w, 28.0, 16.0, 16.0], "+", Some(Action::NewSet));
        out.fill([0.0, 47.0, size[0], 1.0], 0x60FF_FFFF);

        // The filter.
        let frect = [left, 51.0, side + 40.0, 13.0];
        out.fill(frect, if self.filter_focus { UI_ACCENT } else { UI_FIELD_EDGE });
        out.fill([frect[0] + 1.0, frect[1] + 1.0, frect[2] - 2.0, frect[3] - 2.0], UI_FIELD_BG);
        let shown = if self.filter_focus { format!("{}_", self.list_filter) } else { self.list_filter.clone() };
        if shown.is_empty() {
            out.text("Filter...", [frect[0] + 3.0, frect[1] + 3.0], MUTED);
        } else {
            let t = out.fit(&shown, frect[2] - 6.0);
            out.text(&t, [frect[0] + 3.0, frect[1] + 3.0], INK);
        }
        out.widgets.push(Widget { rect: frect, action: Action::FocusFilter });
        // As XaeroPlus's: the whole set off or on at once.
        let all = if self.waypoints.iter().any(|w| w.set == self.set && !w.hidden) { "Disable All" } else { "Enable All" };
        mc_button(out, [frect[0] + frect[2] + 4.0, 50.0, 62.0, 15.0], all, Some(Action::ToggleAll));

        let wanted = self.list_filter.trim().to_lowercase();
        let rows: Vec<usize> = self
            .waypoints
            .iter()
            .enumerate()
            .filter(|(_, p)| self.filter.matches(&p.dimension) && p.set == self.set)
            .filter(|(_, p)| wanted.is_empty() || p.name.to_lowercase().contains(&wanted))
            .map(|(i, _)| i)
            .collect();
        if self.selected.is_some_and(|i| !rows.contains(&i)) {
            self.selected = None;
        }
        let top = 67.0;
        let bottom = size[1] - 50.0;
        let fits = (((bottom - top) / ROW).floor() as usize).max(1);
        self.scroll = self.scroll.min(rows.len().saturating_sub(fits));

        if rows.is_empty() {
            let msg = "No waypoints here. Press B in the game or on the world map.";
            let msg = out.fit(msg, w - 8.0);
            out.text(&msg, [left + 4.0, top + 6.0], MUTED);
        }
        for (slot, &i) in rows.iter().skip(self.scroll).take(fits).enumerate() {
            let wp = &self.waypoints[i];
            let ry = top + slot as f32 * ROW;
            let rect = [left, ry, w, ROW - 2.0];
            if self.selected == Some(i) {
                out.boxed(rect, UI_ACCENT, 0x70405C73);
            } else {
                out.fill(rect, if inside(rect, out.mouse) { 0x60445F78 } else { ROW_BG });
            }
            let mut marks = Vec::new();
            letter_marker(&mut marks, [left + 11.0, ry + 11.0], wp, 5.0, false, 255, out.measure);
            out.draws.extend(marks);
            let dim = dimension_label(&wp.dimension);
            let dist = match here {
                _ if !st.list_distance => String::new(),
                Some(h) if h.dimension == wp.dimension => {
                    distance_text(distance(h.pos, centre(wp)), st.km_at, st.precision)
                }
                _ => "other dimension".into(),
            };
            let (dim_w, dist_w) = (out.width(&dim), out.width(&dist));
            let info_right = left + w - 4.0;
            out.text(&dim, [info_right - dim_w, ry + 3.0], dimension_color(&wp.dimension));
            out.text(&dist, [info_right - dist_w, ry + 3.0 + LINE], MUTED);
            let text_x = left + 21.0;
            let room = info_right - dim_w.max(dist_w) - 6.0 - text_x;
            let tag = match wp.kind {
                WpKind::Normal => "",
                WpKind::Death => " (deathpoint)",
                WpKind::Temporary => " (temporary)",
            };
            let name = out.fit(&format!("{}{tag}", wp.name), room);
            out.text(&name, [text_x, ry + 3.0], if wp.hidden { MUTED } else { INK });
            let coords = if st.hide_coords {
                String::new()
            } else {
                format!("{} {} {}{}", wp.pos[0], wp.pos[1], wp.pos[2], if wp.hidden { "  (disabled)" } else { "" })
            };
            let coords = out.fit(&coords, room);
            out.text(&coords, [text_x, ry + 3.0 + LINE], MUTED);
            out.widgets.push(Widget { rect, action: Action::Select(i) });
        }
        let more = rows.len().saturating_sub(self.scroll + fits);
        if self.scroll > 0 || more > 0 {
            let hint = format!("{} above, {} below", self.scroll, more);
            let tw = out.width(&hint);
            out.text(&hint, [left + w - tw, 54.0], MUTED);
        }

        let picked = self.selected.and_then(|i| self.waypoints.get(i).map(|p| (i, p.hidden)));
        let teleport_hint = if !self.can_teleport {
            Some("Teleport requires operator permission")
        } else {
            self.selected
                .and_then(|i| self.waypoints.get(i))
                .filter(|waypoint| {
                    !st.cross_dim_tp
                        && here.is_some_and(|h| h.dimension != waypoint.dimension)
                })
                .map(|_| "Cross-dimensional teleport is disabled in settings")
        };
        if let Some(hint) = teleport_hint {
            let hint = out.fit(hint, w - 8.0);
            let tw = out.width(&hint);
            out.text(&hint, [((size[0] - tw) / 2.0).round(), size[1] - 59.0], MUTED);
        }

        // Add/Edit, Teleport (T), Share, Enable, Delete; Done.
        out.fill([0.0, size[1] - 48.0, size[0], 1.0], 0x60FF_FFFF);
        let act = |a: fn(usize) -> Action| picked.map(|p| a(p.0));
        let enable = if picked.is_some_and(|p| p.1) { "Enable" } else { "Disable" };
        let del = if picked.is_some_and(|p| self.confirm_delete == Some(p.0)) { "Sure?" } else { "Delete" };
        let tp = self.selected.and_then(|i| {
            self.waypoints.get(i).filter(|waypoint| {
                self.can_teleport
                    && (st.cross_dim_tp
                        || here.is_none_or(|h| h.dimension == waypoint.dimension))
            }).map(|_| Action::Teleport(i))
        });
        let buttons: [(&str, Option<Action>); 5] = [
            ("Add/Edit", Some(Action::AddEdit)),
            ("Teleport (T)", tp),
            ("Share", act(Action::Share)),
            (enable, act(Action::Toggle)),
            (del, act(Action::Delete)),
        ];
        let gap = 3.0;
        let bw = ((w - gap * 4.0) / 5.0).floor();
        for (k, (label, action)) in buttons.into_iter().enumerate() {
            mc_button(out, [left + k as f32 * (bw + gap), size[1] - 45.0, bw, 18.0], label, action);
        }
        let done_w = 150.0_f32.min(w);
        mc_button(out, [((size[0] - done_w) / 2.0).round(), size[1] - 24.0, done_w, 20.0], "Done", Some(Action::ListBack));
    }
}

/// A vanilla button: inert when `action` is None.
fn mc_button(out: &mut Out<'_>, rect: [f32; 4], label: &str, action: Option<Action>) {
    let active = action.is_some();
    let hover = active && inside(rect, out.mouse);
    let sprite = if !active {
        "gui/sprites/widget/button_disabled"
    } else if hover {
        "gui/sprites/widget/button_highlighted"
    } else {
        "gui/sprites/widget/button"
    };
    let tint = if !active { 0xFF909EAA } else if hover { 0xFFB9DDF5 } else { 0xFFD5DDE6 };
    out.draws.push(Draw::Nine(sprite, rect, tint));
    let label = out.fit(label, rect[2] - 6.0);
    let tw = out.width(&label);
    let ink = if active { INK } else { 0xA0A0A0 };
    out.text(&label, [(rect[0] + (rect[2] - tw) / 2.0).round(), (rect[1] + (rect[3] - 8.0) / 2.0).round()], ink);
    if let Some(action) = action {
        out.widgets.push(Widget { rect, action });
    }
}

/// A vanilla slider, its handle `t` of the way along.
fn mc_slider(out: &mut Out<'_>, rect: [f32; 4], label: &str, t: f32, action: Action) {
    let hover = inside(rect, out.mouse);
    let (track, handle) = if hover {
        ("gui/sprites/widget/slider_highlighted", "gui/sprites/widget/slider_handle_highlighted")
    } else {
        ("gui/sprites/widget/slider", "gui/sprites/widget/slider_handle")
    };
    out.draws.push(Draw::Nine(track, rect, 0xFFFF_FFFF));
    let x = rect[0] + (rect[2] - 8.0) * t;
    out.draws.push(Draw::Nine(handle, [x, rect[1], 8.0, rect[3]], 0xFFFF_FFFF));
    let label = out.fit(label, rect[2] - 6.0);
    let tw = out.width(&label);
    out.text(&label, [(rect[0] + (rect[2] - tw) / 2.0).round(), (rect[1] + (rect[3] - 8.0) / 2.0).round()], INK);
    out.widgets.push(Widget { rect, action });
}

fn draw_editor(out: &mut Out<'_>, size: [f32; 2], e: &Editor) {
    let pw = (size[0] - 16.0).min(250.0);
    let ph = 178.0_f32.min(size[1] - 8.0);
    let px = ((size[0] - pw) / 2.0).round();
    let py = ((size[1] - ph) / 2.0).round().max(4.0);
    out.boxed([px, py, pw, ph], PANEL_EDGE, PANEL);
    let (left, inner) = (px + 6.0, pw - 12.0);

    let title = if e.index.is_some() { "Edit waypoint" } else { "New waypoint" };
    out.text(title, [left, py + 6.0], INK);
    // Keep waypoint deletion separate from clearing the name field.
    if let Some(i) = e.index {
        let delete_w = out.width("Delete") + 8.0;
        out.button(
            [left + inner - delete_w, py + 4.0, delete_w, 12.0],
            "Delete",
            Action::Delete(i),
            false,
        );
    }

    out.text("Name", [left, py + 20.0], MUTED);
    text_field(out, [left, py + 30.0, inner - 32.0, 14.0], &e.name, e.focus == Field::Name, Field::Name);
    out.button([left + inner - 28.0, py + 30.0, 28.0, 14.0], "Clear", Action::ClearName, false);

    let third = (inner - 8.0) / 3.0;
    for (i, (field, label)) in [(Field::X, "X"), (Field::Y, "Y"), (Field::Z, "Z")]
        .into_iter()
        .enumerate()
    {
        let x = left + i as f32 * (third + 4.0);
        out.text(label, [x, py + 48.0], MUTED);
        text_field(out, [x, py + 58.0, third, 14.0], &e.coords[i], e.focus == field, field);
    }

    let here_w = out.width("Use my position") + 8.0;
    out.button([left, py + 76.0, here_w, 12.0], "Use my position", Action::Here, false);
    let dim = format!("Dimension: {}", dimension_label(&e.dimension));
    let dim_w = out.width(&dim) + 8.0;
    out.button(
        [left + inner - dim_w, py + 76.0, dim_w, 12.0],
        &dim,
        Action::CycleDimension,
        false,
    );

    out.text("Colour", [left, py + 94.0], MUTED);
    let swatch = ((inner + 2.0) / PALETTE.len() as f32 - 2.0).min(12.0).floor();
    for (i, &color) in PALETTE.iter().enumerate() {
        let x = left + i as f32 * (swatch + 2.0);
        let rect = [x, py + 104.0, swatch, swatch];
        let edge = if color == e.color { FIELD_FOCUS } else { 0xFF00_0000 };
        out.boxed(rect, edge, 0xFF00_0000 | color);
        if color == e.color {
            out.fill([x + 2.0, py + 106.0, swatch - 4.0, swatch - 4.0], 0xFF00_0000 | color);
        }
        out.widgets.push(Widget {
            rect,
            action: Action::Color(color),
        });
    }

    let vis = if e.hidden { "Visible: No" } else { "Visible: Yes" };
    out.button_auto(left, py + 122.0, vis, Action::ToggleHidden, !e.hidden);

    if let Some(error) = &e.error {
        out.text(error, [left, py + 138.0], ERROR);
    } else {
        out.text("Enter save  -  Tab next field  -  Esc cancel", [left, py + 138.0], MUTED);
    }

    let bw = (inner - 4.0) / 2.0;
    out.button([left, py + ph - 20.0, bw, 14.0], "Save", Action::Save, false);
    out.button([left + bw + 4.0, py + ph - 20.0, bw, 14.0], "Cancel", Action::Cancel, false);
}

fn text_field(out: &mut Out<'_>, rect: [f32; 4], text: &str, focused: bool, field: Field) {
    out.boxed(rect, if focused { FIELD_FOCUS } else { FIELD_EDGE }, FIELD);
    let shown = if focused { format!("{text}_") } else { text.to_owned() };
    // Long text shows its end, where the typing is.
    let max = rect[2] - 6.0;
    let mut tail = shown.as_str();
    while out.width(tail) > max && !tail.is_empty() {
        let mut chars = tail.chars();
        chars.next();
        tail = chars.as_str();
    }
    out.text(tail, [rect[0] + 3.0, rect[1] + 3.0], INK);
    out.widgets.push(Widget {
        rect,
        action: Action::Focus(field),
    });
}

/// The widget under `at`, the last drawn winning.
pub fn hit(widgets: &[Widget], at: [f32; 2]) -> Option<Action> {
    widgets
        .iter()
        .rev()
        .find(|w| inside(w.rect, at))
        .map(|w| w.action.clone())
}

// ---- Map sharing -------------------------------------------------------------
//
// A Horizon server running JourneyMap can send the map of every chunk it has had
// loaded to the players who run JourneyMap too. It doesn't send colours: for each
// column it keeps the few block states a map column is made of (from the top
// down through what can be seen through, water included, to the ground), with
// the column's biome and block light, so each player colours them with their
// own palette and settings. Chunk states and biomes are the server's own ids,
// the same ones its chunk packets use.
//
// Bounds, so a big world or a busy server stays safe:
// - memory: the server keeps an index (version and hash per chunk), at most
//   `MAX_SHARED_CHUNKS`; the columns stay on disk, read by a thread of their
//   own with a few regions cached;
// - disk: whole region files, written beside and renamed over the old ones;
//   one that can't be written stays in memory and is tried again;
// - time: a player's catch-up walks out from them a few regions a tick, sends
//   at most `share_rate` KB a second, and the disk is never touched on the
//   server's thread;
// - a client keeps at most `MAX_INBOX` shared chunks waiting, and doesn't
//   count a catch-up as done if it had to drop any.

/// The mod message channel both ways.
pub const SHARE_CHANNEL: &str = "atlas:map";
/// The protocol's version, second in every message.
const SHARE_PROTOCOL: u8 = 1;
const MSG_HELLO: u8 = 1;
const MSG_CHUNKS: u8 = 2;
const MSG_DONE: u8 = 3;
const MSG_OFFER: u8 = 4;
/// Runs of block states one column keeps at most.
pub const MAX_RUNS: usize = 24;
/// Chunks a server keeps the map of at most: about 30 bytes each in memory,
/// about 2 KB each on disk.
pub const MAX_SHARED_CHUNKS: usize = 250_000;
/// One message's bytes at most (Horizon takes 30 000).
const MESSAGE_BYTES: usize = 28_000;
/// Messages to one player a tick at most (Horizon takes 32).
const MESSAGES_PER_TICK: usize = 4;
/// Chunks of one player's catch-up waiting on the disk thread at most.
const IN_FLIGHT: usize = 48;
/// Changes kept per player while they catch up; past it the oldest wait for
/// their next join.
const MAX_LIVE: usize = 4096;
/// Regions a catch-up looks at a tick.
const REGIONS_PER_TICK: usize = 8;
/// Regions the disk thread keeps in memory (about 2.5 MB each at most).
const SHARE_CACHE: usize = 8;
/// Unwritten regions kept at most before new changes are dropped (they come
/// back when their chunks load again).
const MAX_UNSAVED: usize = 32;
/// Shared chunks a client keeps waiting to be coloured at most.
pub const MAX_INBOX: usize = 4096;
/// A dimension id's length at most.
const MAX_DIMENSION: usize = 128;
/// How far out chunk coordinates may be (the world's border is 30 million
/// blocks out).
const MAX_CHUNK: i64 = 1_875_000;

fn put_var(out: &mut Vec<u8>, mut v: u64) {
    loop {
        let b = (v & 0x7F) as u8;
        v >>= 7;
        if v == 0 {
            out.push(b);
            return;
        }
        out.push(b | 0x80);
    }
}

fn put_zig(out: &mut Vec<u8>, v: i64) {
    put_var(out, ((v << 1) ^ (v >> 63)) as u64);
}

/// Reads what `put_var` and `put_zig` wrote; None past the end or for
/// anything malformed.
struct Reader<'a> {
    data: &'a [u8],
    at: usize,
}

impl<'a> Reader<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, at: 0 }
    }
    fn u8(&mut self) -> Option<u8> {
        let b = *self.data.get(self.at)?;
        self.at += 1;
        Some(b)
    }
    fn var(&mut self) -> Option<u64> {
        let mut v = 0u64;
        for shift in (0..64).step_by(7) {
            let b = self.u8()?;
            v |= u64::from(b & 0x7F) << shift;
            if b & 0x80 == 0 {
                return Some(v);
            }
        }
        None
    }
    fn zig(&mut self) -> Option<i64> {
        let v = self.var()?;
        Some((v >> 1) as i64 ^ -((v & 1) as i64))
    }
    fn take(&mut self, n: usize) -> Option<&'a [u8]> {
        let end = self.at.checked_add(n)?;
        let s = self.data.get(self.at..end)?;
        self.at = end;
        Some(s)
    }
    fn done(&self) -> bool {
        self.at == self.data.len()
    }
}

/// `count` blocks of `state`, from `top` down.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Run {
    pub top: i32,
    pub count: u32,
    pub state: u32,
}

/// One column of a shared chunk, top down.
#[derive(Clone, Debug, PartialEq, Eq, Default)]
pub struct SharedColumn {
    pub biome: u16,
    /// The block light over its top.
    pub light: u8,
    pub runs: Vec<Run>,
}

/// What a server shares of a chunk: its 256 columns (`z * 16 + x`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SharedChunk {
    pub x: i32,
    pub z: i32,
    pub min_y: i32,
    pub columns: Vec<SharedColumn>,
}

/// How the share treats a block on the way down a column.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Part {
    /// Not on maps (air, a torch): left out.
    Skip,
    /// On maps but a setting may see through it (flowers, glass, plants,
    /// leaves): kept, and the column goes on.
    Through,
    /// Water or lava without a sturdy top: kept, and on.
    Fluid,
    /// Where the column ends.
    Ground,
}

/// The runs of one column from `top` down to `bottom`: `state` gives the
/// block at a height, `part` how the share treats it.
pub fn share_column(top: i32, bottom: i32, mut state: impl FnMut(i32) -> u32, mut part: impl FnMut(u32) -> Part) -> Vec<Run> {
    let mut runs: Vec<Run> = Vec::new();
    let mut y = top;
    while y > bottom {
        let s = state(y);
        let p = part(s);
        if p != Part::Skip {
            match runs.last_mut() {
                Some(r) if r.state == s && r.top - r.count as i32 == y => r.count += 1,
                _ => {
                    if runs.len() == MAX_RUNS {
                        break;
                    }
                    runs.push(Run { top: y, count: 1, state: s });
                }
            }
            if p == Part::Ground {
                break;
            }
        }
        y -= 1;
    }
    runs
}

impl SharedChunk {
    /// The state at block `(x, y, z)` of the chunk (x and z in 0..16),
    /// `air` where nothing was kept.
    pub fn state(&self, x: i32, y: i32, z: i32, air: u32) -> u32 {
        let Some(c) = self.columns.get(((z & 15) * 16 + (x & 15)) as usize) else {
            return air;
        };
        c.runs
            .iter()
            .find(|r| y <= r.top && y > r.top - r.count as i32)
            .map_or(air, |r| r.state)
    }
    pub fn biome(&self, x: i32, z: i32) -> u16 {
        self.columns.get(((z & 15) * 16 + (x & 15)) as usize).map_or(0, |c| c.biome)
    }
    pub fn light(&self, x: i32, z: i32) -> u8 {
        self.columns.get(((z & 15) * 16 + (x & 15)) as usize).map_or(0, |c| c.light)
    }
    /// The highest block kept.
    pub fn top(&self) -> i32 {
        self.columns.iter().filter_map(|c| c.runs.first()).map(|r| r.top).max().unwrap_or(self.min_y)
    }

    pub fn encode(&self, out: &mut Vec<u8>) {
        put_zig(out, i64::from(self.x));
        put_zig(out, i64::from(self.z));
        put_zig(out, i64::from(self.min_y));
        for c in &self.columns {
            put_var(out, u64::from(c.biome));
            out.push(c.light);
            out.push(c.runs.len() as u8);
            for r in &c.runs {
                put_zig(out, i64::from(r.top));
                put_var(out, u64::from(r.count));
                put_var(out, u64::from(r.state));
            }
        }
    }

    /// One chunk as `encode` wrote it; None for anything out of bounds.
    fn read(b: &mut Reader<'_>) -> Option<Self> {
        let x = b.zig()?;
        let z = b.zig()?;
        let min_y = b.zig()?;
        if x.abs() > MAX_CHUNK || z.abs() > MAX_CHUNK || !(-4096..=4096).contains(&min_y) {
            return None;
        }
        let min_y = min_y as i32;
        let mut columns = Vec::with_capacity(256);
        for _ in 0..256 {
            let biome = u16::try_from(b.var()?).ok()?;
            let light = b.u8()?.min(15);
            let n = usize::from(b.u8()?);
            if n > MAX_RUNS {
                return None;
            }
            let mut runs = Vec::with_capacity(n);
            for _ in 0..n {
                let top = b.zig()?;
                let count = b.var()?;
                let state = u32::try_from(b.var()?).ok()?;
                if !(i64::from(min_y)..=i64::from(min_y) + 8192).contains(&top) || count == 0 || count > 8192 {
                    return None;
                }
                runs.push(Run { top: top as i32, count: count as u32, state });
            }
            columns.push(SharedColumn { biome, light, runs });
        }
        Some(Self { x: x as i32, z: z as i32, min_y, columns })
    }

    pub fn decode(data: &[u8]) -> Option<Self> {
        let mut b = Reader::new(data);
        let c = Self::read(&mut b)?;
        b.done().then_some(c)
    }
}

/// A 64-bit FNV-1a hash: whether a chunk's share changed.
fn share_hash(data: &[u8]) -> u64 {
    data.iter().fold(0xcbf2_9ce4_8422_2325, |h, &b| (h ^ u64::from(b)).wrapping_mul(0x0100_0000_01b3))
}

/// The client's hello: what it has of `dimension` (the one it is in), up
/// to version `since`.
pub fn encode_hello(dimension: &str, since: u64) -> Vec<u8> {
    let mut out = Vec::new();
    put_dimension(&mut out, MSG_HELLO, dimension);
    put_var(&mut out, since);
    out
}

pub fn decode_hello(data: &[u8]) -> Option<(String, u64)> {
    let mut b = Reader::new(data);
    (b.u8()? == MSG_HELLO && b.u8()? == SHARE_PROTOCOL).then_some(())?;
    let dimension = read_dimension(&mut b)?;
    let since = b.var()?;
    b.done().then_some((dimension, since))
}

/// What the server sends.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum FromServer {
    /// Chunks of `dimension`, each with its version.
    Chunks(String, Vec<(u64, SharedChunk)>),
    /// The catch-up of `dimension` is done: the player has it all up to
    /// version `upto`.
    Done(String, u64),
    /// The server shares its map: say what you have.
    Offer,
}

fn put_dimension(out: &mut Vec<u8>, kind: u8, dimension: &str) {
    out.extend([kind, SHARE_PROTOCOL]);
    let d = &dimension.as_bytes()[..dimension.len().min(MAX_DIMENSION)];
    put_var(out, d.len() as u64);
    out.extend_from_slice(d);
}

fn read_dimension(b: &mut Reader<'_>) -> Option<String> {
    let n = usize::try_from(b.var()?).ok()?;
    if n > MAX_DIMENSION {
        return None;
    }
    String::from_utf8(b.take(n)?.to_vec()).ok()
}

pub fn encode_offer() -> Vec<u8> {
    let mut out = Vec::new();
    put_dimension(&mut out, MSG_OFFER, "");
    out
}

pub fn encode_done(dimension: &str, upto: u64) -> Vec<u8> {
    let mut out = Vec::new();
    put_dimension(&mut out, MSG_DONE, dimension);
    put_var(&mut out, upto);
    out
}

impl FromServer {
    pub fn decode(data: &[u8]) -> Option<Self> {
        let mut b = Reader::new(data);
        let kind = b.u8()?;
        if b.u8()? != SHARE_PROTOCOL {
            return None;
        }
        let dimension = read_dimension(&mut b)?;
        let out = match kind {
            MSG_CHUNKS => {
                let n = usize::try_from(b.var()?).ok()?;
                if n > MESSAGE_BYTES {
                    return None;
                }
                let mut chunks = Vec::new();
                for _ in 0..n {
                    let version = b.var()?;
                    let len = usize::try_from(b.var()?).ok()?;
                    chunks.push((version, SharedChunk::decode(b.take(len)?)?));
                }
                Self::Chunks(dimension, chunks)
            }
            MSG_DONE => Self::Done(dimension, b.var()?),
            MSG_OFFER => Self::Offer,
            _ => return None,
        };
        b.done().then_some(out)
    }
}

/// Packs `(version, encoded chunk)`s into messages of at most
/// `MESSAGE_BYTES`, taking from the front of `out` while `budget` bytes and
/// `MESSAGES_PER_TICK` messages last. A chunk too big for any message is
/// dropped.
fn pack_chunks(dimension: &str, out: &mut VecDeque<(u64, Vec<u8>)>, mut budget: usize) -> Vec<Vec<u8>> {
    let mut messages = Vec::new();
    while messages.len() < MESSAGES_PER_TICK && !out.is_empty() && budget > 0 {
        let mut body = Vec::new();
        let mut n = 0u64;
        while let Some((_, bytes)) = out.front() {
            let need = bytes.len() + 20;
            if need > MESSAGE_BYTES - 200 {
                out.pop_front();
                continue;
            }
            if body.len() + need > MESSAGE_BYTES - 200 || (n > 0 && body.len() + need > budget) {
                break;
            }
            let (version, bytes) = out.pop_front().expect("front");
            put_var(&mut body, version);
            put_var(&mut body, bytes.len() as u64);
            body.extend_from_slice(&bytes);
            n += 1;
        }
        if n == 0 {
            break;
        }
        let mut msg = Vec::with_capacity(body.len() + 160);
        put_dimension(&mut msg, MSG_CHUNKS, dimension);
        put_var(&mut msg, n);
        msg.extend_from_slice(&body);
        budget = budget.saturating_sub(msg.len());
        messages.push(msg);
    }
    messages
}

// ---- The server's disk thread ------------------------------------------------------

/// A region file of the share: a header of `REGION_CHUNKS` entries
/// (version, hash, offset, length) and the chunks' bytes after it.
const SHARE_MAGIC: &[u8; 4] = b"ATS1";
const SHARE_HEADER: usize = 4 + REGION_CHUNKS * 24;
/// A chunk's bytes at most on disk: anything bigger is a broken file.
const MAX_CHUNK_BYTES: usize = 64 * 1024;

#[derive(Default)]
struct ShareRegion {
    chunks: HashMap<u16, (u64, u64, Vec<u8>)>,
    dirty: bool,
    used: u64,
}

/// A region file's header: each chunk's version, hash and bytes' place.
/// A chunk's entry in a region file's header: its index in the region,
/// version, hash, and where its bytes are (offset, length).
type HeaderEntry = (u16, u64, u64, usize, usize);

fn read_share_header(data: &[u8]) -> Option<Vec<HeaderEntry>> {
    if data.len() < SHARE_HEADER || &data[..4] != SHARE_MAGIC {
        return None;
    }
    let mut out = Vec::new();
    for i in 0..REGION_CHUNKS {
        let e = &data[4 + i * 24..4 + i * 24 + 24];
        let version = u64::from_le_bytes(e[0..8].try_into().ok()?);
        if version == 0 {
            continue;
        }
        let hash = u64::from_le_bytes(e[8..16].try_into().ok()?);
        let at = u32::from_le_bytes(e[16..20].try_into().ok()?) as usize;
        let len = u32::from_le_bytes(e[20..24].try_into().ok()?) as usize;
        if len > MAX_CHUNK_BYTES || at < SHARE_HEADER || at.checked_add(len)? > data.len() {
            continue;
        }
        out.push((i as u16, version, hash, at, len));
    }
    Some(out)
}

fn encode_share_region(region: &ShareRegion) -> Vec<u8> {
    let mut header = vec![0u8; SHARE_HEADER];
    header[..4].copy_from_slice(SHARE_MAGIC);
    let mut body = Vec::new();
    for (&i, (version, hash, bytes)) in &region.chunks {
        let e = 4 + usize::from(i) * 24;
        header[e..e + 8].copy_from_slice(&version.to_le_bytes());
        header[e + 8..e + 16].copy_from_slice(&hash.to_le_bytes());
        header[e + 16..e + 20].copy_from_slice(&((SHARE_HEADER + body.len()) as u32).to_le_bytes());
        header[e + 20..e + 24].copy_from_slice(&(bytes.len() as u32).to_le_bytes());
        body.extend_from_slice(bytes);
    }
    header.extend(body);
    header
}

/// What the server's thread asks of the disk thread.
enum Job {
    /// The index of every dimension folder under the share's.
    Index,
    Write { dimension: String, chunk: (i32, i32), version: u64, hash: u64, bytes: Vec<u8> },
    Read { player: u128, session: u64, dimension: String, chunks: Vec<(i32, i32)> },
    /// Write what changed.
    Flush,
}

/// What it answers.
enum Answer {
    /// A dimension's chunks on disk: (chunk, version, hash).
    Index(String, Vec<((i32, i32), u64, u64)>),
    /// The index is all there.
    Indexed,
    /// The chunks read for `player`, each with its version; one not found is
    /// left out.
    Read { player: u128, session: u64, asked: usize, found: Vec<(u64, Vec<u8>)> },
}

struct Disk {
    dir: PathBuf,
    regions: HashMap<(String, (i32, i32)), ShareRegion>,
    clock: u64,
}

impl Disk {
    fn region_path(&self, dimension: &str, r: (i32, i32)) -> PathBuf {
        self.dir.join(safe_name(dimension)).join(format!("r.{}.{}.ats", r.0, r.1))
    }

    fn region(&mut self, dimension: &str, r: (i32, i32)) -> &mut ShareRegion {
        self.clock += 1;
        let key = (dimension.to_owned(), r);
        if !self.regions.contains_key(&key) {
            self.trim();
            let mut region = ShareRegion::default();
            if let Ok(data) = std::fs::read(self.region_path(dimension, r))
                && let Some(entries) = read_share_header(&data)
            {
                for (i, version, hash, at, len) in entries {
                    region.chunks.insert(i, (version, hash, data[at..at + len].to_vec()));
                }
            }
            self.regions.insert(key.clone(), region);
        }
        let clock = self.clock;
        let region = self.regions.get_mut(&key).expect("just inserted");
        region.used = clock;
        region
    }

    /// Writes region `key` beside its file and renames it over: whole files only.
    fn write(&mut self, key: &(String, (i32, i32))) -> bool {
        let path = self.region_path(&key.0, key.1);
        let Some(region) = self.regions.get_mut(key) else {
            return true;
        };
        if !region.dirty {
            return true;
        }
        let bytes = encode_share_region(region);
        let tmp = path.with_extension("ats.tmp");
        let done = path
            .parent()
            .map_or(Ok(()), std::fs::create_dir_all)
            .and_then(|()| std::fs::write(&tmp, bytes))
            .and_then(|()| std::fs::rename(&tmp, &path));
        if done.is_err() {
            let _ = std::fs::remove_file(&tmp);
            return false;
        }
        region.dirty = false;
        true
    }

    /// Closes the least used regions past `SHARE_CACHE`, written first; one
    /// that can't be written stays.
    fn trim(&mut self) {
        let mut kept = HashSet::new();
        while self.regions.len() >= SHARE_CACHE + kept.len() {
            let Some(oldest) = self
                .regions
                .iter()
                .filter(|(k, _)| !kept.contains(*k))
                .min_by_key(|(_, r)| r.used)
                .map(|(k, _)| k.clone())
            else {
                break;
            };
            if self.write(&oldest) {
                self.regions.remove(&oldest);
            } else {
                kept.insert(oldest);
            }
        }
    }

    fn flush(&mut self) {
        let keys: Vec<_> = self.regions.keys().cloned().collect();
        for k in keys {
            self.write(&k);
        }
    }

    fn unsaved(&self) -> usize {
        self.regions.values().filter(|r| r.dirty).count()
    }

    fn index(&self, answer: &std::sync::mpsc::Sender<Answer>) {
        let Ok(dims) = std::fs::read_dir(&self.dir) else {
            return;
        };
        for d in dims.flatten() {
            let Some(dimension) = d.path().join("dimension.txt").to_str().and_then(|p| std::fs::read_to_string(p).ok())
            else {
                continue;
            };
            let dimension = dimension.trim().to_owned();
            let mut all = Vec::new();
            let Ok(files) = std::fs::read_dir(d.path()) else {
                continue;
            };
            for f in files.flatten() {
                let name = f.file_name().to_string_lossy().into_owned();
                let Some(rest) = name.strip_prefix("r.").and_then(|n| n.strip_suffix(".ats")) else {
                    continue;
                };
                let Some((rx, rz)) = rest.split_once('.') else {
                    continue;
                };
                let (Ok(rx), Ok(rz)) = (rx.parse::<i32>(), rz.parse::<i32>()) else {
                    continue;
                };
                // The header only.
                let mut head = vec![0u8; SHARE_HEADER];
                let read = std::fs::File::open(f.path()).and_then(|mut file| {
                    use std::io::Read;
                    file.read_exact(&mut head)
                });
                if read.is_err() || &head[..4] != SHARE_MAGIC {
                    continue;
                }
                for i in 0..REGION_CHUNKS {
                    let e = &head[4 + i * 24..4 + i * 24 + 16];
                    let version = u64::from_le_bytes(e[0..8].try_into().unwrap_or_default());
                    let hash = u64::from_le_bytes(e[8..16].try_into().unwrap_or_default());
                    if version != 0 {
                        let chunk = (rx * REGION + (i as i32 % REGION), rz * REGION + (i as i32 / REGION));
                        all.push((chunk, version, hash));
                    }
                }
            }
            let _ = answer.send(Answer::Index(dimension, all));
        }
    }

    fn run(mut self, jobs: std::sync::mpsc::Receiver<Job>, answer: std::sync::mpsc::Sender<Answer>) {
        let mut last_flush = Instant::now();
        loop {
            let job = jobs.recv_timeout(std::time::Duration::from_secs(5));
            match job {
                Ok(Job::Index) => {
                    self.index(&answer);
                    let _ = answer.send(Answer::Indexed);
                }
                Ok(Job::Write { dimension, chunk, version, hash, bytes }) => {
                    let r = (region_of(chunk.0), region_of(chunk.1));
                    let key = (dimension.clone(), r);
                    // Too much unwritten (a full disk): drop it; the chunk is
                    // shared again when it next loads.
                    if !self.regions.get(&key).is_some_and(|r| r.dirty) && self.unsaved() >= MAX_UNSAVED {
                        continue;
                    }
                    if !self.dir.join(safe_name(&dimension)).join("dimension.txt").exists() {
                        let d = self.dir.join(safe_name(&dimension));
                        let _ = std::fs::create_dir_all(&d).and_then(|()| std::fs::write(d.join("dimension.txt"), &dimension));
                    }
                    let region = self.region(&dimension, r);
                    region.chunks.insert(region_index(chunk.0, chunk.1) as u16, (version, hash, bytes));
                    region.dirty = true;
                }
                Ok(Job::Read { player, session, dimension, chunks }) => {
                    let asked = chunks.len();
                    let mut found = Vec::new();
                    for c in chunks {
                        let region = self.region(&dimension, (region_of(c.0), region_of(c.1)));
                        if let Some((version, _, bytes)) = region.chunks.get(&(region_index(c.0, c.1) as u16)) {
                            found.push((*version, bytes.clone()));
                        }
                    }
                    let _ = answer.send(Answer::Read { player, session, asked, found });
                }
                Ok(Job::Flush) => {
                    self.flush();
                    last_flush = Instant::now();
                }
                Err(std::sync::mpsc::RecvTimeoutError::Timeout) => {}
                Err(std::sync::mpsc::RecvTimeoutError::Disconnected) => {
                    self.flush();
                    return;
                }
            }
            if last_flush.elapsed().as_secs() >= 10 {
                self.flush();
                last_flush = Instant::now();
            }
        }
    }
}

// ---- The server's side ---------------------------------------------------------------

/// A region's chunks in the server's index: index in region → (version,
/// hash).
type RegionIndex = HashMap<u16, (u64, u64)>;

/// A player taking the share: their catch-up, walking out from where they
/// were, then the changes since.
#[derive(Debug, Default)]
struct Follower {
    /// Each hello starts a new one: the disk's answers to an older one are
    /// left out.
    session: u64,
    dimension: String,
    since: u64,
    upto: u64,
    /// The chunk the walk is centred on, and the regions left to walk,
    /// nearest first (filled at the first step).
    at: (i32, i32),
    regions: std::collections::BinaryHeap<std::cmp::Reverse<(i64, i32, i32)>>,
    started: bool,
    walked: bool,
    /// Chunks to read, nearest first.
    ready: VecDeque<(i32, i32)>,
    waiting: usize,
    /// Read and waiting to be sent.
    out: VecDeque<(u64, Vec<u8>)>,
    live: VecDeque<(i32, i32)>,
    live_set: HashSet<(i32, i32)>,
    done_sent: bool,
    hello_at: Option<Instant>,
}

/// The server's share of one world.
#[derive(Default)]
pub struct ShareServer {
    /// The share's folder (`<world>/atlas-share`); None: closed.
    pub dir: Option<PathBuf>,
    /// Dimension → region → chunk index in region → (version, hash).
    index: HashMap<String, HashMap<(i32, i32), RegionIndex>>,
    /// The farthest region from the origin, per dimension, for the walks.
    reach: HashMap<String, i32>,
    indexed: bool,
    followers: HashMap<u128, Follower>,
    /// The players told the map is shared.
    offered: HashSet<u128>,
    sessions: u64,
    next_version: u64,
    total: usize,
    pub full: bool,
    jobs: Option<std::sync::mpsc::Sender<Job>>,
    answers: Option<std::sync::mpsc::Receiver<Answer>>,
    thread: Option<std::thread::JoinHandle<()>>,
}

impl std::fmt::Debug for ShareServer {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ShareServer").field("dir", &self.dir).field("total", &self.total).finish()
    }
}

impl ShareServer {
    /// Opens the share in `dir` (a world's), starting its disk thread and
    /// reading its index there.
    pub fn open(&mut self, dir: PathBuf) {
        if self.dir.as_ref() == Some(&dir) {
            return;
        }
        self.close();
        let (jobs, rx) = std::sync::mpsc::channel();
        let (tx, answers) = std::sync::mpsc::channel();
        let disk = Disk { dir: dir.clone(), regions: HashMap::new(), clock: 0 };
        let Ok(thread) = std::thread::Builder::new().name("atlas-share".into()).spawn(move || disk.run(rx, tx)) else {
            return;
        };
        self.thread = Some(thread);
        let _ = jobs.send(Job::Index);
        self.jobs = Some(jobs);
        self.answers = Some(answers);
        self.dir = Some(dir);
    }

    /// Stops the disk thread once it has written what changed, and waits
    /// for it: only as a world closes, so the next share of the folder reads
    /// it whole.
    pub fn close(&mut self) {
        // Closing the channel has it write and stop.
        self.jobs = None;
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
        *self = Self::default();
    }

    /// Closes without waiting: the disk thread writes what changed and
    /// stops on its own. Join the handle before the folder is opened again.
    pub fn detach(&mut self) -> Option<std::thread::JoinHandle<()>> {
        self.jobs = None;
        let thread = self.thread.take();
        *self = Self::default();
        thread
    }

    pub fn ready(&self) -> bool {
        self.indexed
    }

    fn version_of(&self, dimension: &str, chunk: (i32, i32)) -> Option<(u64, u64)> {
        let r = (region_of(chunk.0), region_of(chunk.1));
        self.index.get(dimension)?.get(&r)?.get(&(region_index(chunk.0, chunk.1) as u16)).copied()
    }

    fn put_index(&mut self, dimension: &str, chunk: (i32, i32), version: u64, hash: u64) -> bool {
        let r = (region_of(chunk.0), region_of(chunk.1));
        let regions = self.index.entry(dimension.to_owned()).or_default();
        let fresh = !regions.get(&r).is_some_and(|m| m.contains_key(&(region_index(chunk.0, chunk.1) as u16)));
        if fresh && self.total >= MAX_SHARED_CHUNKS {
            self.full = true;
            return false;
        }
        regions.entry(r).or_default().insert(region_index(chunk.0, chunk.1) as u16, (version, hash));
        if fresh {
            self.total += 1;
        }
        let reach = self.reach.entry(dimension.to_owned()).or_default();
        *reach = (*reach).max(r.0.abs()).max(r.1.abs());
        self.next_version = self.next_version.max(version + 1);
        true
    }

    /// A chunk's share as the server sees it now: kept, and sent to whoever
    /// follows the dimension, when it changed. True when it did.
    pub fn observe(&mut self, dimension: &str, chunk: &SharedChunk) -> bool {
        if !self.indexed || self.jobs.is_none() {
            return false;
        }
        let key = (chunk.x, chunk.z);
        let mut bytes = Vec::new();
        chunk.encode(&mut bytes);
        let hash = share_hash(&bytes);
        if self.version_of(dimension, key).is_some_and(|(_, h)| h == hash) {
            return false;
        }
        let version = self.next_version.max(1);
        if !self.put_index(dimension, key, version, hash) {
            return false;
        }
        if let Some(jobs) = &self.jobs {
            let _ = jobs.send(Job::Write { dimension: dimension.to_owned(), chunk: key, version, hash, bytes });
        }
        for f in self.followers.values_mut() {
            if f.dimension == dimension && f.hello_at.is_some() && version > f.upto && f.live_set.insert(key) {
                f.live.push_back(key);
                if f.live.len() > MAX_LIVE
                    && let Some(old) = f.live.pop_front()
                {
                    f.live_set.remove(&old);
                }
            }
        }
        true
    }

    /// A player's hello: they have `dimension` up to `since`, at chunk
    /// `at`. A hello again within two seconds is ignored.
    pub fn hello(&mut self, player: u128, dimension: &str, since: u64, at: (i32, i32)) {
        if !self.offered.contains(&player) {
            return;
        }
        let upto = self.next_version.saturating_sub(1);
        let f = self.followers.entry(player).or_default();
        if f.dimension == dimension
            && f.hello_at.is_some_and(|t| t.elapsed().as_secs() < 2)
            && !f.done_sent
        {
            // Coalesce duplicate in-flight hellos, but let a client restart
            // immediately after it reports an incomplete (overflowed) catch-up.
            return;
        }
        self.sessions += 1;
        *f = Follower {
            session: self.sessions,
            dimension: dimension.to_owned(),
            since,
            upto,
            at,
            hello_at: Some(Instant::now()),
            ..Follower::default()
        };
    }

    /// Has the disk thread write what changed (a level closed).
    pub fn flush(&self) {
        if let Some(jobs) = &self.jobs {
            let _ = jobs.send(Job::Flush);
        }
    }

    pub fn leave(&mut self, player: u128) {
        self.followers.remove(&player);
        self.offered.remove(&player);
    }

    /// `allowed`: the players the map is shared with now. Offers it to the
    /// new ones (once the index is read) and stops it for those no longer
    /// in.
    pub fn offers(&mut self, allowed: &[u128]) -> Vec<(u128, Vec<u8>)> {
        self.offered.retain(|p| allowed.contains(p));
        self.followers.retain(|p, _| allowed.contains(p));
        if !self.indexed {
            return Vec::new();
        }
        allowed
            .iter()
            .filter(|p| self.offered.insert(**p))
            .map(|p| (*p, encode_offer()))
            .collect()
    }

    /// Takes the disk thread's answers.
    fn take_answers(&mut self) {
        let mut got = Vec::new();
        if let Some(answers) = &self.answers {
            while let Ok(a) = answers.try_recv() {
                got.push(a);
                if got.len() >= 64 {
                    break;
                }
            }
        }
        for a in got {
            match a {
                Answer::Index(dimension, all) => {
                    for (chunk, version, hash) in all {
                        if !self.put_index(&dimension, chunk, version, hash) {
                            break;
                        }
                    }
                }
                Answer::Indexed => self.indexed = true,
                Answer::Read { player, session, asked, found } => {
                    if let Some(f) = self.followers.get_mut(&player)
                        && f.session == session
                    {
                        f.waiting = f.waiting.saturating_sub(asked);
                        f.out.extend(found);
                    }
                }
            }
        }
    }

    /// Once a server tick: moves each follower's catch-up on and gives the
    /// messages to send, at most `rate` bytes a second each. `here`: each
    /// player's dimension now; a catch-up of another waits (the player's
    /// hello can come before the server has them there, and a new hello
    /// replaces it once they are gone).
    pub fn tick(&mut self, rate: usize, here: &HashMap<u128, String>) -> Vec<(u128, Vec<u8>)> {
        self.take_answers();
        if !self.indexed {
            return Vec::new();
        }
        let budget = (rate / 20).max(MESSAGE_BYTES / 4);
        let mut sends = Vec::new();
        let ids: Vec<u128> = self.followers.keys().copied().collect();
        for id in ids {
            let Some(mut f) = self.followers.remove(&id) else {
                continue;
            };
            if f.hello_at.is_some() && here.get(&id) == Some(&f.dimension) {
                self.walk(&mut f);
                // Changes first, then the catch-up.
                while f.ready.len() < IN_FLIGHT * 2
                    && let Some(c) = f.live.pop_front()
                {
                    f.live_set.remove(&c);
                    f.ready.push_front(c);
                }
                if f.waiting == 0 && f.out.len() < IN_FLIGHT && !f.ready.is_empty() {
                    let n = f.ready.len().min(IN_FLIGHT);
                    let chunks: Vec<_> = f.ready.drain(..n).collect();
                    f.waiting = chunks.len();
                    if let Some(jobs) = &self.jobs {
                        let _ = jobs.send(Job::Read { player: id, session: f.session, dimension: f.dimension.clone(), chunks });
                    }
                }
                for msg in pack_chunks(&f.dimension, &mut f.out, budget) {
                    sends.push((id, msg));
                }
                if f.walked && f.ready.is_empty() && f.waiting == 0 && f.out.is_empty() && !f.done_sent {
                    sends.push((id, encode_done(&f.dimension, f.upto)));
                    f.done_sent = true;
                }
            }
            self.followers.insert(id, f);
        }
        sends
    }

    /// Walks a follower's catch-up out a few regions a tick, nearest region
    /// first: the chunks newer than they have, nearest first.
    fn walk(&self, f: &mut Follower) {
        if f.walked || f.ready.len() >= IN_FLIGHT * 2 {
            return;
        }
        let Some(regions) = self.index.get(&f.dimension) else {
            f.walked = true;
            return;
        };
        let distance = |c: (i32, i32)| i64::from((c.0 - f.at.0).abs().max((c.1 - f.at.1).abs()));
        if !f.started {
            // Heapified in one go: linear in the regions.
            let mid = |r: (i32, i32)| (r.0 * REGION + REGION / 2, r.1 * REGION + REGION / 2);
            f.regions = regions.keys().map(|&r| std::cmp::Reverse((distance(mid(r)), r.0, r.1))).collect();
            f.started = true;
        }
        for _ in 0..REGIONS_PER_TICK {
            let Some(std::cmp::Reverse((_, rx, rz))) = f.regions.pop() else {
                f.walked = true;
                return;
            };
            let Some(chunks) = regions.get(&(rx, rz)) else {
                continue;
            };
            let mut new: Vec<(i32, i32)> = chunks
                .iter()
                .filter(|(_, (v, _))| *v > f.since && *v <= f.upto)
                .map(|(&i, _)| (rx * REGION + i32::from(i) % REGION, rz * REGION + i32::from(i) / REGION))
                .collect();
            new.sort_by_key(|&c| distance(c));
            f.ready.extend(new);
        }
    }
}

// ---- The client's side -----------------------------------------------------------------

/// What came from the server, in order, waiting to be coloured.
#[derive(Debug)]
pub enum Shared {
    Chunk(SharedChunk),
    Done(u64),
}

/// The client's share of the map it is on.
#[derive(Debug, Default)]
pub struct ShareClient {
    /// The server's version this map has everything up to.
    pub since: u64,
    pub inbox: VecDeque<Shared>,
    /// Some came that the inbox had no room for: this catch-up isn't whole.
    pub dropped: bool,
    /// The dimension the hello was sent for (and the map folder), so it is
    /// sent again on a change.
    pub hello_for: Option<PathBuf>,
    /// Chunks received.
    pub received: u64,
}

/// The client's side of a connection: whether the server offered its map
/// (kept across dimensions, unlike `ShareClient`).
#[derive(Debug, Default)]
pub struct ShareLink {
    pub offered: bool,
    /// The server the offer came from (the world key).
    pub from: Option<String>,
}

pub const SHARED_FILE: &str = "shared.txt";

impl ShareClient {
    /// A message from the server, for the map of `dimension`.
    pub fn receive(&mut self, dimension: &str, data: &[u8]) {
        match FromServer::decode(data) {
            Some(FromServer::Offer) => {}
            Some(FromServer::Chunks(d, chunks)) if d == dimension => {
                for (_, c) in chunks {
                    if self.inbox.len() >= MAX_INBOX {
                        self.dropped = true;
                        continue;
                    }
                    self.received += 1;
                    self.inbox.push_back(Shared::Chunk(c));
                }
            }
            Some(FromServer::Done(d, upto)) if d == dimension => {
                if self.dropped {
                    // The inbox overflowed, so this catch-up was incomplete.
                    // Re-open the hello gate: the bridge will request the
                    // missing range again after it drains the queued chunks.
                    self.dropped = false;
                    self.hello_for = None;
                } else {
                    self.inbox.push_back(Shared::Done(upto));
                }
            }
            _ => {}
        }
    }

    /// Reads `since` from the map folder.
    pub fn open(&mut self, dir: Option<&std::path::Path>) {
        let since = dir
            .and_then(|d| std::fs::read_to_string(d.join(SHARED_FILE)).ok())
            .and_then(|t| t.lines().find_map(|l| l.strip_prefix("since=")?.trim().parse().ok()))
            .unwrap_or(0);
        *self = Self { since, ..Self::default() };
    }

    /// Writes `since` to the map folder, beside and renamed over.
    pub fn save(&self, dir: &std::path::Path) -> bool {
        let tmp = dir.join(format!("{SHARED_FILE}.tmp"));
        let done = std::fs::create_dir_all(dir)
            .and_then(|()| std::fs::write(&tmp, format!("since={}\n", self.since)))
            .and_then(|()| std::fs::rename(&tmp, dir.join(SHARED_FILE)));
        if done.is_err() {
            let _ = std::fs::remove_file(&tmp);
        }
        done.is_ok()
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn reset_clears_interactions_when_pointer_up_is_lost() {
        let mut state = super::State::default();
        state.mode = super::Mode::Map;
        state.map.dragging = true;
        state.slider = Some((0, [10.0, 20.0, 30.0, 8.0]));
        state.pointer_buttons.insert(0);
        state.pointer_buttons.insert(1);
        state.draw.erasing = true;

        state.reset();

        assert_eq!(state.mode, super::Mode::Closed);
        assert!(!state.map.dragging);
        assert!(state.slider.is_none());
        assert!(state.pointer_buttons.is_empty());
        assert!(!state.draw.erasing);
    }

    use super::*;

    const KEYS: [&str; 4] = [DEFAULT_MAP, DEFAULT_CREATE, DEFAULT_LIST, DEFAULT_SETTINGS];

    fn here(dim: &str) -> Here {
        Here {
            pos: [10.7, 64.0, -3.2],
            dimension: dim.into(),
            yaw: 0.0,
        }
    }

    fn measure(s: &str) -> f32 {
        s.chars().count() as f32 * 6.0
    }

    #[test]
    fn minimap_defaults_match_horizon_corner_map_and_expose_shape_choices() {
        let settings = Settings::default();
        assert!(settings.minimap);
        assert_eq!(settings.corner, 0, "shared JourneyMap minimap default must match upstream");
        assert_eq!(settings.size, 25);
        assert!(!settings.round, "square is the default shape");
        assert!(!settings.rotate, "north-up is the default orientation");
        assert_eq!(settings.zoom, 1.0);
        assert_eq!(settings.names, 0, "match JourneyMap no-name radar default");
        assert_eq!(settings.arrow_color, 0, "match JourneyMap red arrow default");
        assert!(settings.always_map_caves, "fresh installs keep independent height bands populated like the configured JourneyMap layer behavior");
        assert_eq!(CORNER_CHOICES[settings.corner], ("top_left", "Top Left"));
        assert_eq!(NAME_MODES[settings.names], ("none", "No Names"));
        assert_eq!(ARROW_COLORS[settings.arrow_color], ("red", "Red"));
        assert_eq!(CORNER_CHOICES.len(), 4);
        assert_eq!(SHAPES, &[("square", "Square"), ("round", "Round")]);
    }

    #[test]
    fn switching_worlds_discards_the_previous_minimap_frame() {
        let dir = std::env::temp_dir().join(format!("atlas-world-switch-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let mut state = State::default();
        state.world = Some("world-first-save".into());
        state.mini_image = vec![255; 16];
        state.mini_grid = Some(mini_grid(8.0, 12.0, 0.0, false, 1.0, 2));
        state.mini_n = 2;
        state.mini_ready = true;
        state.mini_uploaded = Some(Instant::now());
        state.mini_composed = Some(Instant::now());
        state.share_link = ShareLink { offered: true, from: Some("old-server".into()) };

        state.load_world(Some("world-second-save".into()), dir.clone());

        assert!(!state.share_link.offered);
        assert!(state.share_link.from.is_none());
        assert_eq!(state.world.as_deref(), Some("world-second-save"));
        assert!(state.mini_image.is_empty());
        assert!(state.mini_grid.is_none(), "a new save must not inherit the previous world's player-centred minimap grid");
        assert_eq!(state.mini_n, 2, "switching worlds preserves the configured minimap texture side");
        assert!(!state.mini_ready);
        assert!(state.mini_uploaded.is_none());
        assert!(state.mini_composed.is_none());
        let _ = std::fs::remove_dir_all(&dir);
    }

    fn grass(height: i16) -> Tile {
        let mut t = Tile::blank(-64);
        t.color = [LAND | 0x5D_A040; 256];
        t.height = [height; 256];
        t
    }

    #[test]
    fn waypoint_name_can_be_erased_and_map_back_closes_the_screen() {
        let mut state = State::default();
        state.mode = Mode::Edit(Editor {
            index: None,
            name: "Base".into(),
            coords: ["10".into(), "64".into(), "-3".into()],
            dimension: OVERWORLD.into(),
            color: 0xFFFFFF,
            hidden: false,
            focus: Field::Name,
            back: Back::Game,
            error: None,
            suggested: false,
        });

        // The visible Del control and Android/hardware Backspace share the
        // same editing semantics: remove one trailing character.
        state.act(Action::EraseChar, None);
        assert_eq!(match &state.mode { Mode::Edit(e) => e.name.as_str(), _ => "" }, "Bas");
        state.key("key.keyboard.backspace", false, None, KEYS);
        assert_eq!(match &state.mode { Mode::Edit(e) => e.name.as_str(), _ => "" }, "Ba");

        state.open_map(None, None);
        let (_, widgets) = state.screen([480.0, 270.0], [0.0, 0.0], None, &measure);
        let close = widgets.iter().find(|w| w.action == Action::Close)
            .expect("map toolbar Back button must dispatch Action::Close");
        state.press(0, [close.rect[0] + 1.0, close.rect[1] + 1.0], &widgets, None);
        assert_eq!(state.mode, Mode::Closed);
        assert!(state.take_close(), "map close must request the game screen transition");
    }

    #[test]
    fn storage_round_trips_odd_names() {
        let list = vec![
            Waypoint {
                name: "Base\twith\\tab".into(),
                pos: [-12, 70, 300],
                dimension: NETHER.into(),
                color: 0xFF5555,
                hidden: true,
                ..Waypoint::default()
            },
            Waypoint {
                name: "Ünïcode ⛏".into(),
                pos: [0, -64, 0],
                dimension: OVERWORLD.into(),
                color: 0x00AA00,
                hidden: false,
                ..Waypoint::default()
            },
        ];
        assert_eq!(decode(&encode(&list)), list);
        assert!(decode("garbage\n1\t2").is_empty());
    }

    #[test]
    fn server_folders_by_address_name_or_base_domain() {
        let list = vec![
            ("  Anarchy ".to_owned(), "Connect.2b2t.org".to_owned()),
            (String::new(), "unnamed.example.net".to_owned()),
        ];
        let key = |mode, address| server_key(mode, address, &list);
        assert_eq!(key(0, " Connect.2B2T.org "), "server-connect.2b2t.org");
        assert_eq!(key(FOLDER_NAME, "connect.2b2t.org"), "server-name-Anarchy");
        // Not listed, or listed without a name: the address.
        assert_eq!(key(FOLDER_NAME, "other.net:25570"), "server-other.net:25570");
        assert_eq!(key(FOLDER_NAME, "unnamed.example.net"), "server-unnamed.example.net");
        assert_eq!(key(FOLDER_DOMAIN, "connect.2b2t.org"), "server-2b2t.org");
        assert_eq!(key(FOLDER_DOMAIN, "a.b.example.net:25565"), "server-example.net");
        assert_eq!(key(FOLDER_DOMAIN, "a.example.net:25570"), "server-example.net:25570");
        assert_eq!(key(FOLDER_DOMAIN, "localhost"), "server-localhost");
        assert_eq!(key(FOLDER_DOMAIN, "192.168.1.20:25565"), "server-192.168.1.20");
        assert_eq!(key(FOLDER_DOMAIN, "[::1]:25570"), "server-[::1]:25570");
        assert_eq!(key(FOLDER_DOMAIN, "example.net."), "server-example.net");
        // Whatever the name, the folder is a plain name.
        assert_eq!(safe_name(&key(FOLDER_NAME, "connect.2b2t.org")), "server-name-Anarchy");
    }

    #[test]
    fn lines_drawn_on_the_world_map_are_kept_undone_and_erased() {
        let dir = std::env::temp_dir().join(format!("atlas-draw-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let file = map_dir(&dir, "world-draw", OVERWORLD).join(DRAWINGS_FILE);
        let measure = |t: &str| t.len() as f32 * 6.0;
        let size = [480.0, 270.0];
        let h = here(OVERWORLD);
        let mut s = State::default();
        s.load_world(Some("world-draw".into()), dir.clone());
        s.open_map(Some(&h), None);
        s.screen(size, [100.0, 100.0], Some(&h), &measure);
        let centre = s.map.centre;

        s.key("key.keyboard.d", false, Some(&h), KEYS);
        assert!(s.draw.on);
        // A line across: drawn, not a drag of the map, and written.
        s.press(0, [100.0, 100.0], &[], Some(&h));
        for i in 1..=20 {
            assert!(s.drag(0, [5.0, 0.0], [100.0 + 5.0 * i as f32, 100.0]));
        }
        s.release(0);
        assert_eq!(s.map.centre, centre);
        let saved = decode_drawings(&std::fs::read_to_string(&file).unwrap());
        assert_eq!(saved.len(), 1);
        assert!(saved[0].points.len() >= 20, "{}", saved[0].points.len());
        assert_eq!(saved[0].color, DRAW_COLORS[0].0);
        let (draws, _) = s.screen(size, [0.0, 0.0], Some(&h), &measure);
        assert!(draws.iter().any(|d| matches!(d, Draw::Quad(_, c) if *c == DRAW_COLORS[0].0)));

        // Another, red, then undone.
        s.act(Action::DrawColor, Some(&h));
        s.press(0, [100.0, 200.0], &[], Some(&h));
        s.drag(0, [0.0, -20.0], [100.0, 180.0]);
        s.release(0);
        assert_eq!(decode_drawings(&std::fs::read_to_string(&file).unwrap()).len(), 2);
        s.key("key.keyboard.z", false, Some(&h), KEYS);
        assert_eq!(decode_drawings(&std::fs::read_to_string(&file).unwrap()), saved);

        // Kept: a new start reads it back.
        let mut again = State::default();
        again.load_world(Some("world-draw".into()), dir.clone());
        again.open_map(Some(&h), None);
        let (draws, _) = again.screen(size, [0.0, 0.0], Some(&h), &measure);
        assert!(draws.iter().any(|d| matches!(d, Draw::Quad(_, c) if *c == DRAW_COLORS[0].0)));

        // The eraser: a miss leaves it, a right drag over it takes it.
        again.key("key.keyboard.d", false, Some(&h), KEYS);
        again.press(1, [150.0, 150.0], &[], Some(&h));
        again.release(1);
        assert!(file.exists());
        again.press(1, [150.0, 80.0], &[], Some(&h));
        again.drag(1, [0.0, 20.0], [150.0, 100.0]);
        again.release(1);
        assert!(!file.exists());
        // Off again, the map drags as before.
        again.key("key.keyboard.d", false, Some(&h), KEYS);
        again.press(0, [100.0, 100.0], &[], Some(&h));
        again.drag(0, [10.0, 0.0], [110.0, 100.0]);
        assert_ne!(again.map.centre, centre);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn drawings_read_back_what_they_wrote_and_skip_the_rest() {
        let lines = vec![
            Stroke { color: 0xFFE8_3030, points: vec![[1, -2], [-30000000, 30000000]] },
            Stroke { color: 0xFF10_1010, points: vec![[5, 5]] },
        ];
        assert_eq!(decode_drawings(&encode_drawings(&lines)), lines);
        let text = "zz 1,2\nffffffff\nffffffff 1,2 x,3 4,y 5,6\n\nffffffff 7\n";
        assert_eq!(decode_drawings(text), vec![Stroke { color: 0xFFFF_FFFF, points: vec![[1, 2], [5, 6]] }]);
    }

    #[test]
    fn a_servers_map_downloads_only_once_the_player_says_so() {
        let dir = std::env::temp_dir().join(format!("atlas-ask-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let measure = |t: &str| t.len() as f32 * 6.0;
        let h = here(OVERWORLD);
        let mut s = State::default();
        s.load_world(Some("server-example.net".into()), dir.clone());
        assert!(!s.share_asks() && s.take_share_hint().is_none());
        s.share_link.offered = true;
        // Offered: not downloading, asked once in chat and on the world map.
        assert!(!s.share_wanted() && s.share_asks());
        assert!(s.take_share_hint().is_some_and(|l| l.contains("world map")));
        assert!(s.take_share_hint().is_none());
        s.open_map(Some(&h), None);
        let (_, widgets) = s.screen([480.0, 270.0], [0.0, 0.0], Some(&h), &measure);
        let download = widgets.iter().find(|w| w.action == Action::ShareDownload).expect("asked");
        let at = [download.rect[0] + 1.0, download.rect[1] + 1.0];
        s.press(0, at, &widgets, Some(&h));
        assert!(s.share_wanted() && !s.share_asks());
        // Said in this player's own chat, not sent to the server.
        assert!(s.take_say().is_none());
        assert!(s.take_share_hint().is_some_and(|l| l.contains("downloading")));
        // Kept for this server.
        let mut again = State::default();
        again.load_world(Some("server-example.net".into()), dir.clone());
        assert!(again.share_wanted());
        again.maps.shared.inbox.push_back(Shared::Done(7));
        assert!(again.command("download never").contains("won't"));
        // What was on its way isn't taken.
        assert!(again.maps.shared.inbox.is_empty());
        let mut third = State::default();
        third.load_world(Some("server-example.net".into()), dir.clone());
        third.share_link.offered = true;
        assert!(!third.share_wanted() && !third.share_asks());
        // Another server asks again; Not now only till the next connection.
        third.load_world(Some("server-other.net".into()), dir.clone());
        third.share_link.offered = true;
        assert!(third.share_asks());
        third.act(Action::ShareLater, Some(&h));
        assert!(!third.share_asks() && !third.share_wanted());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn world_files_are_plain_names() {
        assert_eq!(world_file("server-mc.hypixel.net:25565"), "server-mc.hypixel.net_25565.txt");
        assert_eq!(world_file("world-New World"), "world-New_World.txt");
        let root = std::path::Path::new("/d");
        let d = map_dir(root, "world-A B", NETHER);
        assert_eq!(d, PathBuf::from("/d/maps/world-A_B/minecraft_the_nether"));
        assert_ne!(
            map_dir(root, "world-A", OVERWORLD),
            map_dir(root, "world-B", OVERWORLD),
            "different local save keys must never share terrain or waypoints"
        );
        assert_ne!(
            map_dir(root, "world-A", OVERWORLD),
            map_dir(root, "world-A", NETHER),
            "dimensions keep independent terrain and biome cuts"
        );
    }

    #[test]
    fn words() {
        assert_eq!(dimension_label(NETHER), "Nether");
        assert_eq!(dimension_label("mymod:deep_dark"), "deep dark");
        assert_eq!(distance_text(4.44, 10000, 1), "4.4m");
        assert_eq!(distance_text(15300.0, 10000, 1), "15.3km");
        assert_eq!(distance_text(99.0, 10000, 0), "99m");
        assert_eq!(key_char("key.keyboard.n"), Some('n'));
        assert_eq!(key_char("key.keyboard.f1"), None);
        assert_eq!(trim_float(1.0), "1");
        assert_eq!(trim_float(0.25), "0.3");
        assert_eq!(trim_float(4.0), "4");
    }

    #[test]
    fn projection_puts_what_is_ahead_in_the_middle() {
        let size = [400.0, 200.0];
        let view = basis(0.0, 0.0);
        // Facing south: a point straight ahead is in the centre...
        let c = project([0.0; 3], view, 70.0, [0.0, 0.0, 10.0], size).unwrap();
        assert!((c[0] - 200.0).abs() < 0.01 && (c[1] - 100.0).abs() < 0.01);
        // ...east (+X) is on the left, up is up, behind is nothing.
        let e = project([0.0; 3], view, 70.0, [3.0, 2.0, 10.0], size).unwrap();
        assert!(e[0] < 200.0 && e[1] < 100.0);
        assert!(project([0.0; 3], view, 70.0, [0.0, 0.0, -5.0], size).is_none());
        // Looking straight down still has a right vector.
        let down = basis(0.0, 90.0);
        let below = project([0.0; 3], down, 70.0, [0.0, -10.0, 0.0], size).unwrap();
        assert!((below[0] - 200.0).abs() < 0.01 && (below[1] - 100.0).abs() < 0.01);
        // The edge of the vertical field of view is the screen's edge.
        let t = (35f64).to_radians().tan();
        let top = project([0.0; 3], view, 70.0, [0.0, 10.0 * t, 10.0], size).unwrap();
        assert!(top[1].abs() < 0.01);
    }

    #[test]
    fn create_list_edit_hide_delete() {
        let mut s = State::default();
        s.open_create(&here(OVERWORLD), Back::Game, Some('b'));
        // The opening key's character is not typed.
        s.char_typed('b');
        s.char_typed('!');
        // Typing replaces the suggested name.
        let Mode::Edit(e) = &s.mode else { panic!() };
        assert_eq!(e.name, "!");
        assert_eq!(e.coords, ["10".to_string(), "64".into(), "-4".into()]);
        s.key("key.keyboard.backspace", false, None, KEYS);
        for c in "Home".chars() {
            s.char_typed(c);
        }
        s.key("key.keyboard.tab", false, None, KEYS);
        s.char_typed('x'); // not a number: ignored
        s.act(Action::Color(0x5555FF), None);
        s.key("key.keyboard.enter", false, None, KEYS);
        assert_eq!(s.waypoints.len(), 1);
        assert_eq!(s.waypoints[0].name, "Home");
        assert_eq!(s.waypoints[0].color, 0x5555FF);
        assert!(s.take_close());

        s.open_list(None);
        s.act(Action::Toggle(0), None);
        assert!(s.waypoints[0].hidden);
        s.selected = Some(0);
        s.act(Action::AddEdit, None);
        s.act(Action::CycleDimension, None);
        s.act(Action::Save, None);
        assert_eq!(s.waypoints[0].dimension, NETHER);
        assert_eq!(s.mode, Mode::List);

        s.act(Action::Delete(0), None);
        assert_eq!(s.waypoints.len(), 1, "asks first");
        s.act(Action::Delete(0), None);
        assert!(s.waypoints.is_empty());
    }

    #[test]
    fn editing_a_waypoint_keeps_delete_separate_from_clearing_the_name() {
        let mut s = State::default();
        s.waypoints.push(Waypoint {
            name: "Old base".into(),
            pos: [12, 64, -8],
            dimension: OVERWORLD.into(),
            ..Waypoint::default()
        });
        s.open_edit(0, Back::Map);
        let measure = |t: &str| t.chars().count() as f32 * 6.0;
        let (_, widgets) = s.screen([480.0, 270.0], [0.0, 0.0], None, &measure);
        assert!(widgets.iter().any(|w| w.action == Action::Focus(Field::Name)));
        assert!(widgets.iter().any(|w| matches!(&w.action, Action::Delete(0))));

        s.key(
            "key.keyboard.backspace",
            false,
            None,
            [DEFAULT_MAP, DEFAULT_CREATE, DEFAULT_LIST, DEFAULT_SETTINGS],
        );
        assert!(matches!(&s.mode, Mode::Edit(editor) if editor.name == "Old bas"));
        s.act(Action::Focus(Field::Name), None);
        s.act(Action::ClearName, None);
        assert!(matches!(&s.mode, Mode::Edit(editor) if editor.name.is_empty()));
        for c in "New base".chars() {
            s.char_typed(c);
        }
        s.act(Action::Save, None);

        assert_eq!(s.waypoints.len(), 1);
        assert_eq!(s.waypoints[0].name, "New base");
        assert_eq!(s.waypoints[0].pos, [12, 64, -8]);
        assert_eq!(s.mode, Mode::Map);
    }

    #[test]
    fn bad_coordinates_are_refused() {
        let mut s = State::default();
        s.open_create(&here(OVERWORLD), Back::List, None);
        s.act(Action::Focus(Field::Y), None);
        s.key("key.keyboard.delete", false, None, KEYS);
        s.act(Action::Save, None);
        let Mode::Edit(e) = &s.mode else { panic!() };
        assert!(e.error.is_some());
        assert!(s.waypoints.is_empty());
    }

    #[test]
    fn map_has_one_waypoint_entry_and_touch_back_returns_from_settings() {
        let mut s = State::default();
        s.open_map(None, None);
        let (_, widgets) = s.screen([480.0, 270.0], [0.0, 0.0], None, &measure);
        assert_eq!(
            widgets.iter().filter(|w| w.action == Action::OpenList).count(),
            1,
            "the map must expose Puntos only once"
        );

        s.act(Action::GoPage(Page::Main), None);
        let (_, widgets) = s.screen([480.0, 270.0], [0.0, 0.0], None, &measure);
        let back = widgets.iter().find(|w| w.action == Action::SettingsBack)
            .expect("settings must expose a touch Back button");
        s.press(0, [back.rect[0] + 1.0, back.rect[1] + 1.0], &widgets, None);
        assert_eq!(s.mode, Mode::Map, "Back from settings returns to the map");
    }

    #[test]
    fn screens_draw_and_clicks_find_their_buttons() {
        let mut s = State::default();
        s.waypoints.push(Waypoint {
            name: "Far away base with a very long name indeed".into(),
            pos: [100, 64, 100],
            dimension: OVERWORLD.into(),
            color: 0xFFAA00,
            hidden: false,
            ..Waypoint::default()
        });
        s.open_list(None);
        let (draws, widgets) = s.screen([480.0, 270.0], [0.0, 0.0], Some(&here(OVERWORLD)), &measure);
        assert!(draws.iter().any(|d| matches!(d, Draw::Text(t, _, _, _) if t == "Overworld")));
        // Nothing picked: the buttons for one are inert.
        assert!(!widgets.iter().any(|w| w.action == Action::Share(0)));
        let row = widgets.iter().find(|w| w.action == Action::Select(0)).unwrap();
        let at = [row.rect[0] + 1.0, row.rect[1] + 1.0];
        s.press(0, at, &widgets, None);
        assert_eq!(s.selected, Some(0));
        let (_, widgets) = s.screen([480.0, 270.0], [0.0, 0.0], Some(&here(OVERWORLD)), &measure);
        let share = widgets.iter().find(|w| w.action == Action::Share(0)).unwrap();
        let at = [share.rect[0] + 1.0, share.rect[1] + 1.0];
        assert_eq!(hit(&widgets, at), Some(Action::Share(0)));
        // Teleport only for operators, and it closes the screen.
        assert!(!widgets.iter().any(|w| w.action == Action::Teleport(0)));
        s.can_teleport = true;
        let (_, widgets) = s.screen([480.0, 270.0], [0.0, 0.0], Some(&here(OVERWORLD)), &measure);
        assert!(widgets.iter().any(|w| w.action == Action::Teleport(0)));
        s.act(Action::Teleport(0), None);
        assert_eq!(
            s.take_teleport().as_deref(),
            Some("/execute in minecraft:overworld run tp @s 100.5 64 100.5")
        );
        assert!(s.take_close());
        s.open_list(None);

        s.selected = Some(0);
        s.act(Action::AddEdit, None);
        let (_, widgets) = s.screen([480.0, 270.0], [0.0, 0.0], None, &measure);
        assert!(widgets.iter().any(|w| w.action == Action::Color(PALETTE[0])));
        assert!(widgets.iter().any(|w| w.action == Action::Save));
    }

    #[test]
    fn labels_show_only_visible_waypoints_of_this_dimension() {
        let mut s = State::default();
        let camera = Camera {
            pos: [0.5, 65.62, 0.5],
            yaw: 0.0,
            pitch: 0.0,
            fov: 70.0,
        };
        let mk = |name: &str, dim: &str, hidden| Waypoint {
            name: name.into(),
            pos: [0, 65, 20],
            dimension: dim.into(),
            color: 0x55FFFF,
            hidden,
            ..Waypoint::default()
        };
        s.waypoints = vec![mk("A", OVERWORLD, false), mk("B", OVERWORLD, true), mk("C", NETHER, false)];
        let draws = s.labels(camera, [0.5, 64.0, 0.5], OVERWORLD, [480.0, 270.0], &measure);
        let texts: Vec<&str> = draws
            .iter()
            .filter_map(|d| match d {
                Draw::Text(t, ..) | Draw::Label(t, ..) => Some(t.as_str()),
                _ => None,
            })
            .collect();
        assert_eq!(texts[..2], ["A", "A"]);
        assert!(texts[2].ends_with('m'), "the distance while looked at: {texts:?}");
        s.settings = Some(Settings {
            labels: false,
            ..Settings::default()
        });
        assert!(s.labels(camera, [0.5, 64.0, 0.5], OVERWORLD, [480.0, 270.0], &measure).is_empty());
    }

    #[test]
    fn beacons_rise_from_waypoints_in_view() {
        let mut s = State::default();
        let camera = Camera { pos: [0.5, 65.62, 0.5], yaw: 0.0, pitch: 0.0, fov: 70.0 };
        let at = |z: i32| Waypoint {
            name: "A".into(),
            pos: [0, 65, z],
            dimension: OVERWORLD.into(),
            color: 0x55FFFF,
            ..Waypoint::default()
        };
        // Ahead (south, yaw 0) and behind.
        s.waypoints = vec![at(40), at(-40)];
        let quads = |s: &State, size: [f32; 2]| -> Vec<[[f32; 2]; 4]> {
            s.labels(camera, [0.5, 64.0, 0.5], OVERWORLD, size, &measure)
                .into_iter()
                .filter_map(|d| match d {
                    Draw::Quad(q, c) => {
                        assert_eq!(c & RGB, 0x55FFFF);
                        Some(q)
                    }
                    _ => None,
                })
                .collect()
        };
        assert!(quads(&s, [480.0, 270.0]).is_empty(), "off by default");
        s.settings = Some(Settings { beacons: true, ..Settings::default() });
        let q = quads(&s, [480.0, 270.0]);
        // One beam (a glow and a core), only the one ahead: centred, from
        // the waypoint up past the top of the screen.
        assert_eq!(q.len(), 2);
        let mid = (q[0][0][0] + q[0][1][0]) / 2.0;
        assert!((mid - 240.0).abs() < 2.0, "{q:?}");
        assert!(q[0][0][1] > 135.0 && q[0][2][1] < 0.0, "{q:?}");
        // Nearer than the minimum distance: none.
        s.settings = Some(Settings { beacons: true, beacon_min: 100, ..Settings::default() });
        assert!(quads(&s, [480.0, 270.0]).is_empty());
    }

    fn shared_chunk(x: i32, z: i32, ground: u32) -> SharedChunk {
        let columns = (0..256)
            .map(|i| SharedColumn {
                biome: 3,
                light: (i % 16) as u8,
                runs: share_column(80, -64, |y| if y == 64 { ground } else if y < 64 { 7 } else { 0 }, |s| match s {
                    0 => Part::Skip,
                    _ => Part::Ground,
                }),
            })
            .collect();
        SharedChunk { x, z, min_y: -64, columns }
    }

    #[test]
    fn shared_columns_keep_what_a_map_shows() {
        // Air, a flower, two of water, sand: the flower and water kept, down
        // to the sand.
        let state = |y: i32| match y {
            70.. => 0,
            69 => 5,
            67 | 68 => 9,
            66 => 12,
            _ => 1,
        };
        let part = |s: u32| match s {
            0 => Part::Skip,
            5 => Part::Through,
            9 => Part::Fluid,
            _ => Part::Ground,
        };
        let runs = share_column(100, -64, state, part);
        assert_eq!(
            runs,
            [
                Run { top: 69, count: 1, state: 5 },
                Run { top: 68, count: 2, state: 9 },
                Run { top: 66, count: 1, state: 12 },
            ]
        );
        // Never more than MAX_RUNS, however striped.
        let striped = share_column(400, -64, |y| (y & 1) as u32 + 1, |_| Part::Through);
        assert_eq!(striped.len(), MAX_RUNS);
        let c = SharedChunk { x: 0, z: 0, min_y: -64, columns: vec![SharedColumn { biome: 2, light: 7, runs }; 256] };
        assert_eq!(c.state(3, 67, 9, 0), 9);
        assert_eq!(c.state(3, 75, 9, 0), 0);
        assert_eq!(c.top(), 69);
    }

    #[test]
    fn shared_chunks_round_trip_and_refuse_what_is_broken() {
        let c = shared_chunk(-12, 70_000, 4);
        let mut bytes = Vec::new();
        c.encode(&mut bytes);
        assert_eq!(SharedChunk::decode(&bytes), Some(c.clone()));
        // Cut short anywhere, or with anything after: refused.
        for n in [0, 1, 5, bytes.len() / 2, bytes.len() - 1] {
            assert!(SharedChunk::decode(&bytes[..n]).is_none(), "{n}");
        }
        let mut longer = bytes.clone();
        longer.push(0);
        assert!(SharedChunk::decode(&longer).is_none());
        // Past the world's edge: refused.
        let far = SharedChunk { x: 3_000_000, ..c.clone() };
        let mut b = Vec::new();
        far.encode(&mut b);
        assert!(SharedChunk::decode(&b).is_none());
        // Noise never panics, and never makes a huge chunk.
        let mut seed = 0x1234_5678u64;
        for _ in 0..2000 {
            let n = (seed % 600) as usize;
            let noise: Vec<u8> = (0..n)
                .map(|_| {
                    seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
                    (seed >> 33) as u8
                })
                .collect();
            if let Some(c) = SharedChunk::decode(&noise) {
                assert!(c.columns.iter().all(|c| c.runs.len() <= MAX_RUNS));
            }
            let _ = FromServer::decode(&noise);
            let _ = decode_hello(&noise);
            // Flipped bits of a real one.
            let mut bad = bytes.clone();
            let at = (seed as usize) % bad.len();
            bad[at] ^= 1 << (seed % 8);
            let _ = SharedChunk::decode(&bad);
        }
    }

    #[test]
    fn share_messages_stay_under_the_limits() {
        assert_eq!(decode_hello(&encode_hello(NETHER, 77)), Some((NETHER.to_owned(), 77)));
        let mut out: VecDeque<(u64, Vec<u8>)> = (0..40)
            .map(|i| {
                let mut b = Vec::new();
                shared_chunk(i, 0, 4).encode(&mut b);
                (i as u64 + 1, b)
            })
            .collect();
        let messages = pack_chunks(OVERWORLD, &mut out, usize::MAX);
        assert!(messages.len() <= MESSAGES_PER_TICK);
        let mut got = Vec::new();
        for m in &messages {
            assert!(m.len() <= 30_000, "{}", m.len());
            let Some(FromServer::Chunks(d, chunks)) = FromServer::decode(m) else {
                panic!("not chunks");
            };
            assert_eq!(d, OVERWORLD);
            got.extend(chunks.into_iter().map(|(v, c)| (v, c.x)));
        }
        // In order, none lost: what didn't fit waits.
        assert_eq!(got.len() + out.len(), 40);
        assert!(got.iter().enumerate().all(|(i, (v, x))| *v == i as u64 + 1 && *x == i as i32));
        // A small budget sends less, but always something.
        let mut few: VecDeque<_> = (0..10).map(|i| (i, vec![0u8; 3000])).collect();
        let m = pack_chunks(OVERWORLD, &mut few, 1);
        assert_eq!(m.len(), 1);
        assert_eq!(few.len(), 9);
        assert_eq!(FromServer::decode(&encode_done(NETHER, 9)), Some(FromServer::Done(NETHER.into(), 9)));
    }

    /// Ticks `server` until `until` says so, at most two seconds.
    fn tick_until(server: &mut ShareServer, sent: &mut Vec<(u128, Vec<u8>)>, until: impl Fn(&ShareServer, &[(u128, Vec<u8>)]) -> bool) {
        let start = Instant::now();
        while !until(server, sent) {
            assert!(start.elapsed().as_secs() < 5, "timed out");
            let here = HashMap::from([(1, OVERWORLD.to_owned()), (2, NETHER.to_owned()), (3, OVERWORLD.to_owned())]);
            sent.extend(server.tick(1 << 20, &here));
            std::thread::sleep(std::time::Duration::from_millis(2));
        }
    }

    fn received(sent: &[(u128, Vec<u8>)], player: u128) -> (Vec<(i32, i32)>, Option<u64>) {
        let mut chunks = Vec::new();
        let mut done = None;
        for (p, m) in sent.iter().filter(|(p, _)| *p == player) {
            let _ = p;
            match FromServer::decode(m) {
                Some(FromServer::Chunks(_, c)) => chunks.extend(c.into_iter().map(|(_, c)| (c.x, c.z))),
                Some(FromServer::Done(_, upto)) => done = Some(upto),
                Some(FromServer::Offer) => {}
                None => panic!("a broken message"),
            }
        }
        (chunks, done)
    }

    #[test]
    fn the_server_shares_its_map_nearest_first_and_keeps_it() {
        let dir = std::env::temp_dir().join(format!("atlas-share-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let mut server = ShareServer::default();
        server.open(dir.clone());
        let mut sent = Vec::new();
        tick_until(&mut server, &mut sent, |s, _| s.ready());
        // 70 chunks spread over regions, one far off.
        let mut all: Vec<(i32, i32)> = (0..69).map(|i| (i % 10 * 7 - 30, i / 10 * 9 - 20)).collect();
        all.push((5000, 5000));
        for &(x, z) in &all {
            assert!(server.observe(OVERWORLD, &shared_chunk(x, z, 4)));
        }
        // The same again changes nothing.
        assert!(!server.observe(OVERWORLD, &shared_chunk(-30, -20, 4)));
        // Not offered: a hello is ignored.
        server.hello(1, OVERWORLD, 0, (0, 0));
        assert!(server.tick(1 << 20, &HashMap::new()).is_empty());
        let offers = server.offers(&[1, 2, 3]);
        assert_eq!(offers.len(), 3);
        assert_eq!(FromServer::decode(&offers[0].1), Some(FromServer::Offer));
        assert!(server.offers(&[1, 2, 3]).is_empty(), "once");
        // A player at (0, 0) with nothing gets it all, then Done.
        server.hello(1, OVERWORLD, 0, (0, 0));
        tick_until(&mut server, &mut sent, |_, sent| received(sent, 1).1.is_some());
        let (chunks, done) = received(&sent, 1);
        assert_eq!(chunks.len(), all.len());
        assert_eq!(done, Some(all.len() as u64));
        assert_eq!(*chunks.last().unwrap(), (5000, 5000), "the far one last");
        // A client whose inbox overflowed may immediately restart once the
        // server has finished the previous catch-up and sent Done.
        sent.clear();
        server.hello(1, OVERWORLD, 0, (0, 0));
        tick_until(&mut server, &mut sent, |_, sent| received(sent, 1).1.is_some());
        assert_eq!(received(&sent, 1).1, Some(all.len() as u64));
        // A change reaches them live.
        sent.clear();
        assert!(server.observe(OVERWORLD, &shared_chunk(2, 2, 5)));
        tick_until(&mut server, &mut sent, |_, sent| !received(sent, 1).0.is_empty());
        assert_eq!(received(&sent, 1).0, [(2, 2)]);
        // Another dimension's player doesn't get it.
        server.hello(2, NETHER, 0, (0, 0));
        sent.clear();
        tick_until(&mut server, &mut sent, |_, sent| received(sent, 2).1.is_some());
        assert!(received(&sent, 2).0.is_empty());
        // A player who had up to 60 gets only what is newer.
        server.hello(3, OVERWORLD, 60, (0, 0));
        sent.clear();
        tick_until(&mut server, &mut sent, |_, sent| received(sent, 3).1.is_some());
        assert_eq!(received(&sent, 3).0.len(), all.len() + 1 - 60);

        // Closed and opened again: the index is read from disk, so nothing
        // known is shared again, and versions go on.
        server.close();
        let mut server = ShareServer::default();
        server.open(dir.clone());
        let mut s = Vec::new();
        tick_until(&mut server, &mut s, |s, _| s.ready());
        assert_eq!(server.total, all.len() + 1);
        assert!(!server.observe(OVERWORLD, &shared_chunk(2, 2, 5)));
        assert!(server.observe(OVERWORLD, &shared_chunk(2, 2, 6)));
        server.offers(&[1]);
        server.hello(1, OVERWORLD, all.len() as u64 + 1, (0, 0));
        sent.clear();
        tick_until(&mut server, &mut sent, |_, sent| received(sent, 1).1.is_some());
        assert_eq!(received(&sent, 1).0, [(2, 2)]);

        // A broken region file is left out, not a panic.
        server.close();
        for e in std::fs::read_dir(dir.join(safe_name(OVERWORLD))).unwrap().flatten() {
            if e.file_name().to_string_lossy().ends_with(".ats") {
                std::fs::write(e.path(), b"ATS1 broken").unwrap();
            }
        }
        let mut server = ShareServer::default();
        server.open(dir.clone());
        let mut s = Vec::new();
        tick_until(&mut server, &mut s, |s, _| s.ready());
        assert_eq!(server.total, 0);
        server.close();
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_catch_up_waits_till_the_player_is_in_its_dimension() {
        let dir = std::env::temp_dir().join(format!("atlas-share-wait-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let mut server = ShareServer::default();
        server.open(dir.clone());
        let start = Instant::now();
        while !server.ready() {
            assert!(start.elapsed().as_secs() < 5);
            server.tick(1 << 20, &HashMap::new());
            std::thread::sleep(std::time::Duration::from_millis(2));
        }
        assert!(server.observe(NETHER, &shared_chunk(1, 1, 4)));
        server.offers(&[7]);
        // The hello for the Nether comes while the server still has them in
        // the Overworld: it waits, then goes on once they are there.
        server.hello(7, NETHER, 0, (0, 0));
        let mut there = HashMap::from([(7, OVERWORLD.to_owned())]);
        for _ in 0..50 {
            assert!(server.tick(1 << 20, &there).is_empty());
            std::thread::sleep(std::time::Duration::from_millis(1));
        }
        there.insert(7, NETHER.to_owned());
        let mut sent = Vec::new();
        let start = Instant::now();
        while received(&sent, 7).1.is_none() {
            assert!(start.elapsed().as_secs() < 5);
            sent.extend(server.tick(1 << 20, &there));
            std::thread::sleep(std::time::Duration::from_millis(2));
        }
        assert_eq!(received(&sent, 7).0, [(1, 1)]);
        server.close();
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn settings_read_while_being_written_are_refused() {
        let text = Settings { share_map: SHARE_ALL, ..Settings::default() }.to_text();
        assert_eq!(Settings::read_whole(&text).map(|s| s.share_map), Some(SHARE_ALL));
        // Trimmed, as the game hands it.
        assert!(Settings::read_whole(text.trim()).is_some());
        for cut in [0, 5, text.len() / 2, text.len() - 12] {
            assert!(Settings::read_whole(&text[..cut]).is_none(), "{cut}");
        }
        // A line added by hand at the end, or none of the version line: whole.
        let edited = format!("{}\nshare_map=ops\n", text.lines().skip(1).collect::<Vec<_>>().join("\n"));
        assert_eq!(Settings::read_whole(&edited).map(|s| s.share_map), Some(SHARE_OPS));
    }

    #[test]
    fn a_client_counts_a_catch_up_only_when_whole() {
        let mut c = ShareClient::default();
        let mut b = Vec::new();
        shared_chunk(0, 0, 4).encode(&mut b);
        let mut out: VecDeque<_> = (0..3).map(|v| (v, b.clone())).collect();
        for m in pack_chunks(OVERWORLD, &mut out, usize::MAX) {
            c.receive(OVERWORLD, &m);
            // Another dimension's: not for this map.
            c.receive(NETHER, &m);
        }
        c.receive(OVERWORLD, &encode_done(OVERWORLD, 9));
        assert_eq!(c.inbox.len(), 4);
        assert!(matches!(c.inbox.back(), Some(Shared::Done(9))));
        // Too much to hold: the Done doesn't count, and the next frame
        // must be able to ask for the incomplete range again.
        let mut c = ShareClient::default();
        c.hello_for = Some(PathBuf::from("previous-session"));
        let mut out: VecDeque<_> = (0..MAX_INBOX as u64 + 5).map(|v| (v, b.clone())).collect();
        while !out.is_empty() {
            for m in pack_chunks(OVERWORLD, &mut out, usize::MAX) {
                c.receive(OVERWORLD, &m);
            }
        }
        c.receive(OVERWORLD, &encode_done(OVERWORLD, 9));
        assert_eq!(c.inbox.len(), MAX_INBOX);
        assert!(!c.inbox.iter().any(|s| matches!(s, Shared::Done(_))));
        assert!(c.hello_for.is_none(), "an incomplete transfer must be retried");
    }

    #[test]
    fn packbits_round_trips() {
        let mut data = vec![7u8; 300];
        data.extend(0..=255u8);
        data.extend([1, 1, 2, 2, 2, 3]);
        let packed = pack(&data);
        assert!(packed.len() < data.len());
        assert_eq!(unpack(&packed, data.len()).unwrap(), data);
        assert_eq!(unpack(&pack(&[]), 0).unwrap(), Vec::<u8>::new());
        assert!(unpack(&[5, 1, 2], 6).is_none(), "cut short");
    }

    #[test]
    fn regions_round_trip_and_the_store_keeps_what_it_saw() {
        let dir = std::env::temp_dir().join(format!("atlas-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let mut store = Store::default();
        store.open(Some(dir.clone()));
        let mut t = grass(70);
        t.color[5] = WATER | 0x3F_76E4;
        t.depth[5] = 4;
        t.height[17] = -12;
        t.light[17] = 0xD7;
        assert!(store.put(-1, 33, t.clone()));
        assert!(!store.put(-1, 33, t.clone()), "the same tile again is no change");
        assert!(store.has(-1, 33));
        assert!(!store.has(0, 33));
        // Chunk (-1, 33) is blocks x -16..-1, z 528..543.
        assert_eq!(store.column(-16 + 5, 528), Some((WATER | 0x3F_76E4, 70, 4, 0)));
        assert_eq!(store.column(-16 + 1, 529), Some((LAND | 0x5D_A040, -12, 0, 0xD7)));
        assert_eq!(store.column(5, 528), None);
        let before = store.stamp(-16, 528, -1, 543);
        store.put(-1, 33, grass(71));
        assert_ne!(store.stamp(-16, 528, -1, 543), before);
        store.save();
        // Read back by a new store.
        let mut again = Store::default();
        again.open(Some(dir.clone()));
        assert_eq!(again.column(-16 + 3, 530), Some((LAND | 0x5D_A040, 71, 0, 0)));
        assert!(!again.has(-2, 33));
        let _ = std::fs::remove_dir_all(&dir);
        // A region from before block light reads as unlit.
        let mut region = Region::new(0);
        region.chunks[0] = Some(Box::new(t.clone()));
        let mut old = encode_region(&region);
        old[..4].copy_from_slice(MAGIC_2);
        let len = u32::from_le_bytes(old[4..8].try_into().unwrap()) as usize;
        let mut raw = unpack(&old[8..], len).unwrap();
        raw.truncate(raw.len() - 256);
        old.truncate(4);
        old.extend_from_slice(&(raw.len() as u32).to_le_bytes());
        old.extend(pack(&raw));
        let read = decode_region(&old, 0).unwrap();
        let tile = read.chunks[0].as_deref().unwrap();
        assert_eq!((tile.color, tile.height, tile.depth), (t.color, t.height, t.depth));
        assert_eq!(tile.light, [0; 256]);

        // ATL3 already stored the legacy light byte. Keep its low-nibble
        // block-light meaning without inventing captured sky light.
        let mut legacy_region = Region::new(0);
        let mut legacy_tile = t.clone();
        legacy_tile.light[17] = 7;
        legacy_region.chunks[0] = Some(Box::new(legacy_tile));
        let mut atl3 = encode_region(&legacy_region);
        atl3[..4].copy_from_slice(MAGIC_3);
        let read = decode_region(&atl3, 0).unwrap();
        let legacy_light = read.chunks[0].as_deref().unwrap().light;
        assert_eq!(legacy_light[17], 7);
        assert_eq!(legacy_light[18], 0, "old ATL3 files have no captured sky nibble");
    }

    #[test]
    fn overworld_waypoints_show_in_the_nether_at_an_eighth() {
        let mut s = State { settings: Some(Settings { ow_in_nether: true, ..Settings::default() }), ..State::default() };
        let base = Waypoint { name: "Base".into(), pos: [800, 70, -160], ..Waypoint::default() };
        s.waypoints.push(base.clone());
        assert_eq!(s.spot(&base, NETHER), Some([100.0625, 70.5, -19.9375]));
        assert_eq!(s.spot(&base, OVERWORLD), Some([800.5, 70.5, -159.5]));
        assert_eq!(s.spot(&base, END), None);
        // It is drawn in the Nether's world, where it stands there.
        let camera = Camera { pos: [100.5, 71.6, -10.0], yaw: 180.0, pitch: 0.0, fov: 70.0 };
        let labels = s.labels(camera, [100.5, 70.0, -10.0], NETHER, [480.0, 270.0], &measure);
        assert!(!labels.is_empty());
        // One made in the Nether is the Overworld's, eight times as far.
        let h = Here { pos: [10.5, 64.0, -3.5], dimension: NETHER.into(), yaw: 0.0 };
        s.open_create(&h, Back::Game, None);
        let Mode::Edit(e) = &s.mode else { panic!() };
        assert_eq!((e.coords.clone(), e.dimension.as_str()), (["80", "64", "-32"].map(String::from), OVERWORLD));
        // Off, the Nether shows only its own.
        s.settings = Some(Settings::default());
        assert_eq!(s.spot(&base, NETHER), None);
        assert!(s.labels(camera, [100.5, 70.0, -10.0], NETHER, [480.0, 270.0], &measure).is_empty());
    }

    #[test]
    fn disable_all_turns_the_set_off_then_on() {
        let mut s = State::default();
        for (name, set) in [("a", DEFAULT_SET), ("b", DEFAULT_SET), ("c", "other")] {
            s.waypoints.push(Waypoint { name: name.into(), set: set.into(), ..Waypoint::default() });
        }
        s.waypoints[1].hidden = true;
        s.act(Action::ToggleAll, None);
        assert_eq!(s.waypoints.iter().map(|w| w.hidden).collect::<Vec<_>>(), [true, true, false]);
        s.act(Action::ToggleAll, None);
        assert_eq!(s.waypoints.iter().map(|w| w.hidden).collect::<Vec<_>>(), [false, false, false]);
        // The list has the button.
        s.open_list(None);
        let (_, w) = s.screen([480.0, 270.0], [0.0, 0.0], None, &measure);
        assert!(w.iter().any(|x| x.action == Action::ToggleAll));
    }

    #[test]
    fn portal_scans_remember_empty_chunks_and_refresh_changed_chunks() {
        let mut state = State::default();
        let chunk = (4, -7);
        assert!(state.wants_portal_scan(chunk, 10, 5.0));
        state.mark_portal_scan(chunk, 10);
        state.put_portals(chunk, 0);
        assert!(!state.wants_portal_scan(chunk, 10, 5.0), "empty chunks are still marked scanned");
        assert!(!state.wants_portal_scan(chunk, 11, 5.0), "wait for the refresh interval after a revision change");
        assert!(state.wants_portal_scan(chunk, 11, 0.0), "changed chunks become eligible for a refresh");
    }

    #[test]
    fn portals_are_kept_per_dimension_and_highlighted() {
        let dir = std::env::temp_dir().join(format!("atlas-test-portals-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let mut maps = Maps::default();
        maps.open(Some(dir.clone()));
        assert!(maps.portals.put((3, -2), NETHER_PORTAL));
        assert!(!maps.portals.put((3, -2), NETHER_PORTAL), "the same again is no change");
        assert!(maps.portals.put((-40, 7), END_GATEWAY | END_PORTAL));
        assert!(maps.portals.put((9, 9), NETHER_PORTAL));
        // A portal broken: the chunk is scanned again with none.
        assert!(maps.portals.put((9, 9), 0));
        assert!(maps.save());
        let mut again = Maps::default();
        again.open(Some(dir.clone()));
        assert_eq!(again.portals.chunks, HashMap::from([((3, -2), NETHER_PORTAL), ((-40, 7), END_GATEWAY | END_PORTAL)]));
        let _ = std::fs::remove_dir_all(&dir);
        // Bad lines are skipped.
        assert_eq!(ChunkMarks::decode("1 2 1\nx 3 1\n4 5 0\n").chunks.len(), 1);

        // The minimap tints a portal's chunk and redraws when one is found.
        let mut s = State { settings: Some(Settings { portals: true, ..Settings::default() }), ..State::default() };
        s.maps.store(Cut::Surface).put(0, 0, grass(64));
        s.update_minimap(8.0, 8.0, 0.0);
        let before = s.mini_image.clone();
        s.put_portals((0, 0), NETHER_PORTAL);
        assert!(s.update_minimap(8.0, 8.0, 0.0), "a new portal redraws it");
        assert_ne!(s.mini_image, before);
        // The world map fills its chunk.
        let h = here(OVERWORLD);
        s.open_map(Some(&h), None);
        let (draws, _) = s.screen([400.0, 200.0], [0.0, 0.0], Some(&h), &measure);
        assert!(draws.iter().any(|d| matches!(d, Draw::Fill(_, c) if c & RGB == portal_rgb(NETHER_PORTAL))));
    }

    #[test]
    fn a_map_left_while_its_save_fails_is_kept_until_it_is_written() {
        let root = std::env::temp_dir().join(format!("atlas-test-left-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        std::fs::create_dir_all(&root).unwrap();
        // A file where the world's folder should be: every write under it fails.
        let blocker = root.join("world");
        std::fs::write(&blocker, b"").unwrap();
        let dir = blocker.join("overworld");
        let other = root.join("nether");
        let mut maps = Maps::default();
        // Seed dirty in-memory data first, then attach the deliberately broken
        // path. A read through a path whose parent is a file is correctly
        // treated as unreadable and must not be overwritten with an empty map.
        maps.store(Cut::Surface).put(0, 0, grass(64));
        assert!(maps.portals.put((1, 1), NETHER_PORTAL));
        maps.dir = Some(dir.clone());
        maps.stores.get_mut(&Cut::Surface).unwrap().dir = Some(dir.join(Cut::Surface.folder()));
        assert!(!maps.save());
        // Changing dimension while the storage fails keeps the changes.
        maps.open(Some(other.clone()));
        assert!(maps.portals.chunks.is_empty());
        maps.open(Some(dir.clone()));
        assert_eq!(maps.portals.chunks, HashMap::from([((1, 1), NETHER_PORTAL)]), "taken back on return");
        maps.open(Some(other.clone()));
        // The storage is back: the next save writes them.
        std::fs::remove_file(&blocker).unwrap();
        assert!(maps.save());
        assert!(maps.left.is_empty());
        let mut again = Maps::default();
        again.open(Some(dir.clone()));
        assert_eq!(again.portals.chunks, HashMap::from([((1, 1), NETHER_PORTAL)]));
        assert!(std::fs::read_dir(dir.join(Cut::Surface.folder())).unwrap().next().is_some(), "the region was written");
        let _ = std::fs::remove_dir_all(&root);
    }

    /// `indices` packed `bits` to a field, as a section is sent.
    fn pack_indices(indices: &[usize], bits: u8) -> Vec<u64> {
        let per = 64 / usize::from(bits);
        let mut words = vec![0u64; 4096_usize.div_ceil(per)];
        for (i, &v) in indices.iter().enumerate() {
            words[i / per] |= (v as u64) << ((i % per) * usize::from(bits));
        }
        words
    }

    #[test]
    fn a_palette_the_server_never_saved_is_fresh() {
        // Linear: a saved section's entries are first met in palette order.
        let mut idx = vec![0usize; 4096];
        idx[100] = 1;
        idx[200] = 2;
        let saved = pack_indices(&idx, 4);
        assert!(!fresh_palette(4, &[0, 1, 9], &saved));
        // Out of order: generated, never saved.
        idx[100] = 2;
        idx[200] = 1;
        assert!(fresh_palette(4, &[0, 1, 9], &pack_indices(&idx, 4)));
        // Hash map: an entry nothing uses means it was never compacted.
        let idx: Vec<usize> = (0..4096).map(|i| i % 20).collect();
        let palette: Vec<u32> = (0..20).collect();
        assert!(!fresh_palette(5, &palette, &pack_indices(&idx, 5)));
        let idx: Vec<usize> = (0..4096).map(|i| i % 19).collect();
        assert!(fresh_palette(5, &palette, &pack_indices(&idx, 5)));
        // One block kind, or the global palette: nothing to tell.
        assert!(!fresh_palette(0, &[1], &[]));
        assert!(!fresh_palette(15, &[], &[0; 1024]));
        // A chunk needs three fresh sections: one may be a tick's change.
        let fresh = pack_indices(&{ let mut v = vec![0; 4096]; v[5] = 2; v[6] = 1; v }, 4);
        let pal = [0u32, 1, 2];
        let sec = (4u8, &pal[..], &fresh[..]);
        let plain = (4u8, &pal[..], &saved[..]);
        assert!(!is_new_chunk([sec, sec, plain, plain]));
        assert!(is_new_chunk([sec, plain, sec, sec]));
    }

    #[test]
    fn new_and_old_chunks_are_kept_and_drawn() {
        let dir = std::env::temp_dir().join(format!("atlas-test-new-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let mut s = State { settings: Some(Settings { new_chunks: true, ..Settings::default() }), ..State::default() };
        s.load_map(Some(OVERWORLD.into()), Some(dir.clone()));
        assert!(s.wants_new_check((0, 0)));
        s.put_new_chunk((0, 0), true);
        s.put_new_chunk((1, 0), false);
        assert!(!s.wants_new_check((0, 0)), "each chunk is checked once");
        assert!(s.maps.save());
        let mut again = Maps::default();
        again.open(Some(dir.clone()));
        assert_eq!(again.new_chunks.chunks, HashMap::from([((0, 0), NEW_CHUNK), ((1, 0), OLD_CHUNK)]));
        let _ = std::fs::remove_dir_all(&dir);
        // Red on the world map for the new; the old only when asked for.
        let h = here(OVERWORLD);
        s.open_map(Some(&h), None);
        let fills = |s: &mut State, rgb: u32| {
            let (draws, _) = s.screen([400.0, 200.0], [0.0, 0.0], Some(&h), &measure);
            draws.iter().filter(|d| matches!(d, Draw::Fill(_, c) if c & 0xFF00_0000 == 0x6400_0000 && c & RGB == rgb)).count()
        };
        assert_eq!(fills(&mut s, 0xFF_0000), 1);
        assert_eq!(fills(&mut s, 0x00_FF00), 0);
        s.settings = Some(Settings { new_chunks: true, old_chunks: true, ..Settings::default() });
        assert_eq!(fills(&mut s, 0x00_FF00), 1);
    }

    #[test]
    fn the_view_distance_square_edges_its_chunks() {
        let grid = mini_grid(8.0, 8.0, 0.0, false, 1.0, 120);
        let mut image = vec![100u8; 120 * 120 * 4];
        tint_square(&grid, (0, 0), 1, &mut image);
        let at = |x: i32, z: i32| {
            let (i, j) = (0..120).flat_map(|j| (0..120).map(move |i| (i, j))).find(|&(i, j)| grid.block(i, j) == (x, z)).unwrap();
            image[(j * 120 + i) * 4]
        };
        // The square is chunks -1..=1: blocks -16..=31.
        assert_eq!(at(-16, 0), 255);
        assert_eq!(at(31, 5), 255);
        assert_eq!(at(5, -16), 255);
        assert_eq!(at(0, 0), 100);
        assert_eq!(at(-17, 0), 100);
    }

    #[test]
    fn the_minimap_follows_the_dimension_the_maps_show() {
        let data = std::env::temp_dir().join(format!("atlas-test-minidim-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&data);
        // The Nether's map has chunk (1, 1); the Overworld's chunk (10, 10),
        // eight times further out.
        let mut nether = Maps::default();
        nether.open(Some(map_dir(&data, "world-x", NETHER)));
        nether.store(Cut::Surface).put(1, 1, grass(30));
        assert!(nether.save());
        let mut s = State::default();
        s.load_world(Some("world-x".into()), data.clone());
        s.load_map(Some(OVERWORLD.into()), Some(map_dir(&data, "world-x", OVERWORLD)));
        s.maps.store(Cut::Surface).put(10, 10, grass(70));
        let h = Here { pos: [168.0, 70.0, 168.0], dimension: OVERWORLD.into(), yaw: 0.0 };
        let mid = |s: &State| {
            let n = s.mini_n;
            (n / 2 * n + n / 2) * 4
        };
        assert!(s.update_minimap(h.pos[0], h.pos[2], 0.0));
        let own = s.mini_image[mid(&s)..mid(&s) + 4].to_vec();
        // The key: the Nether's map, where the player would be there (21, 21).
        assert_eq!(s.switch_dimension(&h), "JourneyMap: the maps show Nether");
        assert_eq!(s.mini_here(&h).map(|m| m.pos), Some([21.0, 70.0, 21.0]));
        assert!(s.update_minimap(h.pos[0], h.pos[2], 0.0));
        let there = s.mini_image[mid(&s)..mid(&s) + 4].to_vec();
        assert_ne!(there[3], 0, "the Nether's chunk (1, 1) is under the player");
        assert_ne!(own, there);
        // No entities of this dimension on it, and a line saying which.
        let info = MiniInfo::default();
        s.mini_ready = true;
        let dot = Dot { pos: [168.0, 70.0, 170.0], kind: DotKind::Mob, ..Dot::default() };
        let draws = s.minimap_hud([480.0, 270.0], [0.0, 0.0], &h, &info, &[dot], &measure);
        let texts: Vec<&str> = draws.iter().filter_map(|d| match d {
            Draw::Text(t, ..) | Draw::Label(t, ..) => Some(t.as_str()),
            _ => None,
        }).collect();
        assert!(texts.contains(&"Map: Nether"), "{texts:?}");
        // Not following: its own again.
        s.settings = Some(Settings { mini_follows: false, ..Settings::default() });
        assert!(s.mini_here(&h).is_none());
        s.settings = None;
        // The End: the same place, unscaled.
        assert_eq!(s.switch_dimension(&h), "JourneyMap: the maps show The End");
        assert_eq!(s.mini_here(&h).map(|m| m.pos), Some(h.pos));
        assert_eq!(s.switch_dimension(&h), "JourneyMap: the maps show Overworld");
        assert!(s.map_shown.is_none());
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn unsupported_dimension_conversion_keeps_the_last_map_centre() {
        let mut s = State::default();
        s.map_dimension = Some("modded:moon".into());
        s.map.centre = [123.0, -456.0];
        let custom = Here { pos: [900.0, 70.0, 900.0], dimension: "modded:moon".into(), yaw: 0.0 };
        s.show_dimension("modded:unknown", Some(&custom));
        assert_eq!(s.map.centre, [123.0, -456.0]);
        assert!(s.mini_here(&custom).is_none());
    }

    #[test]
    fn the_world_map_shows_another_dimensions_map() {
        let data = std::env::temp_dir().join(format!("atlas-test-dims-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&data);
        // A Nether map saved earlier: a cave cut with a tile at chunk (1, 1).
        let mut nether = Maps::default();
        nether.open(Some(map_dir(&data, "world-x", NETHER)));
        nether.store(Cut::Below(40)).put(1, 1, grass(30));
        nether.portals.put((1, 1), NETHER_PORTAL);
        assert!(nether.save());

        let mut s = State::default();
        s.load_world(Some("world-x".into()), data.clone());
        s.load_map(Some(OVERWORLD.into()), Some(map_dir(&data, "world-x", OVERWORLD)));
        s.maps.store(Cut::Surface).put(0, 0, grass(70));
        let h = Here { pos: [160.0, 70.0, 80.0], dimension: OVERWORLD.into(), yaw: 0.0 };
        s.open_map(Some(&h), None);
        let size = [400.0, 200.0];
        let (_, w) = s.screen(size, [0.0, 0.0], Some(&h), &measure);
        assert!(w.iter().any(|x| x.action == Action::CycleMapDimension));
        s.act(Action::CycleMapDimension, Some(&h));
        assert_eq!(s.shown_dimension(), NETHER);
        assert_eq!(s.map_cut(), Cut::Below(40), "the Nether's fullest cut");
        assert_eq!(s.map.centre, [20.0, 10.0], "where the player would be there");
        assert!(!s.map.follow);
        // Its tiles come from the Nether's map, not the Overworld's.
        let (tile, whole) = s.compose_tile(TileKey { cut: Cut::Below(40), level: 0, x: 0, z: 0 });
        assert!(whole);
        let o = ((20 * MAP_TEXELS + 20) * 4) as usize;
        assert_ne!(tile[o + 3], 0);
        assert_eq!(tile[(4 * MAP_TEXELS * 4 + 4 * 4) as usize + 3], 0, "the Overworld's chunk (0, 0) isn't in it");
        // Centre follows the player there too, at an eighth.
        s.act(Action::Centre, Some(&h));
        s.screen(size, [0.0, 0.0], Some(&h), &measure);
        assert_eq!(s.map.centre, [20.0, 10.0]);
        // A waypoint made on it is the Nether's.
        s.create_at_pointer([200.0, 100.0], Some(&h), None);
        let Mode::Edit(e) = &s.mode else { panic!() };
        assert_eq!(e.dimension, NETHER);
        // The End, then back to the player's own: it follows them again.
        s.open_map(Some(&h), None);
        s.act(Action::CycleMapDimension, Some(&h));
        assert_eq!(s.shown_dimension(), END);
        assert_eq!(s.map_cut(), Cut::Surface);
        s.act(Action::CycleMapDimension, Some(&h));
        assert_eq!(s.shown_dimension(), OVERWORLD);
        assert!(s.map_shown.is_none() && s.map.follow);
        assert_eq!(s.map_cut(), s.cut);
        // Nothing was written into the Nether's folder by looking.
        assert!(!map_dir(&data, "world-x", NETHER).join("surface").exists());
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn android_map_cache_profile_bounds_ram_without_capping_exploration() {
        assert_eq!(map_cache_limits(true), (16, 512, 128));
        assert_eq!(map_cache_limits(false), (160, 4096, 512));
    }

    #[test]
    fn terrain_cache_admission_stops_when_every_dirty_region_cannot_be_saved() {
        let base = std::env::temp_dir().join(format!("atlas-test-cache-pressure-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        std::fs::create_dir_all(&base).unwrap();
        let mut store = Store { dir: Some(base.clone()), ..Store::default() };
        // Make every resident dirty region unwritable: a directory occupies
        // the filename where the atomic region replacement must be installed.
        for i in 0..MAX_REGIONS as i32 {
            let key = (i, 0);
            std::fs::create_dir(base.join(format!("r.{i}.0.atl"))).unwrap();
            let mut region = Region::new(i as u64 + 1);
            region.dirty = true;
            region.used = i as u64 + 1;
            store.regions.insert(key, region);
        }
        assert_eq!(store.regions.len(), MAX_REGIONS);
        assert!(!store.can_put(10_000, 10_000),
            "background scanning must pause rather than grow dirty region RAM without bound");
        assert_eq!(store.regions.len(), MAX_REGIONS);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn a_region_that_cant_be_written_is_kept_and_tried_again() {
        let base = std::env::temp_dir().join(format!("atlas-test-unwritable-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        std::fs::create_dir_all(&base).unwrap();
        // Each region can be read as absent, but its atomic temporary path
        // is blocked by a directory. This makes every write fail while still
        // allowing the scanner to retain all dirty regions in memory.
        let dir = base.join("map");
        std::fs::create_dir_all(&dir).unwrap();
        let mut store = Store::default();
        store.open(Some(dir.clone()));
        for i in 0..MAX_REGIONS as i32 + 5 {
            std::fs::create_dir(dir.join(format!("r.{i}.0.atl.tmp"))).unwrap();
            store.put(i * REGION, 0, grass(70));
        }
        assert!(!store.save(), "the failed write is reported");
        assert!(store.regions.values().all(|r| r.dirty), "and the regions still count as changed");

        assert_eq!(store.regions_loaded(), MAX_REGIONS + 5);
        assert_eq!(store.column(3, 3), Some((LAND | 0x5D_A040, 70, 0, 0)));
        // Once the folder is writable, the next save writes everything.
        std::fs::remove_dir_all(&dir).unwrap();
        std::fs::create_dir_all(&dir).unwrap();
        assert!(store.save());
        assert!(store.regions.values().all(|r| !r.dirty));
        let mut again = Store::default();
        again.open(Some(dir.clone()));
        assert_eq!(again.column(3, 3), Some((LAND | 0x5D_A040, 70, 0, 0)));
        assert!(again.has((MAX_REGIONS as i32 + 4) * REGION, 0));
        // And with the folder writable, trimming forgets saved regions again.
        for i in 0..MAX_REGIONS as i32 + 5 {
            again.put(i * REGION, REGION, grass(71));
        }
        assert!(again.regions_loaded() <= MAX_REGIONS);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn the_minimap_grid_is_fixed_to_the_world_and_shifts_smoothly() {
        // North up, 1 block a texel: moving a tenth of a block shifts the
        // shown area a tenth of a texel and keeps the grid.
        let a = mini_grid(100.0, 50.0, 0.0, false, 1.0, MINI);
        let b = mini_grid(100.1, 50.0, 0.0, false, 1.0, MINI);
        assert_eq!(a.origin, b.origin);
        assert!((b.shift[0] - a.shift[0] - 0.1).abs() < 1e-4);
        // The player is in the middle of what shows.
        let mid = |g: &MiniGrid| {
            let i = (g.shift[0] + (MINI as f32 - 1.0) / 2.0).floor() as usize;
            let j = (g.shift[1] + (MINI as f32 - 1.0) / 2.0).floor() as usize;
            g.block(i, j)
        };
        assert_eq!(mid(&a), (100, 50));
        // Crossing into the next block moves the grid by one.
        let c = mini_grid(101.0, 50.0, 0.0, false, 1.0, MINI);
        assert_eq!(c.origin[0], a.origin[0] + 1);
        assert_eq!(mid(&c), (101, 50));
        // Turning: where the player looks is up.
        let (right, down) = mini_axes(true, 0.0);
        // Facing south (+z): up on the map is +z, so down is -z; right is west (-x).
        assert_eq!(down.map(|v| v.round()), [0.0, -1.0]);
        assert_eq!(right.map(|v| v.round()), [-1.0, 0.0]);
        let g = mini_grid(0.0, 0.0, 0.0, true, 1.0, MINI);
        let ahead = g.to_screen(0.0, 10.0, g.shown());
        assert!(ahead[1] < -9.0 && ahead[0].abs() < 1e-3);
    }

    #[test]
    fn the_fps_limiter_holds_the_minimap_image() {
        let mut s = State::default();
        s.maps.store(Cut::Surface).put(0, 0, grass(64));
        s.settings = Some(Settings { fps_limiter: true, fps_limit: 5, ..Settings::default() });
        assert!(s.update_minimap(0.5, 0.5, 0.0));
        let held = s.mini_grid;
        // A block on, within a fifth of a second: the old image and grid stay.
        assert!(!s.update_minimap(1.5, 0.5, 0.0));
        assert_eq!(s.mini_grid, held);
        // Once the fifth is up, a new one.
        s.mini_composed = Some(Instant::now() - std::time::Duration::from_millis(250));
        assert!(s.update_minimap(1.5, 0.5, 0.0));
        assert_ne!(s.mini_grid, held);
        // Off: every change makes a new image.
        s.settings = Some(Settings::default());
        assert!(s.update_minimap(2.5, 0.5, 0.0));
    }

    #[test]
    fn minimap_upload_key_tracks_visibility_and_opacity() {
        let mut state = State::default();
        assert!(state.update_minimap(0.5, 0.5, 0.0));
        assert!(!state.update_minimap(0.5, 0.5, 0.0));
        state.settings = Some(Settings { opacity: 50, ..Settings::default() });
        assert!(state.update_minimap(0.5, 0.5, 0.0));
        state.settings = Some(Settings { minimap: false, opacity: 50, ..Settings::default() });
        assert!(state.update_minimap(0.5, 0.5, 0.0));
        state.settings = Some(Settings { minimap: true, opacity: 50, ..Settings::default() });
        assert!(state.update_minimap(0.5, 0.5, 0.0));
    }

    #[test]
    fn the_minimap_image_shades_like_a_map_and_rounds() {
        let mut live = Store::default();
        live.put(0, 0, grass(64));
        let grid = mini_grid(8.0, 8.0, 0.0, false, 1.0, MINI);
        let mut img = Vec::new();
        let how = Shading::default();
        let mut pixel = |x, z| {
            let mut column = |x, z| live.column(x, z);
            shaded(&mut column, x, z, 1, how)
        };
        compose_minimap(&grid, true, 78, &mut pixel, &mut img);
        assert_eq!(img.len(), MINI * MINI * 4);
        // The corner is outside the circle; the middle is the grass.
        assert_eq!(&img[0..4], &[0, 0, 0, 0]);
        let mid = (64 * MINI + 64) * 4;
        assert_eq!(img[mid + 3], 255);
        assert_ne!(&img[mid..mid + 4], &UNKNOWN);
        // Far off nothing was seen.
        let far = mini_grid(5000.0, 5000.0, 0.0, false, 1.0, MINI);
        compose_minimap(&far, false, 78, &mut pixel, &mut img);
        assert_eq!(&img[mid..mid + 3], &UNKNOWN[..3]);
        assert_eq!(img[mid + 3], 198);
    }

    #[test]
    fn the_minimap_draws_its_image_dots_waypoints_compass_and_lines() {
        let mut s = State {
            settings: Some(Settings {
                rotate: false,
                biome: true,
                time: true,
                ..Settings::default()
            }),
            ..State::default()
        };
        s.waypoints.push(Waypoint {
            name: "far".into(),
            pos: [1000, 64, 0],
            dimension: OVERWORLD.into(),
            color: 0xFF0000,
            hidden: false,
            ..Waypoint::default()
        });
        let h = Here {
            pos: [0.5, 64.0, 0.5],
            dimension: OVERWORLD.into(),
            yaw: 0.0,
        };
        let info = MiniInfo {
            biome: Some("minecraft:dark_forest".into()),
            day_time: Some(6000),
            ..MiniInfo::default()
        };
        // Nothing before the image was uploaded.
        let gui = [480.0, 270.0];
        assert!(s.minimap_hud(gui, [0.0, 0.0], &h, &info, &[], &measure).is_empty());
        assert!(s.update_minimap(0.5, 0.5, 0.0));
        assert!(!s.update_minimap(0.6, 0.5, 0.0));
        s.mini_ready = true;
        let dots = [
            Dot { pos: [5.0, 64.0, 0.0], kind: DotKind::Mob, ..Dot::default() },
            Dot { pos: [900.0, 64.0, 0.0], kind: DotKind::Item, ..Dot::default() },
        ];
        let draws = s.minimap_hud(gui, [0.0, 0.0], &h, &info, &dots, &measure);
        let mut texts: Vec<&str> = draws
            .iter()
            .filter_map(|d| match d {
                Draw::Text(t, ..) | Draw::Label(t, ..) => Some(t.as_str()),
                _ => None,
            })
            .collect();
        // Each compass letter is drawn five times: four for its outline.
        assert_eq!(facing_text(0.0), "South");
        assert_eq!(facing_text(-90.0), "East");
        texts.dedup();
        assert_eq!(texts, ["F", "N", "E", "S", "W", "0, 64, 0", "Dark Forest", "Day 1, 12:00"]);
        assert!(draws.iter().any(|d| matches!(d, Draw::ModImage(..))));
        // The near mob's dot shows; the far item's doesn't.
        let yellow = draws.iter().filter(|d| matches!(d, Draw::Quad(_, c) if *c == DotKind::Mob.color())).count();
        let red = draws.iter().filter(|d| matches!(d, Draw::Quad(_, c) if *c == DotKind::Item.color())).count();
        assert_eq!((yellow, red), (1, 0));
        // The far waypoint's letter sits on the right edge.
        let at = draws
            .iter()
            .find_map(|d| match d {
                Draw::Label(t, at, ..) if t == "F" => Some(*at),
                _ => None,
            })
            .unwrap();
        let [bw, _] = s.minimap_box(gui, &h, &info, &measure);
        assert!(at[0] > bw / 2.0 + s.mini_side(gui) / 2.0 - 8.0, "{at:?}");
        // A share of the window's height, whatever its size.
        assert_eq!(s.mini_side(gui), 67.0);
        assert_eq!(s.mini_side([200.0, 120.0]), 30.0);
    }

    #[test]
    fn modes_choose_the_cut_and_cuts_keep_their_own_maps() {
        assert_eq!(cut_for(MapMode::Auto, 64, 70, false, false), Cut::Surface);
        assert_eq!(cut_for(MapMode::Auto, 64, 20, true, false), Cut::Below(31));
        assert_eq!(cut_for(MapMode::Auto, 64, 100, false, true), Cut::Below(111));
        assert_eq!(cut_for(MapMode::Auto, 64, -48, true, true), Cut::Below(-33));
        assert_eq!(cut_for(MapMode::Cave, 64, -3, false, false), Cut::Below(-1));
        assert_eq!(cut_for(MapMode::Layer, 40, 100, false, false), Cut::Below(40));
        let dir = std::env::temp_dir().join(format!("atlas-cut-lru-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let mut maps = Maps::default();
        maps.open(Some(dir.clone()));
        maps.store(Cut::Surface).put(0, 0, grass(64));
        assert!(maps.store(Cut::Surface).column(3, 3).is_some());
        assert!(maps.store(Cut::Below(31)).column(3, 3).is_none());
        // More cuts than are kept open: the surface stays.
        for y in 0..6 {
            maps.store(Cut::Below(y * 16 + 15));
        }
        assert!(maps.store(Cut::Surface).column(3, 3).is_some());
        let _ = maps.save();
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn seeds_are_typed_per_world() {
        assert_eq!(parse_seed(" 42 "), Some(42));
        assert_eq!(parse_seed("-7"), Some(-7));
        // Java: "hello".hashCode() == 99162322
        assert_eq!(parse_seed("hello"), Some(99_162_322));
        assert_eq!(parse_seed(""), None);
        let dir = std::env::temp_dir().join(format!("atlas-seed-{}", std::process::id()));
        let mut s = State::default();
        assert_eq!(s.command("seed 5"), "JourneyMap: join a world first");
        s.load_world(Some("world-a".into()), dir.clone());
        assert!(s.command("seed 12345").starts_with("JourneyMap: seed 12345"));
        s.load_world(Some("world-b".into()), dir.clone());
        assert_eq!(s.seed, None);
        s.load_world(Some("world-a".into()), dir.clone());
        assert_eq!(s.seed, Some(12345));
        assert_eq!(s.command("slime on"), "JourneyMap: slime on");
        assert!(s.settings().slime && s.take_changed_settings().is_some());
        assert_eq!(s.command("seed off"), "JourneyMap: seed forgotten");
        assert_eq!(s.seed, None);
        let _ = std::fs::remove_dir_all(dir);
    }

    #[test]
    fn icons_show_while_tab_is_held() {
        let mut s = State::default();
        let h = Here { pos: [0.5, 64.0, 0.5], dimension: OVERWORLD.into(), yaw: 0.0 };
        s.update_minimap(0.5, 0.5, 0.0);
        s.mini_ready = true;
        s.face_slot = Some(4);
        s.faces.insert("minecraft:zombie".into(), [0.0, 0.0, 8.0, 8.0]);
        let dots = [
            Dot { pos: [3.0, 64.0, 0.0], icon: Icon::Mob("minecraft:zombie".into()), ..Dot::default() },
            Dot { pos: [0.0, 64.0, 3.0], kind: DotKind::Item, icon: Icon::Item("minecraft:apple".into()), ..Dot::default() },
            Dot { pos: [3.0, 64.0, 3.0], kind: DotKind::Player, icon: Icon::Skin("skins/x".into()), ..Dot::default() },
        ];
        let info = MiniInfo::default();
        let gui = [480.0, 270.0];
        let count = |s: &State| {
            let d = s.minimap_hud(gui, [0.0, 0.0], &h, &info, &dots, &measure);
            let items = d.iter().filter(|x| matches!(x, Draw::Item(..))).count();
            let skins = d.iter().filter(|x| matches!(x, Draw::Skin(..))).count();
            let faces = d.iter().filter(|x| matches!(x, Draw::Image(4, ..))).count();
            (items, skins, faces)
        };
        assert_eq!(count(&s), (0, 0, 0));
        s.tab_held = true;
        assert_eq!(count(&s), (1, 1, 1));
    }

    #[test]
    fn overlays_mark_chunks_and_dark_blocks() {
        let mut s = State::default();
        s.maps.store(Cut::Surface).put(0, 0, grass(64));
        s.settings = Some(Settings { rotate: false, ..Settings::default() });
        s.update_minimap(8.5, 8.5, 0.0);
        let plain = s.mini_image.clone();
        let mut st = s.settings();
        st.chunk_grid = 3;
        s.change_settings(st);
        assert!(s.update_minimap(8.5, 8.5, 0.0));
        assert_ne!(s.mini_image, plain, "the grid shows");
        st.chunk_grid = 0;
        st.light_overlay = true;
        s.change_settings(st);
        assert!(s.update_minimap_lit(8.5, 8.5, 0.0, &|_, _, _| 0));
        assert_ne!(s.mini_image, plain, "dark blocks show");
        s.change_settings(Settings { light_level: 0, ..st });
        assert!(s.update_minimap_lit(8.5, 8.5, 0.0, &|_, _, _| 0));
        assert_eq!(s.mini_image, plain);
    }

    #[test]
    fn overview_light_averages_sky_and_block_nibbles_independently() {
        // (sky 1, block 15) and (sky 2, block 0) average to sky 2,
        // block 8. Averaging the packed bytes would incorrectly yield 0x1f.
        assert_eq!(average_packed_light(3, 15, 2), 0x28);
        assert_eq!(average_packed_light(0, 0, 0), 0);
    }

    #[test]
    fn light_overlay_uses_the_same_persisted_packed_light_rule_for_both_maps() {
        let land = LAND | 0x00336699;
        let wall = WALL | LAND | 0x00336699;
        assert!(light_overlay_dark(land, 0, 1));
        assert!(light_overlay_dark(land, 1, 2));
        assert!(!light_overlay_dark(land, 2, 2));
        // Propagated sky occupies the high nibble and suppresses the dark mark.
        assert!(!light_overlay_dark(land, 0x10, 1));
        assert!(!light_overlay_dark(wall, 0, 1));
        assert!(!light_overlay_dark(WATER | 0x00336699, 0, 1));
    }

    #[test]
    fn block_scan_filters_follow_flowers_plants_leaves_glass_and_roof_settings() {
        let base = Settings::default();
        assert!(!scan_block_is_filtered("minecraft:dandelion", &["FlowerBlock"], 64, &base));
        assert!(scan_block_is_filtered(
            "minecraft:dandelion",
            &["FlowerBlock"],
            64,
            &Settings { flowers: false, ..base },
        ));
        assert!(scan_block_is_filtered(
            "minecraft:oak_sapling",
            &["SaplingBlock"],
            64,
            &base,
        ));
        assert!(!scan_block_is_filtered(
            "minecraft:oak_sapling",
            &["SaplingBlock"],
            64,
            &Settings { plants: true, ..base },
        ));
        assert!(!scan_block_is_filtered("minecraft:wheat", &["CropBlock"], 64, &base));
        assert!(scan_block_is_filtered(
            "minecraft:wheat",
            &["CropBlock"],
            64,
            &Settings { show_crops: false, ..base },
        ));
        assert!(!scan_block_is_filtered("minecraft:oak_leaves", &["LeavesBlock"], 64, &base));
        assert!(scan_block_is_filtered(
            "minecraft:oak_leaves",
            &["LeavesBlock"],
            64,
            &Settings { leaves: false, ..base },
        ));
        assert!(!scan_block_is_filtered(
            "minecraft:red_stained_glass",
            &["StainedGlassBlock"],
            64,
            &base,
        ));
        assert!(scan_block_is_filtered(
            "minecraft:red_stained_glass",
            &["StainedGlassBlock"],
            64,
            &Settings { stained_glass: false, ..base },
        ));
        let roof = Settings { obsidian_roof: true, roof_y: 120, ..base };
        assert!(!scan_block_is_filtered("minecraft:obsidian", &[] as &[&str], 119, &roof));
        assert!(scan_block_is_filtered("minecraft:obsidian", &[] as &[&str], 120, &roof));
    }

    #[test]
    fn stained_glass_uses_its_dye_color_when_enabled() {
        let base = Settings::default();
        assert_eq!(
            scan_block_color("minecraft:red_stained_glass", &["StainedGlassBlock"], 0, false, 0, 0, 0, &base),
            0xB02E26,
        );
        assert_eq!(
            scan_block_color(
                "minecraft:red_stained_glass_pane",
                &["StainedGlassPaneBlock"],
                0,
                false,
                0,
                0,
                0,
                &base,
            ),
            0xB02E26,
        );
        let hidden = Settings { stained_glass: false, ..base };
        assert_eq!(
            scan_block_color("minecraft:red_stained_glass", &["StainedGlassBlock"], 0, false, 0, 0, 0, &hidden),
            0,
        );
    }

    #[test]
    fn flowering_azalea_leaves_are_not_misclassified_as_a_flower() {
        let settings = Settings { flowers: false, ..Settings::default() };
        assert!(!scan_block_is_filtered(
            "minecraft:flowering_azalea_leaves",
            &["LeavesBlock"],
            64,
            &settings,
        ));
        assert!(scan_block_is_filtered(
            "minecraft:oxeye_daisy",
            &["FlowerBlock"],
            64,
            &settings,
        ));
    }

    #[test]
    fn accurate_block_colors_use_biome_tints_and_vanilla_mode_does_not() {
        let base = Settings::default();
        assert_eq!(
            scan_block_color("minecraft:grass_block", &[] as &[&str], 0x445566, false, 0x112233, 0, 0, &base),
            0x112233,
        );
        assert_eq!(
            scan_block_color("minecraft:oak_leaves", &["LeavesBlock"], 0x445566, false, 0, 0x223344, 0, &base),
            0x223344,
        );
        assert_eq!(
            scan_block_color("minecraft:tall_grass", &["TallGrassBlock"], 0x445566, false, 0x445577, 0, 0, &base),
            0x445577,
        );
        assert_eq!(
            scan_block_color("minecraft:vine", &["VineBlock"], 0x445566, false, 0, 0x667788, 0, &base),
            0x667788,
        );
        assert_eq!(
            scan_block_color("minecraft:water", &[] as &[&str], 0x445566, true, 0, 0, 0x334455, &base),
            0x334455,
        );
        assert_eq!(
            scan_block_color(
                "minecraft:grass_block",
                &[] as &[&str],
                0x445566,
                false,
                0x112233,
                0,
                0,
                &Settings { blend_grass: false, ..base },
            ),
            0x445566,
        );
        assert_eq!(
            scan_block_color(
                "minecraft:oak_leaves",
                &["LeavesBlock"],
                0x445566,
                false,
                0,
                0x223344,
                0,
                &Settings { blend_foliage: false, ..base },
            ),
            0x445566,
        );
        assert_eq!(
            scan_block_color(
                "minecraft:water",
                &[] as &[&str],
                0x445566,
                true,
                0,
                0,
                0x334455,
                &Settings { blend_water: false, ..base },
            ),
            0x445566,
        );
        let vanilla = Settings { color_mode: 1, ..base };
        assert_eq!(
            scan_block_color("minecraft:grass_block", &[] as &[&str], 0x445566, false, 0x112233, 0, 0, &vanilla),
            0x445566,
        );
    }

    #[test]
    fn biome_and_topography_map_layers_are_exclusive() {
        let mut state = State::default();
        let biome = OPTS.iter().position(|opt| opt.key == "biome_map").unwrap();
        let topo = OPTS.iter().position(|opt| opt.key == "topography").unwrap();

        state.act(Action::Opt(biome), None);
        assert!(state.settings().biome_map);
        assert!(!state.settings().topography);

        state.act(Action::Opt(topo), None);
        assert!(state.settings().topography);
        assert!(!state.settings().biome_map);

        state.act(Action::Opt(biome), None);
        assert!(state.settings().biome_map);
        assert!(!state.settings().topography);

        let mut loaded = State::default();
        let settings = loaded.settings_with(|_| Some("biome_map=true\ntopography=true\n".into()));
        assert!(settings.biome_map);
        assert!(!settings.topography, "conflicting persisted palettes normalize on load");
    }

    #[test]
    fn surface_and_cave_biome_layers_are_independent() {
        let surface = Settings { biome_map: true, cave_biome_map: false, ..Settings::default() };
        assert!(biome_layer_enabled(&surface, Cut::Surface));
        assert!(!biome_layer_enabled(&surface, Cut::Below(32)));
        let cave = Settings { biome_map: false, cave_biome_map: true, ..Settings::default() };
        assert!(!biome_layer_enabled(&cave, Cut::Surface));
        assert!(biome_layer_enabled(&cave, Cut::Below(32)));
    }

    #[test]
    fn cave_biome_layer_is_independent_and_persisted() {
        let mut state = State::default();
        let cave = Opt::index("cave_biome_map").expect("Cave Biome Colour Map is registered");
        assert_eq!(OPTS[cave].page, Page::Layers);
        assert!(!state.settings().cave_biome_map);
        state.act(Action::Opt(cave), None);
        assert!(state.settings().cave_biome_map);
        assert!(!state.settings().topography);
        let saved = state.settings().to_text();
        let loaded = Settings::read(|key: &str| (key == SETTINGS_FILE).then(|| saved.clone()));
        assert!(loaded.cave_biome_map, "the cave biome layer survives reload");
        assert!(!loaded.biome_map, "the cave-only layer does not enable surface biome tint");
    }

    #[test]
    fn water_layer_is_independent_and_persisted() {
        let mut state = State::default();
        assert!(state.settings().show_water, "water remains visible by default");
        let water = Opt::index("show_water").expect("Water Layer setting is registered");
        assert_eq!(OPTS[water].page, Page::Layers);
        state.act(Action::Opt(water), None);
        assert!(!state.settings().show_water, "the layer toggle hides water");
        let saved = state.settings().to_text();
        let loaded = Settings::read(|key: &str| (key == SETTINGS_FILE).then(|| saved.clone()));
        assert!(!loaded.show_water, "the layer choice survives reload");
    }

    #[test]
    fn block_map_settings_shade_the_map() {
        let (flat, strong) = (
            Shading { slopes: 0, terrain_depth: false, lighting: false, ..Shading::default() },
            Shading { slopes: 2, terrain_depth: false, lighting: false, ..Shading::default() },
        );
        let at = |how, n, nw| shade(LAND | 0x808080, 70, n, nw, 1, 0, how)[0];
        let flat_at = at(flat, Some(68), Some(68));
        assert_eq!(flat_at, 137, "the grade alone");
        let normal = Shading { slopes: 1, ..flat };
        assert!(at(normal, Some(69), Some(69)) > flat_at, "facing north: lit");
        assert!(at(strong, Some(69), Some(69)) > at(normal, Some(69), Some(69)));
        // Facing south is in shadow, facing east or west half so.
        let (south, east) = (at(strong, Some(71), Some(71)), at(strong, Some(70), Some(69)));
        assert!(south < east && east < flat_at);
        // Xaero's, measured (relative to flat ground): north neighbour,
        // north west neighbour, how bright.
        for (n, nw, xaero) in [
            (69, 69, 1.18),
            (71, 71, 0.578),
            (70, 71, 0.843),
            (70, 69, 0.843),
            (70, 73, 0.717),
            (70, 66, 0.684),
            (71, 75, 0.578),
            (69, 64, 0.738),
            (66, 66, 1.054),
            (38, 38, 1.0),
        ] {
            let got = slope_light(70, Some(n), Some(nw), 1);
            assert!((got - xaero).abs() <= 0.035, "{n} {nw}: {got} against {xaero}");
        }
        assert_eq!(slope_light(70, None, None, 1), 1.0);
        // A level of the world map further out: steps over its distance.
        assert_eq!(slope_light(70, Some(66), Some(66), 4), slope_light(70, Some(69), Some(69), 1));
        // Land is even from sea level up, darker below it with Terrain Depth.
        let depth = Shading { terrain_depth: true, ..flat };
        let high = |how, y| shade(LAND | 0x808080, y, None, None, 1, 0, how)[0];
        assert_eq!(high(depth, 63), high(depth, 200));
        assert!(high(depth, 60) < high(depth, 63));
        assert_eq!(high(flat, 60), high(flat, 63));
        // Water's depth was blended in when read: graded as land here.
        let water = |how| shade(WATER | 0x808080, 60, None, None, 1, 0, how)[0];
        assert_eq!(water(flat), flat_at);
        // Lit by the sky or block light, as Xaero's at midnight: 9 24ths
        // in the dark, a 24th more for each level of light.
        let night = Shading { sky: 0.0, lighting: true, ..flat };
        let lit = |l| shade(LAND | 0x808080, 70, None, None, 1, l, night)[0];
        assert_eq!(lit(0), (137.2f32 * 9.0 / 24.0).round() as u8);
        assert_eq!(lit(13), (137.2f32 * 22.0 / 24.0).round() as u8);
        assert_eq!(lit(15), flat_at);
        assert_eq!(shade(LAND | 0x808080, 70, None, None, 1, 0, Shading { lighting: false, ..night })[0], flat_at);
        assert_eq!(shade(LAND | 0x808080, 70, None, None, 1, 0xF0, Shading { sky: 15.0, ..night })[0], flat_at,
            "full captured skylight is restored to day brightness");
        // The time of day reshades the surface, not cuts.
        let mut s = State::default();
        s.set_day_time(Some(18000));
        assert_eq!(s.shading(Cut::Surface).sky, 0.0);
        assert_eq!(s.shading(Cut::Below(31)).sky, 0.0,
            "cave skylight is time-scaled from the captured per-column sky nibble too");
        let key = TileKey { cut: Cut::Surface, level: 0, x: 0, z: 0 };
        let dark = s.tile_stamp(key);
        s.set_day_time(Some(6000));
        assert_ne!(s.tile_stamp(key), dark);
        s.set_day_time(None);
        assert_eq!(s.sky, 15.0, "no clock, no sky: day");
        s.change_settings(Settings { map_light: 1, ..s.settings() });
        assert_eq!(s.shading(Cut::Surface).sky, 15.0, "forced day");
        s.change_settings(Settings { map_light: 2, ..s.settings() });
        assert_eq!(s.shading(Cut::Surface).sky, 0.0, "forced night");
        assert_eq!(s.shading(Cut::Below(31)).sky, s.sky, "cave slices retain the current sky brightness so captured skylight can be time-scaled");
        assert_ne!(topography_rgb(16), topography_rgb(17), "contour at eight-block interval");
        assert_ne!(topography_rgb(16), topography_rgb(40), "elevation bands differ");
        let topo = Shading { topography: true, lighting: false, ..flat };
        assert_ne!(
            shade(LAND | 0x808080, 16, None, None, 1, 15, topo),
            shade(LAND | 0x808080, 17, None, None, 1, 15, topo),
            "topographic mode uses elevation palette and contour lines"
        );
        // Auto waits for the timer; other modes don't.
        let mut s = State::default();
        s.want_cut(Cut::Below(31));
        assert_eq!(s.cut, Cut::Surface);
        s.change_settings(Settings { cave_timer: 0, ..s.settings() });
        s.want_cut(Cut::Below(31));
        assert_eq!(s.cut, Cut::Below(31));
    }

    #[test]
    fn dots_fade_with_height() {
        assert_eq!(height_fade(0.0, 8.0), 1.0);
        assert_eq!(height_fade(-8.0, 8.0), 1.0, "near heights don't fade");
        assert!(height_fade(24.0, 8.0) > 0.4 && height_fade(24.0, 8.0) < 0.6);
        assert_eq!(height_fade(45.0, 8.0), 0.0);
        assert_eq!(fade(0xFFFF_DD33, 1.0, 1.0), 0xFFFF_DD33);
        let far = fade(0xFFFF_DD33, 0.35, 0.0);
        assert_eq!(far >> 24, 77);
        assert!((far >> 16 & 255) < 100);
    }

    #[test]
    fn dots_show_on_the_level_the_map_shows() {
        let mut s = State {
            settings: Some(Settings { height_limit: 0, ..Settings::default() }),
            ..State::default()
        };
        s.maps.store(Cut::Surface).put(0, 0, grass(64));
        let at = |y: f64| Dot { pos: [5.0, y, 5.0], kind: DotKind::Mob, ..Dot::default() };
        let kept = |s: &mut State, y: f64| !s.visible_dots(vec![at(y)], 65.0).is_empty();
        assert!(kept(&mut s, 65.0));
        assert!(!kept(&mut s, 20.0), "a cave mob under the grass");
        s.set_cut(Cut::Below(31));
        assert!(kept(&mut s, 20.0));
        assert!(!kept(&mut s, 65.0));
    }

    #[test]
    fn sets_deathpoints_and_temporary_waypoints() {
        let dir = std::env::temp_dir().join(format!("atlas-sets-{}", std::process::id()));
        let mut s = State::default();
        s.load_world(Some("w".into()), dir.clone());
        let h = here(OVERWORLD);
        s.open_create(&h, Back::List, None);
        s.act(Action::Save, None);
        assert_eq!(s.waypoints[0].set, DEFAULT_SET);
        // A new set is empty, and what is in another set doesn't show.
        s.list_filter = "Mine".into();
        s.act(Action::NewSet, None);
        assert_eq!(s.set, "Mine");
        let camera = Camera { pos: h.pos, yaw: 0.0, pitch: 0.0, fov: 70.0 };
        assert!(!s.shows(&s.waypoints[0].clone()));
        s.open_create(&h, Back::List, None);
        s.act(Action::Save, None);
        assert_eq!(s.sets(), [DEFAULT_SET, "Mine"]);
        let _ = camera;
        // Clearing the set takes two clicks and leaves the others.
        s.act(Action::ClearSet, None);
        assert_eq!(s.waypoints.len(), 2);
        s.act(Action::ClearSet, None);
        assert_eq!(s.waypoints.len(), 1);
        s.act(Action::CycleSet, None);
        assert_eq!(s.set, DEFAULT_SET);
        // A deathpoint comes once, and goes when reached.
        s.track_death(true, &h);
        s.track_death(true, &h);
        let deaths = |s: &State| s.waypoints.iter().filter(|w| w.kind == WpKind::Death).count();
        assert_eq!(deaths(&s), 1);
        let far = Here { pos: [500.0, 64.0, 500.0], ..h.clone() };
        s.track_death(false, &far);
        assert_eq!(deaths(&s), 1);
        s.track_death(false, &h);
        assert_eq!(deaths(&s), 0);
        // Temporary waypoints aren't kept; sets and deathpoints are.
        s.add_temporary(&h);
        s.track_death(true, &far);
        let back = decode(&encode(&s.waypoints));
        assert_eq!(back.len(), s.waypoints.len() - 1);
        assert!(back.iter().any(|w| w.kind == WpKind::Death));
        s.act(Action::Share(0), None);
        assert!(s.take_say().is_some_and(|l| l.contains("Death")));
        // Settings that act when something happens.
        s.can_teleport = true;
        s.waypoints[0].dimension = NETHER.into();
        s.change_settings(Settings { cross_dim_tp: false, ..s.settings() });
        s.act(Action::Teleport(0), Some(&h));
        assert!(s.teleport.is_none(), "not across dimensions");
        s.change_settings(Settings { cross_dim_tp: true, new_to_bottom: true, ..s.settings() });
        s.act(Action::Teleport(0), Some(&h));
        assert!(s.teleport.is_some());
        s.add_temporary(&h);
        assert_eq!(s.waypoints.last().unwrap().kind, WpKind::Temporary);
        s.change_settings(Settings { deathpoints: false, ..s.settings() });
        let before = s.waypoints.len();
        s.track_death(false, &far);
        s.track_death(true, &far);
        assert_eq!(s.waypoints.len(), before, "no deathpoint when off");
        s.track_death(false, &far);
        s.change_settings(Settings { deathpoints: true, keep_deathpoints: false, ..s.settings() });
        s.track_death(true, &far);
        s.track_death(false, &h);
        s.track_death(true, &h);
        let deaths = s.waypoints.iter().filter(|w| w.kind == WpKind::Death).count();
        assert_eq!(deaths, 1, "old ones go");
        let _ = std::fs::remove_dir_all(dir);
    }

    #[test]
    fn slime_chunks_follow_the_seed() {
        // About one chunk in ten.
        let n = (0..100).flat_map(|x| (0..100).map(move |z| (x, z))).filter(|&(x, z)| is_slime_chunk(12345, x, z)).count();
        assert!((800..1200).contains(&n), "{n}");
        assert_ne!(
            (0..64).map(|x| is_slime_chunk(1, x, 0)).collect::<Vec<_>>(),
            (0..64).map(|x| is_slime_chunk(2, x, 0)).collect::<Vec<_>>()
        );
    }

    #[test]
    fn settings_round_trip_and_commands_set_them() {
        // A file from before version 2 keeps its arrow the same size.
        let old = "arrow_scale=1.00\nheight_limit=0\n".to_string();
        let old_file = Settings::read(|k: &str| (k == SETTINGS_FILE).then(|| old.clone()));
        assert_eq!((old_file.arrow_scale, old_file.arrow_size(), old_file.height_limit), (1.5, 1.0, 0));
        let s = Settings::read(|_| None);
        assert_eq!(s, Settings::default());
        let mut s = s;
        assert_eq!(s.command("size 30"), ("JourneyMap: size 30".to_string(), true));
        assert!(!s.command("size 120").1);
        assert!(s.command("mode layer -20").1);
        assert!(!s.command("mode layer high").1);
        assert!(s.command("zoom 2").1);
        assert!(s.command("shape round").1);
        assert!(s.command("minimap off").1);
        assert_eq!(s.mode, MapMode::Layer);
        assert_eq!(s.layer_y, -20);
        let text = s.to_text();
        let back = Settings::read(|k: &str| (k == SETTINGS_FILE).then(|| text.clone()));
        assert_eq!(back, s);
        assert!(!back.minimap && back.round && back.size == 30);
        let i = Opt::index("zoom").unwrap();
        assert_eq!(OPTS[i].text(back.raw(i)), "Blocks per Pixel: 2");
        let mut back = back;
        assert_eq!(back.command("zoom").0, "JourneyMap: zoom (Blocks per Pixel) is 2; it takes 0.25, 0.5, 1, 2, 4, 8 or 16");
        // Help: the commands, then any page's settings with their values.
        let help = back.command("").0;
        assert!(help.lines().count() >= 6 && help.contains("/atlas help <page>"), "{help}");
        assert_eq!(back.command("help").0, help);
        let misc = back.command("help misc").0;
        assert!(misc.starts_with("Miscellaneous Settings:"), "{misc}");
        assert!(misc.contains("share_map = auto (Share Map with Players): auto, off, ops or all"), "{misc}");
        assert!(back.command("help nowhere").0.contains("pages: minimap"));
        // Every setting is on some page's help, and the chat box completes
        // each with what it takes.
        let all: String = HELP_PAGES.iter().map(|p| back.command(&format!("help {}", p.0)).0).collect();
        let words = command_words();
        assert_eq!(words.len(), OPTS.len());
        for w in &words {
            assert!(all.contains(&format!("  {} = ", w.key)), "{} on no page", w.key);
            assert!(!w.values.is_empty() || w.number.is_some(), "{} completes nothing", w.key);
            for v in &w.values {
                let mut probe = back;
                assert!(probe.set(w.key, v).is_ok(), "{} {v}", w.key);
            }
        }
        // Options > Mods: a title that does nothing, then the main switches.
        let mut s = Settings::default();
        s.click(0);
        assert_eq!(s, Settings::default());
        s.click(1);
        assert!(!s.minimap);
        // The last: Report an Issue, which changes no setting.
        let labels = s.labels();
        let last = labels.len() - 1;
        assert_eq!(labels[last], "Report an Issue");
        assert!(Settings::is_report(last) && !Settings::is_report(1));
        let before = s;
        s.click(last);
        assert_eq!(s, before);
    }

    #[test]
    fn journey_map_toolbar_quick_layers_toggle_without_leaving_the_map() {
        let mut state = State::default();
        let dots = Opt::index("dots").unwrap();
        let grid = Opt::index("chunk_grid").unwrap();
        let time = Opt::index("time").unwrap();

        assert!(state.settings().dots);
        state.act(Action::Opt(dots), None);
        assert!(!state.settings().dots, "Radar quick control must toggle the radar layer");

        assert_eq!(state.settings().chunk_grid, 0);
        state.act(Action::Opt(grid), None);
        assert_ne!(state.settings().chunk_grid, 0, "Grid quick control must enable the grid directly");

        assert!(!state.settings().time);
        state.act(Action::Opt(time), None);
        assert!(state.settings().time, "Info quick control must toggle the time display");
        assert!(matches!(state.mode, Mode::Closed), "quick layers must not open a settings page");
    }

    #[test]
    fn world_map_toolbar_opens_layer_controls_and_back_navigation_returns_to_map() {
        let mut state = State::default();
        state.open_map(None, None);
        let size = [480.0, 270.0];
        let find = |widgets: &[Widget], action: &Action| {
            widgets.iter().find(|widget| widget.action == *action).map(|widget| widget.rect)
        };

        // On narrow Android layouts the ninth control must still remain a
        // separate touch target and must not collide with the close button.
        let (_, narrow_widgets) = state.screen([320.0, 240.0], [0.0, 0.0], None, &measure);
        let narrow_layers = find(&narrow_widgets, &Action::GoPage(Page::Layers))
            .expect("compact toolbar must retain the Layers shortcut");
        let narrow_close = find(&narrow_widgets, &Action::Close)
            .expect("compact toolbar must retain a separate close target");
        assert!(narrow_layers[0] + narrow_layers[2] <= narrow_close[0],
            "Layers touch target must not overlap Close on narrow screens");

        let (_, widgets) = state.screen(size, [0.0, 0.0], None, &measure);
        let layers = find(&widgets, &Action::GoPage(Page::Layers))
            .expect("world-map toolbar must expose direct Map Layers access");
        state.press(0, [layers[0] + 1.0, layers[1] + 1.0], &widgets, None);
        assert!(matches!(&state.mode, Mode::Settings(view) if view.page == Page::Layers));

        // Back follows the existing settings hierarchy, then returns to the
        // same map session rather than closing JourneyMap or resetting it.
        let (_, widgets) = state.screen(size, [0.0, 0.0], None, &measure);
        let back = find(&widgets, &Action::SettingsBack).expect("layer page needs touch Back");
        state.press(0, [back[0] + 1.0, back[1] + 1.0], &widgets, None);
        assert!(matches!(&state.mode, Mode::Settings(view) if view.page == Page::Main));
        let (_, widgets) = state.screen(size, [0.0, 0.0], None, &measure);
        let back = find(&widgets, &Action::SettingsBack).expect("settings hub needs touch Back");
        state.press(0, [back[0] + 1.0, back[1] + 1.0], &widgets, None);
        assert!(matches!(state.mode, Mode::Map), "Back must restore the map session");
        assert!(!state.take_close(), "returning from settings must not request screen closure");
    }

    #[test]
    fn minimap_rotation_is_off_by_default_and_can_be_enabled() {
        assert!(!Settings::default().rotate());
        assert!(Settings { rotate: true, ..Settings::default() }.rotate());
    }

    #[test]
    fn minimap_zoom_steps_are_never_collapsed_by_render_distance_or_rotation() {
        let mut state = State::default();
        state.change_settings(Settings { zoom: 0.25, ..state.settings() });
        for (distance, rotate) in [(2, false), (2, true), (8, false), (8, true), (32, true)] {
            assert_eq!(
                state.mini_zoom_for_render_distance(distance, rotate),
                state.mini_zoom()
            );
        }
        let mut values = Vec::new();
        for _ in 0..7 {
            values.push(state.mini_zoom());
            state.zoom_key(false);
        }
        values.sort_by(f32::total_cmp);
        values.dedup_by(|a, b| (*a - *b).abs() < f32::EPSILON);
        assert_eq!(values.len(), 7, "all seven configured zoom levels must be distinct");
    }

    #[test]
    fn the_enlarged_minimap_and_zoom_keys_work() {
        let mut s = State::default();
        s.change_settings(Settings { rotate: true, ..s.settings() });
        let gui = [480.0, 270.0];
        let small = s.mini_side(gui);
        s.enlarge_key(true);
        assert!(s.mini_side(gui) > small && !s.turning());
        s.enlarge_key(false);
        assert_eq!(s.mini_side(gui), small);
        assert!(s.turning());
        // Toggled, it stays on after the key comes up.
        s.change_settings(Settings { toggle_enlarged: true, ..s.settings() });
        s.enlarge_key(true);
        s.enlarge_key(false);
        assert!(s.enlarged);
        s.enlarge_key(true);
        assert!(!s.enlarged);
        s.change_settings(Settings { toggle_enlarged: false, ..s.settings() });
        s.zoom_key(true);
        assert_eq!(s.settings().zoom, 0.5);
        s.zoom_key(false);
        s.zoom_key(false);
        assert_eq!(s.settings().zoom, 2.0);
        s.set_cut(Cut::Below(31));
        assert_eq!(s.mini_zoom(), 1.0, "closer in caves");
        assert_eq!(sky_light(6000), 15.0);
        assert_eq!(sky_light(1000), 15.0, "after sunrise");
        assert_eq!(sky_light(18000), 0.0);
        // Measured from Xaero's at 12500: 5.1.
        assert!((sky_light(12500) - 5.5).abs() <= 0.5);
        assert!(sky_light(12000) > sky_light(12500) && sky_light(12500) > sky_light(13000));
    }

    #[test]
    fn every_setting_reads_back_what_it_stores() {
        for (i, o) in OPTS.iter().enumerate() {
            let v = Settings::default().raw(i);
            assert_eq!(o.parse(&o.stored(v)), Ok(v), "{}", o.key);
            assert_ne!(o.next(v), v, "{}", o.key);
        }
    }

    /// Everything the logic draws and decides, for settings `st`.
    fn everything(st: Settings) -> String {
        let h = Here { pos: [8.5, 100.0, 8.5], dimension: OVERWORLD.into(), yaw: 30.0 };
        let info = MiniInfo {
            biome: Some("minecraft:plains".into()),
            day_time: Some(18000),
            light: Some((3, 9)),
            weather: Some((0.0, 0.0)),
        };
        let dots = [
            Dot { pos: [12.0, 100.0, 8.0], kind: DotKind::Mob, icon: Icon::Mob("minecraft:zombie".into()), name: Some("Zombie".into()) },
            Dot { pos: [4.0, 126.0, 8.0], kind: DotKind::Player, icon: Icon::Skin("s".into()), name: Some("P".into()) },
            Dot { pos: [8.0, 236.0, 12.0], kind: DotKind::Item, icon: Icon::Item("minecraft:apple".into()), name: Some("Apple".into()) },
            Dot { pos: [8.0, 102.0, 4.0], kind: DotKind::Other, icon: Icon::None, name: Some("Boat".into()) },
        ];
        let camera = Camera { pos: [8.5, 101.6, 8.5], yaw: 0.0, pitch: 5.0, fov: 70.0 };
        let gui = [480.0, 270.0];
        let mut out = String::new();
        for (enlarged, cut, tab, picked) in [
            (false, Cut::Surface, false, None),
            (true, Cut::Surface, true, Some(0)),
            (false, Cut::Below(31), true, Some(0)),
        ] {
            let mut s = State { settings: Some(st), seed: Some(12345), ..State::default() };
            // Night, for Lighting.
            s.set_day_time(Some(18000));
            s.enlarged = enlarged;
            s.tab_held = tab;
            s.set_cut(cut);
            s.can_teleport = true;
            s.selected = picked;
            s.faces.insert("minecraft:zombie".into(), [0.0, 0.0, 8.0, 8.0]);
            s.face_slot = Some(1);
            let mut t = grass(100);
            t.height[5] = 106;
            // A sloped water edge, so Block Transparency changes its tint.
            t.height[8] = 90;
            // Under sea level, for Terrain Depth.
            t.height[40] = 50;
            // At (9, 1), this water column sees (9, 0) and (8, 0)
            // as its north and north-west slope samples.
            t.color[25] = WATER | 0x3F_76E4;
            t.depth[25] = 9;
            s.maps.store(cut).put(0, 0, t);
            // A portal under the player, and the server's view distance.
            s.put_portals((0, 0), NETHER_PORTAL);
            s.view_distance = Some(1);
            s.put_new_chunk((0, 0), true);
            s.put_new_chunk((-1, 0), false);
            for (i, set) in ["a", "b"].into_iter().enumerate() {
                s.waypoints.push(Waypoint {
                    name: "Wp".into(),
                    // 120 blocks off and 11 degrees to the side.
                    pos: [32 + i as i32, 102, 128 + i as i32 * 900],
                    set: if i == 0 { DEFAULT_SET.into() } else { set.into() },
                    ..Waypoint::default()
                });
            }
            s.update_minimap_lit(8.5, 8.5, 30.0, &|_, _, _| 4);
            s.mini_ready = true;
            let image: u64 = s.mini_image.iter().fold(7, |a, b| a.wrapping_mul(31).wrapping_add(u64::from(*b)));
            let shown = s.visible_dots(dots.to_vec(), 100.0);
            let hud = s.minimap_hud(gui, [0.0, 0.0], &h, &info, &shown, &measure);
            let labels = s.labels(camera, h.pos, OVERWORLD, gui, &measure);
            s.open_list(None);
            let list = s.screen(gui, [0.0, 0.0], Some(&h), &measure).0;
            s.open_map(Some(&h), None);
            let map = s.screen(gui, [0.0, 0.0], Some(&h), &measure).0;
            let tile = s.compose_tile(TileKey { cut, level: 0, x: 0, z: 0 }).0;
            let tile: u64 = tile.iter().fold(7, |a, b| a.wrapping_mul(31).wrapping_add(u64::from(*b)));
            out.push_str(&format!("{image} {tile} {hud:?} {labels:?} {list:?} {map:?} {} {}", s.mini_n, s.mini_reach()));
        }
        out
    }

    #[test]
    fn every_setting_does_something() {
        // These settings are consumed by the game-facing bridge. Their
        // source-level wiring is checked by scripts/check_atlas_bridge_settings.py
        // because the mixin bundler requires every support module to be
        // self-contained and does not accept include_str! references.
        const GAME_SIDE: [&str; 25] = [
            "server_folder",
            "auto_cave",
            "cave_nether",
            "cave_depth",
            "always_map_caves",
            "always_map_surface",
            "surface_above_caves",
            "layer",
            "hide_under_screen",
            "hide_under_f3",
            "hide_invisible",
            "entity_limit",
            "minimap",
            "corner",
            "color_mode",
            "blend_grass",
            "blend_foliage",
            "blend_water",
            "show_crops",
            "flowers",
            "plants",
            "leaves",
            "stained_glass",
            "obsidian_roof",
            "roof_y",
        ];
        let mut dead = Vec::new();
        for key in GAME_SIDE {
            assert!(Opt::index(key).is_some(), "{key}");
        }
        // Behaviour over time, covered by their own tests.
        let timed = [
            "toggle_enlarged",
            "keep_rotation",
            "cave_timer",
            "deathpoints",
            "keep_deathpoints",
            "delete_reached",
            "new_to_bottom",
            "cross_dim_tp",
            "fps_limiter",
            "fps_limit",
            // Lighting selection and overlay threshold have focused tests.
            "map_light",
            "light_level",
            // Only in the Nether: its own test.
            "ow_in_nether",
            // Only while the maps show another dimension: its own test.
            "mini_dimension",
            // These affect the next world scan, not already-captured pixels.
            "color_mode",
            "flowers",
            "plants",
            "leaves",
            "stained_glass",
            "obsidian_roof",
            "roof_y",
            // Sharing settings affect network exchange, not local rendering.
            "share_map",
            "share_rate",
            "server_map",
        ];
        // All the rest must change what is drawn.
        let base = Settings {
            chunk_grid: 1,
            light_overlay: true,
            light_level: 8,
            slime: true,
            names: 2,
            entity_height: true,
            facing: true,
            dimension_line: true,
            chunk_line: true,
            light_line: true,
            weather_line: true,
            mode: MapMode::Layer,
            height_limit: 0,
            ..Settings::default()
        };
        for (i, o) in OPTS.iter().enumerate() {
            // Settings about the distance need it shown, or looked for.
            let base = match o.key {
                "distance_scale" | "name_above" => Settings { distance_mode: 2, ..base },
                "angle_v" => Settings { angle_h: 180, ..base },
                "beacon_min" => Settings { beacons: true, ..base },
                _ => base,
            };
            let plain = everything(base);
            let skip = GAME_SIDE.contains(&o.key) || timed.contains(&o.key);
            if skip {
                continue;
            }
            let mut tries = vec![o.next(base.raw(i))];
            if let Kind::Slider { min, max, .. } = o.kind {
                tries.extend([min, max, (min + max) / 2, min + 1]);
            }
            if let Kind::Choice(names) = o.kind {
                tries.extend(0..names.len() as i32);
            }
            let works = tries.into_iter().filter(|v| *v != base.raw(i)).any(|v| {
                let mut st = base;
                st.put(i, v);
                everything(st) != plain
            });
            if !works {
                dead.push(o.key);
            }
        }
        assert!(dead.is_empty(), "settings that do nothing: {dead:?}");
    }

    #[test]
    fn the_settings_screen_pages_and_searches() {
        let mut s = State::default();
        s.open_settings(Page::Main);
        let size = [427.0, 240.0];
        let find = |w: &[Widget], a: &Action| w.iter().find(|x| x.action == *a).map(|x| x.rect);
        let (_, w) = s.screen(size, [0.0, 0.0], None, &measure);
        let back = find(&w, &Action::SettingsBack).expect("settings need a touch Back button");
        assert!(back[1] > size[1] - 30.0);
        let view = find(&w, &Action::GoPage(Page::View)).unwrap();
        s.press(0, [view[0] + 1.0, view[1] + 1.0], &w, None);
        assert!(matches!(&s.mode, Mode::Settings(v) if v.page == Page::View));
        let layers = find(&w, &Action::GoPage(Page::Layers)).expect("main settings must link to Map Layers");
        s.press(0, [layers[0] + 1.0, layers[1] + 1.0], &w, None);
        assert!(matches!(&s.mode, Mode::Settings(v) if v.page == Page::Layers));
        let layer_keys = ["map_light", "topography", "biome_map", "slopes", "terrain_depth", "transparency", "light_overlay", "light_level"];
        for key in layer_keys {
            let i = Opt::index(key).expect("layer option must remain registered");
            assert_eq!(OPTS[i].page, Page::Layers, "{key} belongs in Map Layers");
        }
        for key in [
            "mode",
            "always_map_caves",
            "always_map_surface",
            "layer",
            "flowers",
            "plants",
            "leaves",
            "stained_glass",
            "blend_grass",
            "blend_foliage",
            "blend_water",
            "show_crops",
        ] {
            let i = Opt::index(key).expect("block-map option must remain registered");
            assert_eq!(OPTS[i].page, Page::BlockMap, "{key} belongs in Block Map");
        }
        s.open_settings(Page::View);
        // A slider follows the pointer while dragged.
        let size_opt = Opt::index("size").unwrap();
        let (_, w) = s.screen(size, [0.0, 0.0], None, &measure);
        let slider = w.iter().find(|x| matches!(x.action, Action::Slide(i, _) if i == size_opt)).unwrap().rect;
        s.press(0, [slider[0] + slider[2] - 4.0, slider[1] + 5.0], &w, None);
        assert_eq!(s.settings().size, 60);
        assert!(s.drag(0, [-(slider[2] - 8.0), 0.0], [0.0; 2]));
        assert_eq!(s.settings().size, 10);
        s.release(0);
        assert!(s.take_changed_settings().is_some());
        // Search goes across the pages; Escape clears it, then goes back.
        let (_, w) = s.screen(size, [0.0, 0.0], None, &measure);
        let search = find(&w, &Action::FocusSearch).unwrap();
        s.press(0, [search[0] + 1.0, search[1] + 1.0], &w, None);
        for c in "slime".chars() {
            s.char_typed(c);
        }
        let (_, w) = s.screen(size, [0.0, 0.0], None, &measure);
        assert!(find(&w, &Action::Opt(Opt::index("slime").unwrap())).is_some());
        s.key("key.keyboard.escape", false, None, KEYS);
        s.key("key.keyboard.escape", false, None, KEYS);
        assert!(matches!(&s.mode, Mode::Settings(v) if v.page == Page::Main));
        s.key(DEFAULT_SETTINGS, false, None, KEYS);
        assert!(s.take_close());
    }

    #[test]
    fn the_world_map_pans_zooms_and_makes_waypoints_where_you_click() {
        let mut s = State::default();
        let h = here(OVERWORLD);
        s.open_map(Some(&h), Some('m'));
        assert_eq!(s.map.centre, [10.7, -3.2]);
        let size = [400.0, 200.0];
        s.screen_size = size;
        // Zooming keeps the block under the pointer.
        let at = [300.0, 50.0];
        let before = s.map.world(at, size);
        s.scroll_by(3.0, at);
        let after = s.map.world(at, size);
        assert!((before[0] - after[0]).abs() < 1e-9 && (before[1] - after[1]).abs() < 1e-9);
        assert!(s.map.bpp < 1.0);
        // Dragging moves it and stops following.
        s.press(0, [200.0, 100.0], &[], Some(&h));
        assert!(s.drag(0, [10.0, 0.0], [0.0; 2]));
        assert!(!s.map.follow);
        s.release(0);
        assert!(!s.drag(0, [10.0, 0.0], [0.0; 2]));
        // A right click opens the form there, and Save goes back to the map.
        s.map = MapView {
            centre: [0.0, 0.0],
            bpp: 1.0,
            follow: false,
            ..MapView::default()
        };
        // B over the map opens the form there, as a right click does.
        s.screen(size, [210.0, 80.0], Some(&h), &measure);
        s.key(DEFAULT_CREATE, false, Some(&h), KEYS);
        let Mode::Edit(e) = &s.mode else { panic!() };
        assert_eq!(e.coords, ["10".to_string(), "64".into(), "-20".into()]);
        s.act(Action::Cancel, None);
        s.press(1, [210.0, 80.0], &[], Some(&h));
        let Mode::Edit(e) = &s.mode else { panic!() };
        assert_eq!(e.coords, ["10".to_string(), "64".into(), "-20".into()]);
        assert_eq!(e.back, Back::Map);
        s.act(Action::Save, None);
        assert_eq!(s.mode, Mode::Map);
        assert_eq!(s.waypoints[0].pos, [10, 64, -20]);
        // Its marker is drawn on the map and clicking it edits it.
        let (_, widgets) = s.screen(size, [210.0, 80.0], Some(&h), &measure);
        assert_eq!(hit(&widgets, [210.5, 80.5]), Some(Action::MapWaypoint(0)));
        s.press(0, [210.5, 80.5], &widgets, Some(&h));
        assert!(matches!(&s.mode, Mode::Edit(e) if e.index == Some(0) && e.back == Back::Map));
        // Esc in the form goes back to the map; on the map it closes.
        s.key("key.keyboard.escape", false, None, KEYS);
        assert_eq!(s.mode, Mode::Map);
        s.key("key.keyboard.escape", false, None, KEYS);
        assert!(s.take_close());
    }

    #[test]
    fn changing_dimensions_discards_the_previous_minimap_frame_and_grid() {
        let root = std::env::temp_dir().join(format!("atlas-dimension-switch-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        let mut state = State::default();
        state.load_world(Some("world-dimension-switch".into()), root.clone());
        state.load_map(Some(OVERWORLD.into()), Some(map_dir(&root, "world-dimension-switch", OVERWORLD)));
        state.mini_grid = Some(mini_grid(32.0, 48.0, 0.0, false, 1.0, 2));
        state.mini_image = vec![255; 16];
        state.mini_ready = true;
        state.mini_uploaded = Some(Instant::now());
        state.mini_composed = Some(Instant::now());

        state.load_map(Some(NETHER.into()), Some(map_dir(&root, "world-dimension-switch", NETHER)));

        assert_eq!(state.map_dimension.as_deref(), Some(NETHER));
        assert!(state.mini_grid.is_none());
        assert!(state.mini_image.is_empty());
        assert!(!state.mini_ready);
        assert!(state.mini_uploaded.is_none());
        assert!(state.mini_composed.is_none());
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn journeymap_scans_independent_height_slices_even_above_ground_by_default() {
        let defaults = Settings::default();
        let default_cuts = cuts_for_chunk(-64, 319, Cut::Surface, defaults.always_map_caves, defaults.always_map_surface);
        assert!(default_cuts.contains(&Cut::Surface));
        for y in (-49..=319).step_by(16) {
            assert!(default_cuts.contains(&Cut::Below(y)), "missing default height slice {y}");
        }
        let cuts = cuts_for_chunk(-64, 319, Cut::Below(47), true, true);
        assert_eq!(cuts[0], Cut::Below(47));
        assert_eq!(cuts[1], Cut::Surface);
        for y in (-49..=319).step_by(16) {
            assert!(cuts.contains(&Cut::Below(y)));
        }
        assert_eq!(
            cuts_for_chunk(-64, 319, Cut::Surface, true, true).first(),
            Some(&Cut::Surface)
        );
        let caves_only = cuts_for_chunk(-64, 319, Cut::Below(47), true, false);
        assert!(!caves_only.contains(&Cut::Surface));
        assert!(caves_only.contains(&Cut::Below(47)));
        let surface_only = cuts_for_chunk(-64, 319, Cut::Surface, false, true);
        assert_eq!(surface_only, vec![Cut::Surface]);
        let active_cave_only = cuts_for_chunk(-64, 319, Cut::Below(47), false, false);
        assert_eq!(active_cave_only, vec![Cut::Below(47)]);
        let all_caves = cuts_for_chunk(-64, 319, Cut::Below(47), true, false);
        assert!(all_caves.len() > 1, "the all-caves option maps background slices");
        assert_eq!(all_caves[0], Cut::Below(47));
        assert!(!all_caves.contains(&Cut::Surface));
    }

    #[test]
    fn auto_map_changes_view_without_losing_the_other_saved_layers() {
        // In Auto mode, changing the selected Layer Y never changes the
        // surface map while the player has open sky above them.
        for layer_y in [-64, 0, 64, 128, 320] {
            assert_eq!(cut_for(MapMode::Auto, layer_y, 70, false, false), Cut::Surface);
        }
        // The live Auto minimap stays on the surface in open sky. Background
        // height slices are independently scanned by cuts_for_chunk above,
        // so changing altitude never overwrites the surface or another band.
        for head in [64, 70, 96, 128, 192, 256] {
            assert_eq!(cut_for(MapMode::Auto, 64, head, false, false), Cut::Surface);
        }
        assert_eq!(cut_for(MapMode::Auto, 64, 20, true, false), Cut::Below(31));
        assert_eq!(cut_for(MapMode::Auto, 64, 100, false, true), Cut::Below(111));
        assert_eq!(cut_for(MapMode::Cave, 64, 70, false, false), Cut::Below(79));
    }

    #[test]
    fn checking_a_world_map_tile_stamp_keeps_the_frame_read_budget() {
        let mut state = State::default();
        let key = TileKey { cut: Cut::Surface, level: 5, x: 0, z: 0 };
        state.begin_map_frame();
        let before = state.view_maps().store(Cut::Surface).view_budget;
        let _ = state.tile_stamp(key);
        assert_eq!(state.view_maps().store(Cut::Surface).view_budget, before);
    }

    #[test]
    fn world_map_pan_tracks_each_pointer_move_and_updates_the_pointer_origin() {
        let mut state = State::default();
        state.open_map(Some(&here(OVERWORLD)), None);
        let size = [480.0, 270.0];
        let (_, widgets) = state.screen(size, [200.0, 100.0], Some(&here(OVERWORLD)), &measure);
        state.press(0, [200.0, 100.0], &widgets, Some(&here(OVERWORLD)));
        assert!(state.map.dragging);
        let before = state.map.centre;
        assert!(state.drag(0, [12.0, -7.0], [212.0, 93.0]));
        assert_eq!(state.mouse, [212.0, 93.0]);
        assert_ne!(state.map.centre, before);
        let after_first = state.map.centre;
        assert!(state.drag(0, [8.0, 5.0], [220.0, 98.0]));
        assert_eq!(state.mouse, [220.0, 98.0]);
        assert_ne!(state.map.centre, after_first);
        state.release(0);
        assert!(!state.map.dragging);
    }

    #[test]
    fn world_map_hud_controls_stay_separate_on_mobile_and_desktop_sizes() {
        let mut state = State::default();
        state.open_map(Some(&here(OVERWORLD)), None);
        let controls = [
            Action::Opt(Opt::index("lighting").unwrap()),
            Action::CycleMapMode,
            Action::Opt(Opt::index("biome_map").unwrap()),
            Action::Opt(Opt::index("cave_biome_map").unwrap()),
            Action::Opt(Opt::index("topography").unwrap()),
            Action::CycleMapDimension,
            Action::Opt(Opt::index("dots").unwrap()),
            Action::Opt(Opt::index("chunk_grid").unwrap()),
            Action::Opt(Opt::index("time").unwrap()),
            Action::GoPage(Page::Layers),
            Action::Close,
            Action::Centre,
            Action::ZoomIn,
            Action::ZoomOut,
            Action::OpenList,
            Action::CreateAtPointer,
            Action::GoPage(Page::Main),
            Action::UndoStroke,
            Action::ToggleDraw,
        ];
        for size in [[240.0, 135.0], [320.0, 180.0], [427.0, 240.0], [640.0, 360.0]] {
            let (_, widgets) = state.screen(size, [0.0, 0.0], Some(&here(OVERWORLD)), &measure);
            let rects: Vec<_> = controls
                .iter()
                .map(|action| {
                    widgets
                        .iter()
                        .find(|widget| widget.action == *action)
                        .unwrap_or_else(|| panic!("missing {action:?} at {size:?}"))
                        .rect
                })
                .collect();
            for i in 0..rects.len() {
                for j in i + 1..rects.len() {
                    let a = rects[i];
                    let b = rects[j];
                    let overlap = a[0] < b[0] + b[2]
                        && a[0] + a[2] > b[0]
                        && a[1] < b[1] + b[3]
                        && a[1] + a[3] > b[1];
                    assert!(!overlap, "JourneyMap HUD controls {i} and {j} overlap at {size:?}: {a:?} / {b:?}");
                }
            }
            let close_index = controls
                .iter()
                .position(|action| *action == Action::Close)
                .expect("Close action is included in the HUD controls");
            let close = rects[close_index];
            assert!(close[0] + close[2] >= size[0] - 4.0, "X must stay at the upper-right edge: {close:?}");
        }
    }

    #[test]
    fn world_map_tiles_cover_the_screen_at_a_pixel_or_more() {
        assert_eq!(map_level(0.25), 0);
        assert_eq!(map_level(1.0), 0);
        assert_eq!(map_level(1.5), 1);
        assert_eq!(map_level(8.0), 3);
        assert_eq!(map_level(64.0), 6);
        assert_eq!(map_level(1000.0), MAX_LEVEL);
        let view = MapView {
            centre: [0.0, 0.0],
            bpp: 2.0,
            ..MapView::default()
        };
        let tiles = view.tiles([400.0, 200.0], Cut::Surface, 1.0);
        // 800 x 400 blocks at 256 blocks a tile: x -400..400, z -200..200.
        assert_eq!(tiles.len(), 4 * 2);
        let (key, dst) = tiles[0];
        assert_eq!((key.level, key.x, key.z), (1, -2, -1));
        assert_eq!(dst[2], 128.0);
        // An image shows what the store saw, transparent elsewhere.
        let mut store = Store::default();
        store.put(0, 0, grass(64));
        let mut img = Vec::new();
        compose_map_tile(&mut store, TileKey { cut: Cut::Surface, level: 0, x: 0, z: 0 }, Shading::default(), &mut img);
        assert_eq!(img[3], 255);
        let o = (20 * 128 + 20) * 4;
        assert_eq!(img[o + 3], 0);
    }

    #[test]
    fn world_map_detail_follows_screen_pixels_with_a_cap_on_images() {
        let view = MapView { centre: [0.0, 0.0], bpp: 4.0, ..MapView::default() };
        // 4 blocks a GUI pixel at GUI scale 4: a block a screen pixel.
        assert_eq!(view.tiles([400.0, 200.0], Cut::Surface, 4.0)[0].0.level, 0);
        assert_eq!(view.tiles([400.0, 200.0], Cut::Surface, 1.0)[0].0.level, 2);
        // The furthest out on a big screen: never past the cap.
        for scale in [1.0, 2.0, 3.0, 4.0] {
            let far = MapView { bpp: MAX_BPP, ..view.clone() };
            let tiles = far.tiles([960.0, 540.0], Cut::Surface, scale);
            assert!(tiles.len() <= MAX_TILES, "{scale}: {}", tiles.len());
        }
        let near = MapView { bpp: 1.0, ..view };
        assert!(near.tiles([960.0, 540.0], Cut::Surface, 4.0).len() <= MAX_TILES);
        // A 2560 x 1440 screen at GUI scale 3, 8 blocks a GUI pixel: no
        // coarser than 4 blocks a texel (2.7 a screen pixel), whatever the
        // regions it covers.
        let big = MapView { bpp: 8.0, ..near.clone() };
        let tiles = big.tiles([853.0, 480.0], Cut::Surface, 3.0);
        assert!(tiles.len() <= MAX_TILES && tiles[0].0.level <= 2, "{} {}", tiles.len(), tiles[0].0.level);
        for size in [[427.0, 240.0], [640.0, 360.0], [960.0, 540.0], [1280.0, 720.0]] {
            for scale in [1.0, 2.0, 3.0, 4.0] {
                let mut bpp = MIN_BPP;
                while bpp <= MAX_BPP {
                    let v = MapView { bpp, ..near.clone() };
                    assert!(v.tiles(size, Cut::Surface, scale).len() <= MAX_TILES);
                    bpp *= 2.0;
                }
            }
        }
    }

    #[test]
    fn zoomed_out_the_map_reads_a_few_regions_a_frame_and_keeps_their_overviews() {
        let dir = std::env::temp_dir().join(format!("atlas-overview-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let mut store = Store::default();
        store.open(Some(dir.clone()));
        // A chunk in each of 8 x 8 regions: 4096 blocks square, a level 5
        // image, whose texels (2 chunks) show their second chunk's centre.
        for rz in 0..8 {
            for rx in 0..8 {
                store.put(rx * REGION + 1, rz * REGION + 1, grass(64));
            }
        }
        assert!(store.save());
        let key = TileKey { cut: Cut::Surface, level: 5, x: 0, z: 0 };
        let [x0, z0, x1, z1] = key.blocks();
        let mut again = Store::default();
        again.open(Some(dir.clone()));
        let mut img = Vec::new();
        let mut frames = 0;
        let mut last = 0;
        loop {
            frames += 1;
            again.view_budget = Some(MAP_READS);
            let stamp = again.view_stamp(x0, z0, x1, z1);
            again.view_budget = Some(MAP_READS);
            compose_map_tile(&mut again, key, Shading::default(), &mut img);
            if stamp == last {
                break;
            }
            last = stamp;
            assert!(frames < 64, "never all read");
        }
        // Stamps and image composition each receive MAP_READS reads per
        // frame. Allow a small number of extra frames for region boundaries
        // and for the final unchanged stamp to be observed.
        let minimum = ((64 + MAP_READS * 2 - 1) / (MAP_READS * 2)) as usize;
        assert!((minimum..=minimum + 12).contains(&frames), "{frames}");
        assert!(again.regions_loaded() <= MAX_REGIONS);
        let drawn = img.chunks(4).filter(|p| p[3] == 255).count();
        assert!(drawn >= 64, "{drawn}");
        // Far from anything explored: known at once, with no read spent.
        again.view_budget = Some(0);
        let empty = again.view_stamp(100_000, 100_000, 100_000 + 8191, 100_000 + 8191);
        again.view_budget = Some(MAP_READS);
        assert_eq!(again.view_stamp(100_000, 100_000, 100_000 + 8191, 100_000 + 8191), empty);
        assert_eq!(again.view_budget, Some(MAP_READS));
        // Full detail, its region let go: its stamp still needs no read, and
        // its image, read once the frame allows, says whether it is whole.
        let near_key = TileKey { cut: Cut::Surface, level: 0, x: 0, z: 0 };
        let [nx0, nz0, nx1, nz1] = near_key.blocks();
        let before = again.view_stamp(nx0, nz0, nx1, nz1);
        for i in 0..MAX_REGIONS as i32 + 5 {
            again.put((200 + i) * REGION, 0, grass(64));
        }
        again.view_budget = Some(0);
        assert_eq!(again.view_stamp(nx0, nz0, nx1, nz1), before, "the stamp read or changed");
        let mut s = State::default();
        std::mem::swap(s.maps.store(Cut::Surface), &mut again);
        let (_, whole) = s.compose_tile(near_key);
        assert!(!whole);
        s.maps.store(Cut::Surface).view_budget = Some(MAP_READS);
        let (_, whole) = s.compose_tile(near_key);
        assert!(whole);
        // Read again, the same revision: no image is made again for it.
        s.maps.store(Cut::Surface).view_budget = Some(0);
        assert_eq!(s.maps.store(Cut::Surface).view_stamp(nx0, nz0, nx1, nz1), before);
        std::mem::swap(s.maps.store(Cut::Surface), &mut again);
        // Regions let go keep their overviews: drawing again reads nothing.
        for i in 0..MAX_REGIONS as i32 + 5 {
            again.put((100 + i) * REGION, 0, grass(64));
        }
        again.view_budget = Some(0);
        assert_eq!(again.view_stamp(x0, z0, x1, z1), last);
        let mut img2 = Vec::new();
        compose_map_tile(&mut again, key, Shading::default(), &mut img2);
        assert_eq!(img, img2);
        // A change shows: its region's overview follows the store.
        again.put(3, 3, grass(90));
        again.view_budget = Some(0);
        assert_ne!(again.view_stamp(x0, z0, x1, z1), last);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn zoomed_out_world_map_keeps_explored_chunks_inside_each_texel() {
        let mut store = Store::default();
        // At level 5, one texel covers 2 x 2 chunks. The old centre-only
        // overview missed this explored chunk and rendered the texel blank.
        store.put(0, 0, grass(64));
        assert!(store.overview_column(16, 8).is_none());
        assert!(store.overview_area_column(16, 8, 32).is_some());

        // At the farthest level, preserve a chunk anywhere in the 8 x 8
        // footprint, not only the chunk containing the texel's centre.
        let mut far = Store::default();
        far.put(6, 6, grass(72));
        assert!(far.overview_column(64, 64).is_none());
        assert!(far.overview_area_column(64, 64, 128).is_some());
    }

    #[test]
    fn far_overview_summary_tracks_updates_and_negative_chunks() {
        let mut store = Store::default();
        store.put(6, 6, grass(72));
        let first = store.overview_area_column(64, 64, 128).unwrap();
        assert_eq!(first.1, 72);

        // Once the summary exists, a later chunk update must refresh it too.
        store.put(6, 6, grass(96));
        let updated = store.overview_area_column(64, 64, 128).unwrap();
        assert_eq!(updated.1, 96);
        assert_ne!(first, updated);

        let mut negative = Store::default();
        negative.put(-2, -2, grass(84));
        assert_eq!(negative.overview_area_column(-64, -64, 128).unwrap().1, 84);
    }

    #[test]
    fn map_slot_ids_are_negative_and_stable() {
        let mut images = MapImages::default();
        let a = images.id(TileKey { cut: Cut::Surface, level: 0, x: 0, z: 0 });
        let b = images.id(TileKey { cut: Cut::Surface, level: 0, x: 1, z: 0 });
        assert!(a < 0 && b < 0 && a != b);
        assert_eq!(images.id(TileKey { cut: Cut::Surface, level: 0, x: 0, z: 0 }), a);
        assert!(a > FACES_SLOT_KEY && b > FACES_SLOT_KEY);
    }
}

 
// API-80 bridge. Kept in this bundled source file because the mixin
// packager requires every module source to be self-contained. The portable
// core tests compile this file outside Horizon's game module, so exclude only
// this game-dependent adapter from those standalone test builds.
#[cfg(not(test))]
pub(crate) mod bridge {
    use super as m;

    pub(crate) fn key_api80(game: &mut crate::game::Game<'_>, key: &str, pressed: bool) {
        if !game.native_on(m::ID) {
            return;
        }

        let enlarge = game.native_mod_key(m::ID, m::KEY_ENLARGE, m::DEFAULT_ENLARGE);
        let zoom_in = game.native_mod_key(m::ID, m::KEY_ZOOM_IN, m::DEFAULT_ZOOM_IN);
        let zoom_out = game.native_mod_key(m::ID, m::KEY_ZOOM_OUT, m::DEFAULT_ZOOM_OUT);
        let map = game.native_mod_key(m::ID, m::KEY_MAP, m::DEFAULT_MAP);
        let create = game.native_mod_key(m::ID, m::KEY_CREATE, m::DEFAULT_CREATE);
        let list = game.native_mod_key(m::ID, m::KEY_LIST, m::DEFAULT_LIST);
        let settings = game.native_mod_key(m::ID, m::KEY_SETTINGS, m::DEFAULT_SETTINGS);
        let temporary = game.native_mod_key(m::ID, m::KEY_TEMP, m::DEFAULT_TEMP);
        let dimension = game.native_mod_key(m::ID, m::KEY_DIMENSION, m::DEFAULT_DIMENSION);
        let pan_up = game.native_mod_key(m::ID, m::KEY_PAN_UP, m::DEFAULT_PAN_UP);
        let pan_down = game.native_mod_key(m::ID, m::KEY_PAN_DOWN, m::DEFAULT_PAN_DOWN);
        let pan_left = game.native_mod_key(m::ID, m::KEY_PAN_LEFT, m::DEFAULT_PAN_LEFT);
        let pan_right = game.native_mod_key(m::ID, m::KEY_PAN_RIGHT, m::DEFAULT_PAN_RIGHT);
        let world_zoom_in = game.native_mod_key(m::ID, m::KEY_WORLD_ZOOM_IN, m::DEFAULT_WORLD_ZOOM_IN);
        let world_zoom_out = game.native_mod_key(m::ID, m::KEY_WORLD_ZOOM_OUT, m::DEFAULT_WORLD_ZOOM_OUT);
        let centre = game.native_mod_key(m::ID, m::KEY_CENTRE, m::DEFAULT_CENTRE);
        let draw = game.native_mod_key(m::ID, m::KEY_DRAW, m::DEFAULT_DRAW);
        let undo = game.native_mod_key(m::ID, m::KEY_UNDO, m::DEFAULT_UNDO);
        let teleport = game.native_mod_key(m::ID, m::KEY_TELEPORT, m::DEFAULT_TELEPORT);

        if !pressed {
            if key == enlarge {
                m::with(|state| state.enlarge_key(false));
            }
            return;
        }

        // Once JourneyMap owns the paused screen, the published API-80 mouse
        // hooks handle clicks. Keyboard events still arrive through native_key.
        if game.screen == crate::game::Screen::Paused {
            let here = crate::game::atlas_bridge::here(game);
            m::with(|state| {
                if matches!(&state.mode, m::Mode::Closed) {
                    return;
                }
                let map_mode = matches!(&state.mode, m::Mode::Map);
                let list_mode = matches!(&state.mode, m::Mode::List) && !state.filter_focus;
                if map_mode && key == zoom_in {
                    let size = state.screen_size;
                    state.map.zoom(1.0, [size[0] / 2.0, size[1] / 2.0], size);
                    return;
                }
                if map_mode && key == zoom_out {
                    let size = state.screen_size;
                    state.map.zoom(-1.0, [size[0] / 2.0, size[1] / 2.0], size);
                    return;
                }
                if map_mode && key == dimension {
                    state.act(m::Action::CycleMapDimension, here.as_ref());
                    return;
                }
                if (map_mode || list_mode) && key == temporary {
                    if let Some(here) = here.as_ref() {
                        state.add_temporary(here);
                    }
                    return;
                }
                if (map_mode || list_mode) && key == settings {
                    state.open_settings(m::Page::Main);
                    state.skip_char = m::key_char(key);
                    if let Some(character) = m::key_char(key) {
                        state.char_typed(character);
                    }
                    return;
                }
                state.key_with_controls(key, false, here.as_ref(), [&map, &create, &list, &settings], [&pan_up, &pan_down, &pan_left, &pan_right, &world_zoom_in, &world_zoom_out, &centre, &draw, &undo, &teleport]);
                if let Some(character) = m::key_char(key) {
                    state.char_typed(character);
                }
            });
            return;
        }
        if key == enlarge && game.screen == crate::game::Screen::Playing {
            m::with(|state| state.enlarge_key(true));
            return;
        }
        if key == zoom_in {
            m::with(|state| state.zoom_key(true));
            return;
        }
        if key == zoom_out {
            m::with(|state| state.zoom_key(false));
            return;
        }
        if game.screen != crate::game::Screen::Playing {
            return;
        }
        let here = crate::game::atlas_bridge::here(game);
        let opened = m::with(|state| {
            if !matches!(&state.mode, m::Mode::Closed) || !game.native_playing() {
                return false;
            }
            state.pointer_buttons.clear();
            if key == map {
                state.open_map(here.as_ref(), m::key_char(key));
            } else if key == create {
                if let Some(here) = here.as_ref() {
                    state.open_create(here, m::Back::Game, m::key_char(key));
                }
            } else if key == list {
                state.open_list(m::key_char(key));
            } else if key == settings {
                state.open_settings(m::Page::Main);
                state.skip_char = m::key_char(key);
            } else if key == temporary {
                if let Some(here) = here.as_ref() {
                    state.add_temporary(here);
                }
                return false;
            } else {
                return false;
            }
            if let Some(character) = m::key_char(key) {
                state.char_typed(character);
            }
            true
        });
        if opened {
            game.pause_menu = false;
            game.screen = crate::game::Screen::Paused;
            game.capture(false);
        }
    }
}


#[cfg(test)]
mod biome_storage_tests {
    use super::*;

    #[test]
    fn biome_tile_round_trips_all_ids_and_colours() {
        let mut tile = BiomeTile::default();
        for i in 0..256 {
            tile.biome[i] = (i as u16).wrapping_mul(13);
            tile.grass[i] = 0x120000 | i as u32;
            tile.foliage[i] = 0x340000 | i as u32;
            tile.dry_foliage[i] = 0x560000 | i as u32;
            tile.water[i] = 0x780000 | i as u32;
        }
        assert_eq!(decode_biome_tile(&encode_biome_tile(&tile)), Some(tile));
    }

    #[test]
    fn biome_tile_rejects_unknown_versions_and_truncated_payloads() {
        assert!(decode_biome_tile(b"BAD!").is_none());
        assert!(decode_biome_tile(b"JMB1\x00").is_none());
    }
}


#[cfg(test)]
mod biome_store_persistence_tests {
    use super::*;

    #[test]
    fn terrain_scan_setting_changes_invalidate_completed_and_partial_biomes() {
        let mut state = State::default();
        let cut = Cut::Below(31);
        let chunk = (2, 3);
        state.biome_scans.insert((cut, chunk), (1, Instant::now()));
        state.put_biome_progress(cut, chunk, 2, 64, BiomeTile::default());
        state.change_settings(Settings { cave_depth: state.settings().cave_depth + 1, ..state.settings() });
        assert!(state.biome_scans.is_empty());
        assert!(state.biome_progress.is_empty());
    }

    #[test]
    fn every_block_scan_setting_discards_stale_terrain_and_biome_progress() {
        let base = Settings::default();
        let variants = [
            Settings { color_mode: 1, ..base },
            Settings { flowers: !base.flowers, ..base },
            Settings { plants: !base.plants, ..base },
            Settings { leaves: !base.leaves, ..base },
            Settings { stained_glass: !base.stained_glass, ..base },
            Settings { obsidian_roof: !base.obsidian_roof, ..base },
            Settings { roof_y: base.roof_y - 1, ..base },
            Settings { cave_depth: base.cave_depth + 1, ..base },
        ];
        for next in variants {
            let mut state = State::default();
            let cut = Cut::Below(31);
            let chunk = (2, 3);
            state.scans.insert((cut, chunk), (1, Instant::now()));
            state.put_scan_progress(cut, chunk, 2, 64, Tile::blank(0));
            state.biome_scans.insert((cut, chunk), (1, Instant::now()));
            state.put_biome_progress(cut, chunk, 2, 64, BiomeTile::default());
            state.change_settings(next);
            assert!(state.scans.is_empty(), "terrain scan cache survived {next:?}");
            assert!(state.scan_progress.is_empty(), "partial terrain survived {next:?}");
            assert!(state.biome_scans.is_empty(), "biome scan cache survived {next:?}");
            assert!(state.biome_progress.is_empty(), "partial biome survived {next:?}");
        }
    }

    #[test]
    fn partial_terrain_scans_resume_and_publish_only_when_complete() {
        let mut state = State::default();
        let cut = Cut::Surface;
        let chunk = (3, -2);
        let mut tile = Tile::blank(0);
        tile.color[0] = LAND | 0x123456;
        tile.height[0] = 64;
        state.put_scan_progress(cut, chunk, 41, 127, tile);
        assert!(state.maps.store(cut).column(3 * 16, -2 * 16).is_none(),
            "a partial tile must not leak into either map compositor");

        let (next, mut resumed) = state.take_scan_progress(cut, chunk, 41, 0);
        assert_eq!(next, 127);
        assert_eq!(resumed.color[0], LAND | 0x123456);
        resumed.color[255] = LAND | 0x654321;
        resumed.height[255] = 70;
        state.put_scan_progress(cut, chunk, 41, 256, resumed);
        assert_eq!(state.maps.store(cut).column(3 * 16, -2 * 16),
            Some((LAND | 0x123456, 64, 0, 0)));
        assert_eq!(state.maps.store(cut).column(3 * 16 + 15, -2 * 16 + 15),
            Some((LAND | 0x654321, 70, 0, 0)));
        assert!(!state.scan_progress.contains_key(&(cut, chunk)));
        assert!(state.scans.contains_key(&(cut, chunk)));
    }

    #[test]
    fn partial_terrain_scan_is_discarded_when_world_revision_changes() {
        let mut state = State::default();
        let cut = Cut::Below(63);
        let chunk = (-4, 8);
        let mut partial = Tile::blank(-64);
        partial.color[0] = LAND | 0xABCDEF;
        state.put_scan_progress(cut, chunk, 100, 90, partial);
        let (next, fresh) = state.take_scan_progress(cut, chunk, 101, -64);
        assert_eq!(next, 0);
        assert_eq!(fresh, Tile::blank(-64));
        assert!(!state.scan_progress.contains_key(&(cut, chunk)));
        assert!(state.maps.store(cut).column(-64, 128).is_none());
    }

    #[test]
    fn terrain_scan_setting_changes_invalidate_partial_tiles() {
        let mut state = State::default();
        let key = (Cut::Surface, (0, 0));
        state.put_scan_progress(key.0, key.1, 7, 12, Tile::blank(0));
        let mut changed = state.settings();
        changed.cave_depth += 1;
        state.change_settings(changed);
        assert!(!state.scan_progress.contains_key(&key));
        assert!(state.wants_scan(key.0, key.1, 7, 0.0));
    }

    #[test]
    fn partial_biome_scans_resume_and_publish_only_when_complete() {
        let mut state = State::default();
        let cut = Cut::Below(31);
        let chunk = (4, -2);
        let mut partial = BiomeTile::default();
        partial.biome[0] = 7;
        partial.grass[0] = 0x123456;

        state.put_biome_progress(cut, chunk, 10, 96, partial);
        assert!(!state.maps.biomes.contains_key(&cut), "partial data must not reach map rendering");
        assert!(state.biome_progress.contains_key(&(cut, chunk)));

        let (next, mut resumed) = state.take_biome_progress(cut, chunk, 10);
        assert_eq!(next, 96);
        assert_eq!(resumed.biome[0], 7);
        resumed.biome[255] = 9;
        resumed.grass[255] = 0x654321;
        state.put_biome_progress(cut, chunk, 10, 256, resumed);
        assert!(!state.biome_progress.contains_key(&(cut, chunk)));
        assert_eq!(state.maps.biome_colour_at(cut, 64, -32, 1), Some(0x123456));
        assert_eq!(state.maps.biome_colour_at(cut, 79, -17, 1), Some(0x654321));
    }

    #[test]
    fn partial_biome_scan_is_discarded_when_world_revision_changes() {
        let mut state = State::default();
        let cut = Cut::Surface;
        let chunk = (0, 0);
        let mut stale = BiomeTile::default();
        stale.biome[0] = 99;
        state.put_biome_progress(cut, chunk, 4, 128, stale);
        let (next, fresh) = state.take_biome_progress(cut, chunk, 5);
        assert_eq!(next, 0);
        assert_eq!(fresh.biome[0], 0);
    }

    #[test]
    fn biome_updates_invalidate_minimap_and_world_map_images() {
        let mut state = State::default();
        state.change_settings(Settings { biome_map: true, topography: false, ..state.settings() });
        let tile = TileKey { cut: Cut::Surface, level: 0, x: 0, z: 0 };
        let before = state.tile_stamp(tile);

        assert!(state.update_minimap(0.0, 0.0, 0.0));
        assert!(!state.update_minimap(0.0, 0.0, 0.0), "unchanged biome data should keep the composed minimap");
        state.put_biome_scan(Cut::Surface, (0, 0), 1, BiomeTile::default());

        let after = state.tile_stamp(tile);
        assert_ne!(before, after, "world-map tile stamp must include biome-data revision");
        assert!(state.update_minimap(0.0, 0.0, 0.0), "new biome data must recompose the minimap");
    }

    #[test]
    fn surface_lighting_mode_invalidates_shared_shading_cache() {
        let mut s = State::default();
        let cached = Rc::new(ShadedChunk {
            rgba: [[1, 2, 3, 255]; 256],
            kind: [LAND as u8; 256],
            light: [0; 256],
        });
        s.shade_cache.insert((0, 0), cached);
        s.change_settings(Settings { map_light: 2, ..s.settings() });
        assert!(s.shade_cache.is_empty(), "forced night must not reuse daytime minimap chunks");
        assert_eq!(s.shading(Cut::Surface).sky, 0.0);

        s.shade_cache.insert((0, 0), Rc::new(ShadedChunk {
            rgba: [[4, 5, 6, 255]; 256],
            kind: [LAND as u8; 256],
            light: [0; 256],
        }));
        s.change_settings(Settings { map_light: 1, ..s.settings() });
        assert!(s.shade_cache.is_empty(), "forced day must invalidate chunks shaded for night");
        assert_eq!(s.shading(Cut::Surface).sky, 15.0);
    }

    #[test]
    fn journey_map_lighting_uses_sky_and_block_light_independently() {
        let base = Shading {
            slopes: 0,
            terrain_depth: false,
            transparency: false,
            lighting: true,
            sky: 0.0,
            topography: false,
        };
        let dark = shade(0xFF_FFFF, 64, None, None, 1, 0, base);
        let torch = shade(0xFF_FFFF, 64, None, None, 1, 15, base);
        let day = shade(0xFF_FFFF, 64, None, None, 1, 0xF0, Shading { sky: 15.0, ..base });
        let skylight_at_night = shade(0xFF_FFFF, 64, None, None, 1, 0xF0, base);
        let skylight_at_day = shade(0xFF_FFFF, 64, None, None, 1, 0xF0, Shading { sky: 15.0, ..base });
        let block_light_at_night = shade(0xFF_FFFF, 64, None, None, 1, 0x0F, base);
        let unlit = shade(
            0xFF_FFFF,
            64,
            None,
            None,
            1,
            0,
            Shading { lighting: false, ..base },
        );

        assert!(dark[0] < torch[0] && dark[1] < torch[1] && dark[2] < torch[2]);
        assert_eq!(torch, day, "full block light should match full sky light at noon");
        assert!(skylight_at_night[0] < skylight_at_day[0], "propagated skylight must follow the day/night brightness");
        assert_eq!(torch, block_light_at_night, "block light must remain independent of the day/night clock");
        assert!(unlit[0] > dark[0] && unlit[1] > dark[1] && unlit[2] > dark[2]);
    }

    #[test]
    fn biome_sample_height_comes_from_the_matching_cut_column() {
        let mut maps = Maps::default();
        let mut surface = Tile::blank(0);
        surface.color[0] = LAND | 0x11_2233;
        surface.height[0] = 92;
        let mut cave = Tile::blank(0);
        cave.color[0] = LAND | 0x44_5566;
        cave.height[0] = 27;
        assert!(maps.store(Cut::Surface).put(0, 0, surface));
        assert!(maps.store(Cut::Below(31)).put(0, 0, cave));
        assert_eq!(maps.biome_sample_y(Cut::Surface, 0, 0), Some(92));
        assert_eq!(maps.biome_sample_y(Cut::Below(31), 0, 0), Some(27));
    }

    #[test]
    fn biome_tiles_are_isolated_between_surface_and_cave_cuts() {
        let dir = std::env::temp_dir().join(format!("journeymap-cut-biomes-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let mut maps = Maps::default();
        maps.open(Some(dir.clone()));

        let mut surface = BiomeTile::default();
        surface.biome[0] = 1;
        surface.grass[0] = 0x11_2233;
        let mut cave = BiomeTile::default();
        cave.biome[0] = 2;
        cave.grass[0] = 0x44_5566;
        assert!(maps.put_biome(Cut::Surface, (0, 0), surface));
        assert!(maps.put_biome(Cut::Below(63), (0, 0), cave));
        assert_eq!(maps.biome_colour_at(Cut::Surface, 0, 0, 1), Some(0x11_2233));
        assert_eq!(maps.biome_colour_at(Cut::Below(63), 0, 0, 1), Some(0x44_5566));
        let mut changed_surface = BiomeTile::default();
        changed_surface.biome[0] = 3;
        changed_surface.grass[0] = 0x77_8899;
        assert!(maps.put_biome(Cut::Surface, (0, 0), changed_surface));
        assert_eq!(maps.biome_revision(Cut::Surface), 2);
        assert_eq!(maps.biome_revision(Cut::Below(63)), 1);
        assert!(maps.save());

        let mut reopened = Maps::default();
        reopened.open(Some(dir.clone()));
        assert_eq!(reopened.biome_colour_at(Cut::Surface, 0, 0, 1), Some(0x77_8899));
        assert_eq!(reopened.biome_colour_at(Cut::Below(63), 0, 0, 1), Some(0x44_5566));
        let _ = std::fs::remove_dir_all(dir);
    }

    #[test]
    fn terrain_and_biome_cut_caches_evict_the_least_recently_used_cut() {
        let cuts = [Cut::Below(0), Cut::Below(16), Cut::Below(32), Cut::Below(48), Cut::Below(64)];
        let mut maps = Maps::default();
        for cut in &cuts[..4] { let _ = maps.store(*cut); }
        let _ = maps.store(cuts[0]);
        let _ = maps.store(cuts[4]);
        assert!(maps.stores.contains_key(&cuts[0]));
        assert!(!maps.stores.contains_key(&cuts[1]));
        assert!(maps.stores.contains_key(&cuts[4]));

        let mut maps = Maps::default();
        for cut in &cuts[..4] { let _ = maps.biome_store(*cut); }
        let _ = maps.biome_store(cuts[0]);
        let _ = maps.biome_store(cuts[4]);
        assert!(maps.biomes.contains_key(&cuts[0]));
        assert!(!maps.biomes.contains_key(&cuts[1]));
        assert!(maps.biomes.contains_key(&cuts[4]));
    }

    #[test]
    fn transient_region_and_biome_read_errors_are_retried() {
        let dir = std::env::temp_dir().join(format!("journeymap-retry-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();

        let region_path = dir.join("r.0.0.atl");
        let backup_path = dir.join("r.0.0.backup");
        let mut saved_region = Region::new(1);
        let mut saved_tile = Tile::blank(0);
        saved_tile.color[0] = LAND | 0x123456;
        saved_region.chunks[region_index(1, 0)] = Some(Box::new(saved_tile));
        std::fs::write(&region_path, encode_region(&saved_region)).unwrap();
        // Replace the existing file temporarily with a directory: read() now
        // fails, but the old region's contents still exist behind the fault.
        std::fs::rename(&region_path, &backup_path).unwrap();
        std::fs::create_dir_all(&region_path).unwrap();
        let mut terrain = Store { dir: Some(dir.clone()), ..Store::default() };
        assert!(terrain.region((0, 0)).is_none());
        assert!(!terrain.missing.contains(&(0, 0)), "a non-NotFound I/O error must remain retryable");
        assert!(!terrain.put(1, 0, Tile::blank(0)), "a failed read must not create an empty replacement region");
        assert!(!terrain.regions.contains_key(&(0, 0)));
        std::fs::remove_dir_all(&region_path).unwrap();
        std::fs::rename(&backup_path, &region_path).unwrap();
        let loaded = terrain.region((0, 0)).expect("the repaired region must load on retry");
        assert!(loaded.chunks[region_index(1, 0)].is_some(), "existing explored chunks must survive the transient read fault");

        let biome_path = dir.join("c.0.0.jmb");
        std::fs::create_dir_all(&biome_path).unwrap();
        let mut biomes = BiomeStore { dir: Some(dir.clone()), ..BiomeStore::default() };
        assert!(biomes.get((0, 0)).is_none());
        assert!(!biomes.missing.contains(&(0, 0)), "a transient biome read error must remain retryable");
        assert!(biomes.unreadable.contains(&(0, 0)));
        assert!(!biomes.put((0, 0), BiomeTile::default()),
            "a transient read failure must not replace a saved biome tile");
        std::fs::remove_dir_all(&biome_path).unwrap();
        std::fs::write(&biome_path, encode_biome_tile(&BiomeTile::default())).unwrap();
        assert_eq!(biomes.get((0, 0)), Some(BiomeTile::default()));

        let _ = std::fs::remove_dir_all(dir);
    }

    #[test]
    fn biome_store_persists_chunks_independently() {
        let dir = std::env::temp_dir().join(format!("journeymap-biomes-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let chunk = (-3, 7);
        let mut tile = BiomeTile::default();
        tile.biome[17] = 42;
        tile.grass[17] = 0x12_3456;
        tile.foliage[17] = 0x23_4567;
        tile.dry_foliage[17] = 0x34_5678;
        tile.water[17] = 0x45_6789;

        let mut store = BiomeStore { dir: Some(dir.clone()), ..BiomeStore::default() };
        assert!(store.put(chunk, tile.clone()));
        assert!(store.save());

        let mut reopened = BiomeStore { dir: Some(dir.clone()), ..BiomeStore::default() };
        assert_eq!(reopened.get(chunk), Some(tile));
        assert_eq!(reopened.colour_at(-47, 113, 1), Some(0x12_3456));
        assert_eq!(reopened.colour_at(-47, 113, 3), Some(0x23_4567));
        assert_eq!(reopened.colour_at(-47, 113, 2), Some(0x45_6789));
        assert!(reopened.get((chunk.0 + 1, chunk.1)).is_none());
        let _ = std::fs::remove_dir_all(dir);
    }
}

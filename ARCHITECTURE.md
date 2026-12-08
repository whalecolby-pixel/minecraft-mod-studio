# Architecture

Keep this file in step with the code: every module, file path and data schema is listed here.

## Layout

```
minecraft-mod-studio/
├── modstudio/
│   ├── __main__.py            Entry point: python -m modstudio
│   ├── app.py                 QApplication setup, bundled Inter font, theme
│   ├── mcp_server.py          MCP server (stdio) for Claude Desktop / Claude Code: python -m modstudio.mcp_server --project <dir>
│   ├── core/                  Pure Python, no Qt: everything here is unit-tested
│   │   ├── paths.py           Package, template, config and cache folders (pathlib only)
│   │   ├── settings.py        Settings dataclass <-> <config>/settings.json
│   │   ├── versions.py        Version catalog, Java mapping, loader support per version, features(mc) flags, data folder names
│   │   ├── version_resolver.py Pull Minecraft releases (Mojang manifest) and newest loader / API versions per version
│   │   ├── jdk.py             JDK probe (version, JBR?), discovery, per-MC-version selection, ensure_java()
│   │   ├── java_installer.py  Download and unpack Eclipse Temurin from the Adoptium API (checksum verified)
│   │   ├── importer.py        Detect an existing Fabric/Quilt/NeoForge/Forge project; init-script test runs
│   │   ├── gradle_wrapper.py  Download/cache wrapper jar; write gradlew, gradlew.bat
│   │   ├── elements.py        Item, block, recipe and sound elements; elements/ store; placeholder PNGs; ogg conversion
│   │   ├── designers.py       Event graph, screen, packet, mixin and ore elements (event graphs compile to Java here)
│   │   ├── code_content.py    Hand-written code: block entity elements, items/blocks made in code, hand-written lang names
│   │   ├── bbmodel.py         Blockbench .bbmodel / Java model import into elements/models/
│   │   ├── generator.py       Render template packs and their layers with Jinja2 (paths are templates too)
│   │   ├── protected_regions.py Keep user code between region markers on regeneration
│   │   ├── workspace.py       Project model (modstudio.json), create/open/regenerate, run dirs
│   │   ├── launcher.py        Instances (Build, Client 1/2, Server) and Gradle argv
│   │   ├── jdwp.py            Minimal JDWP client: ClassesBySignature + RedefineClasses
│   │   ├── rcon.py            Source RCON client for the dev command bar
│   │   ├── git_snapshots.py   Checkpoints, working-build tag, revert (GitPython)
│   │   ├── mod_sources.py     Modrinth and CurseForge search, files, dependencies, verified download
│   │   ├── loadout.py         mods/ folder and per-instance loadouts, synced into run/<instance>/mods
│   │   ├── crash.py           Find crash reports, match known problems, excerpt
│   │   ├── ai_explain.py      Ask Claude to explain a crash (Anthropic SDK)
│   │   └── release.py         Build and server-test the mod for several versions/loaders, collect jars
│   ├── ui/                    PySide6 widgets
│   │   ├── theme.py           Colours, QSS style sheet, per-kind colours
│   │   ├── icons.py           Line icons drawn with QPainter (no image files)
│   │   ├── widgets.py         Cards, chips, nav rail, animated page stack, toasts, status pill, flow layout
│   │   ├── pages.py           Home, My Mod, Test and Share pages
│   │   ├── main_window.py     Nav rail + pages, Java setup before builds, save points, Blockbench watcher
│   │   ├── add_dialog.py      "What do you want to add?" picker
│   │   ├── import_dialog.py   Import an existing mod project
│   │   ├── java_setup.py      Download-Java progress dialog
│   │   ├── process_manager.py One QProcess per instance, merged output, logs in .modstudio/logs
│   │   ├── console_tabs.py    Build / Client 1 / Client 2 / Server log tabs
│   │   ├── background.py      run_in_background() on a QThreadPool
│   │   ├── element_dialog.py  Item and block editors (texture, presets, drops, 3D model import)
│   │   ├── model_preview.py   3D model preview widget and display-position dialog
│   │   ├── data_dialogs.py    Recipe and sound editors
│   │   ├── event_editor.py    Event node-graph editor
│   │   ├── screen_designer.py Screen layout designer
│   │   ├── designer_dialogs.py Packet, mixin and ore-generation forms
│   │   ├── mods_dialog.py     Mod browser and loadout table
│   │   ├── ai_dialogs.py      Explain Crash and Connect AI dialogs
│   │   ├── release_dialog.py  Release matrix dialog
│   │   ├── new_project_dialog.py  Three-step wizard; creates the project in the background
│   │   └── settings_dialog.py
│   ├── data/versions.json     Bundled version catalog
│   ├── data/fonts/            Inter (SIL Open Font License, see OFL.txt)
│   └── templates/             Template packs (see below)
├── tools/smoke_mod.py         CI: build a sample mod with every element type, run the server, check over RCON
├── tools/smoke_import.py      CI: import a real mod repo, build it, run the studio's server run
├── tools/check_java_download.py CI: download a JDK with the studio's installer
├── tests/                     pytest suite (fake JDWP/RCON/HTTP, offscreen Qt tests)
└── .github/workflows/tests.yml  pytest on Linux, Windows, macOS; a real build + server run per pack
```

## Data schemas

### `modstudio.json` (workspace root)

| key | type | meaning |
|---|---|---|
| `mod_id` | str | `^[a-z][a-z0-9_]{1,63}$` |
| `name` | str | display name |
| `package` | str | Java package, e.g. `com.example.mymod` |
| `mc_version` | str | Minecraft version, a key in the catalog |
| `loader` | str | `fabric`, `neoforge`, `forge` or `quilt` (what the catalog offers for the version) |
| `version` | str | mod version (semver) |
| `authors` | list[str] | |
| `description` | str | |
| `loader_versions` | dict | per-project overrides of catalog values |
| `schema` | int | file format version, currently 1 |
| `code_tabs` | dict | items/blocks made in your own code → creative tab the studio adds them to (looked up by name) |

### `elements/`

One loader-neutral JSON file per element, `elements/<name>.json` (names are unique across
types). Unknown keys are ignored, so newer files still open in older builds. Side files:

| path | what |
|---|---|
| `elements/textures/<name>.png` | item/block texture (a placeholder is generated without one) |
| `elements/textures/<name>_<n>.png` | extra textures of an imported model |
| `elements/models/<name>.json` | imported model; texture refs are `{TEX}<texture name>` placeholders |
| `elements/sounds/<name>.ogg` | sound file |

Common keys: `type`, `name` (`^[a-z][a-z0-9_]{0,63}$`, id `<mod_id>:<name>`),
`display_name`, `creative_tab`, `schema` (1). Item ids in any field may be `ruby` (this
mod), `minecraft:diamond`, or where allowed a tag `#minecraft:planks`.

| type | keys |
|---|---|
| `item` | `stack_size` (1-99), `rarity` (`common`, `uncommon`, `rare`, `epic`), `fire_resistant`, `model_source` (watched Blockbench file), `java_class` (optional Item subclass: `Name`, `.sub.Name` under the mod package, or a full name) |
| `block` | `hardness`, `resistance`, `sound` (`stone`, `wood`, `gravel`, `grass`, `metal`, `glass`, `wool`, `sand`, `amethyst`, `deepslate`), `tool` (`none`, `pickaxe`, `axe`, `shovel`, `hoe`), `tool_level` (`any`, `stone`, `iron`, `diamond`), `requires_tool`, `light_level` (0-15), `drops` (`self`, `item`, `nothing`), `drop_item`, `drop_min`, `drop_max`, `fortune`, `silk_touch`, `model_source`, `java_class` (optional Block subclass) |
| `block_entity` | `java_class` (BlockEntity with a `(BlockPos, BlockState)` constructor), `blocks` (this mod's block names, made in the studio or in code), `registry_name` (id, default the name) |
| `recipe` | `recipe_type` (`shaped`, `shapeless`, `smelting`, `blasting`, `smoking`, `campfire_cooking`, `stonecutting`), `pattern` (rows), `key` (letter → item), `ingredients`, `result`, `count`, `experience`, `cooking_time` |
| `sound` | `display_name` is the subtitle; `volume`, `pitch`, `stream` |
| `ore` | `block`, `deepslate_block`, `vein_size`, `veins_per_chunk`, `min_y`, `max_y`, `dimension` (`overworld`, `nether`, `end`) |
| `event` | `trigger` (`block_broken`, `block_used`, `item_used`, `player_joined`, `entity_killed`), `target`, `nodes` (`[{id, kind, params, x, y}]`, one `trigger` node), `links` (`[[from, port, to]]`, port `next`/`yes`/`no`) |
| `screen` | `title`, `width`, `height`, `pause_game`, `widgets` (`[{type: label/button/box, x, y, w, h, text, color, action: close/command/screen, value}]`) |
| `packet` | `direction` (`to_server`, `to_client`), `fields` (`[{name, type: int/long/float/double/bool/string/blockpos/uuid/nbt/int_list/string_list/blockpos_list}]`, 1-6). 1.20.5+: payload records with a StreamCodec; Fabric before 1.20.5: records with write/read on a FriendlyByteBuf |
| `mixin` | `target_class`, `method`, `returns`, `at` (`HEAD`, `RETURN`, `TAIL`), `cancellable`, `side` (`common`, `client`, `server`), `log_message` |

Event node kinds and their params are in `designers.NODE_SPECS`. Conditions compile to
Java (`level.getRandom()`, `player.isShiftKeyDown()`, …); actions compile to commands
run through `ModEvents.run(player, pos, command)`, which executes them as the player at
the event position with full permission and no chat output. `open_screen` runs on the
client side of `block_used` / `item_used`.

`.modstudio/generated.json` (`{"version": 2, "files": {path: sha1}}`) lists every file the last
regeneration wrote (pack files and element files) with a hash of what it wrote, so files of deleted
elements, or of a previous loader, are removed. A file that was written or changed by hand since is
never removed, and an element's file that is not the studio's (or was edited by hand) is not
overwritten either (reported as `kept`). The older list format counts every listed file as the studio's.

Every item and block is made in one place, `ModContent.create_<name>(properties)`: its protected
region `create-<name>` may set `custom = new MyBlock(...)` so code-defined classes take over the
element's registry slot. Block entity types are registered after the main class's `on-initialize`
region on Fabric (`ModContent.registerBlockEntities()`), through a DeferredRegister elsewhere.

Language files: `en_us.json` is built in `workspace.py` from the elements, then
`elements/lang/<language>.json` (names written by hand, which win) is merged in, for every language.
Names someone typed into a generated lang file are moved to `elements/lang/` before it is rewritten
(`.modstudio/lang_keys.json` remembers which keys the studio wrote).

Items and blocks made in the mod's own code (found by `code_content.scan_code_entries` in its
blockstates, item models and lang names) are listed read-only on the My Mod page and in the
connector's `list_elements`. The window and the connector reload the project when its files change
on disk.

### `mods/loadout.json`

`{"mods": [{"filename", "title", "version", "source" (modrinth/curseforge/local),
"project_id", "enabled": {"client1": bool, "client2": bool, "server": bool}}]}`. Jars sit
in `mods/`; before a launch `Loadout.sync` copies enabled jars into `run/<instance>/mods/`
and records them in `.modstudio-managed.json` there, so jars added by hand stay.

### `versions.json` (bundled in `modstudio/data/`, user overrides in `<config>/versions.json`)

```json
{"versions": {"<mc version>": {"loaders": {"<loader>": {"gradle": "...", "...": "..."}}}}}
```

Keys per loader: Fabric `gradle`, `loom`, `loader`, `fabric_api`; NeoForge `gradle`,
`moddev`, `neoforge` (+ `parchment` for 1.21.1); Forge `gradle`, `forgegradle`, `forge`;
Quilt `gradle`, `loom`, `quilt_loader`, `fabric_api`. The user file is merged over the
bundled one key by key.

### `settings.json` (`<config>` is the platformdirs user config folder, e.g. `~/.config/MinecraftModStudio`)

`jdk_paths` (`"8"`, `"17"`, `"21"`, `"25"` → JDK home), `use_jbr_enhanced_redefinition`,
`client1_username`, `client2_username`, `client1_debug_port` (5005), `client2_debug_port`
(5006), `server_debug_port` (5007), `auto_join_server` (true), `server_port` (25565),
`rcon_port` (25575), `rcon_password`, `default_workspace_root`, `recent_projects`,
`curseforge_api_key`, `anthropic_api_key`.

### Workspace folders

`run/client1`, `run/client2`, `run/server` (game folders; clients get an `options.txt`
that skips first-launch screens), `mods/` (loadout), `elements/`, `releases/<version>/`
(release jars), `.modstudio/logs/` (console logs, `build.log`, `release-*.log`),
`.modstudio/release/<mc>-<loader>/` (release build copies).

## Template packs

A pack is `templates/<loader>-<era>`; era is `modern` for unobfuscated Minecraft (26.1+)
and `legacy` for older versions. `versions.loaders_for(mc)` offers a loader only if the
catalog has it and its pack exists.

Packs are built from layers. `pack.json` lists them: `{"layers": [...], "unsupported":
[element types]}`. `generator.pack_layers` returns `common`, the listed layers, then the
pack; a file in a later layer replaces the same output path from an earlier one.

| pack | layers |
|---|---|
| `fabric-modern` | `shared-modern` |
| `fabric-legacy` | `shared-legacy`, `fabric-modern` (overrides build files and `ModContent`) |
| `quilt-modern` | `shared-modern`, `fabric-modern` (Fabric Loom + Quilt Loader, Fabric API code) |
| `neoforge-modern` | `shared-modern` |
| `neoforge-legacy` | `shared-legacy`, `neoforge-modern` |
| `forge-modern` | `shared-modern`; `unsupported`: `packet`, `mixin` |
| `forge-legacy` | `shared-legacy` (ModDevGradle legacyforge, 1.20.1); `unsupported`: `packet`, `mixin` |

Legacy packs cover 1.20.1 to 1.21.11. Differences between those versions (data folder
names, recipe format, item components, `setId`, payload API, `ResourceLocation` vs
`Identifier`, pack format) are switched inside templates with `f`, the flags from
`versions.features(mc)`, and `dirs`, the folder names from `versions.data_dirs(mc)`.
`rl(ns, path)` writes the right identifier constructor. Element kinds a version cannot do
(packets below 1.20.5) are refused by `workspace.unsupported_kinds`.

## Java

`versions.gradle_java(mc)` is the Java a build needs (at least 21, for Gradle).
`jdk.ensure_java` uses, in order: the path set in Settings, a Java the studio downloaded
(`<cache>/java/temurin-<major>`), or `JAVA_HOME` if it is the right major; otherwise it
downloads Temurin with `java_installer`. The UI shows a progress dialog
(`ui/java_setup.py`) before any build or run that needs a Java it does not have yet.

## Imported projects

`importer.detect` reads `fabric.mod.json`, `quilt.mod.json`, `META-INF/neoforge.mods.toml`
/ `mods.toml` and `gradle.properties`. An imported project gets only `modstudio.json` and
a `.modstudio/` folder: `studio-runs.gradle` is passed with `--init-script` and adds the
studio's Client 1, Client 2 and Server runs to Loom or ModDevGradle; `tasks.json` maps the
studio's task names to them. Save points use a git directory under the cache
(`git_snapshots.separate_git_dir`) so the mod's own repository is untouched. Regeneration
is skipped for imported projects.

`shared-*` hold loader-neutral resources and code: models, blockstates, client items
(modern only), loot tables, recipes, tags, lang, `sounds.json`, worldgen features,
screens, payload records, mixin classes and `<mod_id>.mixins.json`. Loader packs hold the
build files, the main class, `ModContent` (registration), `ModEvents` (event hooks, Fabric
ore biome modifications) and `ModNetwork` (payload registration; Fabric also
`client/ModClient`). NeoForge/Forge add ore biome modifiers as data files.

Path segments are Jinja expressions (`{{ package_path }}`, `{{ mod_id }}`,
`{{ el.name }}`); `.j2` files are rendered and lose the suffix, other files are copied.
A template that renders to only whitespace is skipped and an older copy deleted (optional
files). Top-level `_<type>/` folders are per-element templates, rendered once per element
of that type with `el` in the context. Shared Jinja macros live in `templates/_macros/`.

Context variables: `mod_id`, `mod_name`, `mod_version`, `package`, `package_path`,
`main_class`, `mc_version`, `loader`, `lv` (catalog values), `java_version`,
`unobfuscated`, `authors`, `description`, `settings`, `project`, and element lists
`elements` (blocks then items), `items`, `blocks`, `mod_tab_elements`, `vanilla_tabs`,
`recipes`, `sounds`, `events`, `screens`, `packets`, `mixins`, `ores`, `custom_models`
(element name → resolved model JSON).

To add a loader or era: add `templates/<loader>-<era>/` (with `pack.json` layers), add
catalog entries in `versions.json`, and if needed pickers in `version_resolver.py`.

## Mods, AI and crashes

- `mod_sources.Modrinth` uses the public v2 API; `CurseForge` needs the user's API key
  (game 432, class 6). `resolve_with_dependencies` follows required dependencies;
  `download` checks the file hash.
- `mcp_server.create_server(root)` exposes tools: `project_info`, `list_elements`,
  `save_item`, `save_block`, `save_recipe`, `save_element` (any element as JSON, for the
  designers), `import_model`, `delete_element`,
  `regenerate_files`, `list_files`, `read_file`, `write_file` (only `src/`, `elements/`
  and Gradle files), `build`, `read_log`, `explain_crash`, `server_command`.
  **Connect AI** shows the Claude Desktop config and the `claude mcp add` command.
- `crash.analyze` matches known patterns (missing mods/dependencies, wrong Java, mixin
  failures, missing methods/classes, …). **Ask Claude** sends the excerpt to the Claude
  API with the user's key.

## Release packager

`release.run_release(workspace, targets, settings, test_server)` for each target: copies
the project (no `run/`, `build/`, `.git`, `releases/`) to
`.modstudio/release/<mc>-<loader>/`, sets the version and loader, regenerates (stale files
of the original loader are removed via `generated.json`), installs the Gradle wrapper,
runs `gradlew build` with the matching JDK, copies the jar to
`releases/<version>/<mod_id>-<version>+<mc>-<loader>.jar`, and optionally starts the
server (RCON and game ports +100) until it is ready, then stops it.

## Test launcher

Every pack's `build.gradle` defines runs `client1`, `client2` and `server` (Loom runs,
ModDevGradle runs or ForgeGradle runs; tasks `runClient1`, `runClient2`, `runServer`)
with their own run folders. Launch flags
come from Gradle properties the studio passes on the command line:

| property | effect |
|---|---|
| `modstudio.client1.username`, `modstudio.client2.username` | `--username` per client, so two clients can join the same server |
| `modstudio.*.debugPort` | JDWP port per instance |
| `modstudio.debug=true` | adds `-agentlib:jdwp=transport=dt_socket,server=y,suspend=n,address=*:<port>` |
| `modstudio.jbr=true` | adds `-XX:+AllowEnhancedClassRedefinition` (only sent when the JDK is a JBR) |
| `modstudio.join=host:port` | clients start with `--quickPlayMultiplayer host:port` and join the server directly (sent when the server is running and `auto_join_server` is on) |

`run/server/server.properties` is written with RCON on, flat world, peaceful, creative,
offline mode. `eula.txt` is only written after the user accepts the EULA.

## Hot-swap

1. `gradlew compileJava` writes classes to `build/classes/java/main`.
2. `jdwp.changed_class_files` picks `.class` files newer than the last swap.
3. For each running instance, `jdwp.hotswap` connects to its debug port, does the
   `JDWP-Handshake`, reads ID sizes, finds each class with
   `VirtualMachine.ClassesBySignature` and sends all new bytecode in one
   `VirtualMachine.RedefineClasses`. Classes not loaded yet are skipped: the JVM loads
   the new file itself.
4. A stock JVM accepts method-body changes only. JBR with
   `-XX:+AllowEnhancedClassRedefinition` also accepts new methods and fields. New registry
   entries (items, blocks) always need a restart.

## Protected regions

Markers are comments: `// <protected-region id="x">` … `// </protected-region>` (or `#`).
On regeneration, `merge_regions` copies each region body from the old file into the
same id in the new render. Regions whose id left the template are appended at the end
of the file in a comment block so nothing is lost.

## Git checkpoints

The workspace is its own Git repo. `run/`, `build/` and `.gradle/` are ignored.
Revert to Last Working Build restores the tagged files as a new commit
(after an automatic checkpoint), so history is never rewritten.

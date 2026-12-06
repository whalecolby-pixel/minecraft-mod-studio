# Architecture

Keep this file in step with the code: every module, file path and data schema is listed here.

## Layout

```
minecraft-mod-studio/
├── modstudio/
│   ├── __main__.py            Entry point: python -m modstudio
│   ├── app.py                 QApplication setup and dark Fusion theme
│   ├── core/                  Pure Python, no Qt: everything here is unit-tested
│   │   ├── paths.py           Package, template, config and cache folders (pathlib only)
│   │   ├── settings.py        Settings dataclass <-> <config>/settings.json
│   │   ├── versions.py        Version catalog, Java mapping, unobfuscated (26.1+) check
│   │   ├── version_resolver.py Pull newest Fabric Loader / Fabric API from fabricmc.net
│   │   ├── jdk.py             JDK probe (version, JBR?), discovery, per-MC-version selection
│   │   ├── gradle_wrapper.py  Download/cache wrapper jar; write gradlew, gradlew.bat
│   │   ├── elements.py        Item/block element model, validation, elements/ store, placeholder PNGs
│   │   ├── generator.py       Render a template pack with Jinja2 (paths are templates too)
│   │   ├── protected_regions.py Keep user code between region markers on regeneration
│   │   ├── workspace.py       Project model (modstudio.json), create/open/regenerate, run dirs
│   │   ├── launcher.py        Instances (Build, Client 1/2, Server) and Gradle argv
│   │   ├── jdwp.py            Minimal JDWP client: ClassesBySignature + RedefineClasses
│   │   ├── rcon.py            Source RCON client for the dev command bar
│   │   └── git_snapshots.py   Checkpoints, working-build tag, revert (GitPython)
│   ├── ui/                    PySide6 widgets
│   │   ├── main_window.py     Toolbar, project panel, launch bar, dev bar, consoles, Git bar
│   │   ├── process_manager.py One QProcess per instance, merged output, JAVA_HOME per run
│   │   ├── console_tabs.py    Build / Client 1 / Client 2 / Server log tabs
│   │   ├── element_dialog.py  Item and block editor forms (texture picker, block presets)
│   │   ├── new_project_dialog.py
│   │   └── settings_dialog.py
│   ├── data/versions.json     Bundled version catalog
│   └── templates/
│       ├── common/            Files every pack gets (.gitignore, .gitattributes)
│       └── fabric-modern/     Fabric on unobfuscated Minecraft 26.1+
│           ├── _item/, _block/  Per-element templates (rendered once per element)
│           └── src/.../ModContent.java.j2  Registers every element
├── tools/smoke_mod.py         CI: build a sample mod, start the server, check content over RCON
├── tests/                     pytest suite (fake JDWP/RCON servers, offscreen Qt smoke test)
└── .github/workflows/tests.yml  pytest on Linux, Windows, macOS; real Fabric build + server run
```

## Data schemas

### `modstudio.json` (workspace root)

| key | type | meaning |
|---|---|---|
| `mod_id` | str | `^[a-z][a-z0-9_]{1,63}$` |
| `name` | str | display name |
| `package` | str | Java package, e.g. `com.example.mymod` |
| `mc_version` | str | Minecraft version, a key in the catalog |
| `loader` | str | `fabric` (v1); `forge`, `neoforge`, `quilt` later |
| `version` | str | mod version (semver) |
| `authors` | list[str] | |
| `description` | str | |
| `loader_versions` | dict | per-project overrides of catalog values |
| `schema` | int | file format version, currently 1 |

### `elements/*.json`

One loader-neutral file per item or block, named `<name>.json`. Textures the user picks
are copied to `elements/textures/<name>.png`; without one, a 16x16 placeholder is
generated. Unknown keys are ignored, so newer files still open in older builds.

Common keys:

| key | type | meaning |
|---|---|---|
| `type` | str | `item` or `block` |
| `name` | str | registry path, `^[a-z][a-z0-9_]{0,63}$`; the id is `<mod_id>:<name>` |
| `display_name` | str | English name (`en_us.json`) |
| `creative_tab` | str | `mod` (the mod's own tab) or a vanilla tab: `building_blocks`, `colored_blocks`, `natural_blocks`, `functional_blocks`, `redstone_blocks`, `tools_and_utilities`, `combat`, `food_and_drinks`, `ingredients`, `spawn_eggs` |
| `schema` | int | currently 1 |

Item keys: `stack_size` (1-99, default 64), `rarity` (`common`, `uncommon`, `rare`,
`epic`), `fire_resistant` (bool).

Block keys: `hardness` (float, stone 1.5), `resistance` (float, stone 6), `sound`
(`stone`, `wood`, `gravel`, `grass`, `metal`, `glass`, `wool`, `sand`, `amethyst`,
`deepslate`), `tool` (`none`, `pickaxe`, `axe`, `shovel`, `hoe`), `tool_level` (`any`,
`stone`, `iron`, `diamond`), `requires_tool` (bool: drops only with the right tool),
`light_level` (0-15). Every block also gets a block item.

What `fabric-modern` generates from them:

- `ModContent.java`: registers blocks (with block items) and items, the mod's creative
  tab if any element uses it, and `CreativeModeTabEvents` entries for vanilla tabs.
  The main class calls `ModContent.initialize()`.
- Per item (`_item/`): `items/<name>.json`, `models/item/<name>.json`, `textures/item/<name>.png`.
- Per block (`_block/`): `blockstates/`, `models/block/` (cube_all), `items/`,
  `textures/block/`, and `data/<mod_id>/loot_table/blocks/<name>.json`.
- Shared: `lang/en_us.json` entries and `data/minecraft/tags/block/mineable/<tool>.json`
  and `needs_<tier>_tool.json`, written only when some block uses them.

`.modstudio/generated.json` lists the files generated for elements, so a deleted
element's files are removed on the next regeneration.

### `versions.json` (bundled in `modstudio/data/`, user overrides in `<config>/versions.json`)

```json
{"versions": {"<mc version>": {"loaders": {"<loader>": {"gradle": "...", "...": "..."}}}}}
```

Fabric keys: `gradle`, `loom`, `loader`, `fabric_api`. The user file is merged over the
bundled one key by key, so a refresh only replaces what it found.

### `settings.json` (`<config>` is the platformdirs user config folder, e.g. `~/.config/MinecraftModStudio`)

`jdk_paths` (`"8"`, `"17"`, `"21"`, `"25"` → JDK home), `use_jbr_enhanced_redefinition`,
`client1_username`, `client2_username`, `client1_debug_port` (5005), `client2_debug_port`
(5006), `server_debug_port` (5007), `auto_join_server` (true), `server_port` (25565),
`rcon_port` (25575), `rcon_password`,
`default_workspace_root`, `recent_projects`, `curseforge_api_key`.

## Template packs

A pack is `templates/<loader>-<era>`; era is `modern` for unobfuscated Minecraft (26.1+)
and `legacy` for older versions. `generator.render_pack` renders `common/` and then the
pack. Path segments are Jinja expressions (`{{ package_path }}`, `{{ mod_id }}`); files
ending in `.j2` are rendered and lose the suffix, other files are copied as-is. A
template that renders to only whitespace is skipped and an older copy is deleted, which
is how optional files (tags) work. Top-level `_<type>/` folders are per-element
templates: `render_pack` skips them and `render_element` renders them once per element
with `el` in the context.

Context variables: `mod_id`, `mod_name`, `mod_version`, `package`, `package_path`,
`main_class`, `mc_version`, `loader`, `lv` (catalog values for this loader), `java_version`,
`unobfuscated`, `authors`, `description`, `settings`, `project`, and for elements
`elements`, `items`, `blocks`, `mod_tab_elements`, `vanilla_tabs` (tab key → elements).

To add a loader or era: add `templates/<loader>-<era>/`, add catalog entries in
`versions.json`, and (if the loader names its run tasks differently) adjust `launcher.py`.

## Test launcher

The generated `build.gradle` defines Loom runs `client1`, `client2` and `server`
(tasks `runClient1`, `runClient2`, `runServer`) with their own run folders. Launch flags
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

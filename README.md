# Minecraft Mod Studio

A cross-platform desktop studio for making Minecraft Java Edition mods: create a mod,
design its content, build it, and test it in two clients and a local server without
touching a terminal.

**Supported:** every Minecraft release from 1.20.1 to 26.1.x. Fabric works on all of them,
NeoForge from 1.20.4, Forge on 1.20.1 and 26.1, Quilt on 26.1. CI builds and starts a test
server for 25 version and loader combinations. Newer releases show up in the version list
on their own and are marked "new" until they have been tested. The studio downloads the
right Java for each version by itself and switches between them automatically.
Each loader family is a template pack; more can be added without changing app code. See
[ARCHITECTURE.md](ARCHITECTURE.md).

## What it does

**Bring your own mod:** **Import a mod** on the Home page opens an existing Fabric,
Quilt, NeoForge or Forge project (Loom or ModDevGradle). Your files are not changed: the
studio adds its test runs through a Gradle init script and keeps its save points in a
separate history, so you can build, run two clients and a server, hot-swap, add mods and
explain crashes on your own project. **My Mod** lists the items, blocks and recipes found in
its resources: change their names and pictures, edit and add recipes, and jump to the line
of Java code that registers each one.

**Code page:** every file of the mod in a tree, opened in tabs with syntax colours, line
numbers, find (Ctrl+F) and save (Ctrl+S); pictures open big with Replace.

**Make content** (My Mod page; each one is a JSON file in `elements/`, turned into code for
the project's loader):

- **Starter templates**: one click adds a working set with generated pixel art: a gem and its
  ore, a metal, a lamp, a lucky block, a welcome message, a guide book, a sword and tools,
  a food, or a mob boss.
- **Items and blocks**: stack size, rarity, fire resistance; hardness, blast resistance,
  sound, best tool and tier, light level, presets like "Like an ore". Textures, creative tabs.
- **Swords, tools and food**: pick the kind (sword, pickaxe, axe, shovel, food), the material
  and damage or the hunger it fills; the right code is written for each Minecraft version.
- **Texture painter**: pencil, fill, picker, mirror, undo, 16×16 or 32×32, with templates.
- **3D view**: spin items and blocks around with the mouse.
- **Block drops**: itself, another item (amount, Fortune, Silk Touch) or nothing.
- **3D models**: import a Blockbench `.bbmodel` (or an exported Java model). The studio
  watches the file and re-imports it whenever you save in Blockbench. **Preview & positions**
  shows the model in 3D with sliders for how it sits in the inventory, in hand, on the
  ground and in item frames.
- **Recipes**: crafting grid, shapeless, furnace, blast furnace, smoker, campfire and
  stonecutter, written in the right format for 1.21.1 or 26.1.
- **Sounds**: pick an `.ogg` (or `.wav`/`.mp3` with ffmpeg installed); the studio writes
  `sounds.json` and subtitles.
- **Ore generation**: vein size, veins per chunk, heights, dimension.
- **Events** ("when … then …"): Scratch-style blocks you drag into a stack (yellow "if"
  blocks hold yes and no stacks), or the same event as a node graph. Pick a trigger (block broken, block or item
  used, player joins, mob killed), add checks (chance, sneaking, holding an item, creative)
  and actions (message, give, sound, effect, lightning, explosion, place block, spawn mob,
  experience, any command, open a screen, spawn one of your mobs, check a setting, go to a
  dimension, place a structure).
  Compiles to Java for each loader.
- **Loot tables and advancements**: weighted pools for chests, gifts and mob drops; goals
  with a toast preview, parents, rewards and triggers.
- **Mobs**: your own mob built on a vanilla one: name, health, speed, damage, size, gear,
  drops. Spawn it with Try in Game, an event, or `/function <mod>:spawn/<name>`.
- **Biomes**: start from a vanilla biome (its trees, plants and ores for your exact Minecraft
  version) and change the sky, fog, water, grass and leaf colours, weather and mobs.
- **Dimensions**: a world of its own (normal, huge mountains, floating islands, one giant
  cave, Nether-like, End islands or flat) filled with up to six biomes. Players travel with the
  "Go to a dimension" event action, Try in Game, or `/execute as <player> run function <mod>:go/<name>`.
- **Structures**: import a build saved with a structure block (`.nbt`) or WorldEdit (`.schem`,
  converted for you). Place it with an event or `/place template`, and let it generate by
  itself in chosen biomes (rare, sometimes or often).
- **Settings pages**: options players change in an in-game screen, saved to
  `config/<mod>-<page>.properties` and readable from events and code.
- **Translations**: one table for names in other languages.
- **Screens**: a drag-and-drop designer for panels with labels, boxes and buttons
  (close, run a command, open another screen).
- **Packets** (Fabric, NeoForge, Quilt): typed fields, generated payload classes and
  registration; you write what happens on arrival in a protected region.
- **Mixins** (Fabric, NeoForge, Quilt): pick a class, method and injection point; the
  studio writes the mixin class and config.
- **Try in Game** gives a stack, unlocks a recipe, plays a sound or places an ore vein on
  the running test server.

**Test it:**

- **Launcher with live consoles**: Build, Client 1 (`Player1`), Client 2 (`Player2`) and
  Server, each in its own folder under `run/` and its own console tab.
- **Multiplayer Test Pair**: starts the server, then both clients, which join it on their own.
- **Dev command bar** over RCON, with quick buttons (daylight lock, gamemode, `/reload`).
- **Hot-reload assets & data** and **Hot-swap Java** over JDWP (with a JetBrains Runtime
  you can also add methods and fields).
- **Mods**: search Modrinth (and CurseForge with an API key), add mods with their
  dependencies, or drop in jars; tick which of Client 1, Client 2 and the Server load each.
- **Explain a crash**: reads the latest crash report or console, explains known problems in
  plain words, points at the line of your own code (with a button that opens it, or the
  studio element it came from), offers fix buttons, and can ask Claude (with an Anthropic API
  key) for a fuller explanation. Error toasts have an Explain button.
- **Health check**: tips on heavy content, a live ticks measurement of the test server, and
  checks for JEI, EMI, Jade, Sodium and other popular mods, which it can add to the test
  world in one click.
- **Connect AI**: an MCP server so Claude Desktop or Claude Code can list, open and create
  projects, add items, blocks and recipes, import models, build, read logs and run commands.
  See [Use it from Claude Desktop](#use-it-from-claude-desktop).

**Ship it:**

- **Release**: builds the mod for every Minecraft version and loader you tick, each in its
  own copy of the project, starts a test server for each to check the mod loads, and
  collects the jars in `releases/<version>/`.
- **Publish**: upload the Release jars to Modrinth and CurseForge as a new version, with
  your own tokens.
- **Port to another version**: a copy of the mod for another Minecraft version or loader.
- **Git checkpoints**: Save Checkpoint, Mark Working Build, and two kinds of revert.
- **GitHub backups**: save points pushed to a private repository on your account, after
  every save point if you like; "From GitHub" on Home gets a mod back.
- **Look**: dark or light, five accent colours (Settings).
- **Guided tutorials**: step-by-step quests on Home with a spotlight on the next button.
- **Protected regions**: your code between `// <protected-region id="...">` markers
  survives when the studio regenerates a file.

## Use it from Claude Desktop

Claude Desktop can drive the studio for you: "make a Fabric 1.21.1 mod called Gems with a
ruby ore and a ruby sword, then build it".

The easy way: open a project in the studio, choose **AI > Connect**, press **Copy Desktop
Config**, and paste it into Claude Desktop's config as in step 2 below.

By hand on Windows:

1. Start the studio once with `run.bat`, so its Python environment (`.venv`) exists.
2. In Claude Desktop, open **Settings > Developer > Edit Config**. It shows the file
   `%APPDATA%\Claude\claude_desktop_config.json`: open it with Notepad.
3. Paste this, changing `C:\\Users\\you\\minecraft-mod-studio` to the folder you put the studio in
   (in JSON every `\` is written twice). If the file already has an `"mcpServers"` section, add
   only the `"minecraft-mod-studio"` entry inside it.

   ```json
   {
     "mcpServers": {
       "minecraft-mod-studio": {
         "command": "C:\\Users\\you\\minecraft-mod-studio\\.venv\\Scripts\\python.exe",
         "args": ["-m", "modstudio.mcp_server"],
         "cwd": "C:\\Users\\you\\minecraft-mod-studio",
         "env": {"PYTHONPATH": "C:\\Users\\you\\minecraft-mod-studio"}
       }
     }
   }
   ```

4. Save, quit Claude Desktop fully (right-click its tray icon > Quit) and start it again.
   `minecraft-mod-studio` then shows up in Claude's list of tools and connectors. If it
   shows an error instead, **Settings > Developer** has its log.

Claude starts with no project open: ask it to list your projects, open one or create a new
one. Add `"--project", "C:\\path\\to\\mod"` to `args` to start with a project open. Claude
only changes files inside the open project, and asks before each tool runs unless you allow
it. The test server tools work while the studio is running it.

## Requirements

- Python 3.12+
- Java is downloaded for you (Eclipse Temurin, from adoptium.net) the first time a version
  needs it. You can still point Settings at your own JDKs; for full hot-swap use a
  **JetBrains Runtime** build (github.com/JetBrains/JetBrainsRuntime/releases).
- Internet access on first build (Gradle, loader mavens, Minecraft assets).
- Optional: ffmpeg (to convert sounds), Blockbench (for models).

## Run it

```bash
git clone <this repo> && cd minecraft-mod-studio
bash run.sh
```

On Windows, double-click `run.bat` (needs Python 3.12+ from python.org with "Add python.exe to PATH" ticked).

`run.sh` creates a virtual environment, installs what the app needs (again whenever
`requirements.txt` changes) and starts it. By hand:

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m modstudio
```

On Linux, Qt needs a few system libraries if they are not already installed:
`sudo apt install libegl1 libxkbcommon0 libfontconfig1` (Debian/Ubuntu).

## First mod in five steps

1. **Create a new mod** on Home: name it, pick a Minecraft version and a loader (the
   wizard explains each one), and accept the Minecraft EULA for the test server.
2. **Add an item** (or a block, recipe, sound, event, screen…) on **My Mod** and save it.
3. **Play** on the **Test** page. The first time, the studio downloads Java, Gradle, the
   loader and Minecraft, which takes a few minutes.
4. **Test multiplayer** starts a server and two players that join it. Select your item and
   press **Try in game**.
5. Edit your main class inside a protected region, then **Apply code changes** while the
   game runs.

Project files are rebuilt automatically when you save; **Rebuild project files** in the
gear menu on My Mod does it by hand.

## Tests

```bash
pip install -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest
```

CI also builds a sample mod with every kind of element for each pack, starts its server
and checks the content over RCON (`tools/smoke_mod.py`).

## Version defaults

Bundled defaults live in `modstudio/data/versions.json`. When you pick a version the
studio looks up the newest loader and API builds for it online, and remembers them.

## Known limits

- Packets need Minecraft 1.20.5 or newer.
- In imported mods, new items and blocks are added in the mod's own code (Code page); the
  studio edits names, pictures and recipes.
- Forge projects do not support packets and mixins yet (the studio says so instead of
  generating code that would not build).
- Event actions run as commands with full permission, at the event's position, as the player.
- The 3D preview is a guide: it draws cubes with their textures but ignores face rotation
  and tinting.

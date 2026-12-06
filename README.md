# Minecraft Mod Studio

A cross-platform desktop studio for making Minecraft Java Edition mods: create a mod,
build it, and test it in two clients and a local server without touching a terminal.

**Version 1 targets Fabric on Minecraft 26.1.x (Java 25).** The template system is
built so Forge, NeoForge, Quilt and older Minecraft versions can be added later as
template packs, without changing app code. See [ARCHITECTURE.md](ARCHITECTURE.md).

## What works today

- **Item and block editors**: add items (stack size, rarity, fire resistance) and blocks
  (hardness, blast resistance, sound, best tool and tier, light level, presets like
  "Like an ore") with a texture and creative tab. Each one is saved as
  `elements/<name>.json` and turned into Fabric code, models, loot tables and tags.
  **Give to Players** hands a stack to everyone on the test server.

- **New Project wizard**: mod id, name, package, version, Minecraft version and loader.
  Generates a Gradle project from Jinja2 templates, with its own Gradle wrapper.
- **Launcher with live consoles**: Build, Client 1 (`Player1`, `run/client1`),
  Client 2 (`Player2`, `run/client2`) and Server (`run/server`), each in its own tab.
- **Multiplayer Test Pair**: starts the server, then both clients once it is ready.
  The clients join the server on their own (turn this off in Settings).
- **Dev command bar**: sends commands to the test server over RCON, with quick buttons
  for daylight lock, gamemode and `/reload`.
- **Hot-reload assets & data**: `processResources`, then `/reload` on the server;
  press F3+T in the clients for textures and models.
- **Hot-swap Java**: `compileJava`, then pushes changed classes into every running game
  over JDWP. With a JetBrains Runtime (JBR) 25 you can also add methods and fields.
- **Git checkpoints**: Save Checkpoint, Mark Working Build, Revert to Last Checkpoint,
  Revert to Last Working Build.
- **Protected regions**: your code between `// <protected-region id="...">` markers
  survives when the studio regenerates a file.
- **Settings**: JDK paths for Java 8 / 17 / 21 / 25 with auto-detection, usernames,
  debug ports and RCON.

## Requirements

- Python 3.12+
- A Java 25 JDK. For full hot-swap use a **JetBrains Runtime 25** build
  (github.com/JetBrains/JetBrainsRuntime/releases); any JDK 25 works for building and running.
- Internet access on first build (Gradle, Fabric maven, Minecraft assets).

## Run it

```bash
git clone <this repo> && cd minecraft-mod-studio
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m modstudio
```

Or just run `./run.sh` from the folder: it sets everything up on first run and starts the app.

On Linux, Qt needs a few system libraries if they are not already installed:
`sudo apt install libegl1 libxkbcommon0 libfontconfig1` (Debian/Ubuntu).

## First mod in five steps

1. **Settings → Find installed JDKs** (or set the Java 25 path by hand).
2. **New Project**, pick Minecraft 26.1.1 / Fabric, tick the EULA box for the test server.
3. **Build**: the first build downloads Gradle, Loom and Minecraft and takes a few minutes.
4. **+ Item** or **+ Block** on the left, fill in the form, Save.
5. **Multiplayer Test Pair**: the server starts, then both clients join it. Find your
   item in its creative tab, or select it and press **Give to Players**.
6. Edit your main class inside a protected region, then **Hot-Swap Java**.

## Tests

```bash
pip install -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest
```

## Version defaults

Bundled defaults live in `modstudio/data/versions.json` (Fabric Loader 0.18.4, Loom
1.15-SNAPSHOT, Gradle 9.4.0, Fabric API 0.145.3+26.1.1). Use **Refresh versions** in the
New Project dialog to pull the newest Fabric Loader and Fabric API builds.

## Roadmap

Done: Phase 1 (launcher, consoles, hot reload, Git) and the item and block editors.
Next, per the build plan: more loaders, the Modrinth/CurseForge mod browser, the MCP
server and crash analyzer, the asset pipeline and 3D preview, the visual designers, and
the release packager.

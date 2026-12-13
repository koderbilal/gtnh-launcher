# GTNH Launcher

**English** | [Türkçe](README.tr.md)

A standalone launcher for **GregTech: New Horizons (GTNH)** on Windows and Linux. It installs GTNH, keeps your
worlds when you update, signs you in and starts the game itself, so **Prism Launcher is not needed**.

![GTNH Launcher](docs/screenshot.png)

## Features
- **Install** any release from the official GTNH version list (stable, beta/special, daily builds), Java 17+ pack or the
  legacy Java 8 pack.
- **Play**: downloads libraries, assets and a matching Java (Adoptium) by itself and starts the game with the pack's own
  settings (lwjgl3ify and all), resolving the pack the same way Prism/MultiMC do.
- **Accounts**: Microsoft (device code, no password in the launcher) and offline accounts, with the player's head on the home screen.
- **Customize** per installation: memory, Java (automatic, your own, detected or downloaded), JVM arguments, window size.
- **Update** by moving your data into a new version: worlds, JourneyMap, settings, optional config files, your own mods.
  The source can be one of this launcher's installations or any **Prism / MultiMC** instance. The old one is never modified.
- Home screen with the number of players on your server (optional), social links, **mod list**, live **console**.
- Turkish and English interface. Command line interface for scripting and diagnostics.

## Download
Get the files from the [Releases](../../releases) page:

| File | For |
|---|---|
| `GTNH-Launcher-windows-x64.exe` | Windows 10/11, just run it |
| `GTNH-Launcher-linux-x64.tar.gz` | Linux x86-64: `tar xzf …` then `./GTNH-Launcher/GTNH-Launcher` |
| `GTNH-Launcher-cli-windows-x64.exe` | Windows command line version (see below) |
| `*.sha256` | checksums |

The executables are not code-signed, so Windows SmartScreen may show "unknown publisher": choose *More info → Run anyway*.
On Linux the same binary works as the command line tool when started from a terminal.

## First steps
1. Press **INSTALL** on the home screen (or **Customize → Install / update a version…**), pick a version, press **Install**
   (about 780 MB).
2. Click the person icon: add an **offline account**, or sign in with **Microsoft** (see below).
3. Press **PLAY**. The first start downloads Java, libraries and assets.

Updating an old world to a new GTNH version: **Customize → Install / update a version… → Update**, choose the old
installation (or browse to a Prism instance folder) and the target version. Make a backup of important worlds anyway.

## Microsoft sign-in
Signing in to Mojang's servers needs an **Azure application (client) ID that you register yourself and Mojang has approved**
(Prism's own ID must not be reused). Until then **offline accounts** work: singleplayer and servers in offline mode.

1. Azure portal → *Microsoft Entra ID* → *App registrations* → *New registration*. Supported account types:
   **Personal Microsoft accounts only**. No redirect URI is needed.
2. *Authentication* → *Advanced settings* → **Allow public client flows: Yes**. Save.
3. Copy the **Application (client) ID**.
4. Ask Mojang to approve the application for the Minecraft API (see <https://aka.ms/AppRegInfo>). Before approval the sign-in
   normally ends with *"Invalid app registration"* (HTTP 403); the launcher says so.
5. Give the launcher the ID: **Settings → Microsoft sign-in**, or the `GTNH_MS_CLIENT_ID` environment variable. For release
   builds set the repository variable `MS_CLIENT_ID` (see *Releasing*) and every download has it built in.

Tokens are stored in `accounts.json` in the data folder (owner-only permissions on Linux). Never share that file.

## Make it yours (`branding.json`)
Edit the defaults in `gtnh_launcher/branding.py` before building, or drop a `branding.json` next to the executable
(or into the data folder). Only the keys you set are replaced:

```json
{
  "pack_title": "GT NEW HORIZONS",
  "tags": ["MINECRAFT 1.7.10", "GREGTECH"],
  "tagline": { "tr": "…", "en": "…" },
  "server": { "host": "play.example.com", "port": 25565 },
  "links": { "discord": "https://discord.gg/…", "youtube": "https://…", "kick": "https://…" },
  "repo": "your-name/your-launcher-repo",
  "background": "C:/path/to/wallpaper.jpg",
  "logo": "C:/path/to/logo.png"
}
```
- `server.host` shows the **Currently Active** player count (and enables "join the server automatically"); empty hides it.
- Icons without a link are dimmed. `repo` is used for the "new version available" notice and the About link.
- `background` / `logo` replace the bundled artwork (the wallpaper is scaled to cover the window).

## Where things are stored
| | |
|---|---|
| Windows | `%APPDATA%\GTNH-Launcher` |
| Linux | `~/.local/share/gtnh-launcher` |
| Portable | create an empty `portable.txt` next to the executable: data goes to `./data` |
| Any | set `GTNH_LAUNCHER_HOME` |

Inside: `instances/`, `libraries/`, `assets/`, `java/`, `logs/` (the game's output of the last runs), `config.json`, `accounts.json`.

## Command line
```
GTNH-Launcher list [--all|--daily]          GTNH-Launcher accounts add-offline NAME
GTNH-Launcher install 2.8.4 [--java8]       GTNH-Launcher accounts login      (Microsoft, in the terminal)
GTNH-Launcher update 2.9.2 --from "GT New Horizons 2.8.4" --optional pollution,menu_music --extra-mods
GTNH-Launcher launch [NAME] [--dry-run]     GTNH-Launcher selftest | paths | java-list adoptium 25
```
On Windows use `GTNH-Launcher-cli-windows-x64.exe` (the windowed build has no console). `--optional` accepts
`ingameinfo, pollution, menu_music, space_elevator, lwjgl3ify, tesla_tower, tinkers_layout, serverutilities` or `all`.

## Releasing
Publishing a release builds the Windows and the Linux version **separately** and attaches them to that release:

1. Make sure `main` is green (the `ci` workflow runs the tests on Linux and Windows and test-builds both executables).
2. GitHub → *Releases* → *Draft a new release* → create a tag such as **`v1.0.0`** (`vMAJOR.MINOR.PATCH`, optionally
   `-beta.1`) → **Publish release**. The version shown in the launcher comes from the tag.
3. The `release` workflow starts by itself: `windows-x64` and `linux-x64` build on their own runners, test the finished
   executables and upload their files as soon as they are done. A failure on one platform does not block the other.
4. A job failed? Fix it, then *Actions → release → Run workflow* with the same tag: files are replaced.

Optional: *Settings → Secrets and variables → Actions → Variables → `MS_CLIENT_ID`* bakes your Azure client ID into the builds.

## Development
```
pip install -r requirements-dev.txt
python -m pytest -q                       # UI tests need a display: xvfb-run -a python -m pytest -q on Linux
python -m gtnh_launcher                   # GUI;  python -m gtnh_launcher --help  for the command line
python -m gtnh_launcher selftest          # offline self check (also run against the built executables)
python packaging/make_icon.py             # regenerate the icons after changing gtnh_launcher/assets/logo.png
```
Layout: `gtnh_launcher/mc` (components, libraries, assets, natives, launch), `auth`, `ui`, `instances.py` / `update.py`
(install and migration), `cli.py`, `.github/` (CI and release).

## Notes
- The bundled wallpaper ([wallhere.com #207467](https://wallhere.com)) and the GTNH logo belong to their respective authors
  and to the GTNH project. Check that you may redistribute them, or replace `gtnh_launcher/assets/*` / use `branding.json`.
- Launch behaviour follows the documented MultiMC/Prism component format; no code was copied from Prism.
  `tests/fixtures/lwjgl3ify` contains component files from [lwjgl3ify](https://github.com/GTNewHorizons/lwjgl3ify) (LGPL-3.0).
- Not affiliated with Mojang, Microsoft or the GTNH team. Thanks to the [GTNH team](https://www.gtnewhorizons.com/) for the pack.

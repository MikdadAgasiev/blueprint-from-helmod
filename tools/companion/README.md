# BFH Worker 1.4.170 r9

This optional Windows x64 preview runs blueprint layout searches in a separate process on your PC. Factorio still reads your Helmod plan and imports the result. The ordinary portal mod works on its own. The installer and its dialogs are in Russian.

## Install and run

1. Start Factorio 2.1 (2.1.7 or later) through Steam, enable Helmod 2.3.6 or later and your usual mods, then close Factorio. Keep Steam running.
2. Download **BFH-Worker-Setup-1.4.170-r9.exe** from [GitHub Releases](https://github.com/MikdadAgasiev/blueprint-from-helmod/releases/tag/worker-v1.4.170-r9). The source archives do not include the installer. This is an unsigned executable. Verify the SHA-256 below before running it. Do not copy the EXE into the mods folder.
3. Run the installer and confirm the installation. Start the game using **Factorio - BFH Worker 170** on your desktop. The first launch needs enough disk space for a copy of your mods.
4. Open a copy of a single-player save. Press **Ctrl+B**, choose a Helmod plan or block and generate a blueprint. Start with **Auto** on the Generation tab. The thread count limits simultaneous layout searches. More threads use more memory and can take longer. The app can reduce the count automatically.
5. Check the result before building. Use **/bfh-cancel** to cancel. A normal Steam launch returns to your usual profile.

SHA-256 of the r9 installer

    F24A854117FB200F1865AA3C7523FF5CAD0B4976F6941BE3F2B35AC52B194174

## What changes

The preview includes its own matching 1.4.170 mod. It can move production groups closer together, avoid unnecessary underground belts and pass items directly between one and two 3x3 assembling machines in either direction. Direct transfer requires compatible recipes, enough inserter capacity and an exclusive intermediate product. It does not apply to every layout.

Two single-player test lines produced 90 electronic circuits and 90 motors respectively during a measured minute after a minute of warm-up with continuous supply, power and output removal. A separate 1,534-machine plan generated 50,859 entities with 257 connections passing validation. Its production rate was not measured. Results depend on the plan, computer and installed mods.

## Profiles and troubleshooting

The shortcut copies enabled settings, mod archives and unpacked mods from the regular Factorio profile into a separate profile on each launch. Change mods through Steam. Worker-only profile edits may be overwritten. Saves are shared. The bundled mod stays at 1.4.170 even if the portal version changes. Use ordinary Steam for multiplayer. External calculation is single-player only. The built-in generator handles fallback.

The launcher enables Lua UDP on port 34198. Worker listens on 127.0.0.1 port 41561. Use only trusted mods. No port forwarding is required. The background process exits after an hour of inactivity. Check %APPDATA%/Factorio/script-output/bfh-worker.log for a completed calculation and bfh-request.log for search details. The request JSON can contain plan and mod information. Review it before sharing.

To uninstall, close Factorio and Worker, remove the shortcut and delete only %LOCALAPPDATA%/BFH-Worker-Preview170-r9. Keep your regular Factorio folder.

## Building from source

From the repository root on Windows x64, use Python 3.14, Lupa 2.8, PyInstaller 6.21.0 and the .NET Framework 4 compiler. Run these commands in order.

    python tools/companion/build.py exe
    python tools/companion/build.py
    python tools/companion/package_setup.py

Output goes to ../.tools/bfh-worker170. The optional live test harness uses private local saves and is not included in the installer. Run the test_*.py scripts in tools/companion individually from the repository root for offline checks.

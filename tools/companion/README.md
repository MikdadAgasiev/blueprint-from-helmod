# BFH Worker 1.4.173 r17
For large automatic container plans with both limits set, Worker can retry disconnected inputs with higher priority and deeper search.
With both dimensions set, r17 tries a tighter layout for large container plans before the usual search.

This optional Windows x64 preview runs blueprint layout searches in a separate process on your PC. Factorio still reads your Helmod plan and imports the result. The ordinary portal mod works on its own. Setup and launcher messages are in English. If Blueprint from Helmod is disabled, Worker shows the profile path and asks before enabling it. Choose No to leave the profile unchanged.

## Install and run

1. Start Factorio 2.1 (2.1.7 or later) through Steam, enable Helmod 2.3.6 or later and your usual mods, then close Factorio. Keep Steam running.
2. Download **BFH-Worker-Setup-1.4.173-r17.exe** from GitHub Releases under Assets. The source archives do not include the installer. This is an unsigned executable. Verify the SHA-256 on the release page before running it. Do not copy the EXE into the mods folder.
3. Run the installer and confirm the installation. Start the game using **Factorio - BFH Worker 173** on your desktop. Worker uses the standard Factorio mods folder. It adds the bundled ZIP only if missing.
4. Open a copy of a save or join a multiplayer game. Press **Ctrl+B**, choose a Helmod plan or block and generate a blueprint. Start with **Auto** on the Generation tab. The thread count limits simultaneous layout searches. More threads use more memory and can take longer. The app can reduce the count automatically.
5. Check the result before building. Use **/bfh-cancel** to cancel. A normal Steam launch uses the same mods without starting Worker.

SHA-256 of the installer

    B2616DAFA37B7305D7416CF2C9082B3D281155ED3B382757F7321C024FB656D4

## Multiplayer

In multiplayer, the game first tries the requesting player's Worker, then the host's Worker, then the built-in generator. Start Factorio with the Worker shortcut on each PC that should provide calculations. Other players only need the matching mod set. The host can receive plan data, and Factorio synchronizes the result across peers. Use trusted multiplayer sessions. One generation job runs at a time.

## What changes

In r13, normal searches for large container layouts first try packing groups with only the port tile reserved. All route checks still apply. The previous search remains available if this fails. Set maximum width and height in tiles on the Connections tab. Blank or zero leaves that dimension unrestricted. Both limits together set the target aspect ratio. The generator rejects oversized results.

The preview includes its own matching 1.4.173 mod. It can move production groups closer together, avoid unnecessary underground belts and pass items directly between one and two 3x3 assembling machines in either direction. Direct transfer requires compatible recipes, enough inserter capacity and an exclusive intermediate product. It does not apply to every layout.

In r9, two single-player test lines produced 90 electronic circuits and 90 motors respectively during a measured minute after a minute of warm-up with continuous supply, power and output removal. In r10 with Helmod 2.4.4, a separate 1,534-machine plan generated 50,859 entities with 257 connections passing validation. Its production rate was not measured. Results depend on the plan, computer and installed mods.

## Profiles and troubleshooting

The shortcut uses %APPDATA%/Factorio/mods directly. Changes to mods and settings are shared with normal Steam launches. Update Helmod normally. The launcher will not overwrite a different build or downgrade a newer version. Use matching mod versions for multiplayer.

The launcher enables Lua UDP on port 34198. Worker listens on 127.0.0.1 port 41561. Use only trusted mods. No port forwarding is required. The background process exits after an hour of inactivity. Check %APPDATA%/Factorio/script-output/bfh-worker.log for a completed calculation and bfh-request.log for search details. The request JSON can contain plan and mod information. Review it before sharing.

To uninstall, close Factorio and Worker, remove the shortcut and delete only %LOCALAPPDATA%/BFH-Worker-Preview173-r17. The 1.4.173 mod ZIP remains in your regular Factorio folder.

## Building from source

From the repository root on Windows x64, use Python 3.14, Lupa 2.8, PyInstaller 6.21.0 and the .NET Framework 4 compiler. Run these commands in order.

    python tools/companion/build.py exe
    python tools/companion/build.py
    python tools/companion/package_setup.py

Output goes to ../.tools/bfh-worker170. The optional live test harness uses private local saves and is not included in the installer. Run the test_*.py scripts in tools/companion individually from the repository root for offline checks.

For a private multiplayer smoke test only, append test_multiplayer.lua to the packaged control.lua on both peers. Use a disposable base + Helmod map. The harness researches all technologies, clears the cursor and starts two gear jobs. Never use it on a player save or ship it. Compare MPTEST result and BFH worker logs on both instances.

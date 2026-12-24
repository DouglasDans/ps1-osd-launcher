# PS1 OSD Launcher

A minimalist game launcher with a PlayStation 1 BIOS-style interface, designed to run on **Raspberry Pi OS Lite** — no desktop, no X11, no RetroArch as a frontend.

![PS1 OSD Launcher](assets/readme.png)

## Overview

PS1 OSD Launcher boots directly into a controller-navigable menu styled after the original PS1 BIOS screen. It recreates the Sony boot intro straight from a PS1 BIOS (or plays an intro video), then presents a configurable list of apps (emulators, scripts, system commands) that launch on selection and return to the menu when closed.

Built with Python and pygame, it runs over KMSDRM (direct framebuffer) on the Pi and opens as a regular window on Linux desktops or WSL for development.

## Features

- Sony PS1 boot intro rebuilt from the BIOS: GPU commands and SPU writes recorded from the real BIOS code, redrawn in HD (1080p, true color, HD textures) and synthesized in pygame
- OSD menu visually faithful to the original PS1 BIOS
- 100% controller-driven navigation — no keyboard or mouse required
- Universal controller support via **SDL2 GameController API** + [SDL_GameControllerDB](https://github.com/mdqinc/SDL_GameControllerDB) (2200+ mappings)
- Apps configured via `apps.ini` — add any emulator, script, or shell command
- Auto-update via `git pull` on boot
- Launched automatically via **systemd** at startup

## How It Works

```
Boot
 └── systemd: git pull (auto-update)
      └── venv/bin/python3 launcher.py
            └── pygame: owns the display from boot to shutdown
                  ├── replays the BIOS intro (bios_intro.trace)
                  ├── reads apps.ini
                  ├── controller navigation
                  └── launches selected app
                        ├── releases display (DRM)
                        ├── subprocess: runs app
                        └── returns to menu when app exits
```

## Requirements

### Hardware
- Raspberry Pi 5 (tested with 4GB RAM)
- USB or Bluetooth controller (PS, Xbox, 8BitDo, or any generic)

### OS
- Raspberry Pi OS Lite (Bookworm)
- No desktop environment, no X11

### Dependencies
```
python3-numpy    (apt)
python3-venv     (apt)
pygame-ce        (pip, inside the project venv — GPU renderer for the intro)
```

## Project Structure

```
ps1-osd-launcher/
├── launcher.py               # Entry point
├── apps.ini                  # App configuration (user-editable)
├── requirements.txt          # Python dependencies
├── install.sh                # Pi installation script
├── assets/
│   ├── bios_intro.trace      # Sony intro recorded from the BIOS (see below)
│   ├── bios_textures/        # HD logo textures, redrawn as vectors
│   ├── ps1_font_sheet.png    # HD version of the BIOS font
│   ├── cursor.png            # HD version of the BIOS cursor
│   └── gamecontrollerdb.txt  # SDL2 controller mappings
├── src/
│   ├── config.py             # apps.ini reader
│   ├── bios_intro.py         # Plays the BIOS intro (replayed video + live audio)
│   ├── display.py            # The single window, drawn by the graphics card
│   ├── bios_shell.py         # The BIOS main menu scene
│   ├── psx/                  # PS1 GPU/SPU software models + trace replay
│   ├── intro.py              # Boot wait and TTY handling
│   ├── controller.py         # Normalized controller input (SDL2)
│   └── menu.py               # OSD menu renderer
├── tools/
│   ├── psxtrace/             # Minimal PS1 emulator that records the BIOS intro
│   └── make_bios_intro.sh    # Builds psxtrace, writes assets/bios_intro.trace
└── systemd/
    └── ps1-osd-launcher.service
```

## Sony Intro from the BIOS

The intro isn't a video inside the BIOS: it's code. The BIOS draws the logo
with GPU polygons and textured sprites and plays the jingle by driving the SPU
(ADPCM samples, ADSR envelopes, reverb). So the launcher recreates it in two
steps:

1. **Record** — `tools/psxtrace` is a small PS1 machine (R3000A CPU, DMA,
   timers, interrupts, a CD drive with no disc) that boots the BIOS and
   records every GPU command and SPU register/RAM write, with timestamps.
   The recording marks where the BIOS asks the drive for a disc and ends
   where it cuts to its menu (plus the SPU tail: the shell keys the jingle
   off and lets the reverb fade).
2. **Replay** — `src/psx/gpu.py` keeps the PS1 GPU's VRAM (uploads, CLUT
   textures, 15-bit drawing) and `src/psx/gpurender.py` draws the same
   commands on the graphics card (SDL's renderer; `src/psx/hires.py` is the
   CPU fallback), the way DuckStation's enhanced renderer does: at the screen resolution,
   progressive instead of 480i, true color without dithering, and textures
   filtered with JINC2 (pre-filtered before the intro starts) or replaced by
   HD versions (see below).
   `src/psx/spu.py` synthesizes the audio like the SPU (ADPCM, gaussian
   interpolation, ADSR, reverb with FIR resampling) while the intro plays, in
   a process of its own (`src/psx/live_audio.py`).

**Waiting for the disc.** A real drive takes a while to conclude that there is
no disc, and the BIOS holds the Sony screen until then. Here that wait is the
Pi's own boot: the screen holds until systemd finishes starting up (60s at
most). `apps.ini` sets the minimum, used when the system is already up:

```ini
[bios]
disc_check_seconds = 0
```

The BIOS then takes another ~2.6s to generate its menu banners before the cut.

**Picture shape.** `stretch_intro` and `stretch_menu`, in the same section: `yes`
fills a widescreen TV with the 4:3 picture, like the console did; `no` keeps 4:3
and extends the background to the sides. Both are drawn at the screen resolution.

## The Menu

`src/bios_shell.py` draws the main menu of the SCPH-5501 with the positions,
colors and timing measured by running the BIOS in `psxtrace` (`PAD=...` presses
buttons). It is computed at the screen resolution, not a screenshot. The
splashes behind the items are random, new on every boot: `src/psx/banner.py`
is a port of the generator in the BIOS, and gives the same shapes for the same
seed. Like the original, the menu makes no sound. The original has two items; a
longer list scrolls, with arrows where there is more.

`menu_uses_sides` in `apps.ini` picks the layout: `yes` moves the list and the
title over the sides of a widescreen TV and shows three items at a time; `no`
keeps the positions of the BIOS, with two. Sizes and background are the same.

## The Game Library

The `Games` item (`Games = @games` in `apps.ini`) opens a library modeled on the
memory card screen of the BIOS: the cards at the top are the systems, the blocks
are the games and the bar has the name of the selected one. Each game opens by
command line, and closing it comes back to the library.

| Button | |
|---|---|
| D-pad | choose a game |
| L1 / R1 (PgUp / PgDn) | change system |
| Cross, square (Enter) | open |
| Circle, triangle (Esc) | back to the menu |
| L3 + R3 together | close the launcher, back to the terminal (on any screen) |

`games.ini` describes the systems, one section each; its comments list the
options. The library is read again every time it opens:

- a new file in a system's `folder` shows up by itself;
- a RetroArch playlist that isn't in the file gets a tab of its own;
- a new system or emulator is a new section with its `folder`, `extensions` and
  `command`.

The discs of a game are one item, which asks for the disc in a window: files with
the same name up to a `(Disc 1)`, `(CD 2)` or `(Arcade Mode)` tag go together, in
any system. The window starts on the disc opened last.

Covers come from DuckStation and from RetroArch's thumbnails, reduced once and
kept in `~/.cache/ps1-osd-laucher/covers`. PSP games show the icon they have on the
XMB, read from the game itself (`src/psp.py`: .iso, .cso, .pbp and .chd). A game without one shows its name.

`src/games.py` reads the games, `src/library.py` has the behavior and
`src/library_shell.py` the picture.

## Regenerating the Assets

The generated files are versioned in `assets/`, so the Pi gets them with the
usual `git pull`; nothing has to be built there. To regenerate them from a
BIOS dump (a C compiler and `make` are needed):

```bash
tools/make_bios_intro.sh scph5501.bin   # writes assets/bios_intro.trace
```

Without the trace, the launcher goes straight to the menu.

**HD textures.** The lettering of the logo is tiny in the BIOS (240x48) but
well antialiased. `tools/vector_logo.py`, run by the script above, redraws it
as vectors: polygons and curves are fitted until, reduced to the original size,
they give the BIOS pixels back (1-2% of RMS error). Any other texture can be
replaced by a `<hash>.png` in `assets/bios_textures/`; without one, JINC2
filtering is used.

## Configuring Apps (`apps.ini`)

```ini
[apps]
RetroArch   = retroarch
Duckstation = duckstation-qt
PPSSPP      = ppsspp
Shutdown    = !sudo shutdown -h now
Reboot      = !sudo reboot
```

- **Key** = label shown in the menu
- **Value** = shell command to execute
- Prefix `!` for system commands (shutdown, reboot)
- Order in the file determines menu order
- Edit via SSH and restart the service to apply

## Installation on Raspberry Pi

### 1. Clone the repository

```bash
git clone https://github.com/<your-username>/ps1-osd-launcher.git ~/ps1-osd-launcher
cd ~/ps1-osd-launcher
```

### 2. Edit the install script

Open `install.sh` and update `INSTALL_DIR` to match your clone path:

```bash
INSTALL_DIR="/home/<your-username>/ps1-osd-launcher"
```

Also update the sudoers line with your Pi username.

### 3. Run the installer

```bash
bash install.sh
```

The installer:
- Installs `python3-numpy` and `python3-venv` via apt
- Creates a venv with system site packages (reuses numpy from apt) and installs `pygame-ce` into it
- Copies the systemd service to `/etc/systemd/system/`
- Grants passwordless `shutdown`/`reboot`/launcher-restart permission
- Silences the boot for a console-like startup:
  - `disable_splash=1` in `/boot/firmware/config.txt` (skips the rainbow splash)
  - `quiet loglevel=3 logo.nologo vt.global_cursor_default=0` in `/boot/firmware/cmdline.txt` (hides kernel text and cursor; a backup is kept at `cmdline.txt.bak` — restore it to revert)
- Enables and starts the service

The launcher service starts right after filesystems and udev are up (before the rest of the boot). After the intro ends, the launcher holds on the last frame until `systemctl is-system-running` leaves `starting` (30s safety timeout), then shows the menu.

### 4. Disable any previous launcher (if applicable)

```bash
sudo systemctl disable retroarch.service
sudo systemctl stop retroarch.service
```

## Updating

Push from your machine — the Pi pulls automatically on the next boot. To apply immediately:

```bash
# On the Pi:
cd ~/ps1-osd-launcher && git pull
sudo systemctl restart ps1-osd-launcher
```

## Development (Linux / WSL)

```bash
# Install dependencies
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt

# Run
.venv/bin/python launcher.py
```

On WSL with WSLg, a normal pygame window opens. On the Pi, it uses KMSDRM directly. Controller detection is automatic — keyboard works as fallback (arrow keys + Enter + Escape).

## Controller Mapping

| Action        | PS           | Xbox       | Keyboard |
|---------------|--------------|------------|----------|
| Navigate      | D-pad ↑↓     | D-pad ↑↓   | ↑↓       |
| Confirm       | X, O, □ or △ | A, B, X, Y | Enter    |
| Quit          | L3 + R3      | LS + RS    | Escape   |

Works with any controller in [SDL_GameControllerDB](https://github.com/mdqinc/SDL_GameControllerDB).

## Logs and Debugging

```bash
# Live logs
sudo journalctl -u ps1-osd-launcher -f

# Last 50 lines
sudo journalctl -u ps1-osd-launcher -n 50 --no-pager

# Restart manually
sudo systemctl restart ps1-osd-launcher
```

## License

MIT License — see [LICENSE](LICENSE) for details.

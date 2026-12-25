# LumiRPC

**Custom Discord Rich Presence manager for Linux** — a native, lightweight alternative to [CustomRP](https://www.customrp.xyz/) built for Linux desktops (Wayland & X11).

LumiRPC speaks Discord's local IPC protocol directly in pure Python with zero third-party RPC dependencies, paired with a responsive PyQt6 desktop interface, real-time Discord profile card preview, system tray controls, and a headless CLI mode.

## Features

- **Compact CustomRP-style Desktop UI**
  - Clean single-window layout mirroring CustomRP 1.19 (`ID / Type / Display`, `Name`, `Details + URL`, `State + URL`, `Party`, `Timestamp` radios + `Start`/`End`, side-by-side `Large/Small Image` and `Button 1/2`, bottom `Connect / Disconnect / Update Presence` bar)
  - Optional floating **Live Discord Preview** (`Help → Live Preview Window` / `Ctrl+P`) that updates in real time as you type, fetches assets & image URLs asynchronously, and ticks timers live
- **Full Rich Presence Field Support**
  - **Activity Types:** Playing, Listening, Watching, and Competing
  - **Status Display Control:** Choose whether Discord prioritizes Name, State, or Details
  - **Custom Activity Name** override (`Name` field)
  - **Details & State** with optional clickable `details_url` and `state_url` hyperlinks
  - **Party Size & Max** (e.g. `In Lobby (2 of 4)`)
  - **Timestamps:** None, Since last connection, Since last presence update, Since LumiRPC started, Your local time, and Custom timestamp (with optional End timestamp)
  - **Large & Small Images:** Auto-fetches uploaded application assets from Discord's public API **or** accepts direct `https://` image/GIF URLs, with hover tooltips and click URLs
  - **Up to 2 Interactive Buttons** with custom text and URLs
- **Multi-Preset Management**
  - Create, duplicate, rename, delete, import, and export presets as JSON
  - 1-click preset switching from the top bar, system tray menu, or CLI (`lumirpc --preset "Coding"`)
- **Linux-First Desktop Integration**
  - Auto-discovers IPC sockets across **Native Discord**, **Vesktop**, **Equibop**, **ArmCord / Legcord / arrpc**, **Flatpak** (`com.discordapp.Discord`, `dev.vencord.Vesktop`, `org.equicord.equibop`), and **Snap** — plus manual socket selection when running multiple clients
  - Native **System Tray** (Wayland StatusNotifierItem / Waybar / KDE / GNOME & X11) with live connected/reconnecting/disconnected icon indicators
  - **XDG Autostart** (`~/.config/autostart/lumirpc.desktop`), single-instance focus/control, auto-reconnect, Dark & Light themes
  - **Headless CLI Mode** (`lumirpc --headless`) with zero GUI overhead for terminals, Waybar scripts, or `systemd --user` services

## Quick Start

### 1. Install Dependencies

LumiRPC only requires **Python 3.10+** and **PyQt6**:

```bash
# Arch / CachyOS / EndeavourOS
sudo pacman -S python-pyqt6

# Debian / Ubuntu
sudo apt install python3-pyqt6 python3-pyqt6.qtsvg

# Fedora
sudo dnf install python3-pyqt6
```

### 2. One-Paste Install

**While the repo is private** (via GitHub CLI `gh` or SSH):

```bash
gh api repos/lunagoat/LumiRPC/contents/install.sh -H "Accept: application/vnd.github.raw" | bash
```

Or with plain `git` + SSH:

```bash
d="${XDG_DATA_HOME:-$HOME/.local/share}/lumirpc"; ([ -d "$d/.git" ] && git -C "$d" pull --ff-only || git clone --depth 1 git@github.com:lunagoat/LumiRPC.git "$d") && "$d/install.sh"
```

**Once the repo is public** (via `curl`):

```bash
curl -fsSL https://raw.githubusercontent.com/lunagoat/LumiRPC/main/install.sh | bash
```

**Or from a local checkout:**

```bash
git clone git@github.com:lunagoat/LumiRPC.git
cd LumiRPC
./install.sh
lumirpc
```

To uninstall:

```bash
"${XDG_DATA_HOME:-$HOME/.local/share}/lumirpc/install.sh" --uninstall
# or from a local checkout: ./install.sh --uninstall
```

### 3. Set Up a Discord Application ID

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) (or click **Dev Portal ↗** inside LumiRPC).
2. Click **New Application** and name it whatever you want displayed as your activity title.
3. Copy the **Application ID** and paste it into LumiRPC's **Client / App ID** field.
4. *(Optional)* Upload custom images under **Rich Presence → Art Assets**, then click **Fetch Assets** in LumiRPC — or simply paste any direct `https://` image/GIF URL!
5. Click **Connect**.

## CLI & Headless Usage

```bash
# Launch the desktop GUI
lumirpc

# Start minimized directly to the system tray
lumirpc --minimized

# Switch an already-running LumiRPC GUI to another preset (or start with it)
lumirpc --preset "Coding"

# Disconnect an already-running LumiRPC instance
lumirpc --disconnect

# Run completely headless in the terminal (no Qt / display server required)
lumirpc --headless --preset "Coding"

# List saved presets or active Linux Discord IPC sockets
lumirpc --list-presets
lumirpc --list-sockets
```

Configuration and presets are stored at `${XDG_CONFIG_HOME:-~/.config}/lumirpc/config.json`.

## Development & Testing

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).

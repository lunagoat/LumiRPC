# LumiRPC

**Custom Discord Rich Presence manager for Linux** — a lightweight, native alternative to [CustomRP](https://www.customrp.xyz/) built for Linux desktops (Wayland & X11).

<p align="center">
  <img src="docs/demo.png" alt="LumiRPC window alongside the optional Live Discord Preview card" width="820">
</p>

LumiRPC speaks Discord's local IPC protocol directly in pure Python with zero third-party RPC dependencies, paired with a compact PyQt6 desktop interface, optional live Discord profile preview, system tray controls, and a headless CLI mode.

---

## Features

- **Compact CustomRP-style Desktop UI**
  - Clean single-window layout mirroring CustomRP 1.19 (`ID / Type / Display`, `Name`, `Details + URL`, `State + URL`, `Party`, `Timestamp` radios + `Start`/`End`, side-by-side `Large/Small Image` and `Button 1/2`, bottom `Connect / Disconnect / Update Presence` bar).
  - Optional floating **Live Discord Preview** (`Help → Live Preview Window` or `Ctrl+P`) that updates in real time as you type, loads images asynchronously, and ticks timers live.
- **Fully Customizable Presence (with Just One Discord App)**
  - **Custom `Name` Override:** Change the activity title directly inside LumiRPC without creating separate Discord apps.
  - **Activity Types:** `Playing`, `Listening`, `Watching`, and `Competing`.
  - **Status Display Control:** Choose whether Discord prioritizes `Name`, `State`, or `Details` in member lists.
  - **Details & State** with optional clickable `URL` links (`details_url` / `state_url`).
  - **Party Size & Max** (e.g. `In Neovim (1 of 4)`).
  - **Timestamps:** `None`, `Since last connection`, `Since last presence update`, `Since LumiRPC started`, `Your local time`, or `Custom timestamp` (with optional `End` time).
  - **Large & Small Images:** Paste any direct `https://` image/GIF URL **or** pick from auto-fetched Discord Developer Portal art assets, with hover tooltips (`Text`) and click links (`URL`).
  - **Up to 2 Interactive Buttons** with custom text and URLs.
- **Multi-Preset Management**
  - Save, switch, duplicate, rename, delete, import, and export presets as JSON (`File → Presets` or right-click the system tray icon).
- **Linux-First Integration**
  - Auto-discovers IPC sockets across **Native Discord**, **Vesktop**, **Equibop**, **ArmCord / Legcord / arrpc**, **Flatpak**, and **Snap**, with manual socket switching in `Settings → Discord IPC Socket`.
  - Native **System Tray** (Wayland StatusNotifierItem / Waybar / KDE / GNOME & X11) with live connection status icons, **XDG Autostart**, Dark & Light themes, single-instance focus, and **Headless CLI mode**.

---

## How to Use (Step-by-Step Demo)

### 1. Create One Discord Application (One-Time Setup)
1. Open the [Discord Developer Portal](https://discord.com/developers/applications) (or click **`Help → Discord Developer Portal ↗`** in LumiRPC).
2. Click **New Application**, give it any fallback name (e.g. `Lumi`), and click **Create**.
3. Copy the numeric **Application ID** from the *General Information* page and paste it into LumiRPC's **`ID`** box.

> **Tip:** You only need to do this once! LumiRPC's **`Name`** field overrides the displayed activity title directly, and **`Large Image` / `Small Image`** accept direct `https://` image or GIF URLs without uploading anything to Discord.

### 2. Customize Your Status
Fill in any fields you want (all fields except `ID` are optional):

| Field | Example | What It Shows on Discord |
| :--- | :--- | :--- |
| **`ID`** | `1234567890123456789` | Your Discord Application ID |
| **`Type`** | `Playing` / `Listening` / `Watching` / `Competing` | Activity prefix (`Playing ...`, `Listening to ...`, etc.) |
| **`Display`** | `Name` / `State` / `Details` | Which line Discord highlights in server member lists |
| **`Name`** | `Arch / Hyprland` | Main activity title (falls back to your app's portal name if blank) |
| **`Details` + `URL`** | `Building LumiRPC` + `https://github.com/...` | Line 1 (clickable when URL is set) |
| **`State` + `URL`** | `In Neovim` | Line 2 (clickable when URL is set) |
| **`Party`** | `1` of `4` | Appends `(1 of 4)` next to State (set to `0 of 0` to hide) |
| **`Timestamp`** | `Since last connection` | Live elapsed timer, local midnight clock, or custom `Start` / `End` |
| **`Large / Small Image`** | `https://example.com/icon.png` or asset key | Square cover image + circular badge, with hover `Text` and click `URL` |
| **`Button 1 / 2`** | `View on GitHub` + `https://github.com/...` | Up to 2 clickable buttons visible to others on your profile |

Press **`Ctrl+P`** (or **`Help → Live Preview Window`**) at any time to preview how your card looks before or while connected.

### 3. Connect & Update Live
1. Click **`Connect`** — the bottom-right status bar changes to **`Connected`** and your Discord username appears on the bottom-left.
2. Edit any field and click **`Update Presence`** (or press **`Ctrl+Enter`**) to update your Discord profile instantly without disconnecting.
3. Click **`Disconnect`** to clear your Rich Presence cleanly.

### 4. Save & Switch Presets
- Use **`File → New Preset…`** / **`Save Preset`** (`Ctrl+S`) to keep multiple statuses (e.g. *Coding*, *Music*, *AFK*).
- Switch presets anytime from **`File → Presets`**, the **system tray icon**, or the CLI (`lumirpc --preset "Coding"`).
- Enable **`Settings → Auto-connect on Startup`** and **`Settings → Start on Login (Autostart)`** to have LumiRPC start quietly in your tray on login.

---

## Installation

### Prerequisites
LumiRPC only requires **Python 3.10+** and **PyQt6**:

```bash
# Arch / CachyOS / EndeavourOS
sudo pacman -S python-pyqt6

# Debian / Ubuntu
sudo apt install python3-pyqt6 python3-pyqt6.qtsvg

# Fedora
sudo dnf install python3-pyqt6
```

### One-Paste Install

**While the repo is private** (via GitHub CLI `gh`):

```bash
gh api repos/lunagoat/LumiRPC/contents/install.sh -H "Accept: application/vnd.github.raw" | bash
```

**While the repo is private** (plain `git` + SSH):

```bash
d="${XDG_DATA_HOME:-$HOME/.local/share}/lumirpc"; ([ -d "$d/.git" ] && git -C "$d" pull --ff-only || git clone --depth 1 git@github.com:lunagoat/LumiRPC.git "$d") && "$d/install.sh"
```

**Once the repo is public** (via `curl`):

```bash
curl -fsSL https://raw.githubusercontent.com/lunagoat/LumiRPC/main/install.sh | bash
```

**From a local checkout:**

```bash
git clone git@github.com:lunagoat/LumiRPC.git
cd LumiRPC
./install.sh
lumirpc
```

To uninstall (preserves your presets in `~/.config/lumirpc/`):

```bash
"${XDG_DATA_HOME:-$HOME/.local/share}/lumirpc/install.sh" --uninstall
```

---

## CLI & Headless Mode

```bash
# Launch the desktop GUI
lumirpc

# Start minimized directly to the system tray
lumirpc --minimized

# Switch an already-running LumiRPC instance to another preset (or start with it)
lumirpc --preset "Coding"

# Disconnect an already-running LumiRPC instance
lumirpc --disconnect

# Run completely headless in the terminal (no Qt / display server required)
lumirpc --headless --preset "Coding"

# List saved presets or active Linux Discord IPC sockets
lumirpc --list-presets
lumirpc --list-sockets
```

### Hyprland Tip
To float LumiRPC at its compact size automatically, add to `~/.config/hypr/hyprland.conf`:

```ini
windowrulev2 = float, class:^(lumirpc)$
```

Configuration and presets are stored at `${XDG_CONFIG_HOME:-~/.config}/lumirpc/config.json`.

---

## Development & Testing

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).

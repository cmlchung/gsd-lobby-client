# GSD Lobby

Online netplay lobby for **Mobile Suit Gundam SEED Destiny: Federation vs. Z.A.F.T. II** (*Rengou vs. Z.A.F.T. II* / 機動戦士ガンダムSEED DESTINY 連合vs.Z.A.F.T.II / 連ザ2, `gundzaft2`) on the **Play!** emulator, with **Windows ↔ Android cross-play**, **zero-VPN Relay**, **8-player Arcade Queue rooms**, and **live Shadow Spectating**.

<p align="center">
  <img src="assets/gameplay-2v2.gif" alt="Gundam SEED Destiny Federation vs. Z.A.F.T. II 4-player 2v2 online netplay synced with live Shadow Spectating, POV switching, input display, 16:9 widescreen, and Teammate HUD" width="852" />
  <br />
  <sub>Live 2v2 online netplay — 4 active players (left) synced in real time with a 5th Shadow Spectator (right) showing live POV switching, real-time input display, 16:9 widescreen, and bottom-left Teammate HUD.</sub>
</p>

## Highlights

- **Online 1v1 & 2v2 Netplay (System 256):** Automatic cabinet slot (`backupram`) and network setup, with live ping display and disconnect notices.
- **Windows ↔ Android Cross-Play:** Play together across PC and Android phones, tablets, or handhelds — includes an Android gamepad button mapper and auto-hiding virtual pad.
- **Zero-Setup Relay + Direct P2P:** Play immediately through the built-in UDP relay with no VPN, ZeroTier, or port forwarding (works over mobile data and CGNAT), or use Direct P2P / LAN for minimum latency.
- **Arcade Queue (up to 8 Players) & Live Shadow Spectating:** Winners stay on, losers rotate to the back of the line, and queued players watch live with POV camera switching (`Left`/`Right` or tap top overlay on Android) without adding lag to active players.
- **Match Replays & Real-Time Input Display:** Optional `.gsdrep` match replay recording, sharing, and offline playback with `0.25×`–`2×` speed control, pause/restart, POV switching, and live directional + button press overlay.
- **16:9 Widescreen, Teammate HUD & Auto-Updates:** Native 16:9 widescreen, built-in bottom-left **Teammate HUD** (partner HP, name, Awakening, and Boost gauges), automatic `backupram`/network setup, and in-app auto-updates.

---

## Setup

### Windows

1. Download and extract the latest `*-windows-x64.zip` from the [Releases](../../releases) page. It bundles both `GSDLobby.exe` and the matching **Play!** emulator (`Play.exe`).
2. Launch `Play.exe` once to create the `Play Data Files` folder under your `Documents` directory, then close it. *(Keyboard and standard gamepads are auto-configured out of the box using your controller's name; customize bindings anytime under **Options → Controller Manager...**.)*
3. Place the game files in **either** your `arcaderoms` folder (`Win + R` → `shell:personal\Play Data Files\arcaderoms`) **or** directly in the same folder as `GSDLobby.exe` and `Play.exe`. Both formats are supported:
   - **CHD + ZIP (MAME format):** `gundzaft2.zip` and `gundzaft2\gsd1dvd0.chd` *(or `gsd1dvd0.chd` in the same folder)*
   - **ISO + PS2 format:** `*.iso` and `*.ps2` *(placed either inside `gundzaft2\` or directly in the same folder)*

> **Note:** Keep `GSDLobby.exe` and `Play.exe` together in the extracted folder. If both formats are present, `.zip` + `.chd` takes priority.

### Android

1. Download and install the latest `*-android-arm64.apk` from the [Releases](../../releases) page (allow installing from unknown sources if prompted). It installs as **Play! GSD** with GSD Lobby built in and can be installed alongside standard **Play!**.
2. Place the game files in a folder on your device (for example, `Roms/arcaderoms/`). Both formats are supported:
   - **CHD + ZIP (MAME format):** `gundzaft2.zip` and `gundzaft2/gsd1dvd0.chd` *(or `gsd1dvd0.chd` directly in the same folder)*
   - **ISO + PS2 format:** `*.iso` and `*.ps2` *(placed either inside `gundzaft2/` or directly in the same folder)*
3. Open **Play! GSD**—it opens directly to the **Lobby** screen. Tap **Add Folder** and grant access to the folder containing your game files.
4. *(Android 13+)* Allow **Notifications** when prompted in the Lobby. **Play! GSD** shows an ongoing notification with your current room status so Android keeps your lobby connection alive while switching apps.
5. **Controls (Virtual Pad & Bluetooth/USB Controllers):**
   Both the on-screen virtual pad (8-way D-pad + left stick, auto-hiding when a physical controller is used) and Bluetooth/USB gamepads & arcade sticks (D-pad / HAT and left-stick modes) are supported out of the box, with a built-in **Button Mapper** under **☰ → Settings** to customize bindings. You can also toggle the on-screen overlay under **☰ → Settings → Show Virtual Pad**.

   | Virtual Pad / PlayStation | Xbox / Standard Gamepad | In-Game Action |
   | :--- | :--- | :--- |
   | **Square** | **X** | Beam *(Button 1)* |
   | **Triangle** | **Y** | Melee *(Button 2)* |
   | **Cross** | **A** | Booster *(Button 3)* |
   | **Circle** | **B** | Target Lock *(Button 4)* |
   | **R1** | **RB** | Beam + Melee *(Btn 1 + Btn 2)* |
   | **R2** | **RT** | Melee + Booster *(Btn 2 + Btn 3)* |
   | **L2** | **LT** | Beam + Booster *(Btn 1 + Btn 3)* |

---

## How to Play

1. Launch **GSDLobby.exe** *(Windows)* or open **Play! GSD** *(Android)*. Your detected **Play!** version is shown under **Player**.
2. Enter your **Name**.
3. Leave **Your IP** blank (recommended for Relay mode and auto-detected public IP), or enter a custom `IP` / `IP:Port` for LAN or custom P2P ports.
4. Select your **Game** (`gundzaft2`, `gundzaft2p`, or `gundzaft2pf`). Rooms are separate per game—you will only see rooms for the game you connect with.
5. Click **Connect**.
6. **Create or join a room:**
   - **Create:** Enter a room name, choose a **Mode**, set **Players**, **Dmg** (damage level **1**–**4**, default **2**), and **Time** (**120**, **150**, **180** default, or **210** seconds), and click **Join / Create**. *(While you are alone in your room before a session starts, you can change **Mode**, **Players**, **Dmg**, or **Time** live without recreating it.)*
   - **Join:** Click an existing room from the list and click **Join / Create**.

### Room Modes

| Mode | Active Seats | Max Room Size | Networking | How It Works |
| :--- | :---: | :---: | :--- | :--- |
| **Queue 2v2** *(Default)* | 4 | 2–8 | Relay | Arcade-style cabinet queue. Up to 4 players play live while extra players wait in line and **Shadow Spectate**. Winners stay on; losing team rotates to the back of the queue automatically. |
| **Queue 1v1** | 2 | 2–8 | Relay | Same arcade queue & live Shadow Spectator rotation, with 2 active seats (1v1 + CPU partners). |
| **Standard** | 2–4 | 2–4 | Direct P2P or Relay | Fixed-slot room. Once full, everyone clicks **READY** and the game launches together. Best choice for **Direct P2P** / LAN play. |

### Starting, Joining, and Spectating

- **Queue rooms (`Queue 2v2` / `Queue 1v1`):**
  - **Start Game:** Launch the session immediately—you can even start **solo** to play single-player Arcade while waiting for others to join (just like sitting at an arcade cabinet).
  - **Join Game:** Shown when a live session has an open cabinet seat. Clicking it syncs you straight into the active cabinet.
  - **Queue & Spectate:** Shown when all active seats are occupied. Clicking it puts you in the next-up queue and launches **Shadow Spectator** mode so you can watch the ongoing match live until it's your turn.
  - **Spectator Camera Controls:** While spectating, press **Left** or **Right** (D-pad / Arrow keys / Stick) — or tap the top overlay pill on Android — to cycle between active players' cameras.
- **Standard rooms:**
  - Wait for the room to fill, then click **READY**. When all players are ready, the game launches automatically.
- **Match Replays:**
  - Open **Replays** from the Lobby screen to enable/disable automatic PvP replay saving (off by default), adjust how many recent replays to keep, star favorites, import/share `.gsdrep` files, or watch matches offline with **Left/Right** POV switching, **Up/Down** speed (`0.25×`–`2×`), **Btn 3** / **×** pause, and **Btn 1** / **□** restart.

---

## Networking

GSD Lobby supports two connection modes—**Relay** (used by all **Queue** rooms and checked by default for zero-config play) and **Direct P2P** (available in **Standard** rooms, **recommended** for lowest latency and LAN play)—with **Windows ↔ Android cross-play** in both modes.

### Option 1: Direct P2P Mode (`Standard` Rooms — Uncheck `Relay`)
Direct P2P connects players straight to each other without a relay hop, giving the **lowest latency**, avoiding shared relay capacity limits, and working great for both internet and LAN play.

To play Direct P2P over the internet, each player must forward **UDP port `12460`** (the default port) to their PC or Android device (on Wi-Fi). *(For mobile cellular data, use **Relay** mode instead since carriers typically use CGNAT.)*

#### 1. Find your device's local IP (for your router)
Your router needs to know which device on your home network should receive incoming game traffic.
- **Windows:** Open **Command Prompt** (`Win + R` → type `cmd` → Enter), run `ipconfig`, and note your **IPv4 Address** (e.g., `192.168.1.50`).
- **Android:** Open **Settings → Wi-Fi** (tap your connected network) and note your **IP address**.

*(Do **not** enter this local IP into GSD Lobby for internet play—the lobby server automatically detects your public IP.)*

#### 2. Forward the port on your router
1. Open your router's settings (via its web admin page or mobile app).
2. Navigate to the **Port Forwarding** section.
3. Add a new rule:
   - **Protocol:** `UDP`
   - **External / Public Port:** `12460`
   - **Internal / Local Port:** `12460`
   - **Internal IP Address:** Your device's local IPv4 address from step 1
4. Save and apply the changes.

#### 3. Allow through Windows Firewall *(Windows)*
If prompted by Windows Defender Firewall when `Play.exe` launches, allow access on both **Private** and **Public** networks.

#### Multiple Players on the Same Network (Direct P2P)

##### Case A: All players are on the same local network (LAN / Wi-Fi)
No port forwarding is required. Create a **Standard** room and uncheck **Relay**:
* Each player enters their own device's **local IP** (e.g., `192.168.1.50`) in the **Your IP** field.

##### Case B: Multiple local players playing with remote players (Direct P2P)
If 2–3 players are on the **same home network** and playing Direct P2P with remote players over the internet, each local device must use a separate UDP port (`12460`–`12462`):

1. Find your shared public IP (e.g., via [whatismyip.com](https://www.whatismyip.com/)).
2. Create a separate **UDP** port forwarding rule on your router for each local device:

| Player | External Port | Internal Port | Internal IP | GSD Lobby **Your IP** Field |
| :--- | :--- | :--- | :--- | :--- |
| **Device 1** | `12460` | `12460` | Device 1's local IP | *(leave blank)* or `PublicIP:12460` |
| **Device 2** | `12461` | `12460` *(or `12461`)* | Device 2's local IP | `PublicIP:12461` |
| **Device 3** | `12462` | `12460` *(or `12462`)* | Device 3's local IP | `PublicIP:12462` |

> **Note:** If your router does not allow different external and internal ports, set the **Internal Port** to match the **External Port** (`12461`–`12462`) and set the same port in **Play!** under **Settings → Arcade USB Ethernet Listen Port** *(Windows)*.

> **Virtual LAN Alternative:** If you cannot port forward but still want Direct P2P, you can play over a virtual LAN / VPN (such as OpenVPN, ZeroTier, or Radmin VPN) by entering your virtual LAN IP in the **Your IP** field.

---

### Option 2: Relay Mode (Default — No Setup Required)
**No port forwarding or VPN is required.** Relay is automatically enabled for **Queue** rooms and checked by default for **Standard** rooms. Use it on mobile data, behind **CGNAT** or a strict firewall, or whenever you cannot configure port forwarding.

- Leave **Your IP** blank.
- Works behind home routers, mobile networks, strict firewalls, and **CGNAT**, including multiple players on the same home network.
- All players in a `[Relay]` room connect outbound to the lobby's built-in UDP relay server, which opens a dedicated ephemeral UDP port for that room and forwards traffic only between players in the room.
- On Windows, if prompted by **Windows Defender Firewall** when `Play.exe` launches, allow access on both **Private** and **Public** networks.

> **Note:** Relay rooms share a limited number of concurrent server slots and add an extra network hop, so **Direct P2P in a `Standard` room (unchecking `Relay`) is recommended** for 2–4 player groups when everyone can port forward or is on the same LAN.

---

## FAQ

**Can I start playing while waiting for others to join?**
Yes. In **Queue 2v2** or **Queue 1v1** rooms, you can click **Start Game** even while alone to play single-player Arcade. Other players can join open seats or queue up while your session is live.

**If a spectator lags or leaves mid-match, does it affect the players?**
No. Shadow Spectators receive a one-way shadow feed and never send gameplay inputs back to active cabinets—a spectator having lag spikes or disconnecting has zero impact on the live match.

**How do I switch who I'm watching while spectating?**
Press **Left** or **Right** (D-pad, arrow keys, or analog stick) to cycle cameras between active players.

**Why is Relay locked on for Queue rooms?**
Queue rooms support mid-session hot-swapping, standby rotation, and live Shadow Spectating for up to 8 players, which are coordinated through the server's UDP relay so anyone can jump in without port forwarding. Use **Standard** mode if you want Direct P2P.

**Can Windows and Android players play together?**
Yes—full Windows ↔ Android cross-play works in both **Queue** and **Standard** rooms, as long as everyone is running the same release version.

**Is the bottom-left Teammate HUD (partner HP/Boost/Awakening) built in?**
Yes. Both 16:9 widescreen adjustments and the bottom-left Teammate HUD are built natively into **Play! GSD** (Windows & Android, Vulkan & OpenGL, and Shadow Spectator)—no extra patches required.

**Why does a room say "Play! version mismatch"?**
Netplay requires identical emulator builds across all cabinets to prevent desyncs. Make sure everyone downloads the same release version from the [Releases](../../releases) page.

---

## Troubleshooting

- **Windows — `Play.exe` fails to launch or complains about missing `VCRUNTIME140.dll` / `MSVCP140.dll`**: Install or update to the latest [Microsoft Visual C++ Redistributable (x64)](https://aka.ms/vc14/vc_redist.x64.exe).
- **Windows — `Play.exe not found`**: Make sure you extracted the entire release zip and kept `GSDLobby.exe` in the same folder as `Play.exe`.
- **Android — Missing ROM files**: Tap **Add Folder** on the Lobby screen (or side menu) and grant access to the folder containing your game files (`gundzaft2.zip` + `gsd1dvd0.chd`, or `*.iso` + `*.ps2`).
- **Android — Disconnected when switching apps**: Allow **Notifications** for **Play! GSD** so its background lobby service stays active, and set battery usage to **Unrestricted** if your device aggressively kills background apps.
- **Android — Graphical glitches or black screen**: Open **☰ → Settings → Video Settings → GS Handler** and try switching between **Vulkan** and **OpenGL**.
- **`Outdated client` or `Outdated Play!` error**: Download the latest release zip *(Windows)* or APK *(Android)* from the [Releases](../../releases) page.
- **Stuck on network sync / cabinet link screen**: Make sure **Play!** is allowed through Windows Firewall. If using **Direct P2P**, verify **UDP 12460** (or `12461`–`12462`) is forwarded on every player's router—or switch the room to **Relay** mode.

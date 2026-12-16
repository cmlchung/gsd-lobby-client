# GSD Lobby

Matchmaking lobby client for **Mobile Suit Gundam SEED Destiny: Rengou vs. Z.A.F.T. II** (`gundzaft2`) on the **Play!** emulator, available for **Windows** and **Android** (with cross-play between both platforms).

When a room is full and all players ready up, GSD Lobby automatically configures each player's cabinet slot (`backupram`), applies network settings, and launches the game.

---

## Setup

### Windows

1. Download and extract the latest `*-windows-x64.zip` from the [Releases](../../releases) page. It bundles both `GSDLobby.exe` and the compatible **Play!** emulator (`Play.exe`).
2. Launch `Play.exe` once to create the `Play Data Files` folder under your `Documents` directory. While it is open, you can also configure your controls under **Options → Controller Manager...** using the mapping below, then close `Play.exe`:

   | Play! Button | In-Game Action |
   | :--- | :--- |
   | **Cross** | Beam *(Button 1)* |
   | **Circle** | Melee *(Button 2)* |
   | **Triangle** | Booster *(Button 3)* |
   | **Square** | Target Lock *(Button 4)* |

   *(Optional 2-button and 3-button combo bindings for Cross / Circle / Triangle / Square are also available in Controller Manager. Both D-pad and left analog stick work for movement.)*
3. Press `Win + R`, paste `shell:personal\Play Data Files\arcaderoms`, and press **Enter** to open the folder. Place the game files inside:
   - `gundzaft2.zip`
   - `gundzaft2\gsd1dvd0.chd`

> **Note:** Keep `GSDLobby.exe` and `Play.exe` together in the extracted folder.

### Android

1. Download and install the latest `*-android-arm64.apk` from the [Releases](../../releases) page (allow installing from unknown sources if prompted). It installs as **Play! GSD** with GSD Lobby built in and can be installed alongside standard **Play!**.
2. Place the game files in a folder on your device (for example, `Roms/arcaderoms/`):
   - `gundzaft2.zip`
   - `gundzaft2/gsd1dvd0.chd` *(or `gsd1dvd0.chd` directly in the same folder)*
3. Open **Play! GSD**, open the side menu (**☰**), tap **Add Folder**, and grant access to the folder containing your game files. *(You can also tap **Add Folder** directly inside the **Lobby** screen.)*
4. *(Android 13+)* Allow **Notifications** when prompted in the Lobby. **Play! GSD** shows an ongoing notification with your current room status so Android keeps your lobby connection alive while switching apps.
5. **Controls (Virtual Pad & Bluetooth/USB Controllers):**
   Both the on-screen virtual pad (8-way D-pad + left stick) and Bluetooth/USB gamepads & arcade sticks (D-pad / HAT and left-stick modes) are supported out of the box. You can toggle the on-screen overlay under **☰ → Settings → Show Virtual Pad**.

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

## Networking

GSD Lobby supports two connection modes per room—**Direct P2P** (**recommended** for lowest latency and best stability) and **Relay** (checked by default for zero-config play)—and supports **Windows ↔ Android cross-play** in both modes.

### Option 1: Direct P2P Mode (Recommended — Uncheck `Relay`)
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
No port forwarding is required. Uncheck **Relay** when creating the room:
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

### Option 2: Relay Mode (Checked by Default — No Setup Required)
**No port forwarding or VPN is required.** Use Relay mode on mobile data, behind **CGNAT** or a strict firewall, or whenever you cannot configure port forwarding.

- Leave the **Relay** checkbox checked when creating a room and leave **Your IP** blank.
- Works behind home routers, mobile networks, strict firewalls, and **CGNAT**, including multiple players on the same home network.
- All players in a `[Relay]` room connect outbound to the lobby's built-in UDP relay server, which opens a dedicated ephemeral UDP port for that room and forwards traffic only between players in the room.
- On Windows, if prompted by **Windows Defender Firewall** when `Play.exe` launches, allow access on both **Private** and **Public** networks.

> **Note:** Relay rooms share a limited number of concurrent server slots and add an extra network hop, so **Direct P2P (unchecking `Relay`) is recommended** whenever all players can port forward or are on the same LAN.

---

## How to Play

1. Launch **GSDLobby.exe** *(Windows)* or open **Play! GSD → ☰ → Lobby** *(Android)*. Your detected **Play!** version is shown under **Player**.
2. Enter your **Name**.
3. Leave **Your IP** blank (recommended for Relay mode and auto-detected public IP), or enter a custom `IP` / `IP:Port` for LAN or custom P2P ports.
4. Select your **Game**. Rooms are separate per game—you will only see rooms for the game you connect with.
5. Click **Connect**.
6. **Create or join a room:**
   - **Create:** Enter a room name, select **Players** (**2**, **3**, or **4**), **Dmg** (damage level **1**–**4**, default **2**), and **Time** (**120**, **150**, **180** default, or **210** seconds), uncheck **Relay** for **Direct P2P** *(recommended if all players have port forwarding or are on LAN)* or leave **Relay** checked for zero-config play, and click **Join / Create**. *(While you are the only player in your room, you can change **Players**, **Dmg**, or **Time** live without recreating it.)*
   - **Join:** Click an existing room from the list and click **Join / Create**.
7. Once the room is full, click **READY**.
8. When all players are ready, the game will launch automatically.

---

## Troubleshooting

- **Windows — `Play.exe not found`**: Make sure you extracted the entire release zip and kept `GSDLobby.exe` in the same folder as `Play.exe`.
- **Android — Missing ROM files**: Tap **Add Folder** (in the Lobby or side menu) and grant access to the folder containing `gundzaft2.zip` and `gundzaft2/gsd1dvd0.chd`.
- **Android — Disconnected when switching apps**: Allow **Notifications** for **Play! GSD** so its background lobby service stays active, and set battery usage to **Unrestricted** if your device aggressively kills background apps.
- **Android — Graphical glitches or black screen**: Open **☰ → Settings → Video Settings → GS Handler** and try switching between **Vulkan** and **OpenGL**.
- **`Outdated client` or `Outdated Play!` error**: Download the latest release zip *(Windows)* or APK *(Android)* from the [Releases](../../releases) page.
- **Stuck on network sync / cabinet link screen**: Make sure **Play!** is allowed through Windows Firewall. If using **Direct P2P**, verify **UDP 12460** (or `12461`–`12462`) is forwarded on every player's router—or switch the room to **Relay** mode.

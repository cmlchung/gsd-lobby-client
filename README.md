# GSD Lobby

Matchmaking lobby client for **Mobile Suit Gundam SEED Destiny: Rengou vs. Z.A.F.T. II** (`gundzaft2`) and **II Plus** (`gundzaft2p`) on the **Play!** emulator.

When a room is full and all players ready up, GSD Lobby automatically configures each player's cabinet slot (`backupram`), updates `config.xml`, and launches `Play.exe`.

---

## Setup

1. Download and unzip the latest **Play!** emulator (with online play support) from [this page](https://github.com/cmlchung/Play-/releases).
2. Launch `Play.exe` once and close it. This creates the `Play Data Files` folder under your `Documents` directory.
3. Press `Win + R`, paste `shell:personal\Play Data Files\arcaderoms`, and press **Enter** to open the folder. Place the game files for `gundzaft2` and/or `gundzaft2p` inside:
   - For **`gundzaft2`**:
     - `gundzaft2.zip`
     - `gundzaft2\gsd1dvd0.chd`
   - For **`gundzaft2p`**:
     - `gundzaft2p.zip`
     - `gundzaft2p\gsd1dvd0.chd`
4. Download and extract `GSDLobby.exe` from the [Releases](../../releases) page.
5. Place `GSDLobby.exe` in the **same folder as `Play.exe`**.

---

## Networking

GSD Lobby supports two connection modes per room: **Direct P2P** (**recommended** for lowest latency and best stability) and **Relay** (checked by default for zero-config play).

### Option 1: Direct P2P Mode (Recommended — Uncheck `Relay`)
Direct P2P connects players straight to each other without a relay hop, giving the **lowest latency**, avoiding shared relay capacity limits, and working great for both internet and LAN play.

To play Direct P2P over the internet, each player must forward **UDP port `12460`** (the default port) to their PC.

#### 1. Find your PC's local IP (for your router)
Your router needs to know which PC on your home network should receive incoming game traffic.
1. Open **Command Prompt** (`Win + R` → type `cmd` → Enter).
2. Run `ipconfig` and note your **IPv4 Address** (e.g., `192.168.1.50`).
   *(Do **not** enter this local IP into GSD Lobby for internet play—the lobby server automatically detects your public IP.)*

#### 2. Forward the port on your router
1. Open your router's settings (via its web admin page or mobile app).
2. Navigate to the **Port Forwarding** section.
3. Add a new rule:
   - **Protocol:** `UDP`
   - **External / Public Port:** `12460`
   - **Internal / Local Port:** `12460`
   - **Internal IP Address:** Your PC's IPv4 address from step 1
4. Save and apply the changes.

#### 3. Allow through Windows Firewall
If prompted by Windows Defender Firewall when `Play.exe` launches, allow access on both **Private** and **Public** networks.

#### Multiple Players on the Same Network (Direct P2P)

##### Case A: All players are on the same local network (LAN)
No port forwarding is required. Uncheck **Relay** when creating the room:
* Each player enters their own PC's **local IP** (e.g., `192.168.1.50`) in the **Your IP** field.

##### Case B: Multiple local players playing with remote players (Direct P2P)
If 2–3 players are on the **same home network** and playing Direct P2P with remote players over the internet, each local PC must use a separate UDP port (`12460`–`12462`):

1. Find your shared public IP (e.g., via [whatismyip.com](https://www.whatismyip.com/)).
2. Create a separate **UDP** port forwarding rule on your router for each local PC:

| Player | External Port | Internal Port | Internal IP | GSD Lobby **Your IP** Field |
| :--- | :--- | :--- | :--- | :--- |
| **PC 1** | `12460` | `12460` | PC 1's local IP | *(leave blank)* or `PublicIP:12460` |
| **PC 2** | `12461` | `12460` *(or `12461`)* | PC 2's local IP | `PublicIP:12461` |
| **PC 3** | `12462` | `12460` *(or `12462`)* | PC 3's local IP | `PublicIP:12462` |

> **Note:** If your router does not allow different external and internal ports, set the **Internal Port** to match the **External Port** (`12461`–`12462`) and set the same port in **Play!** under **Settings → Arcade USB Ethernet Listen Port**.

> **Virtual LAN Alternative:** If you cannot port forward but still want Direct P2P, you can play over a virtual LAN / VPN (such as OpenVPN, ZeroTier, or Radmin VPN) by entering your virtual LAN IP in the **Your IP** field.

---

### Option 2: Relay Mode (Checked by Default — No Setup Required)
**No port forwarding or VPN is required.** Use Relay mode if any player is behind **CGNAT**, a strict firewall, or cannot configure port forwarding.

- Leave the **Relay** checkbox checked when creating a room and leave **Your IP** blank.
- Works behind home routers, strict firewalls, and **CGNAT**, including multiple players on the same home network.
- All players in a `[Relay]` room connect outbound to the lobby's built-in UDP relay server, which opens a dedicated ephemeral UDP port for that room and forwards traffic only between players in the room.
- If prompted by **Windows Defender Firewall** when `Play.exe` launches, allow access on both **Private** and **Public** networks.

> **Note:** Relay rooms share a limited number of concurrent server slots and add an extra network hop, so **Direct P2P (unchecking `Relay`) is recommended** whenever all players can port forward or are on the same LAN.

---

## How to Play

1. Launch `GSDLobby.exe`. Your detected **Play!** version is shown under **Player**.
2. Enter your **Name**.
3. Leave **Your IP** blank (recommended for Relay mode and auto-detected public IP), or enter a custom `IP` / `IP:Port` for LAN or custom P2P ports.
4. Select your **Game** (`gundzaft2` or `gundzaft2p`). Rooms are separate per game—you will only see rooms for the game you connect with.
5. Click **Connect**.
6. **Create or join a room:**
   - **Create:** Enter a room name, select **Players** (**2**, **3**, or **4**), **Dmg** (damage level **1**–**4**, default **2**), and **Time** (**120**, **150**, **180** default, or **210** seconds), uncheck **Relay** for **Direct P2P** *(recommended if all players have port forwarding or are on LAN)* or leave **Relay** checked for zero-config play, and click **Join / Create**.
   - **Join:** Click an existing room from the list and click **Join / Create**.
7. Once the room is full, click **READY**.
8. When all players are ready, `Play.exe` will launch automatically.

---

## Troubleshooting

- **`Play.exe not found`**: Make sure `GSDLobby.exe` is in the exact same directory as `Play.exe`.
- **`Outdated Play!` error**: Download the latest compatible build from [Play- Releases](https://github.com/cmlchung/Play-/releases).
- **Stuck on network sync / cabinet link screen**: Make sure **Play!** is allowed through Windows Firewall. If using **Direct P2P**, verify **UDP 12460** (or `12461`–`12462`) is forwarded on every player's router—or switch the room to **Relay** mode.
- **Outdated client error**: Download the latest release of `GSDLobby.exe` from the [Releases](../../releases) page.

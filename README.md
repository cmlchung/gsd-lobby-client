# GSD Lobby

Matchmaking lobby client for **Mobile Suit Gundam SEED Destiny: Rengou vs. Z.A.F.T. II** (`gundzaft2`) on the **Play!** emulator.

When a room is full and all players ready up, GSD Lobby automatically configures each player's cabinet slot (`backupram`), updates `config.xml`, and launches `Play.exe`.

---

## Setup

1. Download and unzip the latest **Play!** emulator (with online play support) from [this page](https://github.com/cmlchung/Play-/releases).
2. Launch `Play.exe` once and close it. This creates the `Play Data Files` folder under your `Documents` directory.
3. Press `Win + R`, paste `shell:personal\Play Data Files\arcaderoms`, and press **Enter** to open the folder. Place the following game files inside:
   - `gundzaft2.zip`
   - `gundzaft2\gsd1dvd0.chd`
4. Download and extract `GSDLobby.exe` from the [Releases](../../releases) page.
5. Place `GSDLobby.exe` in the **same folder as `Play.exe`**.

---

## Network & Port Forwarding

To play over the internet, each player must forward **UDP port `12460`** (the default port) to their PC.

### 1. Find your PC's local IP (for your router)
Your router needs to know which PC on your home network should receive incoming game traffic.
1. Open **Command Prompt** (`Win + R` → type `cmd` → Enter).
2. Run `ipconfig` and note your **IPv4 Address** (e.g., `192.168.1.50`).
   *(Do **not** enter this local IP into GSD Lobby for remote play—the lobby server automatically detects your public IP.)*

### 2. Forward the port on your router
1. Open your router's settings (via its web admin page or mobile app).
2. Navigate to the **Port Forwarding** section.
3. Add a new rule:
   - **Protocol:** `UDP`
   - **External / Public Port:** `12460`
   - **Internal / Local Port:** `12460`
   - **Internal IP Address:** Your PC's IPv4 address from step 1
4. Save and apply the changes.

### 3. Allow through Windows Firewall
If prompted by Windows Defender Firewall when `Play.exe` launches, allow access on both **Private** and **Public** networks.

---

### Multiple Players on the Same Network

#### Case A: All players are on the same local network (LAN)
No port forwarding is required.
* Each player enters their own PC's **local IP** (e.g., `192.168.1.50`) in the **Your IP** field.

#### Case B: Multiple local players playing with remote players
If 2–3 players are on the **same home network** and playing with remote players over the internet, each local PC must use a separate UDP port (`12460`–`12462`):

1. Find your shared public IP (e.g., via [whatismyip.com](https://www.whatismyip.com/)).
2. Create a separate **UDP** port forwarding rule on your router for each local PC:

| Player | External Port | Internal Port | Internal IP | GSD Lobby **Your IP** Field |
| :--- | :--- | :--- | :--- | :--- |
| **PC 1** | `12460` | `12460` | PC 1's local IP | *(leave blank)* or `PublicIP:12460` |
| **PC 2** | `12461` | `12460` *(or `12461`)* | PC 2's local IP | `PublicIP:12461` |
| **PC 3** | `12462` | `12460` *(or `12462`)* | PC 3's local IP | `PublicIP:12462` |

> **Note:** If your router does not allow different external and internal ports, set the **Internal Port** to match the **External Port** (`12461`–`12462`) and set the same port in **Play!** under **Settings → Arcade USB Ethernet Listen Port**.

> **Behind CGNAT / Cannot Port Forward?**
> You can play over a VPN / virtual LAN (such as OpenVPN, ZeroTier, or Radmin VPN) by entering your virtual LAN IP in the **Your IP** field.

---

## How to Play

1. Launch `GSDLobby.exe`.
2. Enter your **Name**.
3. Leave **Your IP** blank to auto-detect your public IP (uses port `12460`), or enter a custom `IP` / `IP:Port`.
4. Click **Connect**.
5. **Create or join a room:**
   - **Create:** Enter a room name, select the number of players (**2**, **3**, or **4**), and click **Join / Create**.
   - **Join:** Click an existing room from the list and click **Join / Create**.
6. Once the room is full, click **READY**.
7. When all players are ready, `Play.exe` will launch automatically.

---

## Troubleshooting

- **`Play.exe not found`**: Make sure `GSDLobby.exe` is in the exact same directory as `Play.exe`.
- **Stuck on network sync / cabinet link screen**: Verify that **UDP 12460** (or `12461`–`12462` for additional local PCs) is forwarded on every player's router and not blocked by Windows Firewall.
- **Version mismatch error**: Download the latest release of `GSDLobby.exe` from the Releases page.
import collections
import ctypes
from ctypes import wintypes
import errno
import hashlib
import ipaddress
import json
import os
import random
import re
import select
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox
import webbrowser
import xml.etree.ElementTree as ET
import zipfile

import socketio

APP_VERSION = "1.0.12-beta.1"


def install_websocket_ssl_lock():
    """Serialize recv/send on ssl.SSLSocket in websocket-client.

    python-engineio runs _read_loop_websocket and _write_loop concurrently on
    the same websocket-client WebSocket. OpenSSL 3.x SSLSocket is not
    thread-safe for simultaneous SSL_read + SSL_write, causing sporadic
    'Connection to remote host was lost' drops (notably during rtt_ping ACKs).
    """
    try:
        import websocket._core as wc
        from websocket._exceptions import (
            WebSocketConnectionClosedException,
            WebSocketTimeoutException,
        )
    except Exception:
        return

    if getattr(wc.WebSocket, "_gsd_ssl_lock_patched", False):
        return

    orig_recv = wc.WebSocket._recv
    orig_send = wc.WebSocket._send

    def _get_lock(ws):
        lock = getattr(ws, "_gsd_ssl_io_lock", None)
        if lock is None:
            lock = threading.Lock()
            ws._gsd_ssl_io_lock = lock
        return lock

    def _safe_recv(self, bufsize):
        sock = self.sock
        if not isinstance(sock, ssl.SSLSocket):
            return orig_recv(self, bufsize)
        lock = _get_lock(self)
        try:
            timeout = sock.gettimeout()
        except OSError:
            raise WebSocketConnectionClosedException("socket is already closed.")
        deadline = (time.monotonic() + timeout) if timeout is not None else None
        while True:
            with lock:
                if self.sock is not sock or not self.sock:
                    raise WebSocketConnectionClosedException("socket is already closed.")
                try:
                    if sock.pending() > 0:
                        data = sock.recv(bufsize)
                        if not data:
                            raise WebSocketConnectionClosedException("Connection to remote host was lost.")
                        return data
                except ssl.SSLEOFError:
                    raise WebSocketConnectionClosedException("Connection to remote host was lost.")
                except OSError:
                    raise WebSocketConnectionClosedException("socket is already closed.")

            wait = 0.02
            if deadline is not None:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise WebSocketTimeoutException("Connection timed out")
                wait = min(wait, rem)

            try:
                readable, _, _ = select.select([sock], [], [], wait)
            except (OSError, ValueError):
                raise WebSocketConnectionClosedException("socket is already closed.")
            if not readable:
                continue

            with lock:
                if self.sock is not sock or not self.sock:
                    raise WebSocketConnectionClosedException("socket is already closed.")
                try:
                    prev_timeout = sock.gettimeout()
                except OSError:
                    raise WebSocketConnectionClosedException("socket is already closed.")
                try:
                    sock.settimeout(0.0)
                    data = sock.recv(bufsize)
                except (ssl.SSLWantReadError, ssl.SSLWantWriteError, BlockingIOError):
                    continue
                except ssl.SSLEOFError:
                    raise WebSocketConnectionClosedException("Connection to remote host was lost.")
                except OSError as exc:
                    if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                        continue
                    raise
                finally:
                    try:
                        sock.settimeout(prev_timeout)
                    except OSError:
                        pass
                if not data:
                    raise WebSocketConnectionClosedException("Connection to remote host was lost.")
                return data

    def _safe_send(self, data):
        sock = self.sock
        if not isinstance(sock, ssl.SSLSocket):
            return orig_send(self, data)
        with _get_lock(self):
            return orig_send(self, data)

    wc.WebSocket._recv = _safe_recv
    wc.WebSocket._send = _safe_send
    wc.WebSocket._gsd_ssl_lock_patched = True


install_websocket_ssl_lock()


def resource_path(relative_path: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.abspath("."))
    return os.path.join(base, relative_path)


def load_build_config() -> tuple[str, str]:
    cfg_path = resource_path("build_config.json")
    data = {}
    if os.path.isfile(cfg_path):
        with open(cfg_path, "r", encoding="utf-8") as f:
            data = json.load(f)

    server_url = data.get("SERVER_URL") or os.environ.get("SERVER_URL", "")
    lobby_secret = data.get("LOBBY_SECRET") or os.environ.get("LOBBY_SECRET", "")

    if not server_url or not lobby_secret:
        raise RuntimeError("Missing SERVER_URL or LOBBY_SECRET configuration.")

    return server_url, lobby_secret


SERVER_URL, LOBBY_SECRET = load_build_config()


def get_documents_dir() -> str:
    if os.name == "nt":
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        # CSIDL_PERSONAL (5) resolves the actual Documents path, including OneDrive
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return buf.value
    return os.path.join(os.path.expanduser("~"), "Documents")


PLAY_DATA_DIR = os.path.join(get_documents_dir(), "Play Data Files")
CONFIG_XML = os.path.join(PLAY_DATA_DIR, "config.xml")
ARCADE_SAVES_DIR = os.path.join(PLAY_DATA_DIR, "arcadesaves")
ARCADE_ROMS_DIR = os.path.join(PLAY_DATA_DIR, "arcaderoms")
SUPPORTED_GAMES = ("gundzaft2", "gundzaft2p", "gundzaft2pf")
HASHED_GAMES = frozenset(("gundzaft2p", "gundzaft2pf"))
DEFAULT_GAME = "gundzaft2"
DONGLE_FILENAME = "gsd1vera.ic002"
CHD_FILENAME = "gsd1dvd0.chd"
DAMAGE_LEVELS = (1, 2, 3, 4)
DEFAULT_DAMAGE_LEVEL = 2
TIMER_OPTIONS = (120, 150, 180, 210)
DEFAULT_TIMER = 180

BACKUPRAM_DAMAGE_OFFSET = 0x160C
BACKUPRAM_TIMER_OFFSET = 0x1610
BACKUPRAM_TIMER_VALUES = {120: 0, 150: 1, 180: 2, 210: 3}

P2P_DEFAULT_PORT = 12460
P2P_MAX_NODES = 4
P2P_PROBE_MAGIC = b"GSDP"
P2P_PKT_PING = 1
P2P_PKT_PONG = 2
P2P_PKT_STRUCT = struct.Struct("<4sBBHQ")
P2P_SAMPLE_WINDOW = 5
P2P_PROBE_INTERVAL_S = 1.5
P2P_UNREACHABLE_AFTER_S = 4.5

# Same directory as the .exe (or script)
APP_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.abspath(".")
PLAY_EXE = os.path.join(APP_DIR, "Play.exe")


def validate_game_id(game_id: str) -> str:
    if not isinstance(game_id, str) or game_id not in SUPPORTED_GAMES:
        raise ValueError(f"Unsupported game: {game_id}")
    return game_id


def get_required_rom_files(game_id: str) -> tuple[str, ...]:
    validate_game_id(game_id)
    return (
        f"{game_id}.zip",
        os.path.join(game_id, CHD_FILENAME),
    )


def get_missing_rom_files(game_id: str) -> list[str]:
    return [
        rel_path
        for rel_path in get_required_rom_files(game_id)
        if not os.path.isfile(os.path.join(ARCADE_ROMS_DIR, rel_path))
    ]


def get_installed_games() -> list[str]:
    return [game_id for game_id in SUPPORTED_GAMES if not get_missing_rom_files(game_id)]


def uses_rom_hash(game_id: str) -> bool:
    return game_id in HASHED_GAMES


def read_chd_digest(chd_path: str) -> bytes:
    with open(chd_path, "rb") as f:
        header = f.read(124)

    if len(header) < 76 or header[:8] != b"MComprHD":
        raise ValueError(f"Invalid CHD file header: {chd_path}")

    length, version = struct.unpack(">II", header[8:16])
    expected_lengths = {1: 76, 2: 80, 3: 120, 4: 108, 5: 124}
    if version not in expected_lengths or length != expected_lengths[version] or len(header) < length:
        raise ValueError(f"Unsupported or truncated CHD header (v{version}, len={length}): {chd_path}")

    if version == 5:
        digest = header[64:84]  # rawsha1 (uncompressed disc data)
        if not any(digest):
            digest = header[84:104]  # sha1 (raw + meta fallback)
    elif version == 4:
        digest = header[88:108]  # rawsha1
        if not any(digest):
            digest = header[48:68]  # sha1 fallback
    elif version == 3:
        digest = header[80:100]  # sha1 (raw data)
    else:
        digest = header[44:60]  # V1/V2 md5

    if not any(digest):
        raise ValueError(f"CHD header contains an empty checksum: {chd_path}")
    return digest


def read_dongle_digest(zip_path: str) -> bytes:
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            target_info = None
            for info in zf.infolist():
                if info.is_dir():
                    continue
                basename = info.filename.replace("\\", "/").rsplit("/", 1)[-1].lower()
                if basename == DONGLE_FILENAME:
                    target_info = info
                    break
            if target_info is None:
                raise ValueError(f"Missing {DONGLE_FILENAME} inside {os.path.basename(zip_path)}")

            h = hashlib.sha256()
            with zf.open(target_info, "r") as member:
                while True:
                    chunk = member.read(65536)
                    if not chunk:
                        break
                    h.update(chunk)
            return h.digest()
    except zipfile.BadZipFile as e:
        raise ValueError(f"Corrupt ROM archive {os.path.basename(zip_path)}: {e}") from e


def compute_rom_hash(game_id: str, roms_dir: str = ARCADE_ROMS_DIR) -> str:
    validate_game_id(game_id)
    zip_path = os.path.join(roms_dir, f"{game_id}.zip")
    chd_path = os.path.join(roms_dir, game_id, CHD_FILENAME)
    chd_digest = read_chd_digest(chd_path)
    dongle_digest = read_dongle_digest(zip_path)

    h = hashlib.sha256()
    h.update(b"chd:")
    h.update(chd_digest)
    h.update(b"|dongle:")
    h.update(dongle_digest)
    return h.hexdigest()[:8]


def get_rom_hash_safe(game_id: str, roms_dir: str = ARCADE_ROMS_DIR) -> str | None:
    try:
        return compute_rom_hash(game_id, roms_dir=roms_dir)
    except Exception:
        return None


def get_play_version(exe_path: str = PLAY_EXE) -> str:
    if os.name != "nt" or not os.path.isfile(exe_path):
        return "unknown"
    try:
        ver_dll = ctypes.WinDLL("version", use_last_error=True)
        ver_dll.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        ver_dll.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        ver_dll.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
        ver_dll.GetFileVersionInfoW.restype = wintypes.BOOL
        ver_dll.VerQueryValueW.argtypes = [
            wintypes.LPCVOID,
            wintypes.LPCWSTR,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.UINT),
        ]
        ver_dll.VerQueryValueW.restype = wintypes.BOOL

        size = ver_dll.GetFileVersionInfoSizeW(exe_path, None)
        if not size:
            return "unknown"
        buf = ctypes.create_string_buffer(size)
        if not ver_dll.GetFileVersionInfoW(exe_path, 0, size, buf):
            return "unknown"

        trans_ptr = ctypes.c_void_p()
        trans_len = wintypes.UINT()
        lang_cp = "040904b0"
        if (
            ver_dll.VerQueryValueW(buf, r"\VarFileInfo\Translation", ctypes.byref(trans_ptr), ctypes.byref(trans_len))
            and trans_len.value >= 4
        ):
            lang, cp = ctypes.cast(trans_ptr, ctypes.POINTER(wintypes.WORD * 2)).contents
            lang_cp = f"{lang:04x}{cp:04x}"

        for field in ("ProductVersion", "FileVersion"):
            val_ptr = ctypes.c_void_p()
            val_len = wintypes.UINT()
            sub_block = f"\\StringFileInfo\\{lang_cp}\\{field}"
            if ver_dll.VerQueryValueW(buf, sub_block, ctypes.byref(val_ptr), ctypes.byref(val_len)) and val_len.value:
                ver = ctypes.wstring_at(val_ptr).strip()
                if ver:
                    return ver
    except Exception:
        pass
    return "unknown"


def validate_ip_or_ip_port(entry: str):
    try:
        ipaddress.ip_address(entry)
        return
    except ValueError:
        pass

    if ":" not in entry:
        raise ValueError(f"Invalid IP or IP:Port: {entry}")

    ip_part, port_part = entry.rsplit(":", 1)
    ipaddress.ip_address(ip_part.strip("[]"))
    if not port_part.isdigit():
        raise ValueError(f"Invalid port: {port_part}")
    port = int(port_part)
    if not (1 <= port <= 65535):
        raise ValueError(f"Invalid port: {port_part}")


def validate_targets(targets: str):
    if not isinstance(targets, str) or not targets:
        raise ValueError("Invalid targets: empty")
    for entry in targets.split(","):
        validate_ip_or_ip_port(entry)


def parse_target_host_port(entry: str) -> tuple[str, int | None]:
    cleaned = str(entry or "").strip()
    try:
        ipaddress.ip_address(cleaned)
        return cleaned, None
    except ValueError:
        pass
    if ":" not in cleaned:
        return cleaned, None
    host_part, port_part = cleaned.rsplit(":", 1)
    host = host_part.strip("[]")
    if port_part.isdigit():
        port = int(port_part)
        if 1 <= port <= 65535:
            return host, port
    return host, None


def read_configured_eth_port() -> int:
    try:
        if not os.path.exists(CONFIG_XML):
            return 0
        tree = ET.parse(CONFIG_XML)
        pref = tree.getroot().find("./Preference[@Name='ps2.arcade.ethernet.port']")
        if pref is not None and pref.get("Value"):
            val = int(pref.get("Value"))
            if 1 <= val <= 65535:
                return val
    except Exception:
        pass
    return 0


class P2PProber:
    """Direct UDP peer prober active while in a Direct P2P room (closed before Play.exe launches)."""

    def __init__(self, on_update):
        self._on_update = on_update
        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._wakeup_evt = threading.Event()
        self._sock: socket.socket | None = None
        self._local_port = 0
        self._rx_thread: threading.Thread | None = None
        self._tx_thread: threading.Thread | None = None
        self._room_id: str | None = None
        self._self_slot: int | None = None
        self._peers: dict[str, dict] = {}
        self._inflight: dict[tuple[int, int], tuple[str, float]] = {}
        self._seq = 0
        self._last_reported: dict[str, tuple[str, int | None]] = {}

    def _bind_socket(self, preferred_port: int | None) -> tuple[socket.socket, int]:
        candidates = []
        if preferred_port and 1 <= preferred_port <= 65535:
            candidates.append(preferred_port)
        cfg_port = read_configured_eth_port()
        if cfg_port and cfg_port not in candidates:
            candidates.append(cfg_port)
        for offset in range(P2P_MAX_NODES):
            p = P2P_DEFAULT_PORT + offset
            if p not in candidates:
                candidates.append(p)
        candidates.append(0)

        last_err = None
        for port in candidates:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.bind(("0.0.0.0", port))
                s.settimeout(0.2)
                return s, s.getsockname()[1]
            except OSError as e:
                last_err = e
                try:
                    s.close()
                except OSError:
                    pass
        raise OSError(f"Failed to bind P2P probe socket: {last_err}")

    def start_or_update(self, room_id: str, self_slot: int, self_target: str, peers: list[dict]):
        _, target_port = parse_target_host_port(self_target)
        need_rebind = False
        with self._lock:
            if self._sock is None or self._room_id != room_id:
                need_rebind = True
            elif target_port and target_port != self._local_port:
                need_rebind = True

        if need_rebind:
            self.stop()
            try:
                sock, bound_port = self._bind_socket(target_port)
            except OSError:
                return
            with self._lock:
                self._stop_evt.clear()
                self._wakeup_evt.clear()
                self._sock = sock
                self._local_port = bound_port
                self._room_id = room_id
                self._self_slot = self_slot
                self._peers = {}
                self._inflight = {}
                self._last_reported = {}

        with self._lock:
            self._room_id = room_id
            self._self_slot = self_slot
            new_peers: dict[str, dict] = {}
            for p in peers:
                pid = str(p.get("id") or "")
                slot = p.get("slot")
                target = str(p.get("target") or "").strip()
                if not pid or not isinstance(slot, int) or not target:
                    continue
                host, port = parse_target_host_port(target)
                prev = self._peers.get(pid)
                if prev and prev["host"] == host and prev["port"] == port:
                    prev["slot"] = slot
                    new_peers[pid] = prev
                else:
                    new_peers[pid] = {
                        "id": pid,
                        "slot": slot,
                        "host": host,
                        "port": port,
                        "samples": collections.deque(maxlen=P2P_SAMPLE_WINDOW),
                        "rtt_ms": None,
                        "rtt_p75_ms": None,
                        "sent_count": 0,
                        "last_pong": 0.0,
                        "status": "probing",
                    }
            self._peers = new_peers
            self._wakeup_evt.set()

            if self._rx_thread is None or not self._rx_thread.is_alive():
                self._rx_thread = threading.Thread(target=self._rx_loop, daemon=True)
                self._rx_thread.start()
            if self._tx_thread is None or not self._tx_thread.is_alive():
                self._tx_thread = threading.Thread(target=self._tx_loop, daemon=True)
                self._tx_thread.start()

        self._emit_if_changed(force=True)

    def stop(self):
        self._stop_evt.set()
        self._wakeup_evt.set()
        with self._lock:
            sock = self._sock
            self._sock = None
            self._local_port = 0
            self._room_id = None
            self._self_slot = None
            self._peers = {}
            self._inflight = {}
            self._last_reported = {}
            rx = self._rx_thread
            tx = self._tx_thread
            self._rx_thread = None
            self._tx_thread = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        for th in (rx, tx):
            if th is not None and th.is_alive() and th is not threading.current_thread():
                th.join(timeout=0.3)

    def _peer_destinations(self, host: str, port: int | None, local_port: int) -> list[tuple[str, int]]:
        if port is not None:
            return [(host, port)]
        if host == "127.0.0.1":
            return [
                (host, P2P_DEFAULT_PORT + off)
                for off in range(P2P_MAX_NODES)
                if (P2P_DEFAULT_PORT + off) != local_port
            ]
        return [(host, P2P_DEFAULT_PORT)]

    def _send_pings(self):
        now = time.monotonic()
        with self._lock:
            sock = self._sock
            local_port = self._local_port
            if sock is None or not self._peers:
                return
            # Prune stale inflight entries (>5s)
            stale_keys = [k for k, (_, ts) in self._inflight.items() if now - ts > 5.0]
            for k in stale_keys:
                del self._inflight[k]

            to_send = []
            for pid, peer in self._peers.items():
                self._seq = (self._seq + 1) & 0xFFFF
                token = random.getrandbits(64)
                pkt = P2P_PKT_STRUCT.pack(P2P_PROBE_MAGIC, P2P_PKT_PING, 1, self._seq, token)
                self._inflight[(self._seq, token)] = (pid, now)
                peer["sent_count"] += 1
                if peer["sent_count"] >= 3 and (
                    peer["last_pong"] == 0.0 or (now - peer["last_pong"]) > P2P_UNREACHABLE_AFTER_S
                ):
                    peer["status"] = "unreachable"
                    peer["rtt_ms"] = None
                    peer["rtt_p75_ms"] = None
                    peer["samples"].clear()
                for dst in self._peer_destinations(peer["host"], peer["port"], local_port):
                    to_send.append((pkt, dst))

        for pkt, dst in to_send:
            try:
                sock.sendto(pkt, dst)
            except OSError:
                pass

    def _tx_loop(self):
        # Quick initial burst so P2P pings appear within <0.5s of joining
        for wait_s in (0.05, 0.35):
            if self._stop_evt.wait(wait_s):
                return
            self._send_pings()
            self._emit_if_changed()

        while not self._stop_evt.is_set():
            self._wakeup_evt.wait(P2P_PROBE_INTERVAL_S)
            self._wakeup_evt.clear()
            if self._stop_evt.is_set():
                return
            self._send_pings()
            self._emit_if_changed()

    def _rx_loop(self):
        while not self._stop_evt.is_set():
            with self._lock:
                sock = self._sock
            if sock is None:
                return
            try:
                data, src_addr = sock.recvfrom(256)
            except socket.timeout:
                continue
            except OSError:
                return

            if len(data) != P2P_PKT_STRUCT.size:
                continue
            magic, pkt_type, ver, seq, token = P2P_PKT_STRUCT.unpack(data)
            if magic != P2P_PROBE_MAGIC or ver != 1:
                continue

            if pkt_type == P2P_PKT_PING:
                reply = P2P_PKT_STRUCT.pack(P2P_PROBE_MAGIC, P2P_PKT_PONG, 1, seq, token)
                try:
                    sock.sendto(reply, src_addr)
                except OSError:
                    pass
            elif pkt_type == P2P_PKT_PONG:
                now = time.monotonic()
                updated = False
                with self._lock:
                    info = self._inflight.pop((seq, token), None)
                    if info is not None:
                        pid, sent_at = info
                        peer = self._peers.get(pid)
                        if peer is not None:
                            rtt_ms = max(0.0, (now - sent_at) * 1000.0)
                            peer["samples"].append(rtt_ms)
                            ordered = sorted(peer["samples"])
                            median = ordered[len(ordered) // 2]
                            p75 = ordered[min(len(ordered) - 1, int((len(ordered) - 1) * 0.75))]
                            peer["rtt_ms"] = int(round(median))
                            peer["rtt_p75_ms"] = int(round(p75))
                            peer["last_pong"] = now
                            peer["status"] = "ok"
                            updated = True
                if updated:
                    self._emit_if_changed()

    def _emit_if_changed(self, force: bool = False):
        with self._lock:
            room_id = self._room_id
            if not room_id:
                return
            changed = force
            by_slot: dict[int, dict] = {}
            report_by_id: dict[str, dict | None] = {}
            next_reported: dict[str, tuple[str, int | None]] = {}

            for pid, peer in self._peers.items():
                status = peer["status"]
                rtt_ms = peer["rtt_ms"]
                rtt_p75 = peer["rtt_p75_ms"]
                by_slot[peer["slot"]] = {"status": status, "rttMs": rtt_ms}
                report_by_id[pid] = {"rttMs": rtt_ms, "rttP75Ms": rtt_p75} if status == "ok" and rtt_ms is not None else None
                next_reported[pid] = (status, rtt_ms)

                prev = self._last_reported.get(pid)
                if prev is None or prev[0] != status:
                    changed = True
                elif (prev[1] is None) != (rtt_ms is None):
                    changed = True
                elif prev[1] is not None and rtt_ms is not None and abs(prev[1] - rtt_ms) >= 5:
                    changed = True

            if set(next_reported.keys()) != set(self._last_reported.keys()):
                changed = True

            if not changed:
                return
            self._last_reported = next_reported

        self._on_update(room_id, by_slot, report_by_id)


def copy_backupram(
    slot: int,
    room_size: int,
    game_id: str = DEFAULT_GAME,
    damage_level: int = DEFAULT_DAMAGE_LEVEL,
    timer: int = DEFAULT_TIMER,
):
    validate_game_id(game_id)
    if type(room_size) is not int or room_size not in (2, 3, 4):
        raise ValueError(f"Invalid room size: {room_size}")
    if type(slot) is not int or not (1 <= slot <= room_size):
        raise ValueError(f"Invalid slot {slot} for {room_size}p room")
    if type(damage_level) is not int or damage_level not in DAMAGE_LEVELS:
        raise ValueError(f"Invalid damage level: {damage_level}")
    if type(timer) is not int or timer not in BACKUPRAM_TIMER_VALUES:
        raise ValueError(f"Invalid timer: {timer}")
    src = resource_path(os.path.join("backupram", f"{room_size}p", f"{game_id}.backupram.p{slot}"))
    if not os.path.exists(src) and game_id != DEFAULT_GAME:
        src = resource_path(os.path.join("backupram", f"{room_size}p", f"{DEFAULT_GAME}.backupram.p{slot}"))
    if not os.path.exists(src):
        raise FileNotFoundError(f"Missing backupram file: {src}")
    with open(src, "rb") as f:
        data = bytearray(f.read())
    if len(data) <= max(BACKUPRAM_DAMAGE_OFFSET, BACKUPRAM_TIMER_OFFSET):
        raise ValueError(f"Invalid backupram file size ({len(data)} bytes): {src}")
    data[BACKUPRAM_DAMAGE_OFFSET] = damage_level - 1
    data[BACKUPRAM_TIMER_OFFSET] = BACKUPRAM_TIMER_VALUES[timer]
    dest = os.path.join(ARCADE_SAVES_DIR, f"{game_id}.backupram")
    os.makedirs(ARCADE_SAVES_DIR, exist_ok=True)
    with open(dest, "wb") as f:
        f.write(data)


def set_preference(root: ET.Element, name: str, pref_type: str, value: str):
    pref = root.find(f"./Preference[@Name='{name}']")
    if pref is not None:
        pref.set("Type", pref_type)
        pref.set("Value", value)
    else:
        ET.SubElement(
            root,
            "Preference",
            {
                "Name": name,
                "Type": pref_type,
                "Value": value,
            },
        )


def sanitize_delay_steps(raw_steps) -> str | None:
    if not isinstance(raw_steps, str):
        return None
    cleaned = []
    for part in raw_steps.split(","):
        part = part.strip()
        if not part:
            continue
        pieces = part.split(":")
        if len(pieces) != 2 or not pieces[0].isdigit() or not pieces[1].isdigit():
            return None
        rtt = int(pieces[0])
        delay = int(pieces[1])
        if rtt > 5000 or delay < 2 or delay > 24:
            return None
        cleaned.append(f"{rtt}:{delay}")
    return ",".join(cleaned)


def update_config_xml(
    targets: str,
    lockstep_delay: int = 0,
    rollback_frames: int | None = None,
    delay_steps: str | None = None,
):
    if os.path.exists(CONFIG_XML):
        tree = ET.parse(CONFIG_XML)
        root = tree.getroot()
    else:
        os.makedirs(os.path.dirname(CONFIG_XML), exist_ok=True)
        root = ET.Element("Config")
        tree = ET.ElementTree(root)

    safe_delay = max(0, min(24, int(lockstep_delay))) if isinstance(lockstep_delay, int) and not isinstance(lockstep_delay, bool) else 0
    set_preference(root, "ps2.arcade.ethernet.target", "string", targets)
    set_preference(root, "ps2.arcade.lockstep.delay", "integer", str(safe_delay))
    if isinstance(rollback_frames, int) and not isinstance(rollback_frames, bool):
        safe_rb = max(0, min(8, int(rollback_frames)))
        set_preference(root, "ps2.arcade.rollback.frames", "integer", str(safe_rb))
    if delay_steps is not None:
        set_preference(root, "ps2.arcade.lockstep.steps", "string", delay_steps)
    set_preference(root, "ui.pausewhenfocuslost", "boolean", "false")

    ET.indent(tree, space="\t")
    tree.write(CONFIG_XML, encoding="utf-8", xml_declaration=False)


def launch_play(
    slot: int,
    targets: str,
    room_size: int | None = None,
    game_id: str = DEFAULT_GAME,
    damage_level: int = DEFAULT_DAMAGE_LEVEL,
    timer: int = DEFAULT_TIMER,
    lockstep_delay: int = 0,
    rollback_frames: int | None = None,
    delay_steps: str | None = None,
):
    validate_game_id(game_id)
    validate_targets(targets)
    missing_roms = get_missing_rom_files(game_id)
    if missing_roms:
        missing_list = "\n".join(f"- {f}" for f in missing_roms)
        raise FileNotFoundError(
            f"Missing required files for {game_id} in:\n{ARCADE_ROMS_DIR}\n\n{missing_list}"
        )
    if room_size is None:
        room_size = len(targets.split(",")) + 1
    copy_backupram(slot, room_size, game_id, damage_level=damage_level, timer=timer)
    update_config_xml(
        targets,
        lockstep_delay=lockstep_delay,
        rollback_frames=rollback_frames,
        delay_steps=delay_steps,
    )
    subprocess.Popen(
        [PLAY_EXE, "--arcade", game_id],
        cwd=APP_DIR,
    )


class LobbyApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(f"GSD Lobby v{APP_VERSION}")
        self.root.geometry("560x635")
        self.root.resizable(False, False)

        self.sio = socketio.Client(reconnection=True)
        self.current_room = None
        self.connected_game = None
        self.rom_hash = None
        self.rooms_data = []
        self.play_version = get_play_version()
        self._last_connect_error = None
        self.p2p_self_slot: int | None = None
        self.p2p_peer_status: dict[int, dict] = {}
        self.p2p_prober = P2PProber(self._on_p2p_probe_update)

        self._build_ui()
        self._bind_socket_events()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_ui(self):
        # --- Status Bar (packed first so it is never cropped when room details grow) ---
        status_bar = tk.Frame(self.root, relief="sunken", bd=1)
        status_bar.pack(fill="x", side="bottom")

        self.status_var = tk.StringVar(value="Disconnected")
        tk.Label(status_bar, textvariable=self.status_var, anchor="w").pack(
            side="left", fill="x", expand=True, padx=4
        )

        self.online_var = tk.StringVar(value="")
        tk.Label(status_bar, textvariable=self.online_var, anchor="e").pack(
            side="right", padx=6
        )

        # --- Player / Connection Frame ---
        cfg = tk.LabelFrame(self.root, text="Player", padx=8, pady=6)
        cfg.pack(fill="x", padx=10, pady=(10, 5))

        self.name_var = tk.StringVar(value="Player")
        self.ip_var = tk.StringVar(value="")

        tk.Label(cfg, text="Name:").grid(row=0, column=0, sticky="w")
        self.name_entry = tk.Entry(cfg, textvariable=self.name_var, width=42)
        self.name_entry.grid(row=0, column=1, padx=4, pady=2)

        tk.Label(cfg, text="Your IP:").grid(row=1, column=0, sticky="w")
        self.ip_entry = tk.Entry(cfg, textvariable=self.ip_var, width=42)
        self.ip_entry.grid(row=1, column=1, padx=4, pady=2)
        tk.Label(cfg, text="(blank = auto)", fg="gray").grid(row=1, column=2, sticky="w")

        tk.Label(cfg, text="Game:").grid(row=2, column=0, sticky="w")
        installed_games = get_installed_games()
        default_game = installed_games[0] if installed_games else DEFAULT_GAME
        self.game_var = tk.StringVar(value=default_game)
        game_row = tk.Frame(cfg)
        game_row.grid(row=2, column=1, columnspan=2, sticky="w", padx=4, pady=2)
        self.game_menu = tk.OptionMenu(game_row, self.game_var, *SUPPORTED_GAMES)
        self.game_menu.config(width=12)
        self.game_menu.pack(side="left")

        self.rom_hash_var = tk.StringVar(value="")
        tk.Label(game_row, textvariable=self.rom_hash_var, fg="gray", font=("Consolas", 9)).pack(
            side="left", padx=(8, 0)
        )
        self.game_var.trace_add("write", lambda *_: self._refresh_rom_hash_preview())
        self._refresh_rom_hash_preview()

        self.play_ver_var = tk.StringVar(value=self.play_version)
        tk.Label(cfg, text="Play!:").grid(row=3, column=0, sticky="w")
        tk.Label(cfg, textvariable=self.play_ver_var, anchor="w", font=("Consolas", 9)).grid(
            row=3, column=1, columnspan=2, sticky="w", padx=4, pady=2
        )

        self.conn_btn = tk.Button(cfg, text="Connect", command=self.toggle_connect)
        self.conn_btn.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(6, 2))

        # --- Rooms Frame ---
        self.rooms_frame = tk.LabelFrame(self.root, text="Lobby Rooms", padx=8, pady=6)
        self.rooms_frame.pack(fill="both", expand=True, padx=10, pady=5)
        rm = self.rooms_frame

        self.rooms_list = tk.Listbox(rm, height=8, font=("Consolas", 10))
        self.rooms_list.pack(fill="x", pady=(0, 6))
        self.rooms_list.bind("<<ListboxSelect>>", self.on_select_room)

        join_bar = tk.Frame(rm)
        join_bar.pack(fill="x", pady=2)
        tk.Label(join_bar, text="Room:").pack(side="left")
        self.room_var = tk.StringVar(value="Room 1")
        tk.Entry(join_bar, textvariable=self.room_var, width=14).pack(side="left", padx=4)

        tk.Label(join_bar, text="Players:").pack(side="left", padx=(4, 0))
        self.max_players_var = tk.StringVar(value="4")
        self.max_players_menu = tk.OptionMenu(join_bar, self.max_players_var, "2", "3", "4")
        self.max_players_menu.config(width=2)
        self.max_players_menu.pack(side="left", padx=2)

        tk.Label(join_bar, text="Dmg:").pack(side="left", padx=(6, 0))
        self.damage_var = tk.StringVar(value=str(DEFAULT_DAMAGE_LEVEL))
        self.damage_menu = tk.OptionMenu(join_bar, self.damage_var, *(str(d) for d in DAMAGE_LEVELS))
        self.damage_menu.config(width=2)
        self.damage_menu.pack(side="left", padx=2)

        tk.Label(join_bar, text="Time:").pack(side="left", padx=(6, 0))
        self.timer_var = tk.StringVar(value=str(DEFAULT_TIMER))
        self.timer_menu = tk.OptionMenu(join_bar, self.timer_var, *(str(t) for t in TIMER_OPTIONS))
        self.timer_menu.config(width=4)
        self.timer_menu.pack(side="left", padx=2)

        action_bar = tk.Frame(rm)
        action_bar.pack(fill="x", pady=2)
        self.use_relay_var = tk.BooleanVar(value=True)
        self.relay_check = tk.Checkbutton(action_bar, text="Relay", variable=self.use_relay_var)
        self.relay_check.pack(side="left", padx=(0, 6))

        self.join_btn = tk.Button(action_bar, text="Join / Create", command=self.join_room, state="disabled")
        self.join_btn.pack(side="left", padx=2)
        self.leave_btn = tk.Button(action_bar, text="Leave", command=self.leave_room, state="disabled")
        self.leave_btn.pack(side="left", padx=2)

        # --- Current Room Details ---
        self.ready_btn = tk.Button(
            rm, text="WAITING FOR PLAYERS...", height=2, bg="#cccccc", fg="#666666",
            font=("Segoe UI", 10, "bold"), command=self.toggle_ready, state="disabled"
        )
        self.ready_btn.pack(fill="x", side="bottom", pady=(2, 0))

        self.players_label = tk.Label(
            rm, text="Not in a room.", justify="left", anchor="nw", height=5, font=("Consolas", 10)
        )
        self.players_label.pack(fill="both", expand=True, pady=(8, 4))

    def _bind_socket_events(self):
        @self.sio.event
        def connect():
            self._last_connect_error = None
            self.root.after(0, self._on_connected)

        @self.sio.event
        def connect_error(data):
            if isinstance(data, dict) and data.get("message"):
                self._last_connect_error = str(data["message"])
            elif data:
                self._last_connect_error = str(data)

        @self.sio.event
        def disconnect():
            self.root.after(0, self._on_disconnected)

        @self.sio.on("server_info")
        def on_server_info(info):
            if isinstance(info, dict):
                relay_avail = bool(info.get("relayAvailable", False))
                server_game = info.get("game")
                self.root.after(0, lambda r=relay_avail, g=server_game: self._apply_server_info(r, g))

        @self.sio.on("rooms_update")
        def on_rooms_update(data):
            self.root.after(0, lambda: self._update_rooms_ui(data))

        @self.sio.on("online_count")
        def on_online_count(count):
            if type(count) is int and count >= 0:
                self.root.after(0, lambda: self.online_var.set(f"Online: {count}"))

        @self.sio.on("joined_room")
        def on_joined(data):
            room_id = data["roomId"]
            use_relay = data.get("useRelay")
            self_slot = data.get("selfSlot")
            self.root.after(0, lambda r=room_id, u=use_relay, s=self_slot: self._on_joined_room(r, u, s))

        @self.sio.on("p2p_peers")
        def on_p2p_peers(data):
            if isinstance(data, dict):
                self.root.after(0, lambda d=data: self._on_p2p_peers(d))

        @self.sio.on("left_room")
        def on_left():
            self.root.after(0, self._on_left_room)

        @self.sio.on("error_msg")
        def on_error(msg):
            self.root.after(0, lambda m=str(msg): self._show_dialog("Lobby", m, is_error=False))

        @self.sio.on("rtt_ping")
        def on_rtt_ping(_payload=None):
            return True

        @self.sio.on("launch_game")
        def on_launch(data):
            self.root.after(0, lambda: self._handle_launch(data))

    def toggle_connect(self):
        if self.sio.connected:
            self.sio.disconnect()
            return

        if not os.path.isfile(PLAY_EXE):
            messagebox.showwarning("Missing Play.exe", f"Play.exe was not found in:\n{APP_DIR}")
            return

        self.play_version = get_play_version()
        self.play_ver_var.set(self.play_version)

        selected_game = self.game_var.get() or DEFAULT_GAME
        missing_roms = get_missing_rom_files(selected_game)
        if missing_roms:
            missing_list = "\n".join(f"- {f}" for f in missing_roms)
            messagebox.showwarning(
                "Missing Game Files",
                f"The following required files for {selected_game} were not found in:\n"
                f"{ARCADE_ROMS_DIR}\n\n{missing_list}",
            )
            return

        rom_hash = None
        if uses_rom_hash(selected_game):
            try:
                rom_hash = compute_rom_hash(selected_game)
            except Exception as e:
                messagebox.showwarning("Invalid Game Files", str(e))
                return
            self.rom_hash = rom_hash
            self.rom_hash_var.set(f"ROM: {rom_hash}")
        else:
            self.rom_hash = None
            self.rom_hash_var.set("")

        ip_val = self.ip_var.get().strip()
        if ip_val:
            try:
                validate_ip_or_ip_port(ip_val)
            except ValueError:
                messagebox.showwarning(
                    "Invalid IP",
                    "Enter a valid IP or IP:Port, or leave it blank.",
                )
                return

        self.connected_game = selected_game
        self.status_var.set("Connecting...")
        self.conn_btn.config(state="disabled")
        self.game_menu.config(state="disabled")

        def _connect():
            self._last_connect_error = None
            try:
                auth = {
                    "token": LOBBY_SECRET,
                    "version": APP_VERSION,
                    "playVersion": self.play_version,
                    "game": selected_game,
                }
                if rom_hash is not None:
                    auth["romHash"] = rom_hash
                self.sio.connect(
                    SERVER_URL,
                    auth=auth,
                    transports=["polling", "websocket"],
                    wait_timeout=5,
                )
            except Exception as e:
                err_msg = self._last_connect_error or str(e)
                self.root.after(0, lambda msg=err_msg: self._connect_failed(msg))

        threading.Thread(target=_connect, daemon=True).start()

    def _refresh_rom_hash_preview(self):
        game_id = self.game_var.get() or DEFAULT_GAME
        if not uses_rom_hash(game_id):
            self.rom_hash = None
            self.rom_hash_var.set("")
            return
        rom_hash = get_rom_hash_safe(game_id)
        self.rom_hash = rom_hash
        self.rom_hash_var.set(f"ROM: {rom_hash}" if rom_hash else "ROM: missing")

    def _show_dialog(self, title: str, msg: str, is_error: bool = False):
        url_re = re.compile(r"https://[^\s]+")
        if not url_re.search(msg):
            if is_error:
                messagebox.showerror(title, msg)
            else:
                messagebox.showwarning(title, msg)
            return

        dlg = tk.Toplevel(self.root)
        dlg.title(title)
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()

        frame = tk.Frame(dlg, padx=16, pady=12)
        frame.pack(fill="both", expand=True)

        lines = msg.splitlines()
        for line in lines:
            m = url_re.search(line)
            if m and m.group(0) == line.strip():
                url = m.group(0)
                link = tk.Label(
                    frame,
                    text=url,
                    fg="#0066cc",
                    cursor="hand2",
                    font=("Segoe UI", 9, "underline"),
                    justify="left",
                )
                link.pack(anchor="w", pady=(2, 2))
                link.bind("<Button-1>", lambda _e, u=url: webbrowser.open(u))
            else:
                lbl = tk.Label(frame, text=line, justify="left", wraplength=420)
                lbl.pack(anchor="w")

        btn = tk.Button(frame, text="OK", width=10, command=dlg.destroy)
        btn.pack(pady=(12, 0))
        dlg.bind("<Return>", lambda _e: dlg.destroy())
        dlg.bind("<Escape>", lambda _e: dlg.destroy())

        dlg.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - dlg.winfo_width()) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - dlg.winfo_height()) // 2)
        dlg.geometry(f"+{x}+{y}")
        btn.focus_set()
        self.root.wait_window(dlg)

    def _connect_failed(self, err: str):
        self.connected_game = None
        self.status_var.set("Connection failed")
        self.conn_btn.config(state="normal", text="Connect")
        self.game_menu.config(state="normal")
        self._refresh_rom_hash_preview()
        self._show_dialog("Connection Error", err, is_error=True)

    def _on_connected(self):
        game_id = self.connected_game or self.game_var.get() or DEFAULT_GAME
        self.connected_game = game_id
        self.status_var.set(f"Connected ({game_id})")
        self.rooms_frame.config(text=f"Lobby Rooms ({game_id})")
        self.conn_btn.config(state="normal", text="Disconnect")
        self.name_entry.config(state="disabled")
        self.ip_entry.config(state="disabled")
        self.game_menu.config(state="disabled")
        self.join_btn.config(state="normal")

    def _on_disconnected(self):
        self.p2p_prober.stop()
        self.p2p_self_slot = None
        self.p2p_peer_status = {}
        self.current_room = None
        self.connected_game = None
        self.status_var.set("Disconnected")
        self.rooms_frame.config(text="Lobby Rooms")
        self.online_var.set("")
        self.conn_btn.config(state="normal", text="Connect")
        self.name_entry.config(state="normal")
        self.ip_entry.config(state="normal")
        self.game_menu.config(state="normal")
        self.join_btn.config(state="disabled")
        self.leave_btn.config(state="disabled")
        self.ready_btn.config(
            state="disabled", text="WAITING FOR PLAYERS...", bg="#cccccc", fg="#666666"
        )
        self.players_label.config(text="Not in a room.")
        self.rooms_list.delete(0, tk.END)
        self._refresh_rom_hash_preview()

    def _apply_server_info(self, relay_available: bool, server_game: str | None = None):
        if relay_available:
            self.relay_check.config(state="normal")
        else:
            self.use_relay_var.set(False)
            self.relay_check.config(state="disabled")
        if server_game in SUPPORTED_GAMES:
            self.connected_game = server_game
            self.game_var.set(server_game)
            self.rooms_frame.config(text=f"Lobby Rooms ({server_game})")
            if self.current_room is None:
                self.status_var.set(f"Connected ({server_game})")

    def on_select_room(self, _event):
        sel = self.rooms_list.curselection()
        if sel and sel[0] < len(self.rooms_data):
            room = self.rooms_data[sel[0]]
            self.room_var.set(room["id"])
            self.max_players_var.set(str(room.get("maxPlayers", 4)))
            self.use_relay_var.set(bool(room.get("useRelay", True)))
            dmg = room.get("damageLevel", DEFAULT_DAMAGE_LEVEL)
            if dmg in DAMAGE_LEVELS:
                self.damage_var.set(str(dmg))
            tmr = room.get("timer", DEFAULT_TIMER)
            if tmr in TIMER_OPTIONS:
                self.timer_var.set(str(tmr))

    def join_room(self):
        game_id = self.connected_game or self.game_var.get() or DEFAULT_GAME
        room_id = self.room_var.get().strip()
        self.play_version = get_play_version()
        self.play_ver_var.set(self.play_version)
        existing = next((r for r in self.rooms_data if r.get("id") == room_id), None)
        if existing:
            room_play_ver = existing.get("playVersion")
            if (
                room_play_ver
                and room_play_ver != "unknown"
                and not room_play_ver.endswith("+")
                and self.play_version
                and room_play_ver != self.play_version
            ):
                messagebox.showwarning(
                    "Play! Version Mismatch",
                    f'Room "{room_id}" requires Play! {room_play_ver}, but you have {self.play_version}.',
                )
                return
        payload = {
            "roomId": room_id,
            "name": self.name_var.get().strip() or "Player",
            "ip": self.ip_var.get().strip(),
            "maxPlayers": int(self.max_players_var.get()),
            "playVersion": self.play_version,
            "useRelay": self.use_relay_var.get(),
            "game": game_id,
            "damageLevel": int(self.damage_var.get()),
            "timer": int(self.timer_var.get()),
        }
        if uses_rom_hash(game_id):
            try:
                self.rom_hash = compute_rom_hash(game_id)
                self.rom_hash_var.set(f"ROM: {self.rom_hash}")
            except Exception as e:
                messagebox.showwarning("Invalid Game Files", str(e))
                return
            payload["romHash"] = self.rom_hash
        else:
            self.rom_hash = None
        self.sio.emit("join_room", payload)

    def leave_room(self):
        self.sio.emit("leave_room")

    def toggle_ready(self):
        self.sio.emit("toggle_ready")

    def _on_joined_room(self, room_id: str, use_relay=None, self_slot=None):
        self.current_room = room_id
        if use_relay is True:
            self.p2p_prober.stop()
            self.p2p_self_slot = None
            self.p2p_peer_status = {}
        elif isinstance(self_slot, int):
            self.p2p_self_slot = self_slot
        self.leave_btn.config(state="normal")
        self.status_var.set(f"Joined room: {room_id}")

    def _on_p2p_peers(self, data: dict):
        room_id = data.get("roomId")
        self_slot = data.get("selfSlot")
        self_target = str(data.get("selfTarget") or "")
        peers = data.get("peers")
        if not room_id or room_id != self.current_room or not isinstance(peers, list):
            self.p2p_prober.stop()
            self.p2p_self_slot = None
            self.p2p_peer_status = {}
            return
        if isinstance(self_slot, int):
            self.p2p_self_slot = self_slot
        self.p2p_prober.start_or_update(room_id, self.p2p_self_slot or 1, self_target, peers)

    def _on_p2p_probe_update(self, room_id: str, by_slot: dict[int, dict], report_by_id: dict[str, dict | None]):
        if self.sio.connected:
            try:
                self.sio.emit("p2p_rtts", {"roomId": room_id, "rtts": report_by_id})
            except Exception:
                pass
        self.root.after(0, lambda r=room_id, bs=by_slot: self._apply_p2p_probe_ui(r, bs))

    def _apply_p2p_probe_ui(self, room_id: str, by_slot: dict[int, dict]):
        if room_id != self.current_room:
            return
        self.p2p_peer_status = by_slot
        active_room = next((r for r in self.rooms_data if r["id"] == self.current_room), None)
        if active_room is not None:
            self._render_active_room(active_room)

    def _on_left_room(self):
        self.p2p_prober.stop()
        self.p2p_self_slot = None
        self.p2p_peer_status = {}
        self.current_room = None
        self.leave_btn.config(state="disabled")
        self.ready_btn.config(
            state="disabled", text="WAITING FOR PLAYERS...", bg="#cccccc", fg="#666666"
        )
        self.players_label.config(text="Not in a room.")
        game_id = self.connected_game or self.game_var.get() or DEFAULT_GAME
        self.status_var.set(f"Connected ({game_id})")

    def _update_rooms_ui(self, data):
        selected_game = self.connected_game or self.game_var.get() or DEFAULT_GAME
        filtered_rooms = []
        self.rooms_list.delete(0, tk.END)

        active_room = None
        for r in data:
            room_game = r.get("game")
            if room_game and room_game != selected_game:
                continue
            filtered_rooms.append(r)
            max_p = r.get("maxPlayers", 4)
            play_ver = r.get("playVersion") or "unknown"
            mode = "Relay" if r.get("useRelay") else "P2P"
            dmg = r.get("damageLevel", DEFAULT_DAMAGE_LEVEL)
            tmr = r.get("timer", DEFAULT_TIMER)
            room_hash = r.get("romHash")
            hash_mismatch = bool(room_hash and self.rom_hash and room_hash != self.rom_hash)
            ver_mismatch = bool(
                play_ver
                and play_ver != "unknown"
                and not play_ver.endswith("+")
                and self.play_version
                and play_ver != self.play_version
            )
            hash_tag = f"  [{room_hash} !]" if hash_mismatch else (f"  [{room_hash}]" if room_hash else "")
            ver_tag = f"  [Play! {play_ver} !]" if ver_mismatch else f"  [Play! {play_ver}]"
            idx = self.rooms_list.size()
            self.rooms_list.insert(
                tk.END, f"{r['id']}  ({r['count']}/{max_p})  [{mode}]  [Dmg {dmg} | {tmr}s]{hash_tag}{ver_tag}"
            )
            if hash_mismatch or ver_mismatch:
                self.rooms_list.itemconfig(idx, fg="#888888")
            if r["id"] == self.current_room:
                active_room = r

        self.rooms_data = filtered_rooms

        if active_room:
            self._render_active_room(active_room)
        elif self.current_room is not None:
            self._on_left_room()

    def _render_active_room(self, active_room: dict):
        max_p = active_room.get("maxPlayers", 4)
        play_ver = active_room.get("playVersion") or "unknown"
        use_relay = bool(active_room.get("useRelay"))
        mode = "Relay" if use_relay else "P2P"
        dmg = active_room.get("damageLevel", DEFAULT_DAMAGE_LEVEL)
        tmr = active_room.get("timer", DEFAULT_TIMER)
        room_hash = active_room.get("romHash")
        hash_tag = f"  [{room_hash}]" if room_hash else ""
        lines = [
            f"Room: {active_room['id']} ({active_room['count']}/{max_p})  [{mode}]  [Dmg {dmg} | {tmr}s]{hash_tag}  [Play! {play_ver}]"
        ]
        for p in active_room["players"]:
            state = "READY" if p["ready"] else "..."
            net_tag = ""
            if use_relay:
                rtt_ms = p.get("rttMs")
                if isinstance(rtt_ms, (int, float)) and not isinstance(rtt_ms, bool):
                    net_tag = f" ({int(round(rtt_ms))}ms)"
            else:
                slot = p.get("slot")
                if slot == self.p2p_self_slot:
                    net_tag = " (You)"
                else:
                    probe = self.p2p_peer_status.get(slot)
                    if probe:
                        st = probe.get("status")
                        prtt = probe.get("rttMs")
                        if st == "ok" and isinstance(prtt, (int, float)):
                            net_tag = f" ({int(round(prtt))}ms)"
                        elif st == "unreachable":
                            net_tag = " (unreachable)"
                        else:
                            net_tag = " (probing...)"
            lines.append(f"  P{p['slot']}: {p['name']}{net_tag} [{state}]")
        self.players_label.config(text="\n".join(lines))

        if active_room["count"] == max_p:
            self.ready_btn.config(state="normal", text="READY", bg="#2e7d32", fg="white")
        else:
            self.ready_btn.config(
                state="disabled",
                text=f"WAITING FOR PLAYERS ({active_room['count']}/{max_p})...",
                bg="#cccccc",
                fg="#666666",
            )

    def _handle_launch(self, data):
        try:
            # Release Direct P2P probe UDP port immediately before Play.exe binds it
            self.p2p_prober.stop()
            if not isinstance(data, dict):
                raise ValueError("Malformed launch payload")
            slot = data["slot"]
            targets = data["targets"]
            room_size = data.get("maxPlayers")
            active_room = next((r for r in self.rooms_data if r["id"] == self.current_room), None)
            if room_size is None and active_room is not None:
                room_size = active_room.get("maxPlayers")
            game_id = data.get("game") or self.connected_game or self.game_var.get() or DEFAULT_GAME
            damage_level = data.get("damageLevel")
            if damage_level is None and active_room is not None:
                damage_level = active_room.get("damageLevel")
            if damage_level is None:
                damage_level = int(self.damage_var.get())
            timer = data.get("timer")
            if timer is None and active_room is not None:
                timer = active_room.get("timer")
            if timer is None:
                timer = int(self.timer_var.get())
            expected_rom_hash = data.get("romHash")
            if expected_rom_hash is None and active_room is not None:
                expected_rom_hash = active_room.get("romHash")
            if uses_rom_hash(game_id) and expected_rom_hash:
                actual_rom_hash = compute_rom_hash(game_id)
                if actual_rom_hash != expected_rom_hash:
                    raise ValueError(
                        f"ROM mismatch before launch (room uses {expected_rom_hash}, yours is {actual_rom_hash})."
                    )
            raw_delay = data.get("lockstepDelay", 0)
            lockstep_delay = max(0, min(24, raw_delay)) if isinstance(raw_delay, int) and not isinstance(raw_delay, bool) else 0
            raw_rb = data.get("rollbackFrames")
            rollback_frames = max(0, min(8, raw_rb)) if isinstance(raw_rb, int) and not isinstance(raw_rb, bool) else None
            delay_steps = sanitize_delay_steps(data.get("delaySteps"))
            self.status_var.set(f"Launching {game_id} (D{damage_level}/{timer}s) as P{slot} -> {targets}")
            launch_play(
                slot,
                targets,
                room_size,
                game_id,
                damage_level=damage_level,
                timer=timer,
                lockstep_delay=lockstep_delay,
                rollback_frames=rollback_frames,
                delay_steps=delay_steps,
            )
        except Exception as e:
            messagebox.showerror("Launch Failed", str(e))
            self.status_var.set("Launch failed")

    def on_close(self):
        self.p2p_prober.stop()
        if self.sio.connected:
            self.sio.disconnect()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    LobbyApp(root)
    root.mainloop()
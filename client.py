import collections
import ctypes
from ctypes import wintypes
import errno
import hashlib
import hmac
import ipaddress
import json
import os
import random
import re
import secrets
import select
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlencode, urlparse
import urllib.error
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
import zipfile

import socketio
import webview

APP_VERSION = "1.1.5"
GITHUB_REPO = "cmlchung/gsd-lobby-client"
GITHUB_LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASE_DOWNLOAD_PREFIX = f"https://github.com/{GITHUB_REPO}/releases/download/"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"
HD_PACK_GITHUB_REPO = "cmlchung/gsd-hd-pack"
HD_PACK_LATEST_RELEASE_API = f"https://api.github.com/repos/{HD_PACK_GITHUB_REPO}/releases/latest"
HD_PACK_RELEASE_DOWNLOAD_PREFIX = f"https://github.com/{HD_PACK_GITHUB_REPO}/releases/download/"
HD_PACK_RELEASES_URL = f"https://github.com/{HD_PACK_GITHUB_REPO}/releases"
HD_PACK_MAX_BYTES = 1024 * 1024 * 1024  # 1 GiB compressed safety cap
HD_PACK_MAX_EXTRACTED_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB decompressed safety cap
HD_PACK_MAX_FILES = 5000
ALLOWED_UPDATE_CDN_HOSTS = {"objects.githubusercontent.com", "release-assets.githubusercontent.com"}
UPDATE_MAX_BYTES = 150 * 1024 * 1024  # 150 MiB safety cap


def parse_sha256_digest(digest_str: str) -> str | None:
    s = str(digest_str or "").strip().lower()
    if not s:
        return None
    m = re.match(r"^sha256:([0-9a-f]{64})$", s)
    if not m:
        raise ValueError("Malformed asset SHA-256 digest from GitHub API.")
    return m.group(1)


class _StrictUpdateRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_allowed_update_url(newurl):
            raise RuntimeError(f"Blocked redirect to untrusted host during update download.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def parse_semver(ver_str: str) -> tuple[int, int, int, int, int] | None:
    """Parse X.Y.Z[-beta.N] into a comparable tuple where stable > beta."""
    s = re.sub(r"^v", "", str(ver_str or "").strip(), flags=re.I)
    s = re.sub(r"-\d+-g[0-9a-f]+(?:-dirty)?$", "", s, flags=re.I)
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:-(?:beta|rc|alpha)\.?(\d+))?$", s, flags=re.I)
    if not m:
        return None
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if m.group(4) is None:
        return (major, minor, patch, 1, 0)
    return (major, minor, patch, 0, int(m.group(4)))


def is_newer_version(latest: str, current: str) -> bool:
    a = parse_semver(latest)
    b = parse_semver(current)
    if a is None or b is None:
        return False
    return a > b


def is_allowed_update_url(url: str) -> bool:
    if not url or any(ch.isspace() or ord(ch) < 32 for ch in url):
        return False
    parsed = urlparse(url)
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").lower()
    if host == "github.com":
        return url.startswith(GITHUB_RELEASE_DOWNLOAD_PREFIX)
    return host in ALLOWED_UPDATE_CDN_HOSTS


def fetch_latest_github_release() -> dict | None:
    req = urllib.request.Request(
        GITHUB_LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"GSDLobby/{APP_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read(2 * 1024 * 1024).decode("utf-8"))
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "").strip()
    version = re.sub(r"^v", "", tag, flags=re.I)
    if parse_semver(version) is None:
        return None
    assets = data.get("assets") or []
    win_asset = None
    for a in assets:
        name = str(a.get("name") or "").lower()
        if name.endswith(".zip") and "windows" in name:
            win_asset = a
            break
    if win_asset is None:
        for a in assets:
            name = str(a.get("name") or "").lower()
            if name.endswith(".zip"):
                win_asset = a
                break
    if not win_asset:
        return None
    dl_url = str(win_asset.get("browser_download_url") or "").strip()
    if not dl_url.startswith(GITHUB_RELEASE_DOWNLOAD_PREFIX):
        return None
    sha256_hex = parse_sha256_digest(win_asset.get("digest"))
    return {
        "version": version,
        "tag": tag,
        "notes": str(data.get("body") or "").strip(),
        "url": dl_url,
        "htmlUrl": str(data.get("html_url") or GITHUB_RELEASES_URL).strip(),
        "size": int(win_asset.get("size") or 0),
        "sha256": sha256_hex,
        "assetName": str(win_asset.get("name") or f"GSDLobby-v{version}-windows-x64.zip"),
    }


def safe_extract_zip(zip_path: str, dest_dir: str) -> None:
    dest_real = os.path.realpath(dest_dir)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            member_name = info.filename
            if not member_name or member_name.startswith("/") or member_name.startswith("\\"):
                raise ValueError(f"Unsafe zip entry path: {member_name}")
            if re.match(r"^[A-Za-z]:", member_name):
                raise ValueError(f"Absolute zip entry path: {member_name}")
            target_path = os.path.realpath(os.path.join(dest_real, member_name))
            if target_path != dest_real and not target_path.startswith(dest_real + os.sep):
                raise ValueError(f"Zip path traversal detected: {member_name}")
        zf.extractall(dest_real)


def is_allowed_hd_pack_url(url: str) -> bool:
    if not url or any(ch.isspace() or ord(ch) < 32 for ch in url):
        return False
    parsed = urlparse(url)
    if parsed.scheme != "https":
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    if parsed.port not in (None, 443):
        return False
    host = (parsed.hostname or "").lower()
    if host == "github.com":
        return url.startswith(HD_PACK_RELEASE_DOWNLOAD_PREFIX)
    return host in ALLOWED_UPDATE_CDN_HOSTS


class _StrictHdPackRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_allowed_hd_pack_url(newurl):
            raise RuntimeError("Blocked redirect to untrusted host during HD pack download.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_latest_hd_pack_release() -> dict | None:
    req = urllib.request.Request(
        HD_PACK_LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"GSDLobby/{APP_VERSION}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read(2 * 1024 * 1024).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "").strip()
    version = re.sub(r"^v", "", tag, flags=re.I)
    if parse_semver(version) is None:
        return None
    assets = data.get("assets") or []
    pack_asset = None
    for a in assets:
        name = str(a.get("name") or "").lower()
        if name.endswith(".zip"):
            pack_asset = a
            break
    if not pack_asset:
        return None
    dl_url = str(pack_asset.get("browser_download_url") or "").strip()
    if not dl_url.startswith(HD_PACK_RELEASE_DOWNLOAD_PREFIX):
        return None
    sha256_hex = parse_sha256_digest(pack_asset.get("digest"))
    return {
        "version": version,
        "tag": tag,
        "notes": str(data.get("body") or "").strip(),
        "url": dl_url,
        "htmlUrl": str(data.get("html_url") or HD_PACK_RELEASES_URL).strip(),
        "size": int(pack_asset.get("size") or 0),
        "sha256": sha256_hex,
        "assetName": str(pack_asset.get("name") or f"gsd-hd-pack-v{version}.zip"),
    }


def safe_extract_texture_zip(zip_path: str, dest_dir: str) -> int:
    dest_real = os.path.realpath(dest_dir)
    os.makedirs(dest_real, exist_ok=True)
    allowed_exts = (".png", ".jpg", ".jpeg")
    extracted = 0
    total_written = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            member_name = info.filename
            if not member_name or member_name.startswith("/") or member_name.startswith("\\"):
                raise ValueError(f"Unsafe zip entry path: {member_name}")
            if re.match(r"^[A-Za-z]:", member_name):
                raise ValueError(f"Absolute zip entry path: {member_name}")
            if info.is_dir():
                continue
            # Reject symlinks
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError(f"Symlink not allowed in texture pack: {member_name}")
            lower = member_name.lower()
            is_meta = lower == "pack_info.json"
            if not is_meta and not lower.endswith(allowed_exts):
                continue
            if not is_meta and extracted >= HD_PACK_MAX_FILES:
                raise ValueError("HD Texture Pack exceeds maximum allowed file count.")
            target_path = os.path.realpath(os.path.join(dest_real, member_name))
            if target_path == dest_real or not target_path.startswith(dest_real + os.sep):
                raise ValueError(f"Zip path traversal detected: {member_name}")
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            with zf.open(info, "r") as src, open(target_path, "wb") as dst:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    total_written += len(chunk)
                    if total_written > HD_PACK_MAX_EXTRACTED_BYTES:
                        raise ValueError("HD Texture Pack decompressed size exceeds maximum allowed limit.")
                    dst.write(chunk)
            if not is_meta:
                extracted += 1
    return extracted


def is_play_exe_running() -> bool:
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq Play.exe", "/NH"],
            text=True,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            timeout=5,
        )
        return "Play.exe" in out
    except Exception:
        return False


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


def load_build_config() -> tuple[str, str, str]:
    cfg_path = resource_path("build_config.json")
    data = {}
    if os.path.isfile(cfg_path):
        with open(cfg_path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)

    server_url = data.get("SERVER_URL") or os.environ.get("SERVER_URL", "")
    lobby_secret = data.get("LOBBY_SECRET") or os.environ.get("LOBBY_SECRET", "")
    app_version = re.sub(r"^v", "", str(data.get("APP_VERSION") or "").strip(), flags=re.I) or APP_VERSION

    return server_url, lobby_secret, app_version


SERVER_URL, LOBBY_SECRET, APP_VERSION = load_build_config()


def get_documents_dir() -> str:
    if os.name == "nt":
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        # CSIDL_PERSONAL (5) resolves the actual Documents path, including OneDrive
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return buf.value
    return os.path.join(os.path.expanduser("~"), "Documents")


PLAY_DATA_DIR = os.path.join(get_documents_dir(), "Play Data Files")
CONFIG_XML = os.path.join(PLAY_DATA_DIR, "config.xml")
LOBBY_PREFS_FILE = os.path.join(PLAY_DATA_DIR, "gsd_lobby_prefs.json")
ARCADE_SAVES_DIR = os.path.join(PLAY_DATA_DIR, "arcadesaves")
ARCADE_ROMS_DIR = os.path.join(PLAY_DATA_DIR, "arcaderoms")
REPLAYS_DIR = os.path.join(PLAY_DATA_DIR, "replays")
TEXTURES_REPLACEMENTS_DIR = os.path.join(PLAY_DATA_DIR, "textures", "replacements")
DEFAULT_SAVE_REPLAYS = False
DEFAULT_MAX_REPLAYS = 20
REPLAY_MAGIC = b"GSDREP01"
SUPPORTED_GAMES = ("gundzaft2", "gundzaft2p", "gundzaft2pf")
HASHED_GAMES = frozenset(("gundzaft2", "gundzaft2p", "gundzaft2pf"))
DEFAULT_GAME = "gundzaft2"
DONGLE_FILENAME = "gsd1vera.ic002"
CHD_FILENAME = "gsd1dvd0.chd"
PS2_MC_MAGIC = b"Sony PS2 Memory Card Format "
MAX_DONGLE_BYTES = 64 * 1024 * 1024
DAMAGE_LEVELS = (1, 2, 3, 4)
DEFAULT_DAMAGE_LEVEL = 2
TIMER_OPTIONS = (120, 150, 180, 210)
DEFAULT_TIMER = 180

BACKUPRAM_DAMAGE_OFFSET = 0x160C
BACKUPRAM_TIMER_OFFSET = 0x1610
BACKUPRAM_CABINET_ID_OFFSET = 0x1618
BACKUPRAM_CONN_NUM_OFFSET = 0x161C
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


def _get_local_app_dirs() -> list[str]:
    dirs: list[str] = []
    for cand in (APP_DIR, os.getcwd()):
        if not cand or not os.path.isdir(cand):
            continue
        real = os.path.realpath(cand)
        if not any(os.path.realpath(existing) == real for existing in dirs):
            dirs.append(cand)
    return dirs


def _get_rom_search_roots(roms_dir: str = ARCADE_ROMS_DIR) -> list[str]:
    roots: list[str] = []

    def _add(p: str):
        if not p:
            return
        real = os.path.realpath(p)
        if not any(os.path.realpath(existing) == real for existing in roots):
            roots.append(p)

    _add(roms_dir)
    for local_dir in _get_local_app_dirs():
        _add(os.path.join(local_dir, "arcaderoms"))
        _add(local_dir)
    return roots


def _list_files_by_ext(dir_path: str, lower_ext: str) -> list[str]:
    if not dir_path or not os.path.isdir(dir_path):
        return []
    try:
        entries = sorted(os.listdir(dir_path))
    except OSError:
        return []
    matches = []
    for name in entries:
        if not name.lower().endswith(lower_ext):
            continue
        full = os.path.join(dir_path, name)
        if os.path.isfile(full):
            matches.append(full)
    return matches


def _is_valid_ps2_dongle_file(path: str) -> bool:
    try:
        size = os.path.getsize(path)
        if size < 340 or size > MAX_DONGLE_BYTES:
            return False
        with open(path, "rb") as f:
            return f.read(len(PS2_MC_MAGIC)) == PS2_MC_MAGIC
    except OSError:
        return False


def find_dongle_path(game_id: str, roms_dir: str = ARCADE_ROMS_DIR) -> tuple[str, str] | None:
    """Return (path, kind) where kind is 'zip' or 'raw' (.ps2 / uncompressed dongle)."""
    validate_game_id(game_id)
    roots = _get_rom_search_roots(roms_dir)
    local_dirs = _get_local_app_dirs()

    # 1. Classic MAME zip (highest priority)
    zip_name = f"{game_id}.zip"
    for root in roots:
        cand = os.path.join(root, zip_name)
        if os.path.isfile(cand):
            return (cand, "zip")

    # 2. Raw .ps2 / uncompressed dongle in <root>/<game_id>/, <root>/<game_id>.ps2, or flat in APP_DIR/CWD
    raw_candidates: list[str] = []
    for root in roots:
        sub = os.path.join(root, game_id)
        raw_candidates.append(os.path.join(sub, DONGLE_FILENAME))
        raw_candidates.append(os.path.join(root, f"{game_id}.ps2"))
        raw_candidates.extend(_list_files_by_ext(sub, ".ps2"))
    for local_dir in local_dirs:
        raw_candidates.append(os.path.join(local_dir, DONGLE_FILENAME))
        raw_candidates.extend(_list_files_by_ext(local_dir, ".ps2"))

    seen: set[str] = set()
    for cand in raw_candidates:
        if not os.path.isfile(cand):
            continue
        real = os.path.realpath(cand)
        if real in seen:
            continue
        seen.add(real)
        if _is_valid_ps2_dongle_file(cand):
            return (cand, "raw")
    return None


def find_disc_path(game_id: str, roms_dir: str = ARCADE_ROMS_DIR) -> tuple[str, str] | None:
    """Return (path, kind) where kind is 'chd' or 'iso'."""
    validate_game_id(game_id)
    roots = _get_rom_search_roots(roms_dir)
    local_dirs = _get_local_app_dirs()

    # 1. Classic CHD (highest priority)
    for root in roots:
        cand = os.path.join(root, game_id, CHD_FILENAME)
        if os.path.isfile(cand):
            return (cand, "chd")
    for local_dir in local_dirs:
        cand = os.path.join(local_dir, CHD_FILENAME)
        if os.path.isfile(cand):
            return (cand, "chd")

    # 2. ISO fallback (<stem>.iso or largest *.iso in <root>/<game_id>/ or flat in APP_DIR/CWD)
    iso_name = os.path.splitext(CHD_FILENAME)[0] + ".iso"
    for root in roots:
        sub = os.path.join(root, game_id)
        exact_iso = os.path.join(sub, iso_name)
        if os.path.isfile(exact_iso):
            return (exact_iso, "iso")
        isos = _list_files_by_ext(sub, ".iso")
        if isos:
            largest = max(isos, key=lambda p: os.path.getsize(p))
            return (largest, "iso")
    for local_dir in local_dirs:
        flat_exact = os.path.join(local_dir, iso_name)
        if os.path.isfile(flat_exact):
            return (flat_exact, "iso")
        flat_isos = _list_files_by_ext(local_dir, ".iso")
        if flat_isos:
            largest = max(flat_isos, key=lambda p: os.path.getsize(p))
            return (largest, "iso")
    return None


def get_missing_rom_files(game_id: str, roms_dir: str = ARCADE_ROMS_DIR) -> list[str]:
    validate_game_id(game_id)
    missing: list[str] = []
    if find_dongle_path(game_id, roms_dir=roms_dir) is None:
        missing.append(f"{game_id}.zip (or {game_id}/*.ps2)")
    if find_disc_path(game_id, roms_dir=roms_dir) is None:
        missing.append(f"{os.path.join(game_id, CHD_FILENAME)} (or {game_id}/*.iso)")
    return missing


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


def read_iso_digest(iso_path: str) -> bytes:
    file_size = os.path.getsize(iso_path)
    if file_size < 17 * 2048:
        raise ValueError(f"ISO file is too small: {iso_path}")
    h = hashlib.sha256()
    h.update(f"iso:{file_size}:".encode("ascii"))
    with open(iso_path, "rb") as f:
        f.seek(16 * 2048)
        pvd = f.read(4096)
        if len(pvd) < 6 or pvd[:6] != b"\x01CD001":
            raise ValueError(f"Invalid ISO9660 header: {iso_path}")
        h.update(pvd)
        if file_size <= 65536:
            f.seek(0)
            h.update(f.read(file_size))
        else:
            for i in range(16):
                off = ((file_size - 65536) * i) // 15
                f.seek(off)
                h.update(f.read(65536))
    return h.digest()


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


def read_raw_dongle_digest(dongle_path: str) -> bytes:
    size = os.path.getsize(dongle_path)
    if size < 340 or size > MAX_DONGLE_BYTES:
        raise ValueError(f"Invalid PS2 dongle file size: {dongle_path}")
    h = hashlib.sha256()
    with open(dongle_path, "rb") as f:
        head = f.read(65536)
        if len(head) < len(PS2_MC_MAGIC) or head[: len(PS2_MC_MAGIC)] != PS2_MC_MAGIC:
            raise ValueError(f"Invalid PS2 dongle header: {dongle_path}")
        h.update(head)
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.digest()


def compute_rom_hash(game_id: str, roms_dir: str = ARCADE_ROMS_DIR) -> str:
    validate_game_id(game_id)
    dongle = find_dongle_path(game_id, roms_dir=roms_dir)
    disc = find_disc_path(game_id, roms_dir=roms_dir)
    if dongle is None or disc is None:
        raise FileNotFoundError(f"Missing ROM files for {game_id}")

    dongle_path, dongle_kind = dongle
    disc_path, disc_kind = disc

    disc_digest = read_chd_digest(disc_path) if disc_kind == "chd" else read_iso_digest(disc_path)
    dongle_digest = read_dongle_digest(dongle_path) if dongle_kind == "zip" else read_raw_dongle_digest(dongle_path)

    h = hashlib.sha256()
    h.update(b"chd:" if disc_kind == "chd" else b"iso:")
    h.update(disc_digest)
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
    if type(room_size) is not int or room_size not in (1, 2, 3, 4):
        raise ValueError(f"Invalid room size: {room_size}")
    if type(slot) is not int or not (1 <= slot <= room_size):
        raise ValueError(f"Invalid slot {slot} for {room_size}p room")
    if type(damage_level) is not int or damage_level not in DAMAGE_LEVELS:
        raise ValueError(f"Invalid damage level: {damage_level}")
    if type(timer) is not int or timer not in BACKUPRAM_TIMER_VALUES:
        raise ValueError(f"Invalid timer: {timer}")
    src = resource_path(os.path.join("backupram", f"{game_id}.backupram"))
    if not os.path.exists(src) and game_id != DEFAULT_GAME:
        src = resource_path(os.path.join("backupram", f"{DEFAULT_GAME}.backupram"))
    if not os.path.exists(src):
        raise FileNotFoundError(f"Missing backupram file: {src}")
    with open(src, "rb") as f:
        data = bytearray(f.read())
    max_offset = max(
        BACKUPRAM_DAMAGE_OFFSET,
        BACKUPRAM_TIMER_OFFSET,
        BACKUPRAM_CABINET_ID_OFFSET,
        BACKUPRAM_CONN_NUM_OFFSET,
    )
    if len(data) <= max_offset:
        raise ValueError(f"Invalid backupram file size ({len(data)} bytes): {src}")
    data[BACKUPRAM_DAMAGE_OFFSET] = damage_level - 1
    data[BACKUPRAM_TIMER_OFFSET] = BACKUPRAM_TIMER_VALUES[timer]
    data[BACKUPRAM_CABINET_ID_OFFSET] = slot - 1
    data[BACKUPRAM_CONN_NUM_OFFSET] = room_size - 1
    dest = os.path.join(ARCADE_SAVES_DIR, f"{game_id}.backupram")
    bak = dest + ".lobby_bak"
    os.makedirs(ARCADE_SAVES_DIR, exist_ok=True)
    if os.path.isfile(dest) and not os.path.isfile(bak):
        shutil.copy2(dest, bak)
    with open(dest, "wb") as f:
        f.write(data)


_PLAY_LAUNCH_LOCK = threading.Lock()
_PLAY_LAUNCH_SEQ = 0


def restore_backupram(game_id: str):
    """Restore pre-lobby backupram if backed up; otherwise reset slot/connNum to solo so offline play works."""
    try:
        validate_game_id(game_id)
        dest = os.path.join(ARCADE_SAVES_DIR, f"{game_id}.backupram")
        bak = dest + ".lobby_bak"
        if os.path.isfile(bak):
            os.replace(bak, dest)
            return
        if not os.path.isfile(dest):
            return
        max_offset = max(BACKUPRAM_CABINET_ID_OFFSET, BACKUPRAM_CONN_NUM_OFFSET)
        with open(dest, "r+b") as f:
            f.seek(0, os.SEEK_END)
            if f.tell() <= max_offset:
                return
            f.seek(BACKUPRAM_CABINET_ID_OFFSET)
            f.write(b"\x00")
            f.seek(BACKUPRAM_CONN_NUM_OFFSET)
            f.write(b"\x00")
    except Exception:
        pass


def clear_lobby_config_xml():
    """Clear ephemeral lobby/replay preferences in config.xml after Play! exits."""
    try:
        if not os.path.isfile(CONFIG_XML):
            return
        tree = ET.parse(CONFIG_XML)
        root = tree.getroot()
        set_preference(root, "ps2.arcade.ethernet.target", "string", "")
        set_preference(root, "ps2.arcade.ethernet.standby", "boolean", "false")
        set_preference(root, "ps2.arcade.lobby.ctrlport", "integer", "0")
        set_preference(root, "ps2.arcade.lobby.ctrltoken", "string", "")
        set_preference(root, "ps2.arcade.lobby.names", "string", "")
        set_preference(root, "ps2.arcade.lockstep.delay", "integer", "0")
        set_preference(root, "ps2.arcade.replay.playpath", "string", "")
        ET.indent(tree, space="\t")
        tree.write(CONFIG_XML, encoding="utf-8", xml_declaration=False)
    except Exception:
        pass


def _begin_play_launch_seq() -> int:
    global _PLAY_LAUNCH_SEQ
    with _PLAY_LAUNCH_LOCK:
        _PLAY_LAUNCH_SEQ += 1
        return _PLAY_LAUNCH_SEQ


def _watch_play_exit_cleanup(proc: subprocess.Popen, launch_seq: int, game_id: str, reset_backupram: bool):
    def _runner():
        try:
            proc.wait()
        except Exception:
            return
        with _PLAY_LAUNCH_LOCK:
            if _PLAY_LAUNCH_SEQ != launch_seq:
                return
            clear_lobby_config_xml()
            if reset_backupram:
                restore_backupram(game_id)

    threading.Thread(target=_runner, daemon=True).start()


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
    standby: bool = False,
    ctrl_port: int = 0,
    ctrl_token: str = "",
    player_names: str = "",
    replay_save: bool = False,
    replay_max: int = DEFAULT_MAX_REPLAYS,
    replay_game: str = "",
    replay_rom_hash: str = "",
    replay_play_path: str = "",
):
    if os.path.exists(CONFIG_XML):
        tree = ET.parse(CONFIG_XML)
        root = tree.getroot()
    else:
        os.makedirs(os.path.dirname(CONFIG_XML), exist_ok=True)
        root = ET.Element("Config")
        tree = ET.ElementTree(root)

    safe_delay = max(0, min(24, int(lockstep_delay))) if isinstance(lockstep_delay, int) and not isinstance(lockstep_delay, bool) else 0
    safe_replay_max = max(1, min(100, int(replay_max))) if isinstance(replay_max, int) and not isinstance(replay_max, bool) else DEFAULT_MAX_REPLAYS
    set_preference(root, "ps2.arcade.ethernet.target", "string", targets)
    set_preference(root, "ps2.arcade.ethernet.standby", "boolean", "true" if standby else "false")
    set_preference(root, "ps2.arcade.lobby.ctrlport", "integer", str(max(0, min(65535, int(ctrl_port or 0)))))
    set_preference(root, "ps2.arcade.lobby.ctrltoken", "string", str(ctrl_token or ""))
    set_preference(root, "ps2.arcade.lobby.names", "string", str(player_names or ""))
    set_preference(root, "ps2.arcade.lockstep.delay", "integer", str(safe_delay))
    if isinstance(rollback_frames, int) and not isinstance(rollback_frames, bool):
        safe_rb = max(0, min(8, int(rollback_frames)))
        set_preference(root, "ps2.arcade.rollback.frames", "integer", str(safe_rb))
    if delay_steps is not None:
        set_preference(root, "ps2.arcade.lockstep.steps", "string", delay_steps)
    set_preference(root, "ps2.arcade.replay.save", "boolean", "true" if replay_save else "false")
    set_preference(root, "ps2.arcade.replay.max", "integer", str(safe_replay_max))
    set_preference(root, "ps2.arcade.replay.game", "string", str(replay_game or ""))
    set_preference(root, "ps2.arcade.replay.romhash", "string", str(replay_rom_hash or ""))
    set_preference(root, "ps2.arcade.replay.playpath", "string", str(replay_play_path or ""))
    set_preference(root, "ui.pausewhenfocuslost", "boolean", "false")
    set_preference(root, "ps2.limitframerate", "boolean", "true")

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
    standby: bool = False,
    ctrl_port: int = 0,
    ctrl_token: str = "",
    player_names: str = "",
    rom_hash: str = "",
):
    validate_game_id(game_id)
    if targets:
        validate_targets(targets)
    elif not standby:
        raise ValueError("Invalid targets: empty")
    missing_roms = get_missing_rom_files(game_id)
    if missing_roms:
        missing_list = "\n".join(f"- {f}" for f in missing_roms)
        raise FileNotFoundError(
            f"Missing required files for {game_id} in:\n{ARCADE_ROMS_DIR}\n\n{missing_list}"
        )
    if room_size is None:
        room_size = len(targets.split(",")) + 1 if targets else 4
    launch_seq = _begin_play_launch_seq()
    copy_backupram(slot, room_size, game_id, damage_level=damage_level, timer=timer)
    prefs = load_saved_prefs()
    save_replays = bool(prefs.get("saveReplays", DEFAULT_SAVE_REPLAYS))
    max_replays = max(1, min(100, int(prefs.get("maxReplays", DEFAULT_MAX_REPLAYS))))
    update_config_xml(
        targets,
        lockstep_delay=lockstep_delay,
        rollback_frames=rollback_frames,
        delay_steps=delay_steps,
        standby=standby,
        ctrl_port=ctrl_port,
        ctrl_token=ctrl_token,
        player_names=player_names,
        replay_save=save_replays,
        replay_max=max_replays,
        replay_game=game_id,
        replay_rom_hash=rom_hash or "",
        replay_play_path="",
    )
    proc = subprocess.Popen(
        [PLAY_EXE, "--arcade", game_id],
        cwd=APP_DIR,
    )
    _watch_play_exit_cleanup(proc, launch_seq, game_id, reset_backupram=True)
    return proc


def resolve_replay_path(file_name: str) -> str:
    name = str(file_name or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name or not name.endswith(".gsdrep"):
        raise ValueError("Invalid replay filename.")
    replays_real = os.path.realpath(REPLAYS_DIR)
    target = os.path.realpath(os.path.join(replays_real, name))
    if os.path.dirname(target) != replays_real or not os.path.isfile(target):
        raise FileNotFoundError("Replay file not found.")
    return target


def validate_replay_file(file_path: str) -> dict | None:
    """Validate full .gsdrep framing, supported game, ZIP savestate magic, and exact file length."""
    try:
        size_bytes = os.path.getsize(file_path)
        if size_bytes < 48 or size_bytes > 64 * 1024 * 1024:
            return None
        with open(file_path, "rb") as f:
            header = f.read(12)
            if len(header) < 12 or header[:8] != REPLAY_MAGIC:
                return None
            meta_len = struct.unpack("<I", header[8:12])[0]
            if meta_len == 0 or meta_len > 65536:
                return None
            raw_meta = f.read(meta_len)
            if len(raw_meta) != meta_len:
                return None
            meta = json.loads(raw_meta.decode("utf-8"))
            if not isinstance(meta, dict):
                return None
            if meta.get("version") != 1:
                return None
            game_id = str(meta.get("game") or "").strip()
            if game_id not in SUPPORTED_GAMES:
                return None

            state_len_raw = f.read(4)
            if len(state_len_raw) != 4:
                return None
            state_len = struct.unpack("<I", state_len_raw)[0]
            if state_len < 22 or state_len > 64 * 1024 * 1024:
                return None
            zip_magic = f.read(4)
            if zip_magic != b"PK\x03\x04":
                return None

            inputs_hdr_pos = 12 + meta_len + 4 + state_len
            if inputs_hdr_pos + 8 > size_bytes:
                return None
            f.seek(inputs_hdr_pos)
            inputs_hdr = f.read(8)
            if len(inputs_hdr) != 8:
                return None
            raw_inputs_len, comp_inputs_len = struct.unpack("<II", inputs_hdr)
            if raw_inputs_len < 16 or raw_inputs_len > 32 * 1024 * 1024:
                return None
            if comp_inputs_len < 2 or comp_inputs_len > 16 * 1024 * 1024:
                return None
            if inputs_hdr_pos + 8 + comp_inputs_len != size_bytes:
                return None
        base = os.path.basename(file_path)
        meta["fileName"] = base
        meta["sizeBytes"] = size_bytes
        meta["pinned"] = base.startswith("saved_")
        return meta
    except Exception:
        return None


def read_replay_metadata(file_path: str) -> dict | None:
    try:
        size_bytes = os.path.getsize(file_path)
        with open(file_path, "rb") as f:
            header = f.read(12)
            if len(header) < 12 or header[:8] != REPLAY_MAGIC:
                return None
            meta_len = struct.unpack("<I", header[8:12])[0]
            if meta_len == 0 or meta_len > 65536:
                return None
            raw_meta = f.read(meta_len)
            if len(raw_meta) != meta_len:
                return None
        meta = json.loads(raw_meta.decode("utf-8"))
        if not isinstance(meta, dict):
            return None
        base = os.path.basename(file_path)
        meta["fileName"] = base
        meta["sizeBytes"] = size_bytes
        meta["pinned"] = base.startswith("saved_")
        return meta
    except Exception:
        return None


def list_replays() -> list[dict]:
    if not os.path.isdir(REPLAYS_DIR):
        return []
    items = []
    try:
        names = [n for n in os.listdir(REPLAYS_DIR) if n.endswith(".gsdrep")]
    except OSError:
        return []
    for n in names:
        meta = read_replay_metadata(os.path.join(REPLAYS_DIR, n))
        if meta is not None:
            items.append(meta)
    items.sort(key=lambda r: (not bool(r.get("pinned")), -(int(r.get("createdAt") or 0)), str(r.get("fileName") or "")))
    return items


class PlayQueueController:
    """Manages a live Play.exe instance for Arcade Queue pre-boot standby & instant hotswap."""

    def __init__(self, on_client_state, on_match_result, on_status, on_error, on_snap_ready=None, on_replay_saved=None):
        self._on_client_state = on_client_state
        self._on_match_result = on_match_result
        self._on_status = on_status
        self._on_error = on_error
        self._on_snap_ready = on_snap_ready
        self._on_replay_saved = on_replay_saved
        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._sock: socket.socket | None = None
        self._port: int = 0
        self._token: str = ""
        self._peer_addr = None
        self._proc: subprocess.Popen | None = None
        self._game_id: str | None = None
        self._mode: str | None = None
        self._slot: int = 1
        self._sender_id: int = 0
        self._snap_armed: bool = False
        self._snap_arm_base_id: str | None = None
        self._pending_spectate_cmd: str | None = None
        self._last_spectate_meta: str = ""
        self._last_assign: dict | None = None
        self._rx_thread: threading.Thread | None = None

    def _ensure_socket(self):
        if self._sock is not None:
            return
        self._stop_evt.clear()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        s.settimeout(0.2)
        self._sock = s
        self._port = s.getsockname()[1]
        self._token = secrets.token_hex(8)
        self._rx_thread = threading.Thread(target=self._rx_loop, daemon=True)
        self._rx_thread.start()

    def _is_proc_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _send_cmd(self, cmd: str) -> bool:
        with self._lock:
            sock = self._sock
            addr = self._peer_addr
            tok = self._token
        if sock is None or addr is None or not tok:
            return False
        try:
            sock.sendto(f"{tok} {cmd}".encode("utf-8"), addr)
            return True
        except OSError:
            return False

    def _spawn_for_assign(self, assign: dict):
        self._ensure_socket()
        mode = assign["mode"]
        standby = mode == "standby"
        proc = launch_play(
            slot=assign["slot"],
            targets=assign["targets"],
            room_size=assign["room_size"],
            game_id=assign["game_id"],
            damage_level=assign["damage_level"],
            timer=assign["timer"],
            lockstep_delay=assign["lockstep_delay"],
            rollback_frames=assign["rollback_frames"],
            delay_steps=assign["delay_steps"],
            standby=standby,
            ctrl_port=self._port,
            ctrl_token=self._token,
            rom_hash=assign.get("rom_hash") or "",
        )
        with self._lock:
            self._proc = proc
            self._peer_addr = None
            self._game_id = assign["game_id"]
            self._mode = mode
            self._slot = assign["slot"]
            self._sender_id = 0
            self._pending_spectate_cmd = None
            self._last_assign = dict(assign)

        self._on_client_state("booting", 0)
        if standby:
            self._on_status(f"Pre-booting {assign['game_id']} in Standby (Queue)...")
        else:
            self._on_status(f"Launching {assign['game_id']} as Cab {assign['slot']}...")

        threading.Thread(target=self._watch_proc, args=(proc,), daemon=True).start()

    def _watch_proc(self, proc: subprocess.Popen):
        proc.wait()
        notify = False
        sid = 0
        with self._lock:
            if self._proc is proc:
                self._proc = None
                self._peer_addr = None
                sid = self._sender_id
                self._sender_id = 0
                notify = not self._stop_evt.is_set()
        if notify:
            self._on_client_state("closed", sid)
            self._on_status("Play! closed")

    def set_snap_armed(self, armed: bool, base_id: str | None = None):
        clean_base = str(base_id or "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{16}", clean_base):
            clean_base = None
        with self._lock:
            self._snap_armed = bool(armed)
            self._snap_arm_base_id = clean_base if armed else None
        if armed and clean_base:
            self._send_cmd(f"SNAP_ARM 1 {clean_base}")
        else:
            self._send_cmd(f"SNAP_ARM {1 if armed else 0}")

    def send_snap_base(self, base_id: str, base_path: str):
        clean_base = str(base_id or "").strip().lower()
        if re.fullmatch(r"[0-9a-f]{16}", clean_base) and base_path:
            self._send_cmd(f"SNAP_BASE {clean_base} {base_path}")

    def send_spectate_meta(self, payload: str):
        text = str(payload or "")
        with self._lock:
            self._last_spectate_meta = text
        self._send_cmd(f"SPECTATE_META {text}" if text else "SPECTATE_META CLEAR")

    def send_peer_left(self, cab_id: int, sender_id: int = 0):
        if cab_id < 0 or cab_id >= 4:
            return
        cmd = f"PEER_LEFT {int(cab_id)} {int(sender_id) & 0xFFFFFFFF:x}" if sender_id else f"PEER_LEFT {int(cab_id)}"
        self._send_cmd(cmd)

    def send_spectate_load(self, shadow_slot: int, shadow_cab: int, snap_prod: int, snap_fed: list[int], snap_path: str):
        f = [int(snap_fed[i]) if i < len(snap_fed) else 0 for i in range(4)]
        cmd = f"SPECTATE_LOAD {int(shadow_slot)} {int(shadow_cab)} {int(snap_prod)} {f[0]} {f[1]} {f[2]} {f[3]} {snap_path}"
        if not self._send_cmd(cmd):
            with self._lock:
                self._pending_spectate_cmd = cmd

    def apply_assign(self, assign: dict):
        with self._lock:
            alive = self._is_proc_alive()
            same_game = self._game_id == assign["game_id"]
            has_peer = self._peer_addr is not None
            prev_mode = self._mode
            prev_slot = self._slot
            self._last_assign = dict(assign)

        if alive and same_game and has_peer and not assign.get("relaunch"):
            if assign["mode"] == "active":
                if prev_mode == "active" and prev_slot == assign["slot"]:
                    return  # Already active in the exact same cabinet seat!
                rb = assign["rollback_frames"] if assign["rollback_frames"] is not None else -1
                steps = assign["delay_steps"] or "-"
                targets = assign["targets"] or "-"
                cmd = f"ACTIVATE {assign['slot']} {assign['room_size']} {assign['lockstep_delay']} {rb} {targets} {steps}"
                if self._send_cmd(cmd):
                    with self._lock:
                        self._mode = "active"
                        self._slot = assign["slot"]
                    self._on_status(f"Your turn! Activating Cab {assign['slot']}...")
                    return
            elif assign["mode"] == "standby":
                if prev_mode == "standby":
                    return
                if self._send_cmd("STANDBY"):
                    with self._lock:
                        self._mode = "standby"
                    self._on_status("Rotating to Standby Queue...")
                    return

        # Not running yet (or different game / no control channel yet): kill stale standby if any and spawn fresh
        self._terminate_proc()
        self._spawn_for_assign(assign)

    def _terminate_proc(self):
        with self._lock:
            proc = self._proc
            self._proc = None
            self._peer_addr = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _relaunch_current(self):
        with self._lock:
            assign = dict(self._last_assign) if self._last_assign else None
        if not assign:
            return
        self._terminate_proc()
        try:
            self._spawn_for_assign(assign)
        except Exception as e:
            self._on_error(str(e))

    def _rx_loop(self):
        while not self._stop_evt.is_set():
            with self._lock:
                sock = self._sock
                tok = self._token
            if sock is None:
                return
            try:
                data, addr = sock.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                return

            if addr[0] != "127.0.0.1":
                continue
            text = data.decode("utf-8", errors="ignore").strip()
            parts = text.split(" ", 1)
            if len(parts) != 2 or parts[0] != tok:
                continue

            with self._lock:
                self._peer_addr = addr
            self._handle_event(parts[1])

    def _handle_event(self, ev: str):
        tokens = ev.split()
        if not tokens:
            return
        kind = tokens[0]
        kv = {}
        for tok in tokens[1:]:
            if "=" in tok:
                k, v = tok.split("=", 1)
                kv[k] = v

        sid = 0
        if "senderId" in kv:
            try:
                sid = int(kv["senderId"], 16)
            except ValueError:
                sid = 0
        if sid:
            with self._lock:
                self._sender_id = sid

        if kind == "HELLO":
            self._on_client_state("booting", sid)
            with self._lock:
                armed = self._snap_armed
                base_id = self._snap_arm_base_id
                meta = self._last_spectate_meta
            if armed:
                self._send_cmd(f"SNAP_ARM 1 {base_id}" if base_id else "SNAP_ARM 1")
            if meta:
                self._send_cmd(f"SPECTATE_META {meta}")
        elif kind == "ATTRACT_READY":
            is_sb = kv.get("standby") == "1"
            self._on_client_state("standby" if is_sb else "active", sid)
            if is_sb:
                self._on_status("Standby Ready — waiting to spectate or play")
                with self._lock:
                    pending = self._pending_spectate_cmd
                    self._pending_spectate_cmd = None
                    meta = self._last_spectate_meta
                if meta:
                    self._send_cmd(f"SPECTATE_META {meta}")
                if pending:
                    self._send_cmd(pending)
            else:
                with self._lock:
                    armed = self._snap_armed
                    base_id = self._snap_arm_base_id
                    meta = self._last_spectate_meta
                if armed:
                    self._send_cmd(f"SNAP_ARM 1 {base_id}" if base_id else "SNAP_ARM 1")
                if meta:
                    self._send_cmd(f"SPECTATE_META {meta}")
        elif kind == "ACTIVE":
            with self._lock:
                self._pending_spectate_cmd = None
            slot = kv.get("slot", "?")
            self._on_client_state("active", sid)
            self._on_status(f"Active in Cab {slot} — press Start to challenge!")
            with self._lock:
                armed = self._snap_armed
                base_id = self._snap_arm_base_id
                meta = self._last_spectate_meta
            if armed:
                self._send_cmd(f"SNAP_ARM 1 {base_id}" if base_id else "SNAP_ARM 1")
            if meta:
                self._send_cmd(f"SPECTATE_META {meta}")
        elif kind == "STANDBY_READY":
            self._on_client_state("standby", sid)
            self._on_status("Standby Ready — waiting to spectate or play")
            with self._lock:
                pending = self._pending_spectate_cmd
                self._pending_spectate_cmd = None
                meta = self._last_spectate_meta
            if meta:
                self._send_cmd(f"SPECTATE_META {meta}")
            if pending:
                self._send_cmd(pending)
        elif kind == "SPECTATING":
            cab = kv.get("cab", "1")
            self._on_client_state("observing", sid)
            self._on_status(f"Spectating live match (P{cab} view — Left/Right to switch)")
            with self._lock:
                meta = self._last_spectate_meta
            if meta:
                self._send_cmd(f"SPECTATE_META {meta}")
        elif kind == "SPECTATE_POV":
            slot = kv.get("slot", "1")
            self._on_status(f"Spectating live match (P{slot} view — Left/Right to switch)")
        elif kind == "SNAP_READY":
            idx = ev.find(" path=")
            snap_path = ev[idx + 6 :].strip() if idx != -1 else ""
            if snap_path and self._on_snap_ready:
                self._on_snap_ready({
                    "slot": int(kv.get("slot", "0")),
                    "cab": int(kv.get("cab", "1")),
                    "prod": int(kv.get("prod", "0")),
                    "fed": [int(kv.get(f"fed{i}", "0")) for i in range(4)],
                    "delta": kv.get("delta", "0") == "1",
                    "baseId": kv.get("baseId", ""),
                    "path": snap_path,
                })
        elif kind == "MATCH_END":
            res = kv.get("result")
            if res in ("WIN", "LOSS"):
                self._on_match_result(res, sid)
        elif kind == "REPLAY_SAVED":
            if self._on_replay_saved:
                self._on_replay_saved()
        elif kind in ("STANDBY_RELOAD_NEEDED", "ACTIVATE_RELOAD_NEEDED"):
            threading.Thread(target=self._relaunch_current, daemon=True).start()

    def stop(self, terminate_if_standby: bool = True):
        self._stop_evt.set()
        with self._lock:
            sock = self._sock
            self._sock = None
            self._peer_addr = None
            was_standby = self._mode == "standby"
            self._mode = None
            self._pending_spectate_cmd = None
            self._last_assign = None
            proc = self._proc
            if not (terminate_if_standby and was_standby):
                self._proc = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if terminate_if_standby and was_standby and proc is not None and proc.poll() is None:
            self._terminate_proc()


def get_hd_textures_enabled() -> bool:
    try:
        if os.path.isfile(CONFIG_XML):
            root = ET.parse(CONFIG_XML).getroot()
            pref = root.find("./Preference[@Name='renderer.hdtextures']")
            if pref is not None:
                return str(pref.get("Value") or "").strip().lower() == "true"
    except Exception:
        pass
    return False


def set_hd_textures_enabled(enabled: bool) -> bool:
    if os.path.exists(CONFIG_XML):
        tree = ET.parse(CONFIG_XML)
        root = tree.getroot()
    else:
        os.makedirs(os.path.dirname(CONFIG_XML), exist_ok=True)
        root = ET.Element("Config")
        tree = ET.ElementTree(root)
    set_preference(root, "renderer.hdtextures", "boolean", "true" if enabled else "false")
    ET.indent(tree, space="\t")
    tree.write(CONFIG_XML, encoding="utf-8", xml_declaration=False)
    return bool(enabled)


def get_local_texture_pack_status() -> dict:
    installed_ver = ""
    file_count = 0
    total_bytes = 0
    if os.path.isdir(TEXTURES_REPLACEMENTS_DIR):
        meta_path = os.path.join(TEXTURES_REPLACEMENTS_DIR, "pack_info.json")
        if os.path.isfile(meta_path):
            try:
                meta = json.loads(open(meta_path, "r", encoding="utf-8").read())
                if isinstance(meta, dict):
                    installed_ver = str(meta.get("version") or "").strip()
            except Exception:
                pass
        for dirpath, _dirnames, filenames in os.walk(TEXTURES_REPLACEMENTS_DIR):
            for fn in filenames:
                low = fn.lower()
                if low.endswith((".png", ".jpg", ".jpeg")):
                    file_count += 1
                    try:
                        total_bytes += os.path.getsize(os.path.join(dirpath, fn))
                    except OSError:
                        pass
    return {
        "installedVersion": installed_ver,
        "fileCount": file_count,
        "totalBytes": total_bytes,
        "enabled": get_hd_textures_enabled(),
    }


def load_saved_prefs() -> dict:
    data = {}
    try:
        if os.path.isfile(LOBBY_PREFS_FILE):
            with open(LOBBY_PREFS_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    data = loaded
    except Exception:
        pass
    data.setdefault("saveReplays", DEFAULT_SAVE_REPLAYS)
    try:
        data["maxReplays"] = max(1, min(100, int(data.get("maxReplays", DEFAULT_MAX_REPLAYS))))
    except Exception:
        data["maxReplays"] = DEFAULT_MAX_REPLAYS
    return data


def save_saved_prefs(prefs: dict):
    try:
        os.makedirs(PLAY_DATA_DIR, exist_ok=True)
        existing = load_saved_prefs()
        raw_max = prefs.get("maxReplays", existing.get("maxReplays", DEFAULT_MAX_REPLAYS))
        try:
            max_replays = max(1, min(100, int(raw_max)))
        except Exception:
            max_replays = DEFAULT_MAX_REPLAYS
        cleaned = {
            "name": str(prefs.get("name", existing.get("name", "Player")) or "Player").strip() or "Player",
            "ip": str(prefs.get("ip", existing.get("ip", "")) or "").strip(),
            "game": str(prefs.get("game", existing.get("game", DEFAULT_GAME)) or DEFAULT_GAME),
            "saveReplays": bool(prefs.get("saveReplays", existing.get("saveReplays", DEFAULT_SAVE_REPLAYS))),
            "maxReplays": max_replays,
        }
        with open(LOBBY_PREFS_FILE, "w", encoding="utf-8") as f:
            json.dump(cleaned, f, indent=2)
    except Exception:
        pass


class LobbyBridge:
    def __init__(self):
        self._window = None
        self._closed = False
        self._sio = socketio.Client(reconnection=True)
        self._current_room: str | None = None
        self._connected_game: str | None = None
        self._selected_game: str = DEFAULT_GAME
        self._rom_hash: str | None = None
        self._rooms_data: list[dict] = []
        self._play_version: str = get_play_version()
        self._last_connect_error: str | None = None
        self._p2p_self_slot: int | None = None
        self._p2p_prober = P2PProber(self._on_p2p_probe_update)
        self._queue_ctrl = PlayQueueController(
            self._on_queue_client_state,
            self._on_queue_match_result,
            lambda text: self._emit_ui("status", {"text": text}),
            lambda err: self._show_dialog("Queue Launch Failed", err, is_error=True),
            on_snap_ready=self._on_queue_snap_ready,
            on_replay_saved=lambda: self._emit_ui("replays_updated", {}),
        )
        self._queue_snap_upload_path: str | None = None
        self._queue_snap_socket_id: str | None = None
        self._queue_dl_snap_file: str | None = None
        self._queue_base_snap_file: str | None = None
        self._queue_cached_base_id: str | None = None
        self._queue_base_lock = threading.Lock()
        self._self_member_id: str | None = None
        self._last_damage_level: int = DEFAULT_DAMAGE_LEVEL
        self._last_timer: int = DEFAULT_TIMER
        self._update_lock = threading.Lock()
        self._update_info: dict | None = None
        self._update_busy: bool = False
        self._tex_lock = threading.Lock()
        self._tex_latest: dict | None = None
        self._tex_busy: bool = False

        self._bind_socket_events()

    def _attach_window(self, window):
        self._window = window

    def _emit_ui(self, event_name: str, payload: dict):
        if self._closed or self._window is None:
            return
        try:
            js = f"window.__gsdOnEvent({json.dumps(event_name)}, {json.dumps(payload)})"
            self._window.evaluate_js(js)
        except Exception:
            pass

    def _show_dialog(self, title: str, message: str, is_error: bool = False):
        self._emit_ui("dialog", {"title": title, "message": message, "isError": is_error})

    def _bind_socket_events(self):
        @self._sio.event
        def connect():
            self._last_connect_error = None
            game_id = self._connected_game or self._selected_game or DEFAULT_GAME
            self._connected_game = game_id
            self._emit_ui(
                "connection",
                {
                    "state": "connected",
                    "game": game_id,
                    "playVersion": self._play_version,
                    "romHash": self._rom_hash,
                },
            )

        @self._sio.event
        def connect_error(data):
            if isinstance(data, dict) and data.get("message"):
                self._last_connect_error = str(data["message"])
            elif data:
                self._last_connect_error = str(data)

        @self._sio.event
        def disconnect():
            self._p2p_prober.stop()
            self._queue_ctrl.stop(terminate_if_standby=True)
            self._p2p_self_slot = None
            self._current_room = None
            self._connected_game = None
            self._rooms_data = []
            self._emit_ui(
                "connection",
                {
                    "state": "disconnected",
                    "game": None,
                    "playVersion": self._play_version,
                    "statusText": "Disconnected",
                },
            )

        @self._sio.on("server_info")
        def on_server_info(info):
            if isinstance(info, dict):
                relay_avail = bool(info.get("relayAvailable", False))
                server_game = info.get("game")
                if server_game in SUPPORTED_GAMES:
                    self._connected_game = server_game
                if info.get("selfMemberId"):
                    self._self_member_id = str(info.get("selfMemberId"))
                self._emit_ui(
                    "server_info",
                    {
                        "relayAvailable": relay_avail,
                        "game": server_game,
                        "selfMemberId": info.get("selfMemberId"),
                    },
                )

        @self._sio.on("rooms_update")
        def on_rooms_update(data):
            self._rooms_data = data if isinstance(data, list) else []
            if self._current_room is not None and not any(
                r.get("id") == self._current_room for r in self._rooms_data
            ):
                self._p2p_prober.stop()
                self._p2p_self_slot = None
                self._current_room = None
            self._push_spectate_meta()
            self._emit_ui("rooms_update", {"rooms": self._rooms_data})

        @self._sio.on("online_count")
        def on_online_count(count):
            if type(count) is int and count >= 0:
                self._emit_ui("status", {"onlineCount": count})

        @self._sio.on("joined_room")
        def on_joined(data):
            if not isinstance(data, dict):
                return
            room_id = data.get("roomId")
            use_relay = data.get("useRelay")
            self_slot = data.get("selfSlot")
            self._current_room = room_id
            if data.get("selfMemberId"):
                self._self_member_id = str(data.get("selfMemberId"))
            if use_relay is True:
                self._p2p_prober.stop()
                self._p2p_self_slot = None
            elif isinstance(self_slot, int):
                self._p2p_self_slot = self_slot
            self._push_spectate_meta()
            self._emit_ui(
                "joined_room",
                {
                    "roomId": room_id,
                    "useRelay": use_relay,
                    "selfSlot": self_slot,
                    "selfMemberId": data.get("selfMemberId"),
                },
            )

        @self._sio.on("p2p_peers")
        def on_p2p_peers(data):
            if not isinstance(data, dict):
                return
            room_id = data.get("roomId")
            self_slot = data.get("selfSlot")
            self_target = str(data.get("selfTarget") or "")
            peers = data.get("peers")
            if not room_id or room_id != self._current_room or not isinstance(peers, list):
                self._p2p_prober.stop()
                self._p2p_self_slot = None
                return
            if isinstance(self_slot, int):
                self._p2p_self_slot = self_slot
            self._p2p_prober.start_or_update(room_id, self._p2p_self_slot or 1, self_target, peers)

        @self._sio.on("left_room")
        def on_left():
            self._p2p_prober.stop()
            self._queue_ctrl.send_spectate_meta("")
            self._queue_ctrl.stop(terminate_if_standby=True)
            self._p2p_self_slot = None
            self._current_room = None
            self._emit_ui("left_room", {})

        @self._sio.on("error_msg")
        def on_error(msg):
            self._show_dialog("Lobby", str(msg), is_error=False)

        @self._sio.on("rtt_ping")
        def on_rtt_ping(_payload=None):
            return True

        @self._sio.on("launch_game")
        def on_launch(data):
            self._handle_launch(data)

        @self._sio.on("queue_assign")
        def on_queue_assign(data):
            self._handle_queue_assign(data)

        @self._sio.on("queue_snap_arm")
        def on_queue_snap_arm(data):
            if isinstance(data, dict):
                armed = bool(data.get("armed", False))
                self._queue_snap_upload_path = str(data.get("snapPath") or "") or None
                self._queue_snap_socket_id = str(data.get("socketId") or "") or self._sio.get_sid()
                base_id = str(data.get("baseId") or "").strip().lower() or None
                base_rel = str(data.get("baseSnapPath") or "").strip() or None
                self._queue_ctrl.set_snap_armed(armed, base_id=base_id)
                if armed and base_id and base_rel and self._queue_cached_base_id != base_id:
                    sid_use = self._queue_snap_socket_id
                    threading.Thread(
                        target=self._ensure_snap_base,
                        args=(base_id, base_rel, sid_use),
                        daemon=True,
                    ).start()

        @self._sio.on("queue_spectate_snap")
        def on_queue_spectate_snap(data):
            if isinstance(data, dict):
                threading.Thread(target=self._download_and_spectate, args=(data,), daemon=True).start()

        @self._sio.on("peer_left")
        def on_peer_left(data):
            if isinstance(data, dict):
                slot = int(data.get("slot") or 0)
                if 1 <= slot <= 4:
                    sid_raw = data.get("senderId") or 0
                    try:
                        sid = int(sid_raw, 16) if isinstance(sid_raw, str) else int(sid_raw)
                    except (ValueError, TypeError):
                        sid = 0
                    self._queue_ctrl.send_peer_left(slot - 1, sid)

    @staticmethod
    def _encode_meta_field(text: str) -> str:
        s = str(text or "").replace("\r", " ").replace("\n", " ").strip()
        return s.replace("%", "%25").replace("|", "%7C")

    def _build_spectate_meta(self) -> str:
        if not self._current_room:
            return ""
        room = next((r for r in self._rooms_data if r.get("id") == self._current_room), None)
        if not room or room.get("roomType") != "queue":
            return ""

        active_seats = 2 if room.get("activeSeats") == 2 else 4
        seat_names = ["", "", "", ""]
        for s in room.get("seats") or []:
            slot = int(s.get("slot") or 0)
            if 1 <= slot <= 4 and s.get("occupied"):
                seat_names[slot - 1] = str(s.get("name") or "Player").strip()

        q_entries = room.get("queue") or []
        shown = []
        self_entry = None
        for idx, q in enumerate(q_entries):
            pos = int(q.get("pos") or (idx + 1))
            name = str(q.get("name") or "Player").strip()
            is_self = bool(self._self_member_id and q.get("memberId") == self._self_member_id)
            label = f"{name} (#{pos} You)" if is_self else name
            if idx < 3:
                shown.append(label)
            elif is_self:
                self_entry = label

        next_up = ", ".join(shown)
        if len(q_entries) > 3:
            extra = len(q_entries) - 3
            if self_entry:
                next_up += f", ..., {self_entry}"
            else:
                next_up += f" +{extra}"

        fields = [self._encode_meta_field(n) for n in seat_names]
        fields.append(self._encode_meta_field(next_up))
        fields.append(str(active_seats))
        return "|".join(fields)

    def _push_spectate_meta(self):
        self._queue_ctrl.send_spectate_meta(self._build_spectate_meta())

    def _ensure_snap_base(self, base_id: str, base_rel: str, sid: str) -> bool:
        if (
            not re.fullmatch(r"[0-9a-f]{16}", base_id, re.IGNORECASE)
            or not re.fullmatch(r"/queue-snap/[0-9a-f]{16}\?role=base", base_rel, re.IGNORECASE)
            or not sid
            or not SERVER_URL
        ):
            return False
        with self._queue_base_lock:
            if self._queue_cached_base_id == base_id:
                return True
            max_snap_bytes = 32 * 1024 * 1024
            tmp_path = None
            try:
                url = f"{SERVER_URL.rstrip('/')}{base_rel}"
                req = urllib.request.Request(
                    url,
                    method="GET",
                    headers={
                        "X-Lobby-Token": LOBBY_SECRET,
                        "X-Socket-Id": sid,
                    },
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    cl = resp.headers.get("Content-Length")
                    expected_len = int(cl) if (cl and cl.isdigit()) else -1
                    if expected_len > max_snap_bytes:
                        return False
                    fd, tmp_path = tempfile.mkstemp(prefix=f"gsd_base_{base_id}_", suffix=".st")
                    total = 0
                    with os.fdopen(fd, "wb") as f:
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            total += len(chunk)
                            if total > max_snap_bytes:
                                return False
                            f.write(chunk)
                if total == 0 or (expected_len > 0 and total != expected_len):
                    try:
                        if tmp_path:
                            os.remove(tmp_path)
                    except OSError:
                        pass
                    return False
                old_base = self._queue_base_snap_file
                self._queue_base_snap_file = tmp_path
                self._queue_cached_base_id = base_id
                if old_base and old_base != tmp_path:
                    try:
                        os.remove(old_base)
                    except OSError:
                        pass
                self._queue_ctrl.send_snap_base(base_id, tmp_path)
                return True
            except Exception:
                if tmp_path:
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass
                return False

    def _on_queue_snap_ready(self, info: dict):
        snap_rel = self._queue_snap_upload_path
        sid = self._queue_snap_socket_id or self._sio.get_sid()
        local_path = info.get("path") or ""
        if (
            not snap_rel
            or not re.fullmatch(r"/queue-snap/[0-9a-f]{16}", snap_rel, re.IGNORECASE)
            or not sid
            or not SERVER_URL
            or not os.path.isfile(local_path)
        ):
            return
        is_delta = bool(info.get("delta", False))
        base_id = str(info.get("baseId") or "").strip().lower()
        if not is_delta and re.fullmatch(r"[0-9a-f]{16}", base_id):
            with self._queue_base_lock:
                self._queue_cached_base_id = base_id

        def _upload():
            try:
                params = {
                    "slot": info["slot"],
                    "cab": info["cab"],
                    "prod": info["prod"],
                    "fed0": info["fed"][0],
                    "fed1": info["fed"][1],
                    "fed2": info["fed"][2],
                    "fed3": info["fed"][3],
                    "delta": 1 if is_delta else 0,
                }
                if re.fullmatch(r"[0-9a-f]{16}", base_id):
                    params["baseId"] = base_id
                qs = urlencode(params)
                url = f"{SERVER_URL.rstrip('/')}{snap_rel}?{qs}"
                with open(local_path, "rb") as f:
                    body = f.read()
                req = urllib.request.Request(
                    url,
                    data=body,
                    method="PUT",
                    headers={
                        "Content-Type": "application/octet-stream",
                        "X-Lobby-Token": LOBBY_SECRET,
                        "X-Socket-Id": sid,
                    },
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    resp.read()
            except Exception:
                pass
            finally:
                try:
                    os.remove(local_path)
                except OSError:
                    pass

        threading.Thread(target=_upload, daemon=True).start()

    def _download_and_spectate(self, data: dict):
        snap_rel = str(data.get("snapPath") or "")
        sid = str(data.get("socketId") or "") or self._sio.get_sid()
        if (
            not re.fullmatch(r"/queue-snap/[0-9a-f]{16}", snap_rel, re.IGNORECASE)
            or not sid
            or not SERVER_URL
        ):
            return
        is_delta = bool(data.get("isDelta", False))
        base_id = str(data.get("baseId") or "").strip().lower()
        base_rel = str(data.get("baseSnapPath") or "").strip()
        base_thread = None
        base_ok = [True]
        if is_delta and re.fullmatch(r"[0-9a-f]{16}", base_id) and self._queue_cached_base_id != base_id and base_rel:
            def _fetch_base():
                base_ok[0] = self._ensure_snap_base(base_id, base_rel, sid)
            base_thread = threading.Thread(target=_fetch_base, daemon=True)
            base_thread.start()

        max_snap_bytes = 32 * 1024 * 1024
        tmp_path = None
        try:
            url = f"{SERVER_URL.rstrip('/')}{snap_rel}"
            req = urllib.request.Request(
                url,
                method="GET",
                headers={
                    "X-Lobby-Token": LOBBY_SECRET,
                    "X-Socket-Id": sid,
                },
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                cl = resp.headers.get("Content-Length")
                expected_len = int(cl) if (cl and cl.isdigit()) else -1
                if expected_len > max_snap_bytes:
                    return
                fd, tmp_path = tempfile.mkstemp(prefix="gsd_spec_", suffix=".st")
                total = 0
                with os.fdopen(fd, "wb") as f:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > max_snap_bytes:
                            return
                        f.write(chunk)
            if total == 0 or (expected_len > 0 and total != expected_len):
                try:
                    if tmp_path:
                        os.remove(tmp_path)
                except OSError:
                    pass
                return
            if base_thread is not None:
                base_thread.join(timeout=30)
                if not base_ok[0]:
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass
                    return
            if not is_delta and re.fullmatch(r"[0-9a-f]{16}", base_id):
                with self._queue_base_lock:
                    self._queue_cached_base_id = base_id
            old_tmp = self._queue_dl_snap_file
            self._queue_dl_snap_file = tmp_path
            if old_tmp and old_tmp != tmp_path:
                try:
                    os.remove(old_tmp)
                except OSError:
                    pass
            self._queue_ctrl.send_spectate_load(
                shadow_slot=int(data.get("shadowSlot", 0)),
                shadow_cab=int(data.get("shadowCab", 0)),
                snap_prod=int(data.get("snapProd", 0)),
                snap_fed=list(data.get("snapFed") or [0, 0, 0, 0]),
                snap_path=tmp_path,
            )
        except Exception:
            if tmp_path:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def _on_queue_client_state(self, state: str, sender_id: int):
        if state in ("closed", "booting"):
            with self._queue_base_lock:
                self._queue_cached_base_id = None
        if self._sio.connected and self._current_room is not None:
            try:
                self._sio.emit("queue_client_state", {"state": state, "senderId": sender_id})
            except Exception:
                pass

    def _on_queue_match_result(self, result: str, sender_id: int):
        if self._sio.connected and self._current_room is not None:
            try:
                self._sio.emit("match_result", {"result": result, "senderId": sender_id})
            except Exception:
                pass

    def _handle_queue_assign(self, data):
        try:
            self._p2p_prober.stop()
            if not isinstance(data, dict):
                raise ValueError("Malformed queue_assign payload")
            mode = "standby" if data.get("mode") == "standby" else "active"
            slot = int(data.get("slot", 1))
            targets = str(data.get("targets") or "")
            room_size = int(data.get("maxPlayers") or 4)
            active_room = next((r for r in self._rooms_data if r.get("id") == self._current_room), None)
            game_id = data.get("game") or self._connected_game or self._selected_game or DEFAULT_GAME
            damage_level = data.get("damageLevel")
            if damage_level is None and active_room is not None:
                damage_level = active_room.get("damageLevel")
            if damage_level is None:
                damage_level = self._last_damage_level
            timer = data.get("timer")
            if timer is None and active_room is not None:
                timer = active_room.get("timer")
            if timer is None:
                timer = self._last_timer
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
            lockstep_delay = (
                max(0, min(24, raw_delay))
                if isinstance(raw_delay, int) and not isinstance(raw_delay, bool)
                else 0
            )
            raw_rb = data.get("rollbackFrames")
            rollback_frames = (
                max(0, min(8, raw_rb))
                if isinstance(raw_rb, int) and not isinstance(raw_rb, bool)
                else None
            )
            delay_steps = sanitize_delay_steps(data.get("delaySteps"))
            self._queue_ctrl.apply_assign({
                "mode": mode,
                "slot": slot,
                "targets": targets,
                "room_size": room_size,
                "game_id": game_id,
                "damage_level": damage_level,
                "timer": timer,
                "lockstep_delay": lockstep_delay,
                "rollback_frames": rollback_frames,
                "delay_steps": delay_steps,
                "rom_hash": expected_rom_hash or self._rom_hash or "",
                "relaunch": bool(data.get("relaunch", False)),
            })
        except Exception as e:
            self._on_queue_client_state("closed", 0)
            self._show_dialog("Queue Launch Failed", str(e), is_error=True)
            self._emit_ui("status", {"text": "Queue launch failed"})

    def _on_p2p_probe_update(self, room_id: str, by_slot: dict[int, dict], report_by_id: dict[str, dict | None]):
        if self._sio.connected:
            try:
                self._sio.emit("p2p_rtts", {"roomId": room_id, "rtts": report_by_id})
            except Exception:
                pass
        if room_id == self._current_room:
            str_by_slot = {str(k): v for k, v in by_slot.items()}
            self._emit_ui(
                "p2p_status",
                {"roomId": room_id, "bySlot": str_by_slot, "selfSlot": self._p2p_self_slot},
            )

    def _handle_launch(self, data):
        try:
            self._p2p_prober.stop()
            if not isinstance(data, dict):
                raise ValueError("Malformed launch payload")
            slot = data["slot"]
            targets = data["targets"]
            room_size = data.get("maxPlayers")
            active_room = next((r for r in self._rooms_data if r.get("id") == self._current_room), None)
            if room_size is None and active_room is not None:
                room_size = active_room.get("maxPlayers")
            game_id = data.get("game") or self._connected_game or self._selected_game or DEFAULT_GAME
            damage_level = data.get("damageLevel")
            if damage_level is None and active_room is not None:
                damage_level = active_room.get("damageLevel")
            if damage_level is None:
                damage_level = self._last_damage_level
            timer = data.get("timer")
            if timer is None and active_room is not None:
                timer = active_room.get("timer")
            if timer is None:
                timer = self._last_timer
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
            lockstep_delay = (
                max(0, min(24, raw_delay))
                if isinstance(raw_delay, int) and not isinstance(raw_delay, bool)
                else 0
            )
            raw_rb = data.get("rollbackFrames")
            rollback_frames = (
                max(0, min(8, raw_rb))
                if isinstance(raw_rb, int) and not isinstance(raw_rb, bool)
                else None
            )
            delay_steps = sanitize_delay_steps(data.get("delaySteps"))
            seat_names = ["", "", "", ""]
            if active_room is not None:
                for p in active_room.get("players") or []:
                    pslot = int(p.get("slot") or 0)
                    if 1 <= pslot <= 4:
                        seat_names[pslot - 1] = self._encode_meta_field(p.get("name") or "")
            player_names = "|".join(seat_names) if any(seat_names) else ""
            self._emit_ui(
                "status",
                {"text": f"Launching {game_id} (D{damage_level}/{timer}s) as P{slot}..."},
            )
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
                player_names=player_names,
                rom_hash=expected_rom_hash or self._rom_hash or "",
            )
        except Exception as e:
            self._show_dialog("Launch Failed", str(e), is_error=True)
            self._emit_ui("status", {"text": "Launch failed"})

    # --- Public JS API methods exposed to pywebview ---

    def getInitialState(self):
        self._play_version = get_play_version()
        return {
            "appVersion": APP_VERSION,
            "playVersion": self._play_version,
            "platform": "windows",
            "supportedGames": list(SUPPORTED_GAMES),
            "defaultGame": DEFAULT_GAME,
            "installedGames": get_installed_games(),
            "damageLevels": list(DAMAGE_LEVELS),
            "defaultDamageLevel": DEFAULT_DAMAGE_LEVEL,
            "timerOptions": list(TIMER_OPTIONS),
            "defaultTimer": DEFAULT_TIMER,
            "serverConfigured": bool(SERVER_URL and LOBBY_SECRET),
            "savedPrefs": load_saved_prefs(),
        }

    def getRomHash(self, payload):
        game_id = (payload or {}).get("game") or DEFAULT_GAME
        if game_id not in SUPPORTED_GAMES:
            game_id = DEFAULT_GAME
        self._selected_game = game_id
        missing = get_missing_rom_files(game_id)
        if not uses_rom_hash(game_id):
            self._rom_hash = None
            return {"gameId": game_id, "usesHash": False, "romHash": None, "missingFiles": missing}
        rom_hash = get_rom_hash_safe(game_id)
        self._rom_hash = rom_hash
        return {"gameId": game_id, "usesHash": True, "romHash": rom_hash, "missingFiles": missing}

    def savePrefs(self, payload):
        if isinstance(payload, dict):
            save_saved_prefs(payload)
        return {"ok": True}

    def connect(self, payload):
        if self._sio.connected:
            return {"ok": True}
        if not SERVER_URL or not LOBBY_SECRET:
            self._show_dialog("Configuration Error", "Missing SERVER_URL or LOBBY_SECRET configuration.", is_error=True)
            return {"ok": False}

        data = payload or {}
        if not os.path.isfile(PLAY_EXE):
            self._show_dialog("Missing Play.exe", f"Play.exe was not found in:\n{APP_DIR}", is_error=False)
            return {"ok": False}

        self._play_version = get_play_version()
        selected_game = data.get("game") or DEFAULT_GAME
        if selected_game not in SUPPORTED_GAMES:
            selected_game = DEFAULT_GAME
        self._selected_game = selected_game

        missing_roms = get_missing_rom_files(selected_game)
        if missing_roms:
            missing_list = "\n".join(f"- {f}" for f in missing_roms)
            self._show_dialog(
                "Missing Game Files",
                f"The following required files for {selected_game} were not found in:\n"
                f"{ARCADE_ROMS_DIR}\n\n{missing_list}",
                is_error=False,
            )
            return {"ok": False}

        rom_hash = None
        if uses_rom_hash(selected_game):
            try:
                rom_hash = compute_rom_hash(selected_game)
            except Exception as e:
                self._show_dialog("Invalid Game Files", str(e), is_error=False)
                return {"ok": False}
            self._rom_hash = rom_hash
            self._emit_ui("rom_info", {"gameId": selected_game, "usesHash": True, "romHash": rom_hash, "missingFiles": []})
        else:
            self._rom_hash = None
            self._emit_ui("rom_info", {"gameId": selected_game, "usesHash": False, "romHash": None, "missingFiles": []})

        ip_val = str(data.get("ip") or "").strip()
        if ip_val:
            try:
                validate_ip_or_ip_port(ip_val)
            except ValueError:
                self._show_dialog("Invalid IP", "Enter a valid IP or IP:Port, or leave it blank.", is_error=False)
                return {"ok": False}

        self._connected_game = selected_game
        self._emit_ui(
            "connection",
            {
                "state": "connecting",
                "game": selected_game,
                "playVersion": self._play_version,
                "romHash": self._rom_hash,
            },
        )

        def _connect():
            self._last_connect_error = None
            try:
                auth = {
                    "token": LOBBY_SECRET,
                    "version": APP_VERSION,
                    "playVersion": self._play_version,
                    "game": selected_game,
                }
                if rom_hash is not None:
                    auth["romHash"] = rom_hash
                self._sio.connect(
                    SERVER_URL,
                    auth=auth,
                    transports=["polling", "websocket"],
                    wait_timeout=5,
                )
            except Exception as e:
                err_msg = self._last_connect_error or str(e)
                self._connected_game = None
                self._emit_ui(
                    "connection",
                    {
                        "state": "disconnected",
                        "game": None,
                        "playVersion": self._play_version,
                        "statusText": "Connection failed",
                    },
                )
                self._show_dialog("Connection Error", err_msg, is_error=True)

        threading.Thread(target=_connect, daemon=True).start()
        return {"ok": True}

    def disconnect(self):
        if self._sio.connected:
            threading.Thread(target=self._sio.disconnect, daemon=True).start()
        return {"ok": True}

    def joinRoom(self, payload):
        data = payload or {}
        game_id = self._connected_game or data.get("game") or DEFAULT_GAME
        room_id = str(data.get("roomId") or "").strip()
        self._play_version = get_play_version()

        existing = next((r for r in self._rooms_data if r.get("id") == room_id), None)
        if existing:
            room_play_ver = existing.get("playVersion")
            base_room_ver = re.sub(
                r"-\d+-g[0-9a-f]+(?:-dirty)?$",
                "",
                re.sub(r"^v", "", str(room_play_ver or "").strip(), flags=re.I),
                flags=re.I,
            )
            base_my_ver = re.sub(
                r"-\d+-g[0-9a-f]+(?:-dirty)?$",
                "",
                re.sub(r"^v", "", str(self._play_version or "").strip(), flags=re.I),
                flags=re.I,
            )
            if (
                room_play_ver
                and room_play_ver != "unknown"
                and not room_play_ver.endswith("+")
                and self._play_version
                and base_room_ver != base_my_ver
            ):
                self._show_dialog(
                    "Play! Version Mismatch",
                    f'Room "{room_id}" requires Play! {room_play_ver}, but you have {self._play_version}.',
                    is_error=False,
                )
                return {"ok": False}

        damage_level = int(data.get("damageLevel", DEFAULT_DAMAGE_LEVEL))
        timer = int(data.get("timer", DEFAULT_TIMER))
        self._last_damage_level = damage_level
        self._last_timer = timer

        emit_payload = {
            "roomId": room_id,
            "name": str(data.get("name") or "Player").strip() or "Player",
            "ip": str(data.get("ip") or "").strip(),
            "roomType": "queue" if data.get("roomType") == "queue" else "standard",
            "activeSeats": int(data.get("activeSeats", 4)),
            "maxPlayers": int(data.get("maxPlayers", 4)),
            "playVersion": self._play_version,
            "useRelay": bool(data.get("useRelay", True)),
            "game": game_id,
            "damageLevel": damage_level,
            "timer": timer,
        }

        if uses_rom_hash(game_id):
            try:
                self._rom_hash = compute_rom_hash(game_id)
                self._emit_ui(
                    "rom_info",
                    {"gameId": game_id, "usesHash": True, "romHash": self._rom_hash, "missingFiles": []},
                )
            except Exception as e:
                self._show_dialog("Invalid Game Files", str(e), is_error=False)
                return {"ok": False}
            emit_payload["romHash"] = self._rom_hash
        else:
            self._rom_hash = None

        self._sio.emit("join_room", emit_payload)
        return {"ok": True}

    def leaveRoom(self):
        self._sio.emit("leave_room")
        return {"ok": True}

    def updateRoomSettings(self, payload):
        if not self._sio.connected or self._current_room is None:
            return {"ok": False}
        data = payload or {}
        max_players = int(data.get("maxPlayers", 4))
        damage_level = int(data.get("damageLevel", DEFAULT_DAMAGE_LEVEL))
        timer = int(data.get("timer", DEFAULT_TIMER))
        self._last_damage_level = damage_level
        self._last_timer = timer
        self._sio.emit(
            "update_room_settings",
            {
                "activeSeats": int(data.get("activeSeats", 4)),
                "maxPlayers": max_players,
                "damageLevel": damage_level,
                "timer": timer,
            },
        )
        return {"ok": True}

    def toggleReady(self):
        self._sio.emit("toggle_ready")
        return {"ok": True}

    def openUrl(self, payload):
        url = str((payload or {}).get("url") or "").strip()
        if not url or any(ch.isspace() or ord(ch) < 32 for ch in url):
            return {"ok": False}
        parsed = urlparse(url)
        if parsed.scheme == "https" and parsed.netloc:
            webbrowser.open(url)
            return {"ok": True}
        return {"ok": False}

    def listReplays(self):
        return {"ok": True, "replays": list_replays()}

    def watchReplay(self, payload):
        file_name = str((payload or {}).get("fileName") or "").strip()
        try:
            if not os.path.isfile(PLAY_EXE):
                raise FileNotFoundError(f"Play.exe was not found in:\n{APP_DIR}")
            replay_path = resolve_replay_path(file_name)
            meta = read_replay_metadata(replay_path)
            if not meta:
                raise ValueError("Replay file is corrupted or unsupported.")
            game_id = str(meta.get("game") or DEFAULT_GAME)
            validate_game_id(game_id)
            missing_roms = get_missing_rom_files(game_id)
            if missing_roms:
                missing_list = "\n".join(f"- {f}" for f in missing_roms)
                raise FileNotFoundError(
                    f"Missing required files for {game_id} in:\n{ARCADE_ROMS_DIR}\n\n{missing_list}"
                )
            expected_hash = str(meta.get("romHash") or "").strip()
            if uses_rom_hash(game_id) and expected_hash:
                actual_hash = compute_rom_hash(game_id)
                if actual_hash != expected_hash:
                    raise ValueError(
                        f"ROM mismatch for this replay (recorded with {expected_hash}, yours is {actual_hash})."
                    )
            launch_seq = _begin_play_launch_seq()
            update_config_xml(
                "",
                lockstep_delay=0,
                rollback_frames=0,
                standby=True,
                ctrl_port=0,
                ctrl_token="",
                player_names="",
                replay_save=False,
                replay_game=game_id,
                replay_rom_hash=expected_hash,
                replay_play_path=replay_path,
            )
            proc = subprocess.Popen([PLAY_EXE, "--arcade", game_id], cwd=APP_DIR)
            _watch_play_exit_cleanup(proc, launch_seq, game_id, reset_backupram=False)
            self._emit_ui("status", {"text": f"Playing replay ({game_id})..."})
            return {"ok": True}
        except Exception as e:
            self._show_dialog("Replay Failed", str(e), is_error=True)
            return {"ok": False}

    def deleteReplay(self, payload):
        file_name = str((payload or {}).get("fileName") or "").strip()
        try:
            replay_path = resolve_replay_path(file_name)
            os.remove(replay_path)
            return {"ok": True, "replays": list_replays()}
        except Exception as e:
            self._show_dialog("Delete Failed", str(e), is_error=True)
            return {"ok": False, "replays": list_replays()}

    def togglePinReplay(self, payload):
        file_name = str((payload or {}).get("fileName") or "").strip()
        try:
            src = resolve_replay_path(file_name)
            base = os.path.basename(src)
            target_name = base[6:] if base.startswith("saved_") else ("saved_" + base)
            if not target_name.endswith(".gsdrep") or len(target_name) <= 7:
                raise ValueError("Invalid target filename.")
            dst = os.path.join(REPLAYS_DIR, target_name)
            if os.path.exists(dst) and os.path.realpath(dst) != os.path.realpath(src):
                stem = target_name[:-7]
                for i in range(1, 100):
                    cand = os.path.join(REPLAYS_DIR, f"{stem}_{i}.gsdrep")
                    if not os.path.exists(cand):
                        dst = cand
                        break
            os.replace(src, dst)
            return {"ok": True, "replays": list_replays()}
        except Exception as e:
            self._show_dialog("Pin Failed", str(e), is_error=True)
            return {"ok": False, "replays": list_replays()}

    def importReplay(self):
        tmp_path = None
        try:
            if self._window is None:
                return {"ok": False, "replays": list_replays()}
            open_mode = getattr(getattr(webview, "FileDialog", None), "OPEN", None)
            if open_mode is None:
                open_mode = getattr(webview, "OPEN_DIALOG", 10)
            chosen = self._window.create_file_dialog(
                open_mode,
                allow_multiple=False,
                file_types=("GSD Replays (*.gsdrep)", "All files (*.*)"),
            )
            if not chosen:
                return {"ok": False, "replays": list_replays()}
            src_path = chosen[0] if isinstance(chosen, (list, tuple)) else str(chosen)
            if not src_path or not os.path.isfile(src_path):
                raise FileNotFoundError("Selected replay file not found.")
            os.makedirs(REPLAYS_DIR, exist_ok=True)
            base = os.path.basename(src_path)
            stem = base[:-7] if base.endswith(".gsdrep") else base
            stem = re.sub(r"[^A-Za-z0-9_-]", "", stem)[:64] or "replay"
            if stem.startswith("imp_"):
                stem = stem[4:]
            if not stem.startswith("saved_"):
                stem = "saved_" + stem
            dst = os.path.join(REPLAYS_DIR, stem + ".gsdrep")
            for i in range(1, 100):
                if not os.path.exists(dst):
                    break
                dst = os.path.join(REPLAYS_DIR, f"{stem}_{i}.gsdrep")
            tmp_path = dst + ".tmp"
            max_bytes = 64 * 1024 * 1024
            copied = 0
            with open(src_path, "rb") as src_f, open(tmp_path, "wb") as dst_f:
                while True:
                    chunk = src_f.read(65536)
                    if not chunk:
                        break
                    copied += len(chunk)
                    if copied > max_bytes:
                        raise ValueError("File exceeds maximum replay size (64 MB).")
                    dst_f.write(chunk)
            meta = validate_replay_file(tmp_path)
            if not meta:
                raise ValueError("Selected file is not a valid or supported GSD replay (.gsdrep).")
            os.replace(tmp_path, dst)
            tmp_path = None
            self._emit_ui("status", {"text": f"Imported replay: {os.path.basename(dst)}"})
            return {"ok": True, "replays": list_replays()}
        except Exception as e:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            self._show_dialog("Import Failed", str(e), is_error=True)
            return {"ok": False, "replays": list_replays()}

    def openReplaysFolder(self):
        try:
            os.makedirs(REPLAYS_DIR, exist_ok=True)
            os.startfile(REPLAYS_DIR)
            return {"ok": True}
        except Exception:
            return {"ok": False}

    def getTexturePackStatus(self):
        st = get_local_texture_pack_status()
        with self._tex_lock:
            st["busy"] = self._tex_busy
            st["latest"] = dict(self._tex_latest) if self._tex_latest else None
        st["ok"] = True
        return st

    def setHdTexturesEnabled(self, payload):
        enabled = bool((payload or {}).get("enabled", False))
        try:
            actual = set_hd_textures_enabled(enabled)
            return {"ok": True, "enabled": actual}
        except Exception as e:
            self._show_dialog("Settings Error", str(e), is_error=True)
            return {"ok": False, "enabled": get_hd_textures_enabled()}

    def openTexturesFolder(self):
        try:
            os.makedirs(TEXTURES_REPLACEMENTS_DIR, exist_ok=True)
            os.startfile(TEXTURES_REPLACEMENTS_DIR)
            return {"ok": True}
        except Exception:
            return {"ok": False}

    def removeTexturePack(self):
        with self._tex_lock:
            if self._tex_busy:
                return {"ok": False}
        try:
            if os.path.isdir(TEXTURES_REPLACEMENTS_DIR):
                shutil.rmtree(TEXTURES_REPLACEMENTS_DIR)
            set_hd_textures_enabled(False)
            self._emit_ui("status", {"text": "HD Texture Pack removed."})
            return {"ok": True}
        except Exception as e:
            self._show_dialog("Uninstall Failed", str(e), is_error=True)
            return {"ok": False}

    def checkTexturePackUpdate(self):
        def _check():
            try:
                info = fetch_latest_hd_pack_release()
                with self._tex_lock:
                    self._tex_latest = info
                self._emit_ui("texture_pack", {"status": "checked", "latest": info})
            except Exception as e:
                self._emit_ui("texture_pack", {"status": "checked", "latest": None, "error": f"Check failed: {e}"})

        threading.Thread(target=_check, daemon=True).start()
        return {"ok": True}

    def downloadTexturePack(self):
        with self._tex_lock:
            if self._tex_busy:
                return {"ok": False}
            info = dict(self._tex_latest) if self._tex_latest else None
            self._tex_busy = True

        def _do_download():
            work_dir = tempfile.mkdtemp(prefix="gsd_hdpack_")
            zip_path = os.path.join(work_dir, "hd_pack.zip")
            stage_dir = os.path.join(work_dir, "stage")
            try:
                rel = info or fetch_latest_hd_pack_release()
                if not rel:
                    raise RuntimeError("No HD Texture Pack release found on GitHub yet.")
                with self._tex_lock:
                    self._tex_latest = rel
                ver = rel["version"]
                dl_url = rel["url"]
                expected_sha256 = rel.get("sha256")

                self._emit_ui("texture_pack", {"status": "downloading", "percent": 0, "message": f"Downloading v{ver}..."})
                opener = urllib.request.build_opener(_StrictHdPackRedirectHandler())
                req = urllib.request.Request(dl_url, headers={"User-Agent": f"GSDLobby/{APP_VERSION}"})
                downloaded = 0
                last_emit_t = 0.0
                hasher = hashlib.sha256()
                with opener.open(req, timeout=60) as resp:
                    if not is_allowed_hd_pack_url(resp.geturl()):
                        raise RuntimeError("Blocked unexpected redirect URL during HD pack download.")
                    total = int(resp.headers.get("Content-Length") or rel.get("size") or 0)
                    if total > HD_PACK_MAX_BYTES:
                        raise RuntimeError("HD Texture Pack exceeds maximum allowed size.")
                    with open(zip_path, "wb") as out_f:
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            downloaded += len(chunk)
                            if downloaded > HD_PACK_MAX_BYTES:
                                raise RuntimeError("HD Texture Pack download exceeded maximum allowed size.")
                            hasher.update(chunk)
                            out_f.write(chunk)
                            now = time.monotonic()
                            if now - last_emit_t >= 0.15 or (total > 0 and downloaded >= total):
                                last_emit_t = now
                                pct = int(downloaded * 100 / total) if total > 0 else 0
                                dl_mb = downloaded / (1024 * 1024)
                                tot_mb = total / (1024 * 1024) if total > 0 else 0.0
                                msg = (
                                    f"Downloading v{ver}... {pct}% ({dl_mb:.1f} / {tot_mb:.1f} MB)"
                                    if total > 0
                                    else f"Downloading v{ver}... ({dl_mb:.1f} MB)"
                                )
                                self._emit_ui("texture_pack", {"status": "downloading", "percent": pct, "message": msg})

                if not expected_sha256:
                    raise RuntimeError("HD Texture Pack release is missing a SHA-256 integrity digest.")
                actual_sha256 = hasher.hexdigest().lower()
                if not hmac.compare_digest(actual_sha256, expected_sha256):
                    raise RuntimeError("Downloaded HD Texture Pack failed SHA-256 verification.")

                self._emit_ui("texture_pack", {"status": "installing", "percent": 100, "message": f"Extracting v{ver}..."})
                count = safe_extract_texture_zip(zip_path, stage_dir)
                if count <= 0:
                    raise RuntimeError("Archive contained no texture files.")

                meta_path = os.path.join(stage_dir, "pack_info.json")
                if not os.path.isfile(meta_path):
                    with open(meta_path, "w", encoding="utf-8") as mf:
                        json.dump({"version": ver, "fileCount": count}, mf, indent=2)

                os.makedirs(os.path.dirname(TEXTURES_REPLACEMENTS_DIR), exist_ok=True)
                if os.path.isdir(TEXTURES_REPLACEMENTS_DIR):
                    shutil.rmtree(TEXTURES_REPLACEMENTS_DIR)
                shutil.move(stage_dir, TEXTURES_REPLACEMENTS_DIR)
                set_hd_textures_enabled(True)

                with self._tex_lock:
                    self._tex_busy = False
                self._emit_ui("status", {"text": f"Installed HD Texture Pack v{ver} ({count} textures)."})
                self._emit_ui("texture_pack", {"status": "installed", "message": f"Installed v{ver} ({count} textures) — HD Textures enabled!"})
            except Exception as e:
                with self._tex_lock:
                    self._tex_busy = False
                self._emit_ui("texture_pack", {"status": "error", "message": f"Failed: {e}"})
            finally:
                shutil.rmtree(work_dir, ignore_errors=True)

        threading.Thread(target=_do_download, daemon=True).start()
        return {"ok": True}

    def checkForUpdates(self, payload=None):
        force_show = bool((payload or {}).get("forceShow", False))

        def _check():
            try:
                info = fetch_latest_github_release()
                if not info:
                    return
                latest = info["version"]
                self._play_version = get_play_version()
                needs_update = is_newer_version(latest, APP_VERSION) or (
                    bool(self._play_version)
                    and self._play_version != "unknown"
                    and is_newer_version(latest, self._play_version)
                )
                if needs_update:
                    with self._update_lock:
                        self._update_info = info
                    self._emit_ui(
                        "update",
                        {
                            "status": "available",
                            "version": latest,
                            "notes": info["notes"],
                            "forceShow": force_show,
                        },
                    )
                elif force_show:
                    self._emit_ui("update", {"status": "up_to_date"})
            except Exception:
                pass

        threading.Thread(target=_check, daemon=True).start()
        return {"ok": True}

    def startUpdate(self):
        with self._update_lock:
            if self._update_busy:
                return {"ok": False}
            info = dict(self._update_info) if self._update_info else None
            if not info:
                return {"ok": False}
            self._update_busy = True

        if not getattr(sys, "frozen", False):
            with self._update_lock:
                self._update_busy = False
            self.openUrl({"url": info.get("htmlUrl") or GITHUB_RELEASES_URL})
            self._emit_ui(
                "update",
                {
                    "status": "error",
                    "message": "Running from source — opened GitHub release in browser.",
                },
            )
            return {"ok": False}

        def _do_update():
            ver = info["version"]
            dl_url = info["url"]
            expected_sha256 = info.get("sha256")
            pid = os.getpid()
            ppid = os.getppid()
            work_dir = tempfile.mkdtemp(prefix="gsd_upd_")
            zip_path = os.path.join(work_dir, "update.zip")
            stage_dir = os.path.join(work_dir, "stage")
            ps1_path = os.path.join(work_dir, "apply_update.ps1")
            try:
                self._queue_ctrl.stop(terminate_if_standby=True)
                if is_play_exe_running():
                    raise RuntimeError("Please close Play.exe first, then click Retry.")

                self._emit_ui(
                    "update",
                    {
                        "status": "downloading",
                        "percent": 0,
                        "message": f"Downloading v{ver}...",
                    },
                )
                opener = urllib.request.build_opener(_StrictUpdateRedirectHandler())
                req = urllib.request.Request(
                    dl_url,
                    headers={"User-Agent": f"GSDLobby/{APP_VERSION}"},
                )
                downloaded = 0
                last_emit_t = 0.0
                hasher = hashlib.sha256()
                with opener.open(req, timeout=60) as resp:
                    if not is_allowed_update_url(resp.geturl()):
                        raise RuntimeError("Blocked unexpected redirect URL during update download.")
                    total = int(resp.headers.get("Content-Length") or info.get("size") or 0)
                    if total > UPDATE_MAX_BYTES:
                        raise RuntimeError("Update package exceeds maximum allowed size.")
                    with open(zip_path, "wb") as out_f:
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            downloaded += len(chunk)
                            if downloaded > UPDATE_MAX_BYTES:
                                raise RuntimeError("Update download exceeded maximum allowed size.")
                            hasher.update(chunk)
                            out_f.write(chunk)
                            now = time.monotonic()
                            if now - last_emit_t >= 0.15 or (total > 0 and downloaded >= total):
                                last_emit_t = now
                                pct = int(downloaded * 100 / total) if total > 0 else 0
                                dl_mb = downloaded / (1024 * 1024)
                                tot_mb = total / (1024 * 1024) if total > 0 else 0.0
                                msg = (
                                    f"Downloading v{ver}... {pct}% ({dl_mb:.1f} / {tot_mb:.1f} MB)"
                                    if total > 0
                                    else f"Downloading v{ver}... ({dl_mb:.1f} MB)"
                                )
                                self._emit_ui(
                                    "update",
                                    {"status": "downloading", "percent": pct, "message": msg},
                                )

                if expected_sha256:
                    actual_sha256 = hasher.hexdigest().lower()
                    if not hmac.compare_digest(actual_sha256, expected_sha256):
                        raise RuntimeError("Downloaded update failed SHA-256 integrity verification.")

                self._emit_ui(
                    "update",
                    {"status": "installing", "percent": 100, "message": f"Extracting v{ver}..."},
                )
                os.makedirs(stage_dir, exist_ok=True)
                safe_extract_zip(zip_path, stage_dir)

                if not os.path.isfile(os.path.join(stage_dir, "GSDLobby.exe")) or not os.path.isfile(
                    os.path.join(stage_dir, "Play.exe")
                ):
                    raise RuntimeError("Downloaded archive is missing GSDLobby.exe or Play.exe.")

                if is_play_exe_running():
                    raise RuntimeError("Please close Play.exe first, then click Retry.")

                self._emit_ui(
                    "update",
                    {"status": "installing", "percent": 100, "message": f"Installing v{ver} & restarting..."},
                )

                def ps_quote(s: str) -> str:
                    return "'" + s.replace("'", "''") + "'"

                ps_script = f"""$ErrorActionPreference = 'Stop'
$waitPids = @({pid})
if ({ppid} -gt 0) {{
    $pp = Get-Process -Id {ppid} -ErrorAction SilentlyContinue
    if ($pp -and $pp.ProcessName -ieq 'GSDLobby') {{ $waitPids += {ppid} }}
}}
$workDir = {ps_quote(work_dir)}
$stage = {ps_quote(stage_dir)}
$target = {ps_quote(APP_DIR)}

for ($i = 0; $i -lt 60; $i++) {{
    $alive = $false
    foreach ($wp in $waitPids) {{
        if (Get-Process -Id $wp -ErrorAction SilentlyContinue) {{ $alive = $true; break }}
    }}
    if (-not $alive) {{ break }}
    Start-Sleep -Milliseconds 250
}}

$copied = $false
for ($attempt = 0; $attempt -lt 20; $attempt++) {{
    try {{
        Get-ChildItem -Path $stage -Force | ForEach-Object {{
            Copy-Item -Path $_.FullName -Destination $target -Recurse -Force
        }}
        $copied = $true
        break
    }} catch {{
        Start-Sleep -Milliseconds 500
    }}
}}

if ($copied) {{
    Get-ChildItem Env: | Where-Object {{
        $_.Name -like '_PYI_*' -or $_.Name -like '_MEIPASS*' -or $_.Name -eq 'PYTHONHOME' -or $_.Name -eq 'PYTHONPATH'
    }} | ForEach-Object {{ Remove-Item "Env:$($_.Name)" -ErrorAction SilentlyContinue }}
    Start-Process -FilePath (Join-Path $target 'GSDLobby.exe') -WorkingDirectory $target
}}
Remove-Item -Path $workDir -Recurse -Force -ErrorAction SilentlyContinue
"""
                with open(ps1_path, "w", encoding="utf-8") as sf:
                    sf.write(ps_script)

                # Strip PyInstaller onefile env vars so the relaunched GSDLobby.exe does not try
                # to load python312.dll from the old process's deleted _MEI temp directory.
                meipass = getattr(sys, "_MEIPASS", None)
                meipass_norm = os.path.normcase(os.path.normpath(meipass)) if meipass else ""
                clean_env = {}
                for k, v in os.environ.items():
                    ku = k.upper()
                    if ku.startswith("_PYI_") or ku.startswith("_MEIPASS") or ku in ("PYTHONHOME", "PYTHONPATH"):
                        continue
                    if ku == "PATH" and meipass_norm:
                        parts = [p for p in v.split(os.pathsep) if os.path.normcase(os.path.normpath(p)) != meipass_norm]
                        clean_env[k] = os.pathsep.join(parts)
                    else:
                        clean_env[k] = v

                # Use CREATE_NO_WINDOW without DETACHED_PROCESS: Windows PowerShell 5.1 requires a
                # hidden console host to execute -File scripts when spawned from a GUI (--noconsole) app.
                creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                    subprocess, "CREATE_NEW_PROCESS_GROUP", 0
                )
                subprocess.Popen(
                    [
                        "powershell",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-WindowStyle",
                        "Hidden",
                        "-File",
                        ps1_path,
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=clean_env,
                    creationflags=creation_flags,
                    close_fds=True,
                )

                # Exit cleanly so the detached PowerShell script swaps binaries and relaunches
                self._on_close()
                try:
                    if self._window is not None:
                        self._window.destroy()
                except Exception:
                    pass
                os._exit(0)
            except Exception as e:
                shutil.rmtree(work_dir, ignore_errors=True)
                with self._update_lock:
                    self._update_busy = False
                self._emit_ui("update", {"status": "error", "message": f"Update failed: {e}"})

        threading.Thread(target=_do_update, daemon=True).start()
        return {"ok": True}

    def _on_close(self):
        self._closed = True
        self._p2p_prober.stop()
        self._queue_ctrl.stop(terminate_if_standby=True)
        if self._sio.connected:
            try:
                self._sio.disconnect()
            except Exception:
                pass


_WINDOW_HICONS: list[int] = []


def _apply_hidpi_window_icon(window, icon_path: str) -> None:
    if sys.platform != "win32" or not icon_path or not os.path.isfile(icon_path):
        return
    try:
        hwnd = 0
        native = getattr(window, "native", None)
        if native is not None:
            handle = getattr(native, "Handle", None)
            if handle is not None:
                hwnd = int(handle.ToInt64()) if hasattr(handle, "ToInt64") else int(handle)
        if not hwnd:
            user32 = ctypes.windll.user32
            user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
            user32.FindWindowW.restype = wintypes.HWND
            hwnd = int(user32.FindWindowW(None, window.title) or 0)
        if not hwnd:
            return
        user32 = ctypes.windll.user32
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.SendMessageW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
        ]
        user32.SendMessageW.restype = ctypes.c_ssize_t
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        big_sz = max(64, int(user32.GetSystemMetrics(11) or 32))
        sm_sz = max(32, int(user32.GetSystemMetrics(49) or 16))
        hbig = user32.LoadImageW(None, icon_path, IMAGE_ICON, big_sz, big_sz, LR_LOADFROMFILE)
        hsmall = user32.LoadImageW(None, icon_path, IMAGE_ICON, sm_sz, sm_sz, LR_LOADFROMFILE)
        if hbig:
            _WINDOW_HICONS.append(hbig)
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hbig)
        if hsmall:
            _WINDOW_HICONS.append(hsmall)
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hsmall)
    except Exception:
        pass


def main():
    bridge = LobbyBridge()
    ui_index = resource_path(os.path.join("ui", "index.html"))
    window = webview.create_window(
        f"GSD Lobby v{APP_VERSION}",
        url=ui_index,
        js_api=bridge,
        width=620,
        height=760,
        min_size=(460, 600),
        background_color="#12151c",
    )
    bridge._attach_window(window)
    window.events.closed += bridge._on_close
    icon_path = resource_path(os.path.join("assets", "icon.ico"))
    if os.path.isfile(icon_path):
        window.events.shown += lambda: _apply_hidpi_window_icon(window, icon_path)
    webview.start(icon=icon_path if os.path.isfile(icon_path) else None)


if __name__ == "__main__":
    main()
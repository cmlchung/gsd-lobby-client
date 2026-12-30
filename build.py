import argparse
import json
import os
import re
import subprocess
import sys


def detect_git_version() -> str:
    try:
        out = subprocess.check_output(
            ["git", "describe", "--tags", "--always"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        cleaned = re.sub(r"^v", "", out, flags=re.I)
        if re.match(r"^\d+\.\d+\.\d+", cleaned):
            return cleaned
    except Exception:
        pass
    return ""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--lobby-secret", required=True)
    parser.add_argument("--version", default="")
    args, extra = parser.parse_known_args()

    cfg = {
        "SERVER_URL": args.server_url,
        "LOBBY_SECRET": args.lobby_secret,
    }
    app_version = re.sub(r"^v", "", args.version.strip(), flags=re.I) or detect_git_version()
    if app_version:
        cfg["APP_VERSION"] = app_version

    cfg_file = "build_config.json"
    with open(cfg_file, "w", encoding="utf-8") as f:
        json.dump(cfg, f)

    icon_file = os.path.join("assets", "icon.ico")
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--noconsole",
        "--name", "GSDLobby",
        "--icon", icon_file,
        "--add-data", f"{cfg_file};.",
        "--add-data", "backupram;backupram",
        "--add-data", "ui;ui",
        "--add-data", f"{icon_file};assets",
        *extra,
        "client.py",
    ]

    try:
        subprocess.run(cmd, check=True)
    finally:
        if os.path.exists(cfg_file):
            os.remove(cfg_file)


if __name__ == "__main__":
    main()
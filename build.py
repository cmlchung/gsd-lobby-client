import argparse
import json
import os
import subprocess
import sys

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--lobby-secret", required=True)
    args, extra = parser.parse_known_args()

    cfg_file = "build_config.json"
    with open(cfg_file, "w", encoding="utf-8") as f:
        json.dump(
            {
                "SERVER_URL": args.server_url,
                "LOBBY_SECRET": args.lobby_secret,
            },
            f,
        )

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--noconsole",
        "--name", "GSDLobby",
        "--add-data", f"{cfg_file};.",
        "--add-data", "backupram;backupram",
        "--add-data", "ui;ui",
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
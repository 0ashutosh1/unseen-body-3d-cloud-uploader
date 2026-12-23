#!/usr/bin/env python3
"""Generate separate YouTube and Google Drive OAuth tokens.

Usage:
  python3 generate_cloud_tokens.py youtube
  python3 generate_cloud_tokens.py drive
"""
import sys
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2 import id_token

CLIENT_SECRETS = Path("client_secrets.json")
CONFIG = {
    "youtube": {
        "email": "stickmanuniverse013@gmail.com",
        "scopes": [
            "openid", "email",
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube.readonly",
        ],
        "output": "youtube_token.json",
    },
    "drive": {
        "email": "ayushsingh20112004@gmail.com",
        "scopes": ["openid", "email", "https://www.googleapis.com/auth/drive"],
        "output": "drive_token.json",
    },
}

def main():
    if len(sys.argv) != 2 or sys.argv[1].lower() not in CONFIG:
        raise SystemExit("Usage: python3 generate_cloud_tokens.py youtube|drive")
    service = sys.argv[1].lower()
    config = CONFIG[service]
    if not CLIENT_SECRETS.exists():
        raise SystemExit("Put your Desktop OAuth client JSON here as client_secrets.json.")

    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRETS), config["scopes"])
    creds = flow.run_local_server(
        host="localhost", port=0, access_type="offline",
        prompt="select_account consent", login_hint=config["email"],
        open_browser=True,
    )
    claims = id_token.verify_oauth2_token(
        creds.id_token, Request(), audience=creds.client_id
    )
    actual_email = claims.get("email", "").lower()
    expected_email = config["email"].lower()
    if actual_email != expected_email:
        raise SystemExit(
            f"Wrong account: {actual_email or 'unknown'}. Expected {expected_email}. "
            "No token was saved."
        )
    output = Path(config["output"])
    output.write_text(creds.to_json(), encoding="utf-8")
    try:
        output.chmod(0o600)
    except OSError:
        pass
    print(f"SUCCESS: {output} saved for {actual_email}. Keep it private.")

if __name__ == "__main__":
    main()

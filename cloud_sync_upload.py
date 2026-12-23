#!/usr/bin/env python3
"""100% Cloud Auto-Uploader: Google Drive (UnseenBody3D_Dropzone) -> YouTube (@UnseenBody3D)."""
import io
import json
import os
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo


YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive"]
US_TZ = ZoneInfo("America/New_York")
PEAK_ET_SLOTS = [(9, 0), (12, 30), (17, 0), (19, 30)]


def load_credentials(service: str):
    """Load and refresh the token belonging to the requested Google service."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    if service == "youtube":
        env_name, file_name, scopes = (
            "GOOGLE_YOUTUBE_TOKEN_JSON", "youtube_token.json", YOUTUBE_SCOPES
        )
    elif service == "drive":
        env_name, file_name, scopes = (
            "GOOGLE_DRIVE_TOKEN_JSON", "drive_token.json", DRIVE_SCOPES
        )
    else:
        raise ValueError(f"Unknown OAuth service: {service}")

    token_raw = os.environ.get(env_name, "").strip()
    token_path = Path(file_name)
    if token_raw:
        creds = Credentials.from_authorized_user_info(json.loads(token_raw), scopes)
    elif token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), scopes)
    else:
        raise RuntimeError(f"Missing {env_name} secret or local {file_name}")

    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            if not token_raw:
                token_path.write_text(creds.to_json(), encoding="utf-8")
                try:
                    token_path.chmod(0o600)
                except OSError:
                    pass
        else:
            raise RuntimeError(
                f"{file_name} is invalid/expired or has no refresh token. "
                "Regenerate it with generate_cloud_tokens.py."
            )
    return creds


def clamp_tags(tags: List[str], max_chars: int = 480) -> List[str]:
    cleaned: List[str] = []
    total = 0
    for tag in tags:
        t = str(tag).strip()
        if not t:
            continue
        added = len(t) + (1 if cleaned else 0)
        if total + added > max_chars:
            break
        cleaned.append(t)
        total += added
    return cleaned


def resolve_publish_at_utc(
    publish_at_str: Optional[str],
    now_utc: Optional[datetime] = None,
    used_slots: Optional[Set[str]] = None,
) -> Tuple[str, str]:
    """Return (rfc3339_utc, human_et).

    If the requested slot is past, too soon (<15m), or already used in this run,
    roll forward to the next unused US Eastern Time peak slot.
    """
    now = now_utc or datetime.now(timezone.utc)
    min_allowed = now + timedelta(minutes=15)
    taken = used_slots if used_slots is not None else set()

    dt_et: Optional[datetime] = None
    if publish_at_str:
        s = publish_at_str.strip()
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
            try:
                dt_et = datetime.strptime(s, fmt).replace(tzinfo=US_TZ)
                break
            except ValueError:
                continue
        if dt_et is None:
            try:
                parsed = datetime.fromisoformat(s.replace("Z", "+00:00"))
                dt_et = parsed.astimezone(US_TZ) if parsed.tzinfo else parsed.replace(tzinfo=US_TZ)
            except ValueError:
                dt_et = None

    if dt_et is not None:
        cand_utc = dt_et.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if dt_et.astimezone(timezone.utc) < min_allowed or cand_utc in taken:
            dt_et = None

    if dt_et is None:
        now_et = min_allowed.astimezone(US_TZ)
        candidate = None
        for day_offset in range(0, 14):
            day = (now_et + timedelta(days=day_offset)).date()
            for hh, mm in PEAK_ET_SLOTS:
                slot = datetime(day.year, day.month, day.day, hh, mm, tzinfo=US_TZ)
                slot_utc_str = slot.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                if slot.astimezone(timezone.utc) >= min_allowed and slot_utc_str not in taken:
                    candidate = slot
                    break
            if candidate:
                break
        dt_et = candidate or (now_et + timedelta(hours=1))

    dt_utc = dt_et.astimezone(timezone.utc)
    utc_str = dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    taken.add(utc_str)
    return utc_str, dt_et.strftime("%Y-%m-%d %H:%M %Z")


def group_dropzone_triplets(files: List[Dict]) -> Dict[str, Dict[str, Dict]]:
    """Group Drive files by filename stem into mp4 / json / thumb triplets."""
    groups: Dict[str, Dict[str, Dict]] = {}
    for f in files:
        name = f.get("name", "")
        lower = name.lower()
        stem = Path(name).stem
        if lower.endswith(".mp4"):
            groups.setdefault(stem, {})["mp4"] = f
        elif lower.endswith(".json"):
            groups.setdefault(stem, {})["json"] = f
        elif lower.endswith((".jpg", ".jpeg", ".png")):
            groups.setdefault(stem, {})["thumb"] = f
    return groups


def build_video_body(meta: Dict, publish_utc: str) -> Dict:
    title = str(meta.get("title", "Unseen Body 3D Short")).strip()[:100]
    description = str(meta.get("description", "")).strip()[:5000]
    tags = clamp_tags(meta.get("tags", []))
    category_id = str(meta.get("category_id", "28"))
    made_for_kids = bool(meta.get("made_for_kids", False))

    return {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": category_id,
            "defaultLanguage": "en-US",
            "defaultAudioLanguage": "en-US",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_utc,
            "selfDeclaredMadeForKids": made_for_kids,
        },
        "paidProductPlacementDetails": {
            "hasPaidProductPlacement": False,
        },
    }


def find_or_create_folder(drive, folder_name: str) -> str:
    q = (
        f"mimeType='application/vnd.google-apps.folder' "
        f"and name='{folder_name}' and trashed=false"
    )
    res = drive.files().list(q=q, fields="files(id, name)", pageSize=5).execute()
    items = res.get("files", [])
    if items:
        return items[0]["id"]
    created = drive.files().create(
        body={"name": folder_name, "mimeType": "application/vnd.google-apps.folder"},
        fields="id",
    ).execute()
    return created["id"]


def download_drive_file(drive, file_id: str, dest: Path) -> None:
    from googleapiclient.http import MediaIoBaseDownload
    request = drive.files().get_media(fileId=file_id)
    with io.FileIO(dest, "wb") as fh:
        downloader = MediaIoBaseDownload(fh, request, chunksize=8 * 1024 * 1024)
        done = False
        while not done:
            _, done = downloader.next_chunk()


def wait_for_processing(youtube, video_id: str, timeout_sec: int = 300) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        resp = youtube.videos().list(part="processingDetails", id=video_id).execute()
        items = resp.get("items", [])
        if items:
            status = items[0].get("processingDetails", {}).get("processingStatus")
            if status == "succeeded":
                return True
            if status in ("failed", "terminated"):
                return False
        time.sleep(10)
    return False


def move_file(drive, file_id: str, old_parent: str, new_parent: str) -> None:
    drive.files().update(
        fileId=file_id,
        addParents=new_parent,
        removeParents=old_parent,
        fields="id, parents",
    ).execute()


def main() -> None:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload, MediaIoBaseUpload
    dropzone_name = os.environ.get("DRIVE_DROPZONE_FOLDER", "UnseenBody3D_Dropzone")
    uploaded_name = os.environ.get("DRIVE_UPLOADED_FOLDER", "UnseenBody3D_Uploaded")

    # Use the Drive-folder owner's token for Drive and the channel owner's token for YouTube.
    drive_creds = load_credentials("drive")
    youtube_creds = load_credentials("youtube")
    drive = build("drive", "v3", credentials=drive_creds)
    youtube = build("youtube", "v3", credentials=youtube_creds)

    dropzone_id = find_or_create_folder(drive, dropzone_name)
    uploaded_id = find_or_create_folder(drive, uploaded_name)

    res = drive.files().list(
        q=f"'{dropzone_id}' in parents and trashed=false",
        fields="files(id, name, mimeType, size)",
        pageSize=100,
    ).execute()
    files = res.get("files", [])
    groups = group_dropzone_triplets(files)

    ready_stems = sorted(s for s, g in groups.items() if "mp4" in g and "json" in g)
    if not ready_stems:
        print(f"No ready MP4+JSON pairs found in Drive folder '{dropzone_name}'.")
        return

    print(f"Found {len(ready_stems)} Short(s) ready to upload: {ready_stems}")
    used_slots: Set[str] = set()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for stem in ready_stems:
            bundle = groups[stem]
            mp4_local = tmp_path / bundle["mp4"]["name"]
            json_local = tmp_path / bundle["json"]["name"]
            print(f"\n--- Processing: {stem} ---")
            download_drive_file(drive, bundle["mp4"]["id"], mp4_local)
            download_drive_file(drive, bundle["json"]["id"], json_local)

            meta = json.loads(json_local.read_text(encoding="utf-8"))
            publish_utc, publish_et = resolve_publish_at_utc(
                meta.get("publish_at"), used_slots=used_slots
            )
            body = build_video_body(meta, publish_utc)

            media = MediaFileUpload(
                str(mp4_local),
                mimetype="video/mp4",
                resumable=True,
                chunksize=8 * 1024 * 1024,
            )
            req = youtube.videos().insert(
                part="snippet,status,paidProductPlacementDetails",
                body=body,
                media_body=media,
            )
            response = None
            while response is None:
                _, response = req.next_chunk()

            video_id = response["id"]
            print(f"Uploaded video ID: {video_id} | Scheduled: {publish_et}")

            thumb_status = "No thumbnail file"
            if "thumb" in bundle:
                thumb_local = tmp_path / bundle["thumb"]["name"]
                download_drive_file(drive, bundle["thumb"]["id"], thumb_local)
                print("Waiting for YouTube video processing before setting thumbnail...")
                if wait_for_processing(youtube, video_id, timeout_sec=300):
                    try:
                        youtube.thumbnails().set(
                            videoId=video_id,
                            media_body=MediaFileUpload(str(thumb_local)),
                        ).execute()
                        thumb_status = "Custom thumbnail applied"
                    except Exception as exc:
                        thumb_status = f"Thumbnail skipped ({exc}) — apply in Studio"
                    print(thumb_status)
                else:
                    thumb_status = "Processing timeout — apply thumbnail in Studio"
                    print(thumb_status)

            # Move processed files out of Dropzone into Uploaded
            for key in ("mp4", "json", "thumb"):
                if key in bundle:
                    move_file(drive, bundle[key]["id"], dropzone_id, uploaded_id)

            # Save a clean upload receipt with 1-click Related Video Studio link
            related = meta.get("related_video_recommendation", "Pick latest relevant Short")
            receipt_text = (
                f"Title: {body['snippet']['title']}\n"
                f"Video ID: {video_id}\n"
                f"Watch URL: https://www.youtube.com/watch?v={video_id}\n"
                f"Scheduled (US ET): {publish_et}\n"
                f"Thumbnail: {thumb_status}\n"
                f"Recommended Related Video: {related}\n"
                f"1-Click YouTube Studio Edit Link: https://studio.youtube.com/video/{video_id}/edit\n"
            )
            drive.files().create(
                body={"name": f"{stem}_receipt.txt", "parents": [uploaded_id]},
                media_body=MediaIoBaseUpload(
                    io.BytesIO(receipt_text.encode("utf-8")),
                    mimetype="text/plain",
                ),
                fields="id",
            ).execute()
            print(f"Moved {stem} files to '{uploaded_name}' and saved receipt.")


if __name__ == "__main__":
    main()

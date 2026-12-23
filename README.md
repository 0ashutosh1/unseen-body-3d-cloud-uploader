# Unseen Body 3D — Split-account Cloud Shorts Uploader

Separate OAuth tokens:
- YouTube: `stickmanuniverse013@gmail.com`
- Google Drive: `ayushsingh20112004@gmail.com`

The Drive account must own or have access to `UnseenBody3D_Dropzone` and
`UnseenBody3D_Uploaded`. With this split-token design, the Drive account itself
accesses its folders; sharing them with the YouTube account is not required.

## 1. Enable APIs
In Google Cloud project `quick-hangout-518415-h3`, enable YouTube Data API v3
and Google Drive API.

## 2. OAuth audience
Use External audience for consumer Gmail accounts. If Publishing status is
Testing, add BOTH emails as test users:
- stickmanuniverse013@gmail.com
- ayushsingh20112004@gmail.com

## 3. Generate tokens on your Mac
Place your OAuth Desktop app client JSON beside these scripts as
`client_secrets.json`. Install dependencies:

```bash
python3 -m pip install -r requirements.txt
```

Generate the YouTube token and sign in as the YouTube account:

```bash
python3 generate_cloud_tokens.py youtube
```

Generate the Drive token and sign in as the Drive account:

```bash
python3 generate_cloud_tokens.py drive
```

The script checks the returned Google email and will not save a token for the
wrong account. It creates `youtube_token.json` and `drive_token.json`.

## 4. GitHub Actions secrets
Upload the scripts, requirements, README and workflow to a PRIVATE repository.
Do NOT commit `client_secrets.json`, `youtube_token.json`, or `drive_token.json`.

Add repository secrets:
- `GOOGLE_YOUTUBE_TOKEN_JSON`: complete contents of `youtube_token.json`
- `GOOGLE_DRIVE_TOKEN_JSON`: complete contents of `drive_token.json`

Then Actions → Unseen Body 3D Cloud Auto-Uploader → Run workflow.

## Notes
- Workflow runs hourly at minute 7 UTC.
- Uploads are scheduled privately for the assigned US Eastern Time slots.
- YouTube API quota, channel eligibility, account restrictions and thumbnail
  rules still apply.
- If Google revokes a refresh token, regenerate that service token and replace
  its GitHub secret.
# unseen-body-3d-cloud-uploader

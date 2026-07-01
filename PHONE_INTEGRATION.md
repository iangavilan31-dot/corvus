# CORVUS Phone Integration — iOS & Android

Connect your phone so everything you capture saves to Obsidian and CORVUS can search it.

---

## How It Works

```
iPhone/Android
     │
     ├── Obsidian Mobile App ─────────────────┐
     │   (notes sync via iCloud/Obsidian Sync) │
     │                                         ▼
     └── iOS Shortcuts / Tasker ──► CORVUS API (port 8000)
             (text, voice, photo)       │
                                        ├── saves to Obsidian vault
                                        └── embeds in ChromaDB memory
                                                │
                                            Second Brain
                                        can now find it all
```

---

## Part 1 — Find Your PC's Local IP

On your Windows PC, run:
```
ipconfig
```
Look for **IPv4 Address** under Wi-Fi — e.g. `192.168.1.45`

Your phone and PC must be on the same Wi-Fi network.

---

## Part 2 — Obsidian Sync (Notes appear on both devices)

### Option A: Obsidian Sync (paid, $10/month) — easiest
1. Install **Obsidian** on your iPhone/Android
2. Go to Settings → Sync → Start new sync
3. Connect to your existing vault
4. Notes you create on your phone appear in `~/Documents/ObsidianPKM` within seconds
5. CORVUS's Second Brain auto-picks them up (vault watcher)

### Option B: iCloud Drive (free, Mac/iPhone only)
1. Move your vault folder into `~/Library/Mobile Documents/iCloud~md~obsidian/Documents/`
2. In Obsidian iOS: Open vault → select the iCloud folder
3. Update `settings.vault_dir` in CORVUS config to the new path

### Option C: OneDrive / Dropbox (free, cross-platform)
1. Move vault into your OneDrive or Dropbox folder
2. Install the cloud app on your phone
3. Point Obsidian mobile to the synced folder
4. Update CORVUS config vault path

---

## Part 3 — iOS Shortcuts (Send directly to CORVUS)

These shortcuts work even when you're away from your desk — CORVUS queues them and processes when it's running.

### Quick Note Shortcut

1. Open **Shortcuts** app on iPhone
2. Create new shortcut, name it **"CORVUS Note"**
3. Add these actions:
   ```
   [Ask for Input] — "What's your note?" → save to variable "note_text"
   [URL] → http://192.168.1.45:8000/api/capture/note
   [Get Contents of URL]
     Method: POST
     Headers: Content-Type = application/json
     Body: JSON:
       {
         "text": [note_text],
         "source": "ios_shortcut"
       }
   [Show Result]
   ```
4. Add to home screen or Siri: *"Hey Siri, CORVUS Note"*

### Voice Memo Shortcut

1. Create new shortcut: **"CORVUS Voice"**
2. Actions:
   ```
   [Record Audio] → save to variable "recording"
   [URL] → http://192.168.1.45:8000/api/capture/voice
   [Get Contents of URL]
     Method: POST
     Body: Form (multipart):
       file = [recording]
   [Show Result]
   ```
3. Say *"Hey Siri, CORVUS Voice"* to record and send

### Photo to CORVUS Shortcut

1. Create shortcut: **"CORVUS Photo"**
2. Actions:
   ```
   [Take Photo] → save to variable "photo"
   [Ask for Input] — "Context for this photo?" → variable "ctx"
   [URL] → http://192.168.1.45:8000/api/capture/photo
   [Get Contents of URL]
     Method: POST
     Body: Form (multipart):
       file = [photo]
       context = [ctx]
   [Show Result]
   ```
3. *"Hey Siri, CORVUS Photo"* → photos get vision-analyzed and saved

### Status Check Shortcut (verify connection)
```
[URL] → http://192.168.1.45:8000/api/capture/status
[Get Contents of URL] — Method: GET
[Show Result]
```
Should return: `{"status": "online", "corvus": "..."}`

---

## Part 4 — Android / Tasker

### HTTP Task (Tasker)
1. Open Tasker → New Task: "CORVUS Note"
2. Action → Net → HTTP Request:
   - Method: POST
   - URL: `http://192.168.1.45:8000/api/capture/note`
   - Body: `{"text": "%input", "source": "android_tasker"}`
   - Headers: `Content-Type:application/json`
3. Create a Variable Query input first
4. Assign to widget or voice command

### MacroDroid (easier than Tasker)
1. Add Macro → Trigger: Shortcut widget
2. Action → HTTP Request (POST) with the same URL
3. Use "Input Dialog" action to get text first

---

## Part 5 — Add Authentication (optional but recommended)

Set a token so only your phone can send data:

1. In Windows Environment Variables, add:
   ```
   CORVUS_MOBILE_TOKEN = your_secret_token_here
   ```
2. In every iOS Shortcut, add this header:
   ```
   X-CORVUS-TOKEN: your_secret_token_here
   ```

---

## Part 6 — What Gets Saved Where

| Source | Obsidian Location | Also in Memory? |
|--------|-------------------|-----------------|
| Quick notes | `QuickCapture/` | ✓ ChromaDB |
| Voice memos | `QuickCapture/` (transcribed) | ✓ ChromaDB |
| Photos | `QuickCapture/` (vision-described) | ✓ ChromaDB |
| Obsidian Sync | Wherever you put them | ✓ via Second Brain vault search |

---

## Part 7 — Access from CORVUS

Once notes sync, you can find them instantly:

- **Second Brain tab** (◐ BRAIN) → search anything
- **Voice:** *"CORVUS, find my note about..."*
- **Voice:** *"CORVUS, what did I capture on my phone today?"*
- **Voice:** *"CORVUS, search for [topic]"*

The vault watcher ensures new synced notes are indexed within 60 seconds.

---

## Troubleshooting

**Can't connect from phone:**
- Check your PC firewall — allow port 8000 inbound
- Windows Defender: `netsh advfirewall firewall add rule name="CORVUS" dir=in action=allow protocol=TCP localport=8000`
- Make sure CORVUS backend is running (`uvicorn main:app --host 0.0.0.0 --port 8000`)

**Notes not appearing in Second Brain:**
- Check `settings.vault_dir` points to the right folder
- Try `⟳ BRAIN` refresh button
- Voice: "CORVUS, find [note topic]" — Second Brain searches live files

**Voice transcription slow:**
- Uses `tiny` Whisper model by default (fast, less accurate)
- Change to `base` for better accuracy: edit `mobile_capture.py` line with `WhisperModel("tiny"...)`

# deu-door-ai-agent

Daily automation for Dong-Eui University's **DOOR** portal: every night it logs in
with Playwright, downloads new **강의자료** (lecture materials) into Google Drive,
and writes an exam-ready **study-note PDF** next to each new PDF/PPTX using Google
Gemini — then reports one line to Telegram through the `door-probe` Worker.

No console window, no manual step: Windows Task Scheduler (or macOS launchd) runs it at **22:30**,
wakes the laptop if it was asleep, and a run is always logged to `logs/agent.log`.

---

## Quick start (new machine)

**1. Install the prerequisites**
- **Python 3.11** — <https://www.python.org/downloads/> (on Windows tick *Add python.exe to PATH*)
- **Google Drive for Desktop** — <https://www.google.com/drive/download/> (sign in; it creates `G:` on Windows and `~/Library/CloudStorage/...` on macOS)
- **Git** — <https://git-scm.com/downloads> (not needed if you use *Code → Download ZIP*)
- **Gemini API key** — <https://aistudio.google.com/apikey> (free)

**2. Get the code**
```bash
git clone https://github.com/ymukhsin/deu-door-ai-agent.git
cd deu-door-ai-agent
```

**3. Create the Drive folder** `DEU_Lectures_In` inside *My Drive*
- Windows: `G:\My Drive\DEU_Lectures_In`
- macOS: `~/Library/CloudStorage/GoogleDrive-<your-email>/My Drive/DEU_Lectures_In` (`ls ~/Library/CloudStorage/` shows the exact name)

**4. Create the virtualenv and install**

Windows (PowerShell, inside the repo folder):
```powershell
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe -m playwright install chromium
```

macOS:
```bash
python3.11 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python -m playwright install chromium
```

**5. Create `.env`** in the repo folder (see [Configuration](#configuration-env)):
```ini
DOOR_ID=2025xxxxx
DOOR_PW=your-door-password
GEMINI_API_KEY=your-gemini-key
DOWNLOAD_DIR=G:\My Drive\DEU_Lectures_In
```
macOS: `DOWNLOAD_DIR=/Users/<you>/Library/CloudStorage/GoogleDrive-<your-email>/My Drive/DEU_Lectures_In`
(Leave out `AGENT_REPORT_URL`/`AGENT_REPORT_KEY` — they only feed the author's Telegram Worker.)

**6. First run** — Windows: `run_daily.bat`, macOS: `./run_daily.sh`. Watch `logs/agent.log`; new files land in `DEU_Lectures_In/<course>/` and summaries in `DEU_Summaries_Out/<course>/*_Summary.pdf`. The first run can take ~20 min; later runs ~1 min.

**7. Schedule the 22:30 daily run** — see [Daily schedule](#daily-schedule) (Windows: `windows-task.xml`; macOS: `macos-task.plist`).

---

## What it does

1. **Logs in** to `https://door.deu.ac.kr/Account/Index` with a headless Chromium
   (Playwright) and waits until the portal leaves the login page.
2. **Reads the course list fresh every run** from 나의 DOOR (`/CRoom/index/<id>`
   links) — a new semester needs no configuration.
   Rooms badged `일반` (비교과/내부교육) are skipped; `정규` and any unknown badge
   are kept, so a DOOR wording change makes the run do more work, never
   silently less.
3. **Scans the newest 3 posts** in each course's 강의자료
   (`/CRoom/CourseReference/<id>`) for `downfile` attachments. Three, not one:
   an attachment-less notice would otherwise hide the files below it, and two
   materials posted on the same day would never both be fetched.
4. **Downloads only new files** into `DOWNLOAD_DIR/<course>/` and records each
   file number (`fno`) in `downloaded.json`. A file is skipped only when its
   `fno` is already recorded **and** the file still exists on disk — delete the
   local copy and it is fetched again.
5. **Writes a study-note PDF** for each new `.pdf` / `.pptx` into
   `DEU_Summaries_Out/<course>/<name>_Summary.pdf` (sibling of the lectures
   folder).
6. **Reports to Telegram** via the Worker endpoint — one line per run, including
   quiet nights and crashes.

## Output layout

```text
G:\My Drive\
├── DEU_Lectures_In\                 ← DOWNLOAD_DIR
│   ├── 객체지향프로그래밍Ⅱ(1)\
│   │   └── OOPII-Week13.pdf
│   └── 자료구조(4)\
│       └── Class 10 - Data Structure.pdf
└── DEU_Summaries_Out\               ← DOWNLOAD_DIR.parent / "DEU_Summaries_Out"
    ├── 객체지향프로그래밍Ⅱ(1)\
    │   └── OOPII-Week13_Summary.pdf
    └── 자료구조(4)\
        └── Class 10 - Data Structure_Summary.pdf
```

Course folder names are sanitised (`\ / * ? : " < > |` → `_`).
`DEU_Summaries_Out` must sit **next to** `DOWNLOAD_DIR`, not inside it.

---

## How it works

```mermaid
flowchart LR
    TS["Windows Task Scheduler / macOS launchd\n22:30 daily, runs on wake"] --> VBS["run_hidden.vbs (Win)\nrun_daily.sh (mac)"]
    VBS --> BAT["run_daily.bat / run_daily.sh\nlogs/agent.log"]
    BAT --> PY["agent.py\nPlaywright (Chromium)"]
    PY -->|login + scrape| DOOR["door.deu.ac.kr"]
    PY -->|new PDF / PPTX| DRIVE["G:\My Drive\nDEU_Lectures_In"]
    PY -->|upload PDF / slide text| GEM["Gemini API\n4-model fallback"]
    GEM -->|Markdown notes| PDF["Playwright page.pdf\n+ KaTeX (A4)"]
    PDF --> OUT["DEU_Summaries_Out\n*_Summary.pdf"]
    PY -->|one-line report| WRK["door-probe Worker\n/agent"]
    WRK --> TG["Telegram @door_deubot"]
```

### Study-note generation

- **PDF** lectures are uploaded with the Gemini Files API (and deleted from the
  Gemini account in a `finally` block afterwards — a cleanup failure never masks
  the result).
- **PPTX** lectures are text-extracted locally with `python-pptx`, including
  `[Speaker Notes]`, and sent as plain text.
- The prompt asks for a fixed 5-section Markdown note in the **lecture's
  language**: Core Topic & Overview · Key Concepts & Definitions · Essential
  Formulas, Algorithms or Code · Worked Example, Real-World Use & Exam Traps ·
  High-Yield Exam Practice (4–5 Q/A). Math stays in LaTeX (`$…$`, `$$…$$`),
  code stays in fenced blocks.
- **Model fallback:** `gemini-3.5-flash-lite` → `gemini-3.1-flash-lite` →
  `gemini-2.5-flash-lite` → `gemini-3.8-flash`. Any failure (quota, renamed
  model, transient 400) moves to the next model instead of ending the sync; if
  all four fail, no summary file is written and the file is retried next run.
- **PDF rendering:** Markdown → HTML → headless Chromium `page.pdf(format=A4,
  print_background=True)`. Code blocks and LaTeX are stashed before Markdown
  parsing so underscores in PHP variables / math are not mangled. The page waits
  for `window.__katexDone` (10 s) and `document.fonts.ready` before printing.
- **KaTeX is local:** assets live in `static/katex/` (committed on purpose) and
  are referenced via `file://` — no network needed. If `katex.min.js` is
  missing the run prints a warning and skips summaries rather than burning a
  10-second timeout per file.
- Existing summaries are never overwritten; already-synced files that still
  lack a summary get one on the next run.

### Notifications

`notify()` POSTs JSON to `AGENT_REPORT_URL` with the shared `X-Agent-Key`
header and a descriptive `User-Agent` (Cloudflare answers **403** to the
default `Python-urllib/x.y` agent — that looks exactly like a bad key). The
payload is `{courses, new, synced, summaries, failed, durationS, names[0..5],
error?}` where `synced` counts already-synced files. The agent holds **no bot
token**: the Worker owns it and turns the counts into a Telegram message.
A crashed run posts `crashed: <type>: <message>` before re-raising; a failed
notification never fails the sync.

---

## Project structure

```text
.
├── agent.py            # Single-file pipeline: scrape, download, summarize, notify
├── run_daily.bat       # Windows task entry point: runs venv python -X utf8, appends to logs/agent.log
├── run_hidden.vbs      # Launches the .bat with window style 0 and propagates its exit code
├── windows-task.xml    # Task Scheduler definition (UTF-8 XML; import as UTF-16)
├── run_daily.sh        # macOS/Linux entry point (same log contract as run_daily.bat)
├── macos-task.plist    # launchd LaunchAgent template (22:30 daily)
├── requirements.txt    # The five direct dependencies (pinned)
├── static/katex/       # Offline KaTeX assets (CSS, JS, fonts, auto-render) — committed
├── logs/agent.log      # Run log (gitignored)
├── downloaded.json     # State: fno values already downloaded (gitignored)
└── .env                # Secrets and local paths (gitignored)
```

## Requirements

- **Windows 10/11** or **macOS** (the Python agent itself is cross-platform; only
  the scheduler wrapper differs per OS)
- **Python 3.11** and a `venv/` in the project folder
- `pip install -r requirements.txt` (the five direct dependencies) plus the
  browser binary: `venv\Scripts\python.exe -m playwright install chromium`
  (macOS/Linux: `venv/bin/python -m playwright install chromium`)
- **Google Drive for Desktop** running: on Windows it provides `G:`, on macOS
  the Drive folder lives under
  `~/Library/CloudStorage/GoogleDrive-<your-email>/My Drive/`

## Configuration (`.env`)

| Variable | Required | Purpose |
| --- | --- | --- |
| `DOOR_ID` | ✅ | Student ID used for the DOOR login |
| `DOOR_PW` | ✅ | DOOR password |
| `GEMINI_API_KEY` | ✅ | Gemini API key for study notes (without it, downloads still run) |
| `DOWNLOAD_DIR` | ✅ | Lectures folder, e.g. `G:\My Drive\DEU_Lectures_In` |
| `AGENT_REPORT_URL` | optional | `https://<your-worker>.workers.dev/agent` |
| `AGENT_REPORT_KEY` | optional | Shared key accepted by the Worker's `/agent` route |

`.env` is gitignored and ACL-restricted on this machine; never commit it.

---

## Run by hand

Windows:
```bat
run_daily.bat
```

macOS / Linux:
```bash
./run_daily.sh
```

or directly (either OS):
```bat
venv\Scripts\python.exe -X utf8 agent.py
```
```bash
venv/bin/python -X utf8 agent.py
```

`-X utf8` is not optional in some shells — without a UTF-8 stream the first
Korean course name can raise `UnicodeEncodeError`. The script also normalises
`stdout`/`stderr` at import (reconfigure to UTF-8, or replace `None` with
`os.devnull`), because a scheduled task runs with redirected output or no
console at all.

## Daily schedule

**Windows:** Task Scheduler task **DEU DOOR lecture sync**, daily at **22:30** local time, launched through `run_hidden.vbs` → `run_daily.bat`.

**macOS:** launchd LaunchAgent `com.deu.door-agent` from `macos-task.plist`, daily at **22:30** local time, launched through `run_daily.sh`:

```bash
cp macos-task.plist ~/Library/LaunchAgents/com.deu.door-agent.plist
# edit YOUR_USERNAME in the copy (ProgramArguments + WorkingDirectory)
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.deu.door-agent.plist
launchctl kickstart -k gui/$(id -u)/com.deu.door-agent    # run once now to test
launchctl print gui/$(id -u)/com.deu.door-agent | head    # status
# remove: launchctl bootout gui/$(id -u)/com.deu.door-agent
```

If the Mac is asleep at 22:30, launchd runs the job when it wakes; the user must be logged in for the Drive folder to exist.

Windows details:

- **Runs as the logged-on user (Interactive).** `G:` is the Google Drive virtual
  drive and exists only inside the user session, so a logged-off machine cannot
  run this — a locked screen is fine. DOOR login is done by the agent itself.
- **`WakeToRun` + `StartWhenAvailable`:** if the laptop is asleep at 22:30 the
  task runs on wake instead of being skipped. A missed run (logged off / shut
  down) fires at the next logon rather than being lost.
- **No console window.** The task launches `wscript.exe run_hidden.vbs`, which
  runs `run_daily.bat` with WSH window style 0 and `bWaitOnReturn=True`, so the
  batch's exit code still becomes the task's Last Result. Pointing the task at
  the `.bat` directly makes Windows spawn `cmd.exe`, which pops a visible black
  console — and `<Hidden>` in the task XML does **not** suppress that, it only
  hides the task from the Task Scheduler UI.
- **Execution limit 2h.** A normal run is ~1 min; the first run of a semester
  (everything new, every summary generated) can take ~20 min.
- **Log:** `logs/agent.log`, one block per run, ending in `exit=<code>`.
- `run_hidden.vbs` resolves `run_daily.bat` from its own folder, so the repo
  works wherever it is cloned — no hardcoded path or username.

Check it:

```powershell
powershell -Command "Get-ScheduledTaskInfo -TaskName 'DEU DOOR lecture sync'"
```

## Re-registering the task (Windows)

Before importing, edit `windows-task.xml`: set `<UserId>` to your own
`whoami` output (`PC-NAME\username`) and the `<Arguments>` /
`<WorkingDirectory>` paths to where you cloned the repo.

`windows-task.xml` is UTF-8 so it stays editable; `schtasks` wants UTF-16, so convert it first.

PowerShell (Windows, no extra tools needed):
```powershell
$xml = Get-Content .\windows-task.xml -Raw
Set-Content .\windows-task-utf16.xml -Value $xml -Encoding Unicode
schtasks /create /tn "DEU DOOR lecture sync" /xml "$PWD\windows-task-utf16.xml" /f
```

Git Bash users can do the same conversion with `iconv`:
```bash
iconv -f UTF-8 -t UTF-16 windows-task.xml > windows-task-utf16.xml
```

---

## Reliability notes

- **One failure never kills the run:** a broken course room, a post that will
  not open, a failed download or a failed summary is logged and skipped; the
  next course/post/file continues. A download failure is not recorded as `fno`,
  so it is retried next run.
- **Honest final line:** the script prints real counters (`courses scanned ·
  new downloaded · already synced · summaries written`) and says explicitly when
  courses failed or none were found — it never reports success on a failed run.
- **State is saved per downloaded file**, so an interrupted run does not
  re-download what already landed.
- **Keep `static/katex/` in the repo:** deleting it disables summary PDFs (with
  a warning) instead of failing silently.

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `UnicodeEncodeError` in the log | Ran `agent.py` without `-X utf8` in a non-UTF-8 shell — use `run_daily.bat` / `./run_daily.sh` or `python -X utf8 agent.py` |
| Task did nothing | Check `Get-ScheduledTaskInfo`; needs the user logged in (Drive `G:`) |
| Visible console when the task runs | Task points at the `.bat` instead of `run_hidden.vbs` |
| `[Notify] rejected (HTTP 403)` | Missing/renamed `User-Agent` or wrong `AGENT_REPORT_KEY` |
| `[Notify] failed` | Worker unreachable; the sync itself still succeeded |
| No summaries at all | `static/katex/katex.min.js` missing, or `GEMINI_API_KEY` unset |
| Summary missing for a file | All four models failed — it is retried on the next run |
| A file is never downloaded twice / never refreshed | By design: `fno` in `downloaded.json` + file exists on disk |
| Login fails | DOOR maintenance window is 03:00–04:00 KST; check `DOOR_ID` / `DOOR_PW` |

## Security notes

- Credentials and keys live only in `.env` (gitignored); `downloaded.json`,
  `logs/` and `venv/` are gitignored too.
- The local agent holds no Telegram token — only the shared Worker key.
- PDF lectures are uploaded to Gemini for summarization and deleted from the
  Gemini account afterwards.

## Possible next steps

- Optional CI (byte-compile `agent.py` + guard `.env`)
- Compact summaries for `.zip` / `.docx` attachments too

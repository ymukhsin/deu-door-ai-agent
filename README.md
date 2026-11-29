# deu-door-ai-agent

Syncs new 강의자료 (lecture materials) from Dong-Eui DOOR into Google Drive and
writes Gemini study-note PDFs next to them.

- Lectures land in `DOWNLOAD_DIR` (default `G:\My Drive\DEU_Lectures_In\<course>\`)
- Study notes land in `G:\My Drive\DEU_Summaries_Out\<course>\<file>_Summary.pdf`
- The course list is read from 나의 DOOR on every run, so a new semester needs no
  configuration; `일반` (비교과/내부교육) rooms are skipped, only `정규` lectures sync.

## Run by hand

```
run_daily.bat
```

or directly:

```
venv\Scripts\python.exe -X utf8 agent.py
```

`-X utf8` is not optional in some shells — without a UTF-8 stream the first Korean
course name can raise `UnicodeEncodeError` (the script also forces UTF-8 at import).

## Daily schedule

Task Scheduler task **DEU DOOR lecture sync**, daily at **22:30** local time.

- **Runs as the logged-on user (Interactive).** `G:` is the Google Drive virtual
  drive and exists only inside your session, so a logged-off machine cannot run
  this — a locked screen is fine.
- **WakeToRun + StartWhenAvailable:** if the laptop is asleep at 22:30 the task
  runs on wake instead of being skipped. A missed run (logged off / shut down)
  fires at the next logon rather than being lost.
- **No console window.** The task launches `wscript.exe run_hidden.vbs`, which
  runs `run_daily.bat` with WSH window style 0 (hidden) and `bWaitOnReturn=True`,
  so the batch's exit code still becomes the task's Last Result. Pointing the task
  at the `.bat` directly makes Windows spawn `cmd.exe`, which pops a visible black
  console — and `<Hidden>` in the task XML does **not** suppress that, it only
  hides the task from the Task Scheduler UI.
- **Execution limit 2h.** A normal run is ~1 min; the first run of a semester
  (everything new, every summary generated) can take ~20 min.
- **Log:** `logs\agent.log`, one block per run, ending in `exit=<code>`.

Check it:

```
powershell -Command "Get-ScheduledTaskInfo -TaskName 'DEU DOOR lecture sync'"
```

## Re-registering the task

`windows-task.xml` is UTF-8 so it stays editable; `schtasks` wants UTF-16:

```
iconv -f UTF-8 -t UTF-16 windows-task.xml > windows-task-utf16.xml
schtasks /create /tn "DEU DOOR lecture sync" /xml <abs path>\windows-task-utf16.xml /f
```

## Requirements

- Windows Python with `venv\` containing playwright (+ chromium), google-genai,
  python-dotenv, markdown, python-pptx
- `static/katex/` — committed; without it summary PDFs cannot render maths
- `.env`: `DOOR_ID`, `DOOR_PW`, `GEMINI_API_KEY`, `DOWNLOAD_DIR`

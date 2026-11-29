' Launch run_daily.bat with NO console window.
'
' Window style 0 = hidden. bWaitOnReturn = True so the .bat's exit code becomes
' this script's exit code, which Task Scheduler records as Last Result.
' Do NOT point the task at run_daily.bat directly: Windows then spawns cmd.exe,
' which pops a visible console, and <Hidden> in the task XML does not stop it.
Dim sh, rc
Set sh = CreateObject("WScript.Shell")
rc = sh.Run(Chr(34) & "C:\Users\hp\Desktop\deu-door-ai-agent\run_daily.bat" & Chr(34), 0, True)
WScript.Quit rc

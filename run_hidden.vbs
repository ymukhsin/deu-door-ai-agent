' Launch run_daily.bat with NO console window.
'
' Window style 0 = hidden. bWaitOnReturn = True so the .bat's exit code becomes
' this script's exit code, which Task Scheduler records as Last Result.
' Do NOT point the task at run_daily.bat directly: Windows then spawns cmd.exe,
' which pops a visible console, and <Hidden> in the task XML does not stop it.
'
' The .bat is resolved from this script's own folder, so the repo works from
' wherever it is cloned and no username appears in the file.
Dim sh, fso, here, rc
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
rc = sh.Run(Chr(34) & here & "\run_daily.bat" & Chr(34), 0, True)
WScript.Quit rc

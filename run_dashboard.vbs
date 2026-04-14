Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Users\orion\.gemini\antigravity\scratch\animation-list"
WshShell.Run "cmd.exe /c streamlit run app.py", 0, False

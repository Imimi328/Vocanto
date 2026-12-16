#define VersionFile FileOpen(AddBackslash(SourcePath) + "..\..\app\VERSION")
#define Version Trim(FileRead(VersionFile))
#expr FileClose(VersionFile)

; "ISCC setup.iss" writes one install.exe. "ISCC /DSplit setup.iss" writes install.exe and install-1.bin, install-2.bin,
; because GitHub only takes files under 2 GiB.
[Setup]
#ifdef Split
DiskSpanning=yes
DiskSliceSize=2000000000
#endif
SetupArchitecture=x64
; Up to 1.1 the app was called Voice Typing. This id stays the same, so those copies are updated.
AppId=LocalVoiceTyping
AppName=Vocanto
AppVersion={#Version}
AppPublisher=Emogi
AppVerName=Vocanto {#Version} by Emogi
AppCopyright=Made by Emogi
VersionInfoVersion={#Version}.0
WizardStyle=modern
SetupIconFile=..\..\app\icon.ico
UninstallDisplayIcon={app}\app\icon.ico
DefaultDirName={localappdata}\Programs\Vocanto
DisableProgramGroupPage=yes
DisableDirPage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
MinVersion=10.0.19041
#ifdef Split
OutputDir=..\github
#else
OutputDir=..
#endif
OutputBaseFilename=install
Compression=lzma2/normal
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=6
SolidCompression=no
InfoBeforeFile=before.txt
CloseApplications=no

[InstallDelete]
; Files from other versions, which an update may have brought
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\runtime\update"
; The old name
Type: files; Name: "{userprograms}\Voice Typing.lnk"
Type: files; Name: "{userdesktop}\Voice Typing.lnk"
Type: files; Name: "{app}\voice-typing.log*"

[Tasks]
Name: startup; Description: "Start with Windows"
Name: desktop; Description: "Desktop shortcut"; Flags: unchecked

[Files]
Source: stage\*; Excludes: "\runtime\python\Lib\site-packages\PySide6\opengl32sw.dll,\runtime\python\Lib\site-packages\PySide6\qml,\runtime\python\Lib\site-packages\PySide6\translations,\runtime\python\Lib\site-packages\PySide6\resources,\runtime\python\Lib\site-packages\PySide6\metatypes,\runtime\python\Lib\site-packages\PySide6\typesystems,\runtime\python\Lib\site-packages\PySide6\include,\runtime\python\Lib\site-packages\PySide6\scripts,\runtime\python\Lib\site-packages\PySide6\doc,\runtime\python\Lib\site-packages\PySide6\glue,\runtime\python\Lib\site-packages\PySide6\support,\runtime\python\Lib\site-packages\PySide6\Qt6Quick*,\runtime\python\Lib\site-packages\PySide6\Qt6Qml*,\runtime\python\Lib\site-packages\PySide6\Qt6Designer*,\runtime\python\Lib\site-packages\PySide6\Qt6Labs*,\runtime\python\Lib\site-packages\PySide6\QtQuick*,\runtime\python\Lib\site-packages\PySide6\QtQml*,\runtime\python\Lib\site-packages\PySide6\QtDesigner*,\runtime\python\Lib\site-packages\PySide6\QtOpenGL*,\runtime\python\Lib\site-packages\PySide6\Qt6OpenGL*,\runtime\python\Lib\site-packages\PySide6\QtSql*,\runtime\python\Lib\site-packages\PySide6\Qt6Sql*,\runtime\python\Lib\site-packages\PySide6\QtNetwork*,\runtime\python\Lib\site-packages\PySide6\Qt6Network*,\runtime\python\Lib\site-packages\PySide6\QtTest*,\runtime\python\Lib\site-packages\PySide6\Qt6Test*,\runtime\python\Lib\site-packages\PySide6\QtHelp*,\runtime\python\Lib\site-packages\PySide6\Qt6Help*,\runtime\python\Lib\site-packages\PySide6\QtUiTools*,\runtime\python\Lib\site-packages\PySide6\Qt6UiTools*,\runtime\python\Lib\site-packages\PySide6\QtPrintSupport*,\runtime\python\Lib\site-packages\PySide6\Qt6PrintSupport*,\runtime\python\Lib\site-packages\PySide6\QtXml*,\runtime\python\Lib\site-packages\PySide6\Qt6Xml*,\runtime\python\Lib\site-packages\PySide6\QtConcurrent*,\runtime\python\Lib\site-packages\PySide6\Qt6Concurrent*,\runtime\python\Lib\site-packages\PySide6\Qt6VirtualKeyboard*,\runtime\python\Lib\site-packages\PySide6\QtDBus*,\runtime\python\Lib\site-packages\PySide6\Qt6DBus*,\runtime\python\Lib\site-packages\PySide6\plugins\sqldrivers,\runtime\python\Lib\site-packages\PySide6\plugins\qmltooling,\runtime\python\Lib\site-packages\PySide6\plugins\qmllint,\runtime\python\Lib\site-packages\PySide6\plugins\qmlls,\runtime\python\Lib\site-packages\PySide6\plugins\tls,\runtime\python\Lib\site-packages\PySide6\plugins\networkinformation,\runtime\python\Lib\site-packages\PySide6\plugins\platforminputcontexts,\runtime\python\Lib\site-packages\PySide6\plugins\designer,\runtime\python\Lib\site-packages\PySide6\plugins\printsupport,\runtime\python\Lib\site-packages\PySide6\plugins\generic,\runtime\python\Lib\site-packages\PySide6\*.exe,\runtime\python\Lib\site-packages\PySide6\*.pyi,\runtime\cache,__pycache__,\settings.json,\*.log*,\models\cleanup"; DestDir: {app}; Flags: recursesubdirs ignoreversion
Source: stage\models\cleanup\*; DestDir: {app}\models\cleanup; Flags: ignoreversion nocompression
Source: LICENSES.txt; DestDir: {app}; Flags: ignoreversion
Source: README.txt; DestDir: {app}; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Vocanto"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: "-E -s ""{app}\app\main.pyw"""; IconFilename: "{app}\app\icon.ico"; AppUserModelID: LocalVoiceTyping
Name: "{userdesktop}\Vocanto"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: "-E -s ""{app}\app\main.pyw"""; IconFilename: "{app}\app\icon.ico"; Tasks: desktop

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: LocalVoiceTyping; ValueType: string; ValueData: """{app}\runtime\python\pythonw.exe"" -E -s ""{app}\app\main.pyw"""; Tasks: startup

[Run]
Filename: "{app}\runtime\python\pythonw.exe"; Parameters: "-E -s ""{app}\app\main.pyw"""; Description: "Start Vocanto now"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\app"
Type: files; Name: "{app}\voice-typing.log*"
Type: files; Name: "{app}\vocanto.log*"
Type: files; Name: "{app}\settings.json"
Type: dirifempty; Name: "{app}"

[Code]
procedure StopApp;
var Code: Integer; Exe: String;
begin
  Exe := ExpandConstant('{app}\runtime\python\pythonw.exe');
  if FileExists(Exe) then begin
    Exec(Exe, '-E -s "' + ExpandConstant('{app}\app\main.pyw') + '" --quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(2000);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopApp;
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var Value: String;
begin
  if Step = usUninstall then begin
    StopApp;
    { Remove the startup entry only if it belongs to this copy }
    if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'LocalVoiceTyping', Value) then
      if Pos(Lowercase(ExpandConstant('{app}')), Lowercase(Value)) > 0 then
        RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'LocalVoiceTyping');
  end;
end;

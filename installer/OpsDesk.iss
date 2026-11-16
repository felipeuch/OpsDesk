#define MyAppName "OpsDesk"
#define MyAppPublisher "OpsDesk"
#define MyAppExeName "OpsDesk.exe"

#ifndef MyAppVersion
  #error MyAppVersion must be provided by scripts/build.ps1
#endif

[Setup]
AppId={{7C44BF90-BD25-4B94-B168-7C29B90CB99D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
VersionInfoVersion={#MyAppVersion}
VersionInfoProductVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\OpsDesk
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\dist\installer
OutputBaseFilename=OpsDesk-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
SetupLogging=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Files]
Source: "..\dist\OpsDesk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
Name: "{commonappdata}\OpsDesk"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\config"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\database"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\logs"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_documents"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_documents\Pendientes"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_documents\Procesados"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_documents\Error"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_documents\Logs"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\room_schedules"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\room_schedules\Entrada"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\room_schedules\Salida"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\room_schedules\Procesados"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\room_schedules\Logs"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_students"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_students\Entrada"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_students\Procesados"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_students\Error"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_students\Logs"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_schedules"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_schedules\Entrada"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_schedules\Procesados"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_schedules\Error"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_schedules\Logs"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_subjects"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_subjects\Entrada"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_subjects\Procesados"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_subjects\Error"; Flags: uninsneveruninstall
Name: "{commonappdata}\OpsDesk\automations\smile_subjects\Logs"; Flags: uninsneveruninstall

[Icons]
Name: "{autoprograms}\OpsDesk"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\OpsDesk"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Abrir OpsDesk"; Flags: nowait postinstall skipifsilent runasoriginaluser

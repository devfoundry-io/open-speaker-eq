; Script de Inno Setup 6 para OpenSpeaker EQ (Aplicación Autónoma para Windows 10/11)
; Genera OpenSpeaker-EQ-Setup.exe completamente independiente sin drivers externos.

#ifndef DistDir
  #define DistDir "..\..\dist\OpenSpeakerEQ"
#endif

#ifndef OutputDir
  #define OutputDir "..\..\dist-installer"
#endif

#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif

[Setup]
AppId={{8D6E4A2C-9F3B-4E1D-8B7A-3C2F1E5A9D04}
AppName=OpenSpeaker EQ
AppVersion={#AppVersion}
AppVerName=OpenSpeaker EQ {#AppVersion}
AppPublisher=OpenSpeaker EQ Contributors
AppPublisherURL=https://github.com/devfoundry-io/open-speaker-eq
AppSupportURL=https://github.com/devfoundry-io/open-speaker-eq/issues
AppUpdatesURL=https://github.com/devfoundry-io/open-speaker-eq/releases
DefaultDirName={autopf}\OpenSpeaker EQ
DefaultGroupName=OpenSpeaker EQ
AllowNoIcons=yes
LicenseFile=..\..\LICENSE
OutputDir={#OutputDir}
OutputBaseFilename=OpenSpeaker-EQ-Setup
SetupIconFile=app_icon.ico
UninstallDisplayIcon={app}\OpenSpeakerEQ.exe
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DisableProgramGroupPage=yes
AppMutex=Local\OpenSpeakerEQ_SingleInstance_Mutex
CloseApplications=force
CloseApplicationsFilter=OpenSpeakerEQ.exe,*.dll,*.pyd
RestartApplications=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el Escritorio"; GroupDescription: "Accesos directos adicionales:"

[Files]
; Copia recursiva completa de OpenSpeakerEQ.exe, _internal\ (.pyd, .dll de numpy/PyAudioWPatch) y data\speakers.json
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\OpenSpeaker EQ"; Filename: "{app}\OpenSpeakerEQ.exe"; IconFilename: "{app}\OpenSpeakerEQ.exe"
Name: "{autodesktop}\OpenSpeaker EQ"; Filename: "{app}\OpenSpeakerEQ.exe"; IconFilename: "{app}\OpenSpeakerEQ.exe"; Tasks: desktopicon

[Registry]
; Limpia la entrada de inicio automático opcional creada por la app al desinstalar (sin crearla al instalar)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "OpenSpeakerEQ"; Flags: dontcreatekey uninsdeletevalue

[Run]
Filename: "{app}\OpenSpeakerEQ.exe"; Description: "Ejecutar OpenSpeaker EQ ahora"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{userappdata}\OpenSpeakerEQ\settings.json.tmp"
Type: files; Name: "{userappdata}\OpenSpeakerEQ\openspeaker_eq.log"
Type: files; Name: "{userappdata}\OpenSpeakerEQ\audio_engine.log*"
Type: filesandordirs; Name: "{userappdata}\OpenSpeakerEQ\comtypes_gen"
Type: dirifempty; Name: "{userappdata}\OpenSpeakerEQ"

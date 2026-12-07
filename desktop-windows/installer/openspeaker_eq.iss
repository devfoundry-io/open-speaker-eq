; Script de Inno Setup 6 para OpenSpeaker EQ (Escritorio Windows)
; Genera un instalador profesional con soporte HiDPI, accesos directos y
; limpieza automática de configuración al desinstalar.

#ifndef DistDir
  #define DistDir "..\..\dist\OpenSpeakerEQ"
#endif

#ifndef OutputDir
  #define OutputDir "..\..\dist-installer"
#endif

#ifndef AppVersion
  #define AppVersion "1.0.0"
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
PrivilegesRequired=admin
DisableProgramGroupPage=yes
CloseApplications=force
RestartApplications=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el Escritorio"; GroupDescription: "Accesos directos adicionales:"
Name: "linkapo"; Description: "Vincular automáticamente con Equalizer APO al finalizar"; GroupDescription: "Integración de audio del sistema:"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\OpenSpeaker EQ"; Filename: "{app}\OpenSpeakerEQ.exe"; IconFilename: "{app}\OpenSpeakerEQ.exe"
Name: "{autodesktop}\OpenSpeaker EQ"; Filename: "{app}\OpenSpeakerEQ.exe"; IconFilename: "{app}\OpenSpeakerEQ.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\OpenSpeakerEQ.exe"; Parameters: "--link-apo"; StatusMsg: "Vinculando OpenSpeaker EQ con Equalizer APO..."; Flags: runhidden waituntilterminated; Tasks: linkapo
Filename: "{app}\OpenSpeakerEQ.exe"; Description: "Ejecutar OpenSpeaker EQ ahora"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\OpenSpeakerEQ.exe"; Parameters: "--uninstall-cleanup"; Flags: runhidden waituntilterminated; RunOnceId: "OpenSpeakerEQCleanup"

[UninstallDelete]
Type: files; Name: "{userappdata}\OpenSpeakerEQ\openspeaker_eq.txt.tmp"

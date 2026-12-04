; Locanda Reels installer (Inno Setup 6). Build: _setup/build_installer.py
#define AppVer GetEnv("LOCANDA_VER")
#define Src GetEnv("LOCANDA_PKG")
#define Out GetEnv("LOCANDA_OUT")

[Setup]
AppId={{6E1B2C7A-4F3D-4B8E-9C11-LOCANDAREELS}
AppName=Locanda Reels
AppVersion={#AppVer}
AppPublisher=Locanda Productions
DefaultDirName={sd}\LOCANDA PRODUCTION\LOCANDA REELS SKILL
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#Out}
OutputBaseFilename=LocandaReels-Setup-{#AppVer}
SetupIconFile={#Src}\app\brand\app.ico
UninstallDisplayIcon={app}\app\brand\app.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "ar"; MessagesFile: "compiler:Languages\Arabic.isl"

[Types]
Name: "both"; Description: "البرنامج المنفصل + بلاجن بريمير"
Name: "app"; Description: "البرنامج المنفصل بس"
Name: "premiere"; Description: "بلاجن بريمير بس (Premiere Pro 25.6 أو أحدث)"

[Components]
Name: "app"; Description: "البرنامج المنفصل (أيقونة على الديسكتوب)"; Types: both app
Name: "premiere"; Description: "بلاجن جوه بريمير (Window > UXP Plugins > Locanda Reels)"; Types: both premiere

[Files]
Source: "{#Src}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion; Excludes: "memory\*,vendor\hyperframes\node_modules\*,__pycache__"
; vendor\hyperframes\node_modules is shipped as _setup\vendor-hyperframes.zip (its paths are too long for an installer); setup_laptop.ps1 unzips it
; the user's memory: only created when missing, never overwritten by a reinstall
Source: "{#Src}\memory\*"; DestDir: "{app}\memory"; Flags: recursesubdirs createallsubdirs onlyifdoesntexist uninsneveruninstall

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\_setup\setup_laptop.ps1"" -OfflineKit ""{src}\offline-kit"""; StatusMsg: "بيسطّب Python و Node و ffmpeg ويجهّز البرنامج (أول مرة بياخد كام دقيقة)..."; Flags: waituntilterminated; Components: app
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\_setup\setup_laptop.ps1"" -NoAppShortcut -OfflineKit ""{src}\offline-kit"""; StatusMsg: "بيسطّب Python و Node و ffmpeg ويجهّز المحرك (أول مرة بياخد كام دقيقة)..."; Flags: waituntilterminated; Components: premiere and not app
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\_setup\premiere_panel.ps1"""; StatusMsg: "بيسطّب بلاجن بريمير..."; Flags: waituntilterminated runhidden; Components: premiere
Filename: "{userdesktop}\Locanda Reels.lnk"; Description: "افتح Locanda Reels"; Flags: postinstall shellexec nowait skipifsilent; Components: app

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\_setup\premiere_panel.ps1"" -Uninstall"; Flags: runhidden; Components: premiere; RunOnceId: "LocandaPanel"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_update"

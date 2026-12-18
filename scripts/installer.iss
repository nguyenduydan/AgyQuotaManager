#ifndef AppVersion
  #define AppVersion "1.8.0"
#endif

[Setup]
AppId={{8F6A2D1E-4B3C-4E9A-9D2B-1A7C5E8F0B4D}
AppName=Agy Quota
AppVersion={#AppVersion}
AppPublisher=nguyenduydan
AppPublisherURL=https://github.com/nguyenduydan/AgyQuotaManager
AppSupportURL=https://github.com/nguyenduydan/AgyQuotaManager/issues
AppUpdatesURL=https://github.com/nguyenduydan/AgyQuotaManager/releases
DefaultDirName={localappdata}\Programs\AgyQuota
DefaultGroupName=Agy Quota
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=AgyQuota-Setup
SetupIconFile=..\data\app.ico
UninstallDisplayIcon={app}\AgyQuota.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\AgyQuota.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\app\agyquota.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\app\web\*"; DestDir: "{app}\app\web"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\app\core\*.py"; DestDir: "{app}\app\core"; Flags: ignoreversion
Source: "..\app\webview2\Microsoft.Web.WebView2.Core.dll"; DestDir: "{app}\app\webview2"; Flags: ignoreversion
Source: "..\app\webview2\Microsoft.Web.WebView2.WinForms.dll"; DestDir: "{app}\app\webview2"; Flags: ignoreversion
Source: "..\app\webview2\WebView2Loader.dll"; DestDir: "{app}\app\webview2"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Agy Quota"; Filename: "{app}\AgyQuota.exe"; AppUserModelID: "AgyQuota.App"
Name: "{autodesktop}\Agy Quota"; Filename: "{app}\AgyQuota.exe"; Tasks: desktopicon; AppUserModelID: "AgyQuota.App"

[Run]
Filename: "{app}\AgyQuota.exe"; Description: "{cm:LaunchProgram,Agy Quota}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app\core\__pycache__"
Type: filesandordirs; Name: "{app}\app\__pycache__"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  AppDir: string;
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
  begin
    if MsgBox(
      'Do you also want to delete all saved data, profiles, and logs (remove the entire AgyQuota folder)?',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2
    ) = IDYES then
    begin
      AppDir := ExpandConstant('{app}');
      DelTree(AppDir + '\data', True, True, True);
      DelTree(AppDir + '\log', True, True, True);
      DelTree(AppDir + '\app', True, True, True);
      RemoveDir(AppDir);
    end;
  end;
end;

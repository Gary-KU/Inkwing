; Run stage_offline.py first, then pass /DOfflineDir=... /DOutputDir=... to ISCC.
#define PackVersion "1.3.0"
#define PackName "Inkwing · 墨翎 EN-ZH Offline Pack"
#ifndef ChineseFile
  #define ChineseFile "compiler:Languages\ChineseSimplified.isl"
#endif

[Setup]
AppId={{05B7F584-4BB6-4DDA-A3AB-B0E017A0623C}
AppName={#PackName}
AppVersion={#PackVersion}
AppPublisher=Gary-KU
AppPublisherURL=https://github.com/Gary-KU/Inkwing
VersionInfoVersion={#PackVersion}.0
VersionInfoDescription={#PackName}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={code:OfflinePath}
UsePreviousAppDir=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableReadyPage=no
DisableStartupPrompt=yes
DirExistsWarning=no
UninstallFilesDir={app}\uninstall
UninstallDisplayIcon={app}\CrowOffline.exe
CloseApplications=no
RestartApplications=no
WizardStyle=modern
WizardImageFile=wizard.bmp
WizardSmallImageFile=mark.bmp
SetupIconFile=crow.ico
Compression=lzma2/fast
SolidCompression=yes
OutputDir={#OutputDir}
#ifdef RelocatePack
OutputBaseFilename=Inkwing-Restore-Pack
#else
OutputBaseFilename=Inkwing-Offline-{#PackVersion}-x64
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "zhcn"; MessagesFile: "{#ChineseFile}"

[Messages]
english.WelcomeLabel2=Add offline English and Chinese translation to Inkwing.%n%nInstall Inkwing first and close it before continuing. Choose Offline only under Translation engine after restarting.%n%nYou can uninstall this pack separately in Windows Settings.
zhcn.WelcomeLabel2=此组件为墨翎添加中文与英文双向离线翻译。%n%n请先安装墨翎主程序，退出正在运行的墨翎后再继续。安装完成后，打开「翻译引擎」，选择「仅本机翻译」。%n%n可在 Windows 的「已安装的应用」中单独卸载此组件。

[CustomMessages]
english.NeedApp=Install Inkwing for the current Windows user first.
zhcn.NeedApp=请先为当前用户安装墨翎主程序，再运行离线翻译包。

[Files]
; Only staged payload files are registered for removal. Never recursively delete a directory.
#ifdef RelocatePack
Source: "{src}\payload\*"; DestDir: "{app}"; Flags: external ignoreversion recursesubdirs
#else
Source: "{#OfflineDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
#endif

[Code]
#ifdef RelocatePack
#include "pack_payload.iss"

{ The external file wildcard must match only the verified manifest and its members. }
function CountPayload(Folder: String): Integer;
var
  Entry: TFindRec;
begin
  Result := 0;
  if FindFirst(AddBackslash(Folder) + '*', Entry) then
  try
    repeat
      if (Entry.Name <> '.') and (Entry.Name <> '..') then
      begin
        if (Entry.Attributes and $400) <> 0 then RaiseException('Unexpected link');
        if (Entry.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0 then
          Result := Result + CountPayload(AddBackslash(Folder) + Entry.Name)
        else
          Result := Result + 1;
      end;
    until not FindNext(Entry);
  finally
    FindClose(Entry);
  end;
end;
#endif

function OfflinePath(Param: String): String;
var
  Base: String;
begin
  if not RegQueryStringValue(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\{FB5324CE-9B64-4B27-AE5C-25BD4FAF4968}_is1',
    'InstallLocation', Base) or (Base = '') then
    Base := ExpandConstant('{localappdata}\Programs\Crow Overlay');
  Result := AddBackslash(Base) + 'offline';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Target: String;
begin
  Target := OfflinePath('');
#ifdef RelocatePack
  Result := CustomMessage('NeedApp');
  if CountPayload(ExpandConstant('{src}\payload')) <> PackFiles + 1 then Exit;
  if not CheckedPayload(ExpandConstant('{src}\payload'), ExpandConstant('{src}\payload')) then Exit;
#endif
  if (CompareText(RemoveBackslashUnlessRoot(ExpandConstant('{app}')), Target) <> 0)
     or not FileExists(AddBackslash(ExtractFileDir(Target)) + 'CrowOverlay.exe') then
    Result := CustomMessage('NeedApp')
  else
    Result := '';
end;

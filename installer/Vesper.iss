; Установщик Vesper (Inno Setup 6/7). Собирается через tools\build.py.
; По умолчанию ставится для текущего пользователя без прав администратора
; (%LOCALAPPDATA%\Programs\Vesper); в мастере можно выбрать установку для всех.
; Мастер на русском или английском - по языку системы, иначе спрашивает (русский первым).
; Выбранный язык уходит в Vesper (--language=ru|en) и становится языком программы при первом запуске.

#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif
#define AppName "Vesper"
#define AppExe "Vesper.exe"
#define AppUrl "https://github.com/SagDeap/vesper"
#define SiteUrl "https://vesper-app.ru"

[Setup]
AppId={{0A11E2A9-6E83-440E-8589-07619AD0AF1B}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=SagDeap
AppPublisherURL={#SiteUrl}
AppSupportURL={#AppUrl}/issues
AppUpdatesURL={#SiteUrl}
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=VesperSetup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
ShowLanguageDialog=auto

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
ru.DesktopIcon=Создать ярлык на рабочем столе
en.DesktopIcon=Create a desktop shortcut
ru.ShortcutsGroup=Ярлыки:
en.ShortcutsGroup=Shortcuts:
ru.DownloadIcons=Сразу скачать все иконки (~20 МБ, около минуты). Иначе они подгружаются по мере использования
en.DownloadIcons=Download all icons now (~20 MB, about a minute). Otherwise they load as you use the app
ru.IconsGroup=Иконки:
en.IconsGroup=Icons:
ru.DownloadingIcons=Загрузка иконок…
en.DownloadingIcons=Downloading icons…

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; GroupDescription: "{cm:ShortcutsGroup}"
Name: "downloadicons"; Description: "{cm:DownloadIcons}"; GroupDescription: "{cm:IconsGroup}"

[Files]
Source: "..\dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
; помощник импорта из игры: рядом с Vesper.exe, чтобы окно UAC показывало понятный путь
Source: "..\capture\target\release\vesper-capture.exe"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\capture\THIRD_PARTY_LICENSES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "--download-icons --language={language}"; StatusMsg: "{cm:DownloadingIcons}"; Tasks: downloadicons; Flags: runasoriginaluser waituntilterminated; Check: not IsRelaunch
Filename: "{app}\{#AppExe}"; Parameters: "--language={language}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser
; обновление из самого Vesper: тихая установка с /RELAUNCH=1, после неё открываем программу снова
Filename: "{app}\{#AppExe}"; Flags: nowait runasoriginaluser; Check: IsRelaunch

[UninstallDelete]
; кеш иконок и скачанная база восстанавливаются сами; план (user_data.json) не трогаем
Type: filesandordirs; Name: "{app}\cache"
Type: filesandordirs; Name: "{app}\data"

[Code]
function IsRelaunch: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:relaunch|0}') = '1');
end;

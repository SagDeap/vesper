; Установщик Vesper (Inno Setup 7). Собирается через tools\build.py.
; По умолчанию ставится для текущего пользователя без прав администратора
; (%LOCALAPPDATA%\Programs\Vesper); в «Параметрах установки» можно выбрать установку для всех.
; Мастер свой, в стиле Vesper: экраны рисует код из ui\, картинки и раскладку - tools\installer_art.py (art\).
; Язык мастера - русский на русской системе, иначе английский; переключатель RU | EN на главном экране.
; Выбранный язык уходит в Vesper (--language=ru|en) и становится языком программы при первом запуске.

#ifndef AppVersion
  #define AppVersion "2.2.0"
#endif
#define AppName "Vesper"
#define AppExe "Vesper.exe"
#define AppUrl "https://github.com/SagDeap/vesper-app"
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
DisableWelcomePage=yes
DisableDirPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
; окна «для меня / для всех» нет: выбор - в наших параметрах, режим прошлой установки ищет ui\modes.iss
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=VesperSetup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
WizardStyle=modern dark hidebevels
WizardBackColor=#0f1117
WizardImageFile=
WizardSmallImageFile=
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
ShowLanguageDialog=no

[Languages]
; английский первым: им становится любой язык системы, кроме русского
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Messages]
; в русском переводе Inno в заголовках окон длинное тире, у нас везде обычный дефис
ru.SetupWindowTitle=Установка - %1
ru.UninstallAppFullTitle=Деинсталляция - %1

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
; экраны мастера (ui\screens.iss)
ru.UiInstall=Установить
en.UiInstall=Install
ru.UiUpdate=Обновить
en.UiUpdate=Update
ru.UiTagline=Планировщик прокачки для Genshin Impact
en.UiTagline=Level-up planner for Genshin Impact
ru.UiParamsLink=Параметры установки
en.UiParamsLink=Installation options
ru.UiBack=‹ Назад
en.UiBack=‹ Back
ru.UiParamsTitle=Параметры установки
en.UiParamsTitle=Installation options
ru.UiFolder=Папка
en.UiFolder=Folder
ru.UiFolderLocked=Папка - Vesper уже установлен здесь
en.UiFolderLocked=Folder - Vesper is already installed here
ru.UiDesktop=Ярлык на рабочем столе
en.UiDesktop=Desktop shortcut
ru.UiIcons=Сразу скачать все иконки
en.UiIcons=Download all icons now
ru.UiIconsHint=~20 МБ, около минуты. Иначе подгрузятся по ходу
en.UiIconsHint=~20 MB, about a minute. Otherwise they load as you go
ru.UiAllUsers=Для всех пользователей компьютера
en.UiAllUsers=For all users of this PC
ru.UiAllUsersHint=Попросит права администратора и поставит в Program Files
en.UiAllUsersHint=Asks for administrator rights and installs to Program Files
ru.UiSlide1Title=План прокачки
en.UiSlide1Title=Level-up plan
ru.UiSlide1Text=Кто выше в списке, тот первым забирает материалы
en.UiSlide1Text=Whoever is higher on the list gets materials first
ru.UiSlide2Title=Склад
en.UiSlide2Title=Inventory
ru.UiSlide2Text=Сколько чего есть и сколько нужно. Вручную или из игры
en.UiSlide2Text=What you have and what you need. By hand or from the game
ru.UiSlide3Title=Распределение
en.UiSlide3Title=Allocation
ru.UiSlide3Text=Кому всего хватает и что докрафтить алхимией 3 → 1
en.UiSlide3Text=Who has everything and what to craft 3 → 1
ru.UiSlide4Title=Сегодня
en.UiSlide4Title=Today
ru.UiSlide4Text=Какие подземелья открыты и куда потратить смолу
en.UiSlide4Text=Which domains are open and where to spend resin
ru.UiSlide5Title=События
en.UiSlide5Title=Events
ru.UiSlide5Text=Молитвы и события по датам, календарь следующей версии
en.UiSlide5Text=Banners and events by date, next version's calendar
ru.UiSlide6Title=Импорт из игры
en.UiSlide6Title=Import from game
ru.UiSlide6Text=Склад и персонажи подтягиваются сами при входе в мир
en.UiSlide6Text=Inventory and characters sync when you enter the world
ru.UiDoneInstalled=Vesper установлен
en.UiDoneInstalled=Vesper is installed
ru.UiDoneUpdated=Vesper обновлён
en.UiDoneUpdated=Vesper is updated
ru.UiDoneShortcuts=Ярлык есть в меню «Пуск» и на рабочем столе
en.UiDoneShortcuts=Shortcuts are in the Start menu and on the desktop
ru.UiDoneStartMenu=Ярлык есть в меню «Пуск»
en.UiDoneStartMenu=The shortcut is in the Start menu
ru.UiOpen=Открыть Vesper
en.UiOpen=Open Vesper
ru.UiClose=Закрыть
en.UiClose=Close
ru.UiBusyTitle=Vesper запущен
en.UiBusyTitle=Vesper is running
ru.UiContinue=Продолжить
en.UiContinue=Continue

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; GroupDescription: "{cm:ShortcutsGroup}"
Name: "downloadicons"; Description: "{cm:DownloadIcons}"; GroupDescription: "{cm:IconsGroup}"; Flags: unchecked

[Files]
; картинки мастера - первыми: при сплошном сжатии достать файл можно, только распаковав всё, что перед ним
Source: "art\*.png"; DestDir: "{tmp}"; Flags: dontcopy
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

#include "ui\winapi.iss"
#include "art\layout.iss"
#include "ui\modes.iss"
#include "ui\art.iss"
#include "ui\screens.iss"
#include "ui\motion.iss"

// Запущенный exe нельзя открыть на запись: Windows ответит «файл занят другим процессом»
function FileBusy(const Path: String): Boolean;
var
  H: NativeInt;
begin
  Result := False;
  if not FileExists(Path) then
    Exit;
  H := CreateFile(Path, GENERIC_WRITE, 0, 0, OPEN_EXISTING, 0, 0);
  if H = INVALID_HANDLE_VALUE then
    Result := DLLGetLastError = ERROR_SHARING_VIOLATION
  else
    CloseHandle(H);
end;

// Обновление из самого Vesper: он запускает установщик и только потом закрывается, а помощник автоимпорта
// с правами администратора выходит ещё позже. Restart Manager закрыть их не может (у помощника права выше,
// у Vesper.exe от PyInstaller нет окна), и тихая установка молча отменялась. Поэтому сначала ждём, пока
// оба exe освободятся. Вызывается до проверки занятых файлов (CloseApplications).
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Deadline: DWORD;
begin
  Result := '';
  if not IsRelaunch then
    Exit;
  Deadline := GetTickCount + 60000;
  while (FileBusy(ExpandConstant('{app}\{#AppExe}')) or FileBusy(ExpandConstant('{app}\vesper-capture.exe')))
        and (GetTickCount < Deadline) do
    Sleep(250);
end;

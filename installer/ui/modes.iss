// Перезапуск установщика: на другом языке, «для всех пользователей» и в режиме прошлой установки.

const
  imKeep = 0;
  imCurrentUser = 1;
  imAllUsers = 2;
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{0A11E2A9-6E83-440E-8589-07619AD0AF1B}_is1';
  // ключи командной строки, которые переносятся в перезапуск; служебные ключи Inno и наши /LANG, /ALLUSERS - нет
  KeptSwitches = ' SILENT VERYSILENT SUPPRESSMSGBOXES NORESTART CLOSEAPPLICATIONS NOCLOSEAPPLICATIONS RESTARTAPPLICATIONS NORESTARTAPPLICATIONS RELAUNCH LOG DIR TASKS MERGETASKS NOICONS SP- NOCANCEL VESPERGO ';

var
  Leaving: Boolean;  // уходим сами (перезапуск): без вопроса «Выйти из установки?»

function SwitchName(const P: String): String;
var
  Eq: Integer;
begin
  Result := '';
  if (Length(P) < 2) or ((P[1] <> '/') and (P[1] <> '-')) then
    Exit;
  Eq := Pos('=', P);
  if Eq > 0 then
    Result := Uppercase(Copy(P, 2, Eq - 2))
  else
    Result := Uppercase(Copy(P, 2, MaxInt));
end;

function HasSwitch(const Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if SwitchName(ParamStr(I)) = Uppercase(Name) then
      Result := True;
end;

// Значение в кавычках. Inno разбирает командную строку по правилам Delphi: обратный слэш перед кавычкой
// её не экранирует, поэтому путь вида C:\Vesper\ удваивать не нужно
function Quoted(const S: String): String;
begin
  Result := '"' + S + '"';
end;

// Параметры для перезапуска: разрешённые ключи из текущей командной строки (кроме тех, что задаёт Extra),
// затем Extra, язык (пусто - текущий) и режим установки
function SetupParams(const NewLang: String; Mode: Integer; const Extra: String): String;
var
  I, Eq: Integer;
  P, Name: String;
begin
  Result := '';
  for I := 1 to ParamCount do
  begin
    P := ParamStr(I);
    Name := SwitchName(P);
    if (Name = '') or (Pos(' ' + Name + ' ', KeptSwitches) = 0) or (Pos('/' + Name, Uppercase(Extra)) > 0) then
      Continue;
    Eq := Pos('=', P);
    if Eq = 0 then
      Result := Result + ' /' + Name
    else
      Result := Result + ' /' + Name + '=' + Quoted(Copy(P, Eq + 1, MaxInt));
  end;
  if Extra <> '' then
    Result := Result + ' ' + Extra;
  if NewLang <> '' then
    Result := Result + ' /LANG=' + NewLang
  else
    Result := Result + ' /LANG=' + ActiveLanguage;
  if Mode = imAllUsers then
    Result := Result + ' /ALLUSERS'
  else if Mode = imCurrentUser then
    Result := Result + ' /CURRENTUSER';
  Result := Trim(Result);
end;

// Inno 7 не даёт запустить собственный exe напрямую (Exec и ShellExec - «Отказано в доступе»), через start можно.
// AsOriginalUser - запустить без прав администратора, даже если этот установщик их получил
function RelaunchSetup(const Params: String; AsOriginalUser: Boolean): Boolean;
var
  Cmd: String;
  Rc: Integer;
begin
  Cmd := '/c start "" "' + ExpandConstant('{srcexe}') + '" ' + Params;
  if AsOriginalUser then
    Result := ExecAsOriginalUser(ExpandConstant('{cmd}'), Cmd, '', SW_HIDE, ewWaitUntilTerminated, Rc)
  else
    Result := Exec(ExpandConstant('{cmd}'), Cmd, '', SW_HIDE, ewWaitUntilTerminated, Rc);
  Result := Result and (Rc = 0);
  Log(Format('Перезапуск установщика (%s): %d', [Params, Rc]));
end;

// Как Vesper стоит сейчас: для пользователя, для всех или нигде
function PrevInstallMode: Integer;
begin
  if RegKeyExists(HKCU, UninstallKey) then
    Result := imCurrentUser
  else if RegKeyExists(HKLM64, UninstallKey) or RegKeyExists(HKLM32, UninstallKey) then
    Result := imAllUsers
  else
    Result := imKeep;
end;

// /VESPERGO=1 - перезапуск из «Параметров»: сразу к установке, главный экран и параметры уже пройдены
function IsGo: Boolean;
begin
  Result := ExpandConstant('{param:vespergo|0}') = '1';
end;

<event('InitializeSetup')>
function ModesInitializeSetup: Boolean;
begin
  Result := True;
  // UsePreviousPrivileges работает только вместе с окном «для меня / для всех», которого у нас нет. Без этого
  // обновление установки «для всех» поставило бы вторую копию в профиль пользователя
  if not HasSwitch('ALLUSERS') and not HasSwitch('CURRENTUSER') and not IsAdminInstallMode
     and (PrevInstallMode = imAllUsers) then
  begin
    Log('Vesper установлен для всех пользователей: перезапуск с /ALLUSERS');
    if RelaunchSetup(SetupParams('', imAllUsers, ''), False) then
      Result := False;
  end;
end;

<event('CancelButtonClick')>
procedure ModesCancelButtonClick(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  if Leaving then
    Confirm := False;
end;

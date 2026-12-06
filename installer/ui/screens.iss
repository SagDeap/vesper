// Экраны мастера: главный, параметры, установка, готово и «Vesper запущен» (страница Preparing).
// Стандартные страницы и кнопки Inno работают как раньше, но их закрывает наша панель с холстом. Enter и Esc
// по-прежнему жмут Далее и Отмену, а наши кнопки вызывают их OnClick.

const
  scMain = 0;
  scParams = 1;
  scInstall = 2;
  scDone = 3;
  scBusy = 4;
  hitNone = 0;
  hitPrimary = 1;
  hitParams = 2;
  hitBack = 3;
  hitRu = 4;
  hitEn = 5;
  hitToggle1 = 6;
  hitToggle2 = 7;
  hitToggle3 = 8;
  hitClose = 9;
  DirBrowseW = 96;  // кнопка «Обзор…» справа от поля папки

var
  UiPanel: TPanel;
  UiImage: TBitmapImage;
  UiReady: Boolean;  // окно мастера есть (не /VERYSILENT) и экраны построены
  CurScreen, HoverHit: Integer;
  MainPage, ParamsPage: TWizardPage;
  ParamsWanted: Boolean;  // на главном нажали «Параметры установки», а не «Установить»
  AllUsersWanted: Boolean;  // переключатель «Для всех пользователей»
  Upgrading: Boolean;  // Vesper уже стоит: папку и режим не меняем
  SlideIndex: Integer;
  RealProgress, ShownProgress: Integer;  // прогресс установки, 0..1000
  BusyDx, BusyDy: Integer;  // насколько сдвинуты родные контролы страницы Preparing
  BusyShrink: Integer;  // и насколько укорочен список занятых файлов
  BusyMoved: Boolean;
  LastProgressPaint: DWORD;
  SlideCache: array of TBitmap;  // готовые кадры слайдов с подписью и точками
  GoTimer: UINT_PTR;
  Animate: Boolean;  // анимации в Windows включены и окно есть (motion.iss)

// из motion.iss
procedure ChangeScreen(Screen: Integer); forward;
procedure FadeOutWindow; forward;
procedure MotionPump; forward;

// Страница Preparing ждёт ответа: Inno показал список занятых файлов и выбор «закрыть приложения или нет».
// Обычно Inno проходит эту страницу сам, тогда на экране остаётся установка
function PreparingBlocked: Boolean;
begin
  Result := WizardForm.PreparingYesRadio.Visible or WizardForm.PreparingMemo.Visible;
end;

function ScreenOf(PageID: Integer): Integer;
begin
  if PageID = ParamsPage.ID then
    Result := scParams
  else if (PageID = wpPreparing) or (PageID = wpInstalling) or (PageID = wpReady) then
    Result := scInstall
  else if PageID = wpFinished then
    Result := scDone
  else
    Result := scMain;
end;

function InRect(X, Y, RX, RY, RW, RH: Integer): Boolean;
begin
  Result := (X >= RX) and (X < RX + RW) and (Y >= RY) and (Y < RY + RH);
end;

function PrimaryCaption: String;
begin
  if Upgrading then
    Result := CustomMessage('UiUpdate')
  else
    Result := CustomMessage('UiInstall');
end;

function DefaultDir(AllUsers: Boolean): String;
begin
  if AllUsers then
    Result := ExpandConstant('{commonpf64}\Vesper')
  else
    Result := ExpandConstant('{userpf}\Vesper');
end;

// --- рисование

procedure DrawToggle(Dst: TBitmap; On, Enabled: Boolean; X, Y, W, H: Integer; const Title, Hint: String);
var
  Pic: String;
  TitleColor: TColor;
begin
  if On then
    Pic := 'toggle_on'
  else
    Pic := 'toggle_off';
  if Enabled then
  begin
    PutArt(Dst, Pic, X, Y + (H - ToggleH) div 2, ToggleW, ToggleH);
    TitleColor := ColText;
  end else
  begin
    PutArtFaded(Dst, Pic, X, Y + (H - ToggleH) div 2, ToggleW, ToggleH, 110);
    TitleColor := ColFaint;
  end;
  if Hint = '' then
    PutText(Dst, Title, X + ToggleW + 12, Y, W - ToggleW - 12, H, 14, False, TitleColor, DT_VCENTER or DT_SINGLELINE)
  else
  begin
    PutText(Dst, Title, X + ToggleW + 12, Y + 1, W - ToggleW - 12, 20, 14, False, TitleColor, DT_SINGLELINE);
    PutText(Dst, Hint, X + ToggleW + 12, Y + 22, W - ToggleW - 12, 18, 12, False, ColMuted, DT_SINGLELINE or DT_END_ELLIPSIS);
  end;
end;

procedure DrawDots(Dst: TBitmap);
var
  I, X: Integer;
begin
  X := (UiW - (DotOnW + (SlideCount - 1) * (DotOffW + DotGap))) div 2;
  for I := 0 to SlideCount - 1 do
    if I = SlideIndex then
    begin
      PutArt(Dst, 'dot_on', X, DotsY, DotOnW, DotH);
      X := X + DotOnW + DotGap;
    end else
    begin
      PutArt(Dst, 'dot_off', X, DotsY, DotOffW, DotH);
      X := X + DotOffW + DotGap;
    end;
end;

// Слайд с подписью и точками - всё, что меняется при смене слайда (для растворения в motion.iss)
procedure DrawSlide(Dst: TBitmap; Index: Integer);
var
  Keep: Integer;
begin
  PutArt(Dst, 'bg_plain', 0, 0, UiW, UiH);
  PutArt(Dst, LangArt('slide' + IntToStr(Index + 1)), SlideBandX, SlideBandY, SlideBandW, SlideBandH);
  PutText(Dst, CustomMessage('UiSlide' + IntToStr(Index + 1) + 'Title'), CaptionTitleX, CaptionTitleY, CaptionTitleW,
    CaptionTitleH, 15, True, ColText, DT_CENTER or DT_SINGLELINE);
  PutText(Dst, CustomMessage('UiSlide' + IntToStr(Index + 1) + 'Text'), CaptionTextX, CaptionTextY, CaptionTextW,
    CaptionTextH, 13, False, ColMuted, DT_CENTER or DT_SINGLELINE or DT_END_ELLIPSIS);
  Keep := SlideIndex;
  SlideIndex := Index;
  DrawDots(Dst);
  SlideIndex := Keep;
end;

// Полоса прогресса и строка состояния под слайдом
function SlideFrame(Index: Integer): TBitmap;
begin
  if GetArrayLength(SlideCache) = 0 then
    SetArrayLength(SlideCache, SlideCount);
  if SlideCache[Index] = nil then
  begin
    SlideCache[Index] := TBitmap.Create;
    SlideCache[Index].Width := Dp(UiW);
    SlideCache[Index].Height := Dp(UiH);
    DrawSlide(SlideCache[Index], Index);
  end;
  Result := SlideCache[Index];
end;

procedure DrawProgress(Dst: TBitmap);
begin
  PutText(Dst, WizardForm.StatusLabel.Caption, StatusX, StatusY, StatusW, StatusH, 12, False, ColFaint,
    DT_SINGLELINE or DT_END_ELLIPSIS);
  PutText(Dst, IntToStr(ShownProgress div 10) + '%', PercentX, PercentY, PercentW, PercentH, 12, False, ColFaint,
    DT_RIGHT or DT_SINGLELINE);
  PutArt(Dst, 'bar_track', BarX, BarY, BarW, BarH);
  PutArtPart(Dst, 'bar_fill', BarX, BarY, BarW, BarH, BarW * ShownProgress div 1000);
end;

procedure RenderScreen(Screen: Integer; Dst: TBitmap);
var
  LinkColor: TColor;
begin
  Dst.Width := Dp(UiW);
  Dst.Height := Dp(UiH);
  case Screen of
    scMain:
      begin
        PutArt(Dst, LangArt('bg_main'), 0, 0, UiW, UiH);
        PutArt(Dst, 'seg_' + ActiveLanguage, SegX, SegY, SegW, SegH);
        PutText(Dst, CustomMessage('UiTagline'), TaglineX, TaglineY, TaglineW, TaglineH, 15, False, ColMuted,
          DT_CENTER or DT_SINGLELINE);
        PutButton(Dst, 'btn_main', HoverHit = hitPrimary, MainBtnX, MainBtnY, MainBtnW, MainBtnH, PrimaryCaption);
        if HoverHit = hitParams then
          LinkColor := ColLinkHover
        else
          LinkColor := ColLink;
        PutText(Dst, CustomMessage('UiParamsLink'), ParamsLinkX, ParamsLinkY, ParamsLinkW, ParamsLinkH, 13, False,
          LinkColor, DT_CENTER or DT_VCENTER or DT_SINGLELINE);
      end;
    scParams:
      begin
        PutArt(Dst, 'bg_params', 0, 0, UiW, UiH);
        if HoverHit = hitBack then
          LinkColor := ColLinkHover
        else
          LinkColor := ColLink;
        PutText(Dst, CustomMessage('UiBack'), BackX, BackY, BackW, BackH, 13, False, LinkColor, DT_VCENTER or DT_SINGLELINE);
        PutText(Dst, CustomMessage('UiParamsTitle'), ParamsTitleX, ParamsTitleY, ParamsTitleW, ParamsTitleH, 22, True,
          ColText, DT_CENTER or DT_VCENTER or DT_SINGLELINE);
        if Upgrading then
          PutText(Dst, CustomMessage('UiFolderLocked'), FolderLabelX, FolderLabelY, FolderLabelW, FolderLabelH, 12,
            False, ColMuted, DT_SINGLELINE)
        else
          PutText(Dst, CustomMessage('UiFolder'), FolderLabelX, FolderLabelY, FolderLabelW, FolderLabelH, 12, False,
            ColMuted, DT_SINGLELINE);
        DrawToggle(Dst, WizardIsTaskSelected('desktopicon'), True, Toggle1X, Toggle1Y, Toggle1W, Toggle1H,
          CustomMessage('UiDesktop'), '');
        DrawToggle(Dst, WizardIsTaskSelected('downloadicons'), True, Toggle2X, Toggle2Y, Toggle2W, Toggle2H,
          CustomMessage('UiIcons'), CustomMessage('UiIconsHint'));
        DrawToggle(Dst, AllUsersWanted, not Upgrading, Toggle3X, Toggle3Y, Toggle3W, Toggle3H,
          CustomMessage('UiAllUsers'), CustomMessage('UiAllUsersHint'));
        PutButton(Dst, 'btn_params', HoverHit = hitPrimary, ParamsBtnX, ParamsBtnY, ParamsBtnW, ParamsBtnH,
          PrimaryCaption);
        PutText(Dst, WizardForm.DiskSpaceLabel.Caption, DiskLabelX, DiskLabelY, DiskLabelW, DiskLabelH, 12, False,
          ColFaint, DT_CENTER or DT_SINGLELINE or DT_END_ELLIPSIS);
      end;
    scInstall:
      begin
        BitBlt(Dst.Canvas.Handle, 0, 0, Dst.Width, Dst.Height, SlideFrame(SlideIndex).Canvas.Handle, 0, 0, SRCCOPY);
        DrawProgress(Dst);
      end;
    scDone:
      begin
        PutArt(Dst, LangArt('bg_done'), 0, 0, UiW, UiH);
        if Upgrading then
          PutText(Dst, CustomMessage('UiDoneUpdated'), DoneTitleX, DoneTitleY, DoneTitleW, DoneTitleH, 22, True,
            ColText, DT_CENTER or DT_VCENTER or DT_SINGLELINE)
        else
          PutText(Dst, CustomMessage('UiDoneInstalled'), DoneTitleX, DoneTitleY, DoneTitleW, DoneTitleH, 22, True,
            ColText, DT_CENTER or DT_VCENTER or DT_SINGLELINE);
        if WizardIsTaskSelected('desktopicon') then
          PutText(Dst, CustomMessage('UiDoneShortcuts'), DoneSubX, DoneSubY, DoneSubW, DoneSubH, 14, False, ColMuted,
            DT_CENTER or DT_SINGLELINE)
        else
          PutText(Dst, CustomMessage('UiDoneStartMenu'), DoneSubX, DoneSubY, DoneSubW, DoneSubH, 14, False, ColMuted,
            DT_CENTER or DT_SINGLELINE);
        PutButton(Dst, 'btn_done', HoverHit = hitPrimary, DoneBtnX, DoneBtnY, DoneBtnW, DoneBtnH, CustomMessage('UiOpen'));
        if HoverHit = hitClose then
          LinkColor := ColText
        else
          LinkColor := ColMuted;
        PutText(Dst, CustomMessage('UiClose'), CloseLinkX, CloseLinkY, CloseLinkW, CloseLinkH, 13, False, LinkColor,
          DT_CENTER or DT_VCENTER or DT_SINGLELINE);
      end;
    scBusy:
      begin
        PutArt(Dst, 'bg_plain', 0, 0, UiW, UiH);
        PutText(Dst, CustomMessage('UiBusyTitle'), PrepTitleX, PrepTitleY, PrepTitleW, PrepTitleH, 22, True, ColText,
          DT_CENTER or DT_VCENTER or DT_SINGLELINE);
        PutButton(Dst, 'btn_prep', HoverHit = hitPrimary, PrepBtnX, PrepBtnY, PrepBtnW, PrepBtnH, CustomMessage('UiContinue'));
      end;
  end;
end;

procedure RepaintUi;
begin
  RenderScreen(CurScreen, UiImage.Bitmap);
  UiImage.Invalidate;
end;

// --- родные контролы на наших экранах

// Родные контролы страницы Preparing - на наш экран под заголовок (Show) и обратно.
// Список занятых файлов у Inno высокий: укорачиваем его, чтобы переключатели встали над нашей кнопкой
procedure MoveBusyControls(Show: Boolean);
var
  I, Sign: Integer;
  C: TControl;
begin
  if Show = BusyMoved then
    Exit;
  BusyMoved := Show;
  if Show then
    Sign := 1
  else
  begin
    Sign := -1;
    WizardForm.PreparingMemo.Height := WizardForm.PreparingMemo.Height + BusyShrink;
    WizardForm.PreparingYesRadio.Top := WizardForm.PreparingYesRadio.Top + BusyShrink;
    WizardForm.PreparingNoRadio.Top := WizardForm.PreparingNoRadio.Top + BusyShrink;
  end;
  for I := 0 to 3 do
  begin
    case I of
      0: C := WizardForm.PreparingLabel;
      1: C := WizardForm.PreparingMemo;
      2: C := WizardForm.PreparingYesRadio;
    else
      C := WizardForm.PreparingNoRadio;
    end;
    if Show then
      C.Parent := UiPanel
    else
      C.Parent := WizardForm.PreparingPage;
    C.Left := C.Left + Sign * BusyDx;
    C.Top := C.Top + Sign * BusyDy;
  end;
  WizardForm.PreparingErrorBitmapImage.Visible := False;
  if Show then
  begin
    BusyShrink := WizardForm.PreparingNoRadio.Top + WizardForm.PreparingNoRadio.Height - (Dp(PrepBtnY) - Dp(14));
    if BusyShrink > WizardForm.PreparingMemo.Height - Dp(48) then
      BusyShrink := WizardForm.PreparingMemo.Height - Dp(48);
    if BusyShrink < 0 then
      BusyShrink := 0;
    WizardForm.PreparingMemo.Height := WizardForm.PreparingMemo.Height - BusyShrink;
    WizardForm.PreparingYesRadio.Top := WizardForm.PreparingYesRadio.Top - BusyShrink;
    WizardForm.PreparingNoRadio.Top := WizardForm.PreparingNoRadio.Top - BusyShrink;
  end;
end;

procedure ShowScreen(Screen: Integer);
var
  OnParams, OnBusy: Boolean;
begin
  if not UiReady then
    Exit;
  OnParams := Screen = scParams;
  OnBusy := Screen = scBusy;
  if OnBusy and (CurScreen <> scBusy) then
  begin
    // Inno уже разложил страницу Preparing (текст, список приложений, переключатели): сдвигаем её целиком под заголовок
    BusyDx := Dp(PrepBodyX) - WizardForm.PreparingLabel.Left;
    BusyDy := Dp(PrepBodyY) - WizardForm.PreparingLabel.Top;
  end;
  CurScreen := Screen;
  HoverHit := hitNone;
  WizardForm.DirEdit.Visible := OnParams;
  WizardForm.DirBrowseButton.Visible := OnParams;
  WizardForm.DirEdit.Enabled := not Upgrading;
  WizardForm.DirBrowseButton.Enabled := not Upgrading;
  MoveBusyControls(OnBusy);
  RepaintUi;
end;

// --- действия

procedure ClickNext;
begin
  WizardForm.NextButton.OnClick(WizardForm.NextButton);
end;

procedure GoTimerTick(H: HWND; Msg: UINT; Id: UINT_PTR; Time: DWORD);
begin
  KillTimer(0, GoTimer);
  if WizardForm.CurPageID = wpReady then
    ClickNext;
end;

procedure ClickBack;
begin
  WizardForm.BackButton.OnClick(WizardForm.BackButton);
end;

procedure SwitchLanguage(const Lang: String);
var
  Mode: Integer;
begin
  Mode := imKeep;
  if IsAdminInstallMode then
    Mode := imAllUsers;
  Leaving := True;
  if RelaunchSetup(SetupParams(Lang, Mode, ''), False) then
  begin
    FadeOutWindow;
    WizardForm.Close;
  end else
    Leaving := False;
end;

procedure ToggleAllUsers;
var
  Dir: String;
begin
  Dir := RemoveBackslashUnlessRoot(Trim(WizardForm.DirEdit.Text));
  // путь меняем вместе с режимом, только если его не правили руками
  if CompareText(Dir, DefaultDir(AllUsersWanted)) = 0 then
    WizardForm.DirEdit.Text := DefaultDir(not AllUsersWanted);
  AllUsersWanted := not AllUsersWanted;
end;

// Режим «для меня / для всех» поменяли: перезапуск в нужном режиме сразу к установке. True - этот мастер закрывается
function RelaunchForMode: Boolean;
var
  Extra: String;
begin
  Result := False;
  if AllUsersWanted = IsAdminInstallMode then
    Exit;
  Extra := '/DIR=' + Quoted(WizardForm.DirEdit.Text) + ' /TASKS=' + Quoted(WizardSelectedTasks(False)) + ' /VESPERGO=1';
  Leaving := True;
  if AllUsersWanted then
    Result := RelaunchSetup(SetupParams('', imAllUsers, Extra), False)
  else
    Result := RelaunchSetup(SetupParams('', imCurrentUser, Extra), True);
  if Result then
  begin
    FadeOutWindow;
    WizardForm.Close;
  end else
    Leaving := False;
end;

function DirLooksValid: Boolean;
var
  Dir: String;
begin
  Dir := Trim(WizardForm.DirEdit.Text);
  Result := ((Length(Dir) >= 3) and (Dir[2] = ':') and (Dir[3] = '\')) or (Copy(Dir, 1, 2) = '\\');
end;

function CursorDesign(var X, Y: Integer): Boolean;
var
  P: TWinPoint;
begin
  Result := GetCursorPos(P) and ScreenToClient(UiPanel.Handle, P);
  X := Round(P.X / UiK);
  Y := Round(P.Y / UiK);
end;

function HitAt(X, Y: Integer): Integer;
begin
  Result := hitNone;
  case CurScreen of
    scMain:
      if InRect(X, Y, MainBtnX, MainBtnY, MainBtnW, MainBtnH) then
        Result := hitPrimary
      else if InRect(X, Y, ParamsLinkX, ParamsLinkY, ParamsLinkW, ParamsLinkH) then
        Result := hitParams
      else if InRect(X, Y, SegX, SegY, SegW div 2, SegH) and (ActiveLanguage <> 'ru') then
        Result := hitRu
      else if InRect(X, Y, SegX + SegW div 2, SegY, SegW - SegW div 2, SegH) and (ActiveLanguage <> 'en') then
        Result := hitEn;
    scParams:
      if InRect(X, Y, ParamsBtnX, ParamsBtnY, ParamsBtnW, ParamsBtnH) then
        Result := hitPrimary
      else if InRect(X, Y, BackX, BackY, BackW, BackH) then
        Result := hitBack
      else if InRect(X, Y, Toggle1X, Toggle1Y, Toggle1W, Toggle1H) then
        Result := hitToggle1
      else if InRect(X, Y, Toggle2X, Toggle2Y, Toggle2W, Toggle2H) then
        Result := hitToggle2
      else if InRect(X, Y, Toggle3X, Toggle3Y, Toggle3W, Toggle3H) and not Upgrading then
        Result := hitToggle3;
    scDone:
      if InRect(X, Y, DoneBtnX, DoneBtnY, DoneBtnW, DoneBtnH) then
        Result := hitPrimary
      else if InRect(X, Y, CloseLinkX, CloseLinkY, CloseLinkW, CloseLinkH) then
        Result := hitClose;
    scBusy:
      if InRect(X, Y, PrepBtnX, PrepBtnY, PrepBtnW, PrepBtnH) then
        Result := hitPrimary;
  end;
end;

procedure UpdateHover;
var
  X, Y, Hit: Integer;
begin
  if not UiReady then
    Exit;
  Hit := hitNone;
  if CursorDesign(X, Y) then
    Hit := HitAt(X, Y);
  if Hit = HoverHit then
    Exit;
  HoverHit := Hit;
  if Hit = hitNone then
    UiImage.Cursor := crDefault
  else
    UiImage.Cursor := crHand;
  RepaintUi;
end;

procedure UiClick(Sender: TObject);
var
  X, Y, Hit: Integer;
begin
  if not CursorDesign(X, Y) then
    Exit;
  Hit := HitAt(X, Y);
  case CurScreen of
    scMain:
      case Hit of
        hitPrimary:
          begin
            ParamsWanted := False;
            ClickNext;
          end;
        hitParams:
          begin
            ParamsWanted := True;
            ClickNext;
          end;
        hitRu: SwitchLanguage('ru');
        hitEn: SwitchLanguage('en');
      end;
    scParams:
      case Hit of
        hitPrimary: ClickNext;
        hitBack: ClickBack;
        hitToggle1:
          if WizardIsTaskSelected('desktopicon') then
            WizardSelectTasks('!desktopicon')
          else
            WizardSelectTasks('desktopicon');
        hitToggle2:
          if WizardIsTaskSelected('downloadicons') then
            WizardSelectTasks('!downloadicons')
          else
            WizardSelectTasks('downloadicons');
        hitToggle3: ToggleAllUsers;
      end;
    scDone:
      if (Hit = hitPrimary) or (Hit = hitClose) then
      begin
        // в RunList один пункт - postinstall «Запустить Vesper»
        if WizardForm.RunList.Items.Count > 0 then
          WizardForm.RunList.Checked[0] := Hit = hitPrimary;
        ClickNext;
      end;
    scBusy:
      if Hit = hitPrimary then
        ClickNext;
  end;
  if UiReady and (CurScreen = scParams) then
    RepaintUi;
end;

// --- события мастера

<event('InitializeWizard')>
procedure ScreensInitializeWizard;
begin
  // после страницы задач: Inno заполняет список задач, только когда мастер её проходит (пусть и пропуская)
  MainPage := CreateCustomPage(wpSelectTasks, '', '');
  ParamsPage := CreateCustomPage(MainPage.ID, '', '');
  Upgrading := WizardForm.PrevAppDir <> '';
  AllUsersWanted := IsAdminInstallMode;
  if HasSwitch('VERYSILENT') then
    Exit;  // окна нет
  InitArt;
  ExtractArt;
  WizardForm.ClientWidth := Dp(UiW);
  WizardForm.ClientHeight := Dp(UiH);
  UiPanel := TPanel.Create(WizardForm);
  UiPanel.Parent := WizardForm;
  UiPanel.BevelOuter := bvNone;
  UiPanel.Color := ColBg;
  UiPanel.ParentBackground := False;
  UiPanel.SetBounds(0, 0, WizardForm.ClientWidth, WizardForm.ClientHeight);
  UiPanel.Anchors := [akLeft, akTop, akRight, akBottom];
  UiPanel.BringToFront;
  UiImage := TBitmapImage.Create(UiPanel);
  UiImage.Parent := UiPanel;
  UiImage.SetBounds(0, 0, Dp(UiW), Dp(UiH));
  UiImage.OnClick := @UiClick;
  // поле папки и «Обзор…» Inno - на наш экран параметров
  WizardForm.DirEdit.Parent := UiPanel;
  WizardForm.DirBrowseButton.Parent := UiPanel;
  WizardForm.DirEdit.SetBounds(Dp(DirX), Dp(DirY), Dp(DirX + DirW - DirBrowseW - 8) - Dp(DirX), Dp(DirY + DirH) - Dp(DirY));
  WizardForm.DirBrowseButton.SetBounds(Dp(DirX + DirW - DirBrowseW), Dp(DirY), Dp(DirX + DirW) - Dp(DirX + DirW - DirBrowseW),
    Dp(DirY + DirH) - Dp(DirY));
  WizardForm.DirEdit.Visible := False;
  WizardForm.DirBrowseButton.Visible := False;
  CurScreen := -1;
  UiReady := True;
end;

<event('ShouldSkipPage')>
function ScreensShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = wpSelectTasks)
    or ((PageID = MainPage.ID) and IsGo)
    or ((PageID = ParamsPage.ID) and (IsGo or not ParamsWanted));
end;

<event('CurPageChanged')>
procedure ScreensCurPageChanged(CurPageID: Integer);
begin
  ChangeScreen(ScreenOf(CurPageID));
  // «Готово к установке» Inno показывает, только когда все страницы до неё пропущены (/VESPERGO): жмём за человека
  if (CurPageID = wpReady) and (GoTimer = 0) then
    GoTimer := SetTimer(0, 0, 10, CreateCallback(@GoTimerTick));
end;

<event('NextButtonClick')>
function ScreensNextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  // «Установить» - с главного (без параметров) или с параметров: проверить папку и режим установки
  if ((CurPageID = MainPage.ID) and not ParamsWanted) or (CurPageID = ParamsPage.ID) then
  begin
    if not DirLooksValid then
    begin
      MsgBox(SetupMessage(msgInvalidPath), mbError, MB_OK);
      Result := False;
    end else if RelaunchForMode then
      Result := False;
  end;
end;

<event('CurInstallProgressChanged')>
procedure ScreensCurInstallProgressChanged(CurProgress, MaxProgress: Integer);
begin
  if MaxProgress > 0 then
    RealProgress := Round(CurProgress * 1000.0 / MaxProgress);
  if Animate then
  begin
    MotionPump;  // полосу и слайды двигает motion.iss
    Exit;
  end;
  ShownProgress := RealProgress;
  // Inno зовёт это тысячи раз за установку: перерисовка на каждый вызов замедлила бы её в разы
  if UiReady and (CurScreen = scInstall) and (GetTickCount - LastProgressPaint >= 50) then
  begin
    LastProgressPaint := GetTickCount;
    RepaintUi;
  end;
end;

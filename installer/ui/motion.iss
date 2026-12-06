// Движение: появление окна, переходы между экранами, слайд-шоу, плавный прогресс и наведение на кнопки.
// Всё на одном таймере. Без окна (/VERYSILENT) таймер не заводится, с выключенными анимациями Windows
// экраны и слайды меняются сразу.
//
// Переход «проявление с подъёмом»: снимаем окно (GetDC + BitBlt - DWM отдаёт собственную поверхность окна),
// накрываем мастер окном-оверлеем со снимком, под ним рисуем новый экран и снимаем его ещё раз - оверлей
// в снимок не попадает. Дальше оверлей сам рисует кадры: старый экран гаснет и уходит вверх, новый проявляется
// снизу. В конце оверлей прячется, под ним уже живой новый экран в той же позиции.

const
  FadeInMs = 200;
  FadeOutMs = 150;
  OutMs = 150;  // старый экран гаснет
  InDelayMs = 110;  // новый начинает проявляться
  InMs = 280;
  LiftOut = 8;  // на сколько дизайн-пикселей уходит вверх старый экран
  LiftIn = 18;  // и откуда поднимается новый
  SlideMs = 4500;  // слайд на экране
  SlideFadeMs = 400;
  ProgressMs = 33;  // как часто перерисовывать полосу прогресса

var
  MotionTimer: UINT_PTR;
  FadeStart: DWORD;
  Fading, FadedIn: Boolean;
  Overlay: TSetupForm;
  OverlayImage: TBitmapImage;
  OldShot, NewShot: TBitmap;
  TransStart: DWORD;
  Transition: Boolean;
  SlideShownAt, SlideFadeStart, LastProgressFrame: DWORD;
  SlideFrom: Integer;
  SlideFading: Boolean;
  LastTick: DWORD;
  PaintedProgress: Integer;
  PaintedStatus: String;

function SnapWizard: TBitmap;
var
  Dc: NativeUInt;
begin
  Result := TBitmap.Create;
  Result.Width := WizardForm.ClientWidth;
  Result.Height := WizardForm.ClientHeight;
  Dc := GetDC(WizardForm.Handle);
  BitBlt(Result.Canvas.Handle, 0, 0, Result.Width, Result.Height, Dc, 0, 0, SRCCOPY);
  ReleaseDC(WizardForm.Handle, Dc);
end;

procedure FreeShots;
begin
  if OldShot <> nil then
    OldShot.Free;
  if NewShot <> nil then
    NewShot.Free;
  OldShot := nil;
  NewShot := nil;
end;

function SinceMs(Start: DWORD): Integer;
begin
  Result := GetTickCount - Start;
end;

// --- окно целиком: появление и исчезновение

procedure SetWizardAlpha(Alpha: Byte);
begin
  SetLayeredWindowAttributes(WizardForm.Handle, 0, Alpha, LWA_ALPHA);
end;

procedure SetLayered(On: Boolean);
begin
  if On then
    SetWindowLong(WizardForm.Handle, GWL_EXSTYLE, GetWindowLong(WizardForm.Handle, GWL_EXSTYLE) or WS_EX_LAYERED)
  else
    SetWindowLong(WizardForm.Handle, GWL_EXSTYLE, GetWindowLong(WizardForm.Handle, GWL_EXSTYLE) and not WS_EX_LAYERED);
end;

// Таймер останавливаем, как только окно мастера закрывается: иначе он может сработать уже без окна
procedure StopMotion;
begin
  if MotionTimer <> 0 then
    KillTimer(0, MotionTimer);
  MotionTimer := 0;
  Transition := False;
  if Overlay <> nil then
    ShowWindow(Overlay.Handle, SW_HIDE);
end;

// Перед перезапуском на другом языке или в другом режиме: окно плавно гаснет, потом закрывается
procedure FadeOutWindow;
var
  Start: DWORD;
  T: Integer;
begin
  StopMotion;
  if not Animate then
    Exit;
  SetLayered(True);
  Start := GetTickCount;
  repeat
    T := SinceMs(Start);
    if T > FadeOutMs then
      T := FadeOutMs;
    SetWizardAlpha(255 - T * 255 div FadeOutMs);
    Sleep(10);
  until T >= FadeOutMs;
end;

// --- переход между экранами

procedure DrawTransitionFrame;
var
  T, W, H, A, B, Shift: Integer;
  E: Extended;
  Dc: NativeUInt;
  R: TRect;
begin
  T := SinceMs(TransStart);
  W := OldShot.Width;
  H := OldShot.Height;
  Dc := OverlayImage.Bitmap.Canvas.Handle;
  R.Left := 0;
  R.Top := 0;
  R.Right := W;
  R.Bottom := H;
  OverlayImage.Bitmap.Canvas.Brush.Color := ColBg;
  OverlayImage.Bitmap.Canvas.FillRect(R);
  // AlphaBlend не рисует, если прямоугольник выходит за край картинки: сдвиг делаем, обрезая источник
  if T < OutMs then
  begin
    A := 255 - T * 255 div OutMs;
    Shift := Dp(LiftOut) * T div OutMs;  // старый уходит вверх
    AlphaBlend(Dc, 0, 0, W, H - Shift, OldShot.Canvas.Handle, 0, Shift, W, H - Shift, BlendFn(A));
  end;
  if T > InDelayMs then
  begin
    E := (T - InDelayMs) / (InMs * 1.0);  // в Pascal Script деление двух целых - целочисленное
    if E > 1 then
      E := 1;
    B := Round(255 * E);
    E := 1 - (1 - E) * (1 - E) * (1 - E);  // замедление к концу
    Shift := Round(Dp(LiftIn) * (1 - E));  // новый поднимается снизу
    AlphaBlend(Dc, 0, Shift, W, H - Shift, NewShot.Canvas.Handle, 0, 0, W, H - Shift, BlendFn(B));
  end;
  OverlayImage.Invalidate;
  OverlayImage.Update;
  if T >= InDelayMs + InMs then
  begin
    Transition := False;
    ShowWindow(Overlay.Handle, SW_HIDE);
    FreeShots;
  end;
end;

// Сменить экран: с переходом, если окно на виду и анимации включены, иначе сразу
procedure ChangeScreen(Screen: Integer);
var
  P: TWinPoint;
begin
  if not UiReady then
    Exit;
  if not Animate or not FadedIn or Fading or (CurScreen < 0) or (Screen = CurScreen) or WizardSilent then
  begin
    ShowScreen(Screen);
    Exit;
  end;
  if Transition then
  begin
    // новый переход поверх недоигранного: начинаем от того, что сейчас на оверлее
    FreeShots;
    OldShot := TBitmap.Create;
    OldShot.Width := OverlayImage.Bitmap.Width;
    OldShot.Height := OverlayImage.Bitmap.Height;
    BitBlt(OldShot.Canvas.Handle, 0, 0, OldShot.Width, OldShot.Height, OverlayImage.Bitmap.Canvas.Handle, 0, 0, SRCCOPY);
  end else
  begin
    OldShot := SnapWizard;
    OverlayImage.Bitmap.Width := OldShot.Width;
    OverlayImage.Bitmap.Height := OldShot.Height;
    BitBlt(OverlayImage.Bitmap.Canvas.Handle, 0, 0, OldShot.Width, OldShot.Height, OldShot.Canvas.Handle, 0, 0, SRCCOPY);
    P.X := 0;
    P.Y := 0;
    ClientToScreen(WizardForm.Handle, P);
    SetWindowPos(Overlay.Handle, 0, P.X, P.Y, OldShot.Width, OldShot.Height, SWP_NOACTIVATE or SWP_SHOWWINDOW);
    RedrawWindow(Overlay.Handle, 0, 0, RDW_UPDATENOW or RDW_ALLCHILDREN);
  end;
  ShowScreen(Screen);
  // холст лежит на дочерней панели: WizardForm.Update её не перерисует, а снимок нужен уже с новым экраном
  RedrawWindow(WizardForm.Handle, 0, 0, RDW_UPDATENOW or RDW_ALLCHILDREN);
  NewShot := SnapWizard;
  TransStart := GetTickCount;
  Transition := True;
  // дальше Inno сразу начнёт распаковку и таймер будет получать ход редко: переход к установке доигрываем здесь
  if (WizardForm.CurPageID = wpPreparing) or (WizardForm.CurPageID = wpInstalling) then
    while Transition do
    begin
      DrawTransitionFrame;
      Sleep(10);
    end;
end;

// --- экран установки: слайд-шоу и полоса прогресса

procedure PaintInstall(FadeAlpha: Integer);
var
  Dst: TBitmap;
begin
  Dst := UiImage.Bitmap;
  BitBlt(Dst.Canvas.Handle, 0, 0, Dst.Width, Dst.Height, SlideFrame(SlideFrom).Canvas.Handle, 0, 0, SRCCOPY);
  if FadeAlpha > 0 then
    AlphaBlend(Dst.Canvas.Handle, 0, 0, Dst.Width, Dst.Height, SlideFrame(SlideIndex).Canvas.Handle, 0, 0,
      Dst.Width, Dst.Height, BlendFn(FadeAlpha));
  DrawProgress(Dst);
  UiImage.Invalidate;
  PaintedProgress := ShownProgress;
  PaintedStatus := WizardForm.StatusLabel.Caption;
end;

procedure TickInstall;
var
  T: Integer;
  Step: Integer;
begin
  // полоса догоняет настоящий прогресс плавно
  Step := (RealProgress - ShownProgress) * 15 div 100;
  if (Step = 0) and (RealProgress <> ShownProgress) then
    Step := RealProgress - ShownProgress;
  ShownProgress := ShownProgress + Step;
  if SlideFading then
  begin
    T := SinceMs(SlideFadeStart);
    if T >= SlideFadeMs then
    begin
      SlideFading := False;
      SlideFrom := SlideIndex;
      SlideShownAt := GetTickCount;
      PaintInstall(0);
    end else
      PaintInstall(255 * T div SlideFadeMs);
    Exit;
  end;
  if SinceMs(SlideShownAt) >= SlideMs then
  begin
    SlideFrom := SlideIndex;
    SlideIndex := (SlideIndex + 1) mod SlideCount;
    SlideFadeStart := GetTickCount;
    SlideFading := True;
    PaintInstall(1);
    Exit;
  end;
  if ((ShownProgress <> PaintedProgress) or (WizardForm.StatusLabel.Caption <> PaintedStatus))
     and (SinceMs(LastProgressFrame) >= ProgressMs) then
  begin
    LastProgressFrame := GetTickCount;
    PaintInstall(0);
  end;
end;

// --- таймер

procedure MotionTick(H: HWND; Msg: UINT; Id: UINT_PTR; Time: DWORD);
var
  A: Integer;
begin
  LastTick := GetTickCount;
  if Fading then
  begin
    A := SinceMs(FadeStart) * 255 div FadeInMs;
    if A >= 255 then
    begin
      SetWizardAlpha(255);
      SetLayered(False);
      Fading := False;
      FadedIn := True;
    end else
      SetWizardAlpha(A);
  end;
  if Transition then
  begin
    DrawTransitionFrame;
    Exit;
  end;
  // Inno остановился на странице Preparing: файлы заняты (обычно запущенным Vesper) - нужен ответ человека
  if (WizardForm.CurPageID = wpPreparing) and (CurScreen <> scBusy) and PreparingBlocked then
  begin
    ChangeScreen(scBusy);
    Exit;
  end;
  if CurScreen = scInstall then
  begin
    if Animate then
      TickInstall
    else if SinceMs(SlideShownAt) >= SlideMs then
    begin
      SlideIndex := (SlideIndex + 1) mod SlideCount;
      SlideFrom := SlideIndex;
      SlideShownAt := GetTickCount;
      RepaintUi;
    end;
  end else
    UpdateHover;
end;

// Во время распаковки таймер получает ход редко, а прогресс Inno сообщает часто: двигаем слайды и полосу и отсюда
procedure MotionPump;
begin
  if SinceMs(LastTick) >= 15 then
    MotionTick(0, 0, 0, 0);
end;

procedure StartMotion;
begin
  Animate := AnimationsEnabled;
  Overlay := CreateCustomForm(100, 100, False, False);
  Overlay.BorderStyle := bsNone;
  Overlay.Color := ColBg;  // если окно успеет показаться до картинки - пусть это будет цвет фона
  Overlay.PopupMode := pmExplicit;
  Overlay.PopupParent := WizardForm;
  OverlayImage := TBitmapImage.Create(Overlay);
  OverlayImage.Parent := Overlay;
  OverlayImage.Align := alClient;
  SetWindowLong(Overlay.Handle, GWL_EXSTYLE,
    GetWindowLong(Overlay.Handle, GWL_EXSTYLE) or WS_EX_NOACTIVATE or WS_EX_TOOLWINDOW);
  Log(Format('Анимации: %d, окно перехода: %d', [Ord(Animate), Overlay.Handle]));
  SlideShownAt := GetTickCount;
  if Animate and not WizardSilent then
  begin
    // окно появляется прозрачным и проявляется при первом показе страницы
    SetLayered(True);
    SetWizardAlpha(0);
  end else
    FadedIn := True;
  MotionTimer := SetTimer(0, 0, 15, CreateCallback(@MotionTick));
end;

<event('InitializeWizard')>
procedure MotionInitializeWizard;
begin
  if UiReady then
    StartMotion;
end;

<event('CurPageChanged')>
procedure MotionCurPageChanged(CurPageID: Integer);
begin
  if UiReady and not FadedIn and not Fading then
  begin
    FadeStart := GetTickCount;
    Fading := True;
  end;
  if CurPageID = wpInstalling then
    SlideShownAt := GetTickCount;
end;

<event('NextButtonClick')>
function MotionNextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = wpFinished then
    StopMotion;  // «Готово»: окно сейчас закроется
end;

<event('DeinitializeSetup')>
procedure MotionDeinitializeSetup;
begin
  StopMotion;
end;

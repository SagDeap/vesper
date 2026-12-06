// Рисование экранов: масштаб, картинки из installer\art (в 2x) и текст.
// Координаты везде в дизайн-пикселях (окно 640x440 при 100%), в пиксели экрана их переводит Dp.

var
  UiK: Extended;  // пикселей экрана на дизайн-пиксель: DPI / 96
  UiFont, UiFontBold: String;
  ArtNames: array of String;  // картинки, уже переведённые из PNG в TBitmap
  ArtBitmaps: array of TBitmap;

function Dp(V: Integer): Integer;
begin
  Result := Round(V * UiK);
end;

procedure InitArt;
var
  Dpi: Integer;
begin
  Dpi := GetDpiForWindow(WizardForm.Handle);
  if Dpi <= 0 then
    Dpi := 96;
  UiK := Dpi / 96.0;
  if FontExists('Segoe UI Variable Text') then
    UiFont := 'Segoe UI Variable Text'
  else
    UiFont := 'Segoe UI';
  UiFontBold := 'Segoe UI Semibold';
end;

// Все картинки - одним проходом при запуске мастера. Позже, во время установки, распаковка одного файла
// из сплошного архива идёт заново с начала архива и тормозит всё
procedure ExtractArt;
begin
  ExtractTemporaryFiles('{tmp}\*.png');
end;

// PNG переводим в TBitmap один раз: холст TPngImage при каждом обращении распаковывает картинку заново
function Art(const Name: String): TBitmap;
var
  I: Integer;
  Png: TPngImage;
begin
  for I := 0 to GetArrayLength(ArtNames) - 1 do
    if ArtNames[I] = Name then
    begin
      Result := ArtBitmaps[I];
      Exit;
    end;
  Png := TPngImage.Create;
  try
    Png.LoadFromFile(ExpandConstant('{tmp}\' + Name + '.png'));
    Result := TBitmap.Create;
    Result.Width := Png.Width;
    Result.Height := Png.Height;
    BitBlt(Result.Canvas.Handle, 0, 0, Png.Width, Png.Height, Png.Canvas.Handle, 0, 0, SRCCOPY);
  finally
    Png.Free;
  end;
  I := GetArrayLength(ArtNames);
  SetArrayLength(ArtNames, I + 1);
  SetArrayLength(ArtBitmaps, I + 1);
  ArtNames[I] := Name;
  ArtBitmaps[I] := Result;
end;

// Картинка на языке мастера: slide1.ru, bg_main.en
function LangArt(const Base: String): String;
begin
  Result := Base + '.' + ActiveLanguage;
end;

// Картинка целиком в прямоугольник; уменьшение из 2x через HALFTONE - без лесенки
procedure PutArt(Dst: TBitmap; const Name: String; X, Y, W, H: Integer);
var
  Pic: TBitmap;
  Dc: NativeUInt;
begin
  Pic := Art(Name);
  Dc := Dst.Canvas.Handle;
  SetStretchBltMode(Dc, HALFTONE);
  SetBrushOrgEx(Dc, 0, 0, 0);
  StretchBlt(Dc, Dp(X), Dp(Y), Dp(X + W) - Dp(X), Dp(Y + H) - Dp(Y), Pic.Canvas.Handle, 0, 0, Pic.Width, Pic.Height, SRCCOPY);
end;

// Левая часть картинки шириной Part из W: заполненная полоса прогресса
procedure PutArtPart(Dst: TBitmap; const Name: String; X, Y, W, H, Part: Integer);
var
  Pic: TBitmap;
  Dc: NativeUInt;
begin
  if Part <= 0 then
    Exit;
  Pic := Art(Name);
  Dc := Dst.Canvas.Handle;
  SetStretchBltMode(Dc, HALFTONE);
  SetBrushOrgEx(Dc, 0, 0, 0);
  StretchBlt(Dc, Dp(X), Dp(Y), Dp(X + Part) - Dp(X), Dp(Y + H) - Dp(Y), Pic.Canvas.Handle, 0, 0,
    Pic.Width * Part div W, Pic.Height, SRCCOPY);
end;

// Полупрозрачная картинка поверх того, что уже нарисовано: недоступный переключатель
procedure PutArtFaded(Dst: TBitmap; const Name: String; X, Y, W, H: Integer; Alpha: Byte);
var
  Tmp: TBitmap;
begin
  Tmp := TBitmap.Create;
  try
    Tmp.Width := Dst.Width;
    Tmp.Height := Dst.Height;
    PutArt(Tmp, Name, X, Y, W, H);
    AlphaBlend(Dst.Canvas.Handle, Dp(X), Dp(Y), Dp(X + W) - Dp(X), Dp(Y + H) - Dp(Y),
      Tmp.Canvas.Handle, Dp(X), Dp(Y), Dp(X + W) - Dp(X), Dp(Y + H) - Dp(Y), BlendFn(Alpha));
  finally
    Tmp.Free;
  end;
end;

// Текст в прямоугольнике. Px - высота шрифта в дизайн-пикселях, Flags - DT_CENTER, DT_VCENTER и т.п.
procedure PutText(Dst: TBitmap; const S: String; X, Y, W, H, Px: Integer; Bold: Boolean; Color: TColor; Flags: Cardinal);
var
  R: TWinRect;
begin
  if Bold then
    Dst.Canvas.Font.Name := UiFontBold
  else
    Dst.Canvas.Font.Name := UiFont;
  Dst.Canvas.Font.Height := -Dp(Px);
  Dst.Canvas.Font.Style := [];
  Dst.Canvas.Font.Color := Color;
  Dst.Canvas.TextWidth('x');  // холст выбирает шрифт и цвет только перед своим рисованием
  SetBkMode(Dst.Canvas.Handle, TRANSPARENT_BK);
  R.Left := Dp(X);
  R.Top := Dp(Y);
  R.Right := Dp(X + W);
  R.Bottom := Dp(Y + H);
  DrawText(Dst.Canvas.Handle, S, -1, R, Flags or DT_NOPREFIX);
end;

// Кнопка-картинка с надписью: картинка больше кнопки на поля BtnPad* (в ней тень)
procedure PutButton(Dst: TBitmap; const Name: String; Hot: Boolean; X, Y, W, H: Integer; const Caption: String);
var
  Pic: String;
begin
  Pic := Name;
  if Hot then
    Pic := Name + '_hover';
  PutArt(Dst, Pic, X - BtnPadL, Y - BtnPadT, W + BtnPadL + BtnPadR, H + BtnPadT + BtnPadB);
  PutText(Dst, Caption, X, Y, W, H, 14, True, $FFFFFF, DT_CENTER or DT_VCENTER or DT_SINGLELINE);
end;

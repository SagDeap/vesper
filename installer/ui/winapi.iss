// Функции Windows для своего мастера: таймер, рисование, прозрачность окна, курсор, занят ли файл.
// Setup 32-битный: дескрипторы и указатели - NativeInt/NativeUInt/HWND, BLENDFUNCTION передаём одним DWORD.

const
  GWL_EXSTYLE = -20;
  WS_EX_LAYERED = $80000;
  WS_EX_NOACTIVATE = $8000000;
  WS_EX_TOOLWINDOW = $80;
  LWA_ALPHA = 2;
  SWP_NOACTIVATE = $10;
  SWP_SHOWWINDOW = $40;
  HALFTONE = 4;
  SRCCOPY = $CC0020;
  TRANSPARENT_BK = 1;
  DT_CENTER = $1;
  DT_RIGHT = $2;
  DT_VCENTER = $4;
  DT_WORDBREAK = $10;
  DT_SINGLELINE = $20;
  DT_NOPREFIX = $800;
  DT_END_ELLIPSIS = $8000;
  SPI_GETCLIENTAREAANIMATION = $1042;
  RDW_UPDATENOW = $100;
  RDW_ALLCHILDREN = $80;
  GENERIC_WRITE = $40000000;
  OPEN_EXISTING = 3;
  INVALID_HANDLE_VALUE = -1;
  ERROR_SHARING_VIOLATION = 32;

type
  TWinPoint = record
    X, Y: Longint;
  end;
  TWinRect = record
    Left, Top, Right, Bottom: Longint;
  end;

function SetTimer(hWnd: HWND; nIDEvent: UINT_PTR; uElapse: UINT; lpTimerFunc: NativeInt): UINT_PTR; external 'SetTimer@user32.dll stdcall';
function KillTimer(hWnd: HWND; uIDEvent: UINT_PTR): BOOL; external 'KillTimer@user32.dll stdcall';
function GetTickCount: DWORD; external 'GetTickCount@kernel32.dll stdcall';
function GetDpiForWindow(hwnd: HWND): UINT; external 'GetDpiForWindow@user32.dll stdcall';
function GetWindowLong(hWnd: HWND; nIndex: Integer): Longint; external 'GetWindowLongW@user32.dll stdcall';
function SetWindowLong(hWnd: HWND; nIndex: Integer; dwNewLong: Longint): Longint; external 'SetWindowLongW@user32.dll stdcall';
function SetLayeredWindowAttributes(hwnd: HWND; crKey: DWORD; bAlpha: Byte; dwFlags: DWORD): BOOL; external 'SetLayeredWindowAttributes@user32.dll stdcall';
function ShowWindow(hWnd: HWND; nCmdShow: Integer): BOOL; external 'ShowWindow@user32.dll stdcall';
function SetWindowPos(hWnd, hWndInsertAfter: HWND; X, Y, cx, cy: Integer; uFlags: UINT): BOOL; external 'SetWindowPos@user32.dll stdcall';
function ClientToScreen(hWnd: HWND; var lpPoint: TWinPoint): BOOL; external 'ClientToScreen@user32.dll stdcall';
function ScreenToClient(hWnd: HWND; var lpPoint: TWinPoint): BOOL; external 'ScreenToClient@user32.dll stdcall';
function GetCursorPos(var lpPoint: TWinPoint): BOOL; external 'GetCursorPos@user32.dll stdcall';
function RedrawWindow(hWnd: HWND; lprcUpdate, hrgnUpdate: NativeUInt; flags: UINT): BOOL; external 'RedrawWindow@user32.dll stdcall';
function GetDC(hWnd: HWND): NativeUInt; external 'GetDC@user32.dll stdcall';
function ReleaseDC(hWnd: HWND; hDC: NativeUInt): Integer; external 'ReleaseDC@user32.dll stdcall';
function DrawText(hDC: NativeUInt; lpString: String; nCount: Integer; var lpRect: TWinRect; uFormat: UINT): Integer; external 'DrawTextW@user32.dll stdcall';
function SystemParametersInfo(uiAction, uiParam: UINT; var pvParam: Longint; fWinIni: UINT): BOOL; external 'SystemParametersInfoW@user32.dll stdcall';
function BitBlt(hdcDest: NativeUInt; x, y, cx, cy: Integer; hdcSrc: NativeUInt; x1, y1: Integer; rop: DWORD): BOOL; external 'BitBlt@gdi32.dll stdcall';
function StretchBlt(hdcDest: NativeUInt; xDest, yDest, wDest, hDest: Integer; hdcSrc: NativeUInt; xSrc, ySrc, wSrc, hSrc: Integer; rop: DWORD): BOOL; external 'StretchBlt@gdi32.dll stdcall';
function SetStretchBltMode(hdc: NativeUInt; mode: Integer): Integer; external 'SetStretchBltMode@gdi32.dll stdcall';
function SetBrushOrgEx(hdc: NativeUInt; x, y: Integer; lppt: NativeUInt): BOOL; external 'SetBrushOrgEx@gdi32.dll stdcall';
function SetBkMode(hdc: NativeUInt; mode: Integer): Integer; external 'SetBkMode@gdi32.dll stdcall';
function AlphaBlend(hdcDest: NativeUInt; xDest, yDest, wDest, hDest: Integer; hdcSrc: NativeUInt; xSrc, ySrc, wSrc, hSrc: Integer; ftn: DWORD): BOOL; external 'AlphaBlend@msimg32.dll stdcall';
function CreateFile(lpFileName: String; dwDesiredAccess, dwShareMode: DWORD; lpSecurityAttributes: NativeUInt; dwCreationDisposition, dwFlagsAndAttributes: DWORD; hTemplateFile: NativeUInt): NativeInt; external 'CreateFileW@kernel32.dll stdcall';
function CloseHandle(hObject: NativeInt): BOOL; external 'CloseHandle@kernel32.dll stdcall';

// BLENDFUNCTION с постоянной прозрачностью: BlendOp = AC_SRC_OVER, без альфы по пикселям
function BlendFn(Alpha: Byte): DWORD;
begin
  Result := DWORD(Alpha) shl 16;
end;

// «Анимировать элементы управления и окна» в настройках Windows: если выключено, мастер обходится без анимаций
function AnimationsEnabled: Boolean;
var
  On: Longint;
begin
  On := 1;
  SystemParametersInfo(SPI_GETCLIENTAREAANIMATION, 0, On, 0);
  Result := On <> 0;
end;

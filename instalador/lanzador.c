/* Abre la aplicación. La primera vez (o tras actualizar) prepara Python y PyTorch
   mostrando el avance en una ventana. Todo queda en %LOCALAPPDATA%\SeparadorGuitarras */
#include <windows.h>
#include <commctrl.h>
#include <shellapi.h>
#include <stdio.h>
#include <wchar.h>

#define TITULO L"Divisigence"
#define MARCA L"instalado-2.txt" /* igual que en preparar.py */
#define LIGERO L"ligero-1.txt"   /* ídem: falta al actualizar desde la 2.3.0 o anterior */
#define CLASE L"DivisigencePreparar" /* la misma que en instalador.nsi */
#define N 2048

static wchar_t aqui[N], datos[N], python[N], registro[N], avance[N];
static HWND ventana, texto;
static HANDLE grupo; /* al cerrar la ventana se cierran también los procesos hijos */

static BOOL existe(const wchar_t *r) { return GetFileAttributesW(r) != INVALID_FILE_ATTRIBUTES; }

static BOOL lanzar(wchar_t *orden, HANDLE salida, BOOL esperar, DWORD *codigo) {
    STARTUPINFOW si = {sizeof si};
    PROCESS_INFORMATION pi;
    if (salida) {
        si.dwFlags = STARTF_USESTDHANDLES;
        si.hStdOutput = si.hStdError = salida;
    }
    if (!CreateProcessW(NULL, orden, NULL, NULL, salida != NULL, CREATE_NO_WINDOW | CREATE_SUSPENDED, NULL, aqui, &si, &pi))
        return FALSE;
    if (esperar) AssignProcessToJobObject(grupo, pi.hProcess);
    else AllowSetForegroundWindow(pi.dwProcessId);
    ResumeThread(pi.hThread);
    if (esperar) {
        WaitForSingleObject(pi.hProcess, INFINITE);
        GetExitCodeProcess(pi.hProcess, codigo);
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return TRUE;
}

/* Una desinstalación con la aplicación abierta deja restos de python y env con los que uv falla */
static BOOL python_funciona(wchar_t *orden, HANDLE f) {
    DWORD c = 1;
    if (!existe(python)) return FALSE;
    swprintf(orden, N * 3, L"\"%ls\" -c \"import ssl, ctypes, subprocess\"", python);
    return lanzar(orden, f, TRUE, &c) && c == 0;
}

static DWORD WINAPI preparar(void *nada) {
    (void)nada;
    wchar_t orden[N * 3];
    DWORD c = 1;
    SECURITY_ATTRIBUTES sa = {sizeof sa, NULL, TRUE};
    HANDLE f = CreateFileW(registro, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa, CREATE_ALWAYS, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) f = NULL;
    if (!python_funciona(orden, f)) {
        swprintf(orden, N * 3, L"cmd.exe /d /c rd /s /q \"%ls\\python\" \"%ls\\env\"", datos, datos);
        lanzar(orden, NULL, TRUE, &c);
        c = 1;
        swprintf(orden, N * 3, L"\"%ls\\uv.exe\" venv --managed-python --python 3.12 --clear \"%ls\\env\"", aqui, datos);
        if (!lanzar(orden, f, TRUE, &c) || c) goto fin;
    }
    swprintf(orden, N * 3, L"\"%ls\" -u \"%ls\\app\\preparar.py\"", python, aqui);
    c = 1;
    if (!lanzar(orden, f, TRUE, &c)) c = 1;
fin:
    if (f) CloseHandle(f);
    PostMessageW(ventana, WM_APP, c, 0);
    return 0;
}

static void leer_avance(void) {
    char b[600];
    wchar_t w[600];
    FILE *f = _wfopen(avance, L"rb");
    if (!f) return;
    size_t n = fread(b, 1, sizeof b - 1, f);
    fclose(f);
    b[n] = 0;
    if (n && MultiByteToWideChar(CP_UTF8, 0, b, -1, w, 600)) SetWindowTextW(texto, w);
}

static LRESULT CALLBACK proc(HWND h, UINT m, WPARAM w, LPARAM l) {
    switch (m) {
    case WM_TIMER:
        leer_avance();
        return 0;
    case WM_APP:
        KillTimer(h, 1);
        if (w == 0) {
            DestroyWindow(h);
            return 0;
        }
        if (MessageBoxW(h, L"La preparación no ha terminado.\n\nComprueba la conexión a internet y que tengas unos 15 GB "
                           L"libres, y vuelve a abrir la aplicación: seguirá desde donde se quedó.\n\n¿Quieres ver los detalles del error?",
                        TITULO, MB_YESNO | MB_ICONWARNING) == IDYES)
            ShellExecuteW(NULL, L"open", L"notepad.exe", registro, NULL, SW_SHOW);
        ExitProcess(1);
    case WM_CLOSE:
        if (MessageBoxW(h, L"¿Dejar la preparación a medias? Podrás seguir la próxima vez que la abras.", TITULO,
                        MB_YESNO | MB_ICONQUESTION) == IDYES)
            ExitProcess(1);
        return 0;
    case WM_CTLCOLORSTATIC:
        SetBkMode((HDC)w, TRANSPARENT);
        return (LRESULT)GetSysColorBrush(COLOR_WINDOW);
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(h, m, w, l);
}

static void ventana_preparacion(HINSTANCE inst) {
    INITCOMMONCONTROLSEX ic = {sizeof ic, ICC_PROGRESS_CLASS | ICC_STANDARD_CLASSES};
    WNDCLASSW k = {0};
    NONCLIENTMETRICSW ncm = {sizeof ncm};
    int e, an, al;
    HFONT fu;
    HWND barra;
    MSG m;

    InitCommonControlsEx(&ic);
    e = GetDeviceCaps(GetDC(NULL), LOGPIXELSX);
    an = MulDiv(520, e, 96);
    al = MulDiv(210, e, 96);
    k.lpfnWndProc = proc;
    k.hInstance = inst;
    k.hIcon = LoadIconW(inst, MAKEINTRESOURCEW(1));
    k.hCursor = LoadCursorW(NULL, IDC_ARROW);
    k.hbrBackground = GetSysColorBrush(COLOR_WINDOW);
    k.lpszClassName = CLASE;
    RegisterClassW(&k);
    ventana = CreateWindowW(k.lpszClassName, TITULO, WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX,
                            (GetSystemMetrics(SM_CXSCREEN) - an) / 2, (GetSystemMetrics(SM_CYSCREEN) - al) / 2, an, al,
                            NULL, NULL, inst, NULL);
    SystemParametersInfoW(SPI_GETNONCLIENTMETRICS, sizeof ncm, &ncm, 0);
    fu = CreateFontIndirectW(&ncm.lfMessageFont);
#define P(x) MulDiv(x, e, 96)
    texto = CreateWindowW(L"STATIC", L"Preparando Python", WS_CHILD | WS_VISIBLE, P(24), P(20), P(460), P(44), ventana, NULL, inst, NULL);
    barra = CreateWindowW(PROGRESS_CLASSW, NULL, WS_CHILD | WS_VISIBLE | PBS_MARQUEE, P(24), P(68), P(456), P(18), ventana, NULL, inst, NULL);
    HWND nota = CreateWindowW(L"STATIC", L"Solo ocurre tras instalar o al cambiar de versión. Si hay que descargar, puede tardar bastante. "
                              L"Puedes minimizar esta ventana.", WS_CHILD | WS_VISIBLE, P(24), P(102), P(460), P(48), ventana, NULL, inst, NULL);
    SendMessageW(texto, WM_SETFONT, (WPARAM)fu, 1);
    SendMessageW(nota, WM_SETFONT, (WPARAM)fu, 1);
    SendMessageW(barra, PBM_SETMARQUEE, 1, 30);
    DeleteFileW(avance);
    ShowWindow(ventana, SW_SHOW);
    SetTimer(ventana, 1, 500, NULL);
    CloseHandle(CreateThread(NULL, 0, preparar, NULL, 0, NULL));
    while (GetMessageW(&m, NULL, 0, 0) > 0) {
        TranslateMessage(&m);
        DispatchMessageW(&m);
    }
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE p, PWSTR args, int ver) {
    (void)p; (void)args; (void)ver;
    wchar_t r[N * 2], l[N * 2], orden[N * 3];
    HWND otra = FindWindowW(CLASE, NULL);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION lim = {0};

    if (otra) { /* ya se está preparando: dos a la vez se estorbarían */
        ShowWindow(otra, SW_RESTORE);
        SetForegroundWindow(otra);
        return 0;
    }
    GetModuleFileNameW(NULL, aqui, N);
    *wcsrchr(aqui, L'\\') = 0;
    if (!GetEnvironmentVariableW(L"SG_DATOS", datos, N)) {
        GetEnvironmentVariableW(L"LOCALAPPDATA", datos, N - 40);
        wcscat(datos, L"\\SeparadorGuitarras");
    }
    CreateDirectoryW(datos, NULL);
    SetEnvironmentVariableW(L"SG_DATOS", datos);
    swprintf(python, N, L"%ls\\env\\Scripts\\python.exe", datos);
    swprintf(registro, N, L"%ls\\instalacion.txt", datos);
    swprintf(avance, N, L"%ls\\avance.txt", datos);
    swprintf(r, N * 2, L"%ls\\cache", datos);
    SetEnvironmentVariableW(L"UV_CACHE_DIR", r);
    swprintf(r, N * 2, L"%ls\\python", datos);
    SetEnvironmentVariableW(L"UV_PYTHON_INSTALL_DIR", r);
    SetEnvironmentVariableW(L"UV_NO_CONFIG", L"1");

    grupo = CreateJobObjectW(NULL, NULL);
    lim.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    SetInformationJobObject(grupo, JobObjectExtendedLimitInformation, &lim, sizeof lim);

    swprintf(r, N * 2, L"%ls\\" MARCA, datos);
    swprintf(l, N * 2, L"%ls\\" LIGERO, datos);
    if (!existe(r) || !existe(python) || !existe(l)) ventana_preparacion(inst);
    if (!existe(r)) return 1;

    swprintf(orden, N * 3, L"\"%ls\\env\\Scripts\\pythonw.exe\" \"%ls\\app\\app.py\"", datos, aqui);
    if (!lanzar(orden, NULL, FALSE, NULL)) {
        MessageBoxW(NULL, L"No se ha podido abrir la aplicación. Prueba a reinstalarla.", TITULO, MB_ICONERROR);
        return 1;
    }
    return 0;
}

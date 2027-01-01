/* A small Windows program: one green window for a few seconds, a file in
 * "Meus Documentos" and a try at what it must not do. Named "instalar", it is
 * the installer of itself, as real ones are: Program Files and two shortcuts. */
#define COBJMACROS
#include <windows.h>
#include <shlobj.h>
#include <stdio.h>
#include <string.h>

static int shortcut(int where, const WCHAR *name, const WCHAR *target, const WCHAR *line)
{
	WCHAR path[MAX_PATH];
	IShellLinkW *link;
	IPersistFile *file;

	if (SHGetFolderPathW(NULL, where, NULL, 0, path) != S_OK ||
	    CoCreateInstance(&CLSID_ShellLink, NULL, CLSCTX_INPROC_SERVER, &IID_IShellLinkW, (void **)&link) != S_OK)
		return 0;
	lstrcatW(path, name);
	return IShellLinkW_SetPath(link, target) == S_OK && IShellLinkW_SetArguments(link, line) == S_OK &&
		IShellLinkW_QueryInterface(link, &IID_IPersistFile, (void **)&file) == S_OK &&
		IPersistFile_Save(file, path, TRUE) == S_OK;
}

static int install(const char *self)
{
	CreateDirectoryA("C:\\Program Files\\Prova", NULL);
	CoInitialize(NULL);
	return CopyFileA(self, "C:\\Program Files\\Prova\\prova.exe", FALSE) &&
		shortcut(CSIDL_COMMON_PROGRAMS, L"\\Prova.lnk", L"C:\\Program Files\\Prova\\prova.exe", L"--menu \"um dois\"") &&
		shortcut(CSIDL_DESKTOPDIRECTORY, L"\\Prova na mesa.lnk", L"C:\\Program Files\\Prova\\prova.exe", L"--mesa") ? 0 : 4;
}

static LRESULT CALLBACK handle(HWND window, UINT message, WPARAM w, LPARAM l)
{
	if (message == WM_TIMER || message == WM_DESTROY) {
		PostQuitMessage(0);
		return 0;
	}
	return DefWindowProcA(window, message, w, l);
}

int WINAPI WinMain(HINSTANCE instance, HINSTANCE before, LPSTR line, int show)
{
	char path[MAX_PATH], self[MAX_PATH], folder[MAX_PATH];
	SYSTEM_INFO info;
	MSG message;
	WNDCLASSA type = {0};

	GetNativeSystemInfo(&info);
	SHGetFolderPathA(NULL, CSIDL_PERSONAL, NULL, 0, path);
	lstrcatA(path, "\\prova.txt");
	GetModuleFileNameA(NULL, self, MAX_PATH);
	GetCurrentDirectoryA(MAX_PATH, folder);
	if (strstr(self, "instalar"))
		return install(self);
	FILE *own = fopen(self, "r+b"); /* read-only for it */
	FILE *file = fopen(path, "w");
	if (!file)
		return 2;
	fprintf(file, "bits=%d windows=%s own-file-writable=%d\n", (int)sizeof(void *) * 8,
		info.wProcessorArchitecture == PROCESSOR_ARCHITECTURE_AMD64 ? "x86_64" : "x86", own != NULL);
	fprintf(file, "folder=%s line=%s\n", folder, line);
	fclose(file);

	if (strstr(line, "--link"))
		return (INT_PTR)ShellExecuteA(NULL, "open", "https://example.com/ajuda?p=1&q=um%20dois", NULL, NULL, SW_SHOWNORMAL) > 32 ? 0 : 5;

	type.lpfnWndProc = handle;
	type.hInstance = instance;
	type.hbrBackground = CreateSolidBrush(RGB(0, 255, 0));
	type.lpszClassName = "OrdaXProva";
	RegisterClassA(&type);
	HWND window = CreateWindowA("OrdaXProva", "Prova", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 50, 50, 640, 480, NULL, NULL, instance, NULL);
	if (!window)
		return 3;
	SetTimer(window, 1, 12000, NULL);
	while (GetMessageA(&message, NULL, 0, 0) > 0) {
		TranslateMessage(&message);
		DispatchMessageA(&message);
	}
	return 0;
}

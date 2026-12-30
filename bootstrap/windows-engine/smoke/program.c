/* A small Windows program: one green window for a few seconds, a file in
 * "Meus Documentos" and a try at what it must not do. */
#include <windows.h>
#include <shlobj.h>
#include <stdio.h>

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
	char path[MAX_PATH], self[MAX_PATH];
	SYSTEM_INFO info;
	MSG message;
	WNDCLASSA type = {0};

	GetNativeSystemInfo(&info);
	SHGetFolderPathA(NULL, CSIDL_PERSONAL, NULL, 0, path);
	lstrcatA(path, "\\prova.txt");
	GetModuleFileNameA(NULL, self, MAX_PATH);
	FILE *own = fopen(self, "r+b"); /* read-only for it */
	FILE *file = fopen(path, "w");
	if (!file)
		return 2;
	fprintf(file, "bits=%d windows=%s own-file-writable=%d\n", (int)sizeof(void *) * 8,
		info.wProcessorArchitecture == PROCESSOR_ARCHITECTURE_AMD64 ? "x86_64" : "x86", own != NULL);
	fclose(file);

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

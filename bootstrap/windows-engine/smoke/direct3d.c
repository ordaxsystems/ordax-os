/* A small game, as far as drawing goes: Direct3D 11 (Direct3D 9 when its name
 * says "nove") fills the window with green for a few seconds. It leaves in
 * "Meus Documentos" which card drew and whose Direct3D it was: DXVK's devices
 * have an interface for Vulkan, Wine's do not. */
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <d3d9.h>
#include <d3d11.h>
#include <dxgi.h>
#include <shlobj.h>
#include <stdio.h>
#include <string.h>

DEFINE_GUID(IID_VkDevice11, 0xe2ef5fa5, 0xdc21, 0x4af7, 0x90, 0xc4, 0xf6, 0x7e, 0xf6, 0xa0, 0x93, 0x23);
DEFINE_GUID(IID_VkDevice9, 0x2eaa4b89, 0x0107, 0x4bdb, 0x87, 0xf7, 0x0f, 0x54, 0x1c, 0x49, 0x3c, 0xe0);

#define SECONDS 8

static int report(const char *api, int level, const char *card, IUnknown *device, const GUID *vulkan)
{
	char path[MAX_PATH];
	IUnknown *found = NULL;
	FILE *file;

	SHGetFolderPathA(NULL, CSIDL_PERSONAL, NULL, 0, path);
	lstrcatA(path, "\\prova.txt");
	if (!(file = fopen(path, "w")))
		return 2;
	fprintf(file, "api=%s bits=%d on=%s level=%x card=%s\n", api, (int)sizeof(void *) * 8,
		IUnknown_QueryInterface(device, vulkan, (void **)&found) == S_OK ? "vulkan" : "opengl", level, card);
	return fclose(file) ? 2 : 0;
}

static int go_on(DWORD start)
{
	MSG message;

	while (PeekMessageA(&message, NULL, 0, 0, PM_REMOVE))
		DispatchMessageA(&message);
	return GetTickCount() - start < SECONDS * 1000;
}

static int eleven(HWND window)
{
	DXGI_SWAP_CHAIN_DESC wanted = {.BufferCount = 2, .SampleDesc = {1, 0}, .OutputWindow = window, .Windowed = TRUE,
		.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT, .SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD};
	const float green[4] = {0, 1, 0, 1};
	DWORD start = GetTickCount();
	ID3D11DeviceContext *context;
	ID3D11RenderTargetView *view;
	ID3D11Texture2D *picture;
	D3D_FEATURE_LEVEL level;
	IDXGIAdapter *adapter;
	IDXGIDevice *about;
	IDXGISwapChain *chain;
	ID3D11Device *device;
	DXGI_ADAPTER_DESC card;
	char name[256] = "";
	int code;

	wanted.BufferDesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
	if (D3D11CreateDeviceAndSwapChain(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0, NULL, 0, D3D11_SDK_VERSION,
					  &wanted, &chain, &device, &level, &context) != S_OK)
		return 10;
	if (ID3D11Device_QueryInterface(device, &IID_IDXGIDevice, (void **)&about) != S_OK ||
	    IDXGIDevice_GetAdapter(about, &adapter) != S_OK || IDXGIAdapter_GetDesc(adapter, &card) != S_OK)
		return 11;
	WideCharToMultiByte(CP_UTF8, 0, card.Description, -1, name, sizeof(name), NULL, NULL);
	if ((code = report("d3d11", level, name, (IUnknown *)device, &IID_VkDevice11)))
		return code;
	while (go_on(start)) {
		if (IDXGISwapChain_GetBuffer(chain, 0, &IID_ID3D11Texture2D, (void **)&picture) != S_OK ||
		    ID3D11Device_CreateRenderTargetView(device, (ID3D11Resource *)picture, NULL, &view) != S_OK)
			return 12;
		ID3D11DeviceContext_ClearRenderTargetView(context, view, green);
		ID3D11RenderTargetView_Release(view);
		ID3D11Texture2D_Release(picture);
		if (FAILED(IDXGISwapChain_Present(chain, 1, 0)))
			return 13;
	}
	return 0;
}

static int nine(HWND window)
{
	D3DPRESENT_PARAMETERS wanted = {.Windowed = TRUE, .SwapEffect = D3DSWAPEFFECT_DISCARD, .hDeviceWindow = window};
	IDirect3D9 *direct = Direct3DCreate9(D3D_SDK_VERSION);
	D3DADAPTER_IDENTIFIER9 card;
	DWORD start = GetTickCount();
	IDirect3DDevice9 *device;
	D3DCAPS9 caps;
	int code;

	if (!direct || IDirect3D9_CreateDevice(direct, 0, D3DDEVTYPE_HAL, window, D3DCREATE_HARDWARE_VERTEXPROCESSING, &wanted, &device) != D3D_OK)
		return 20;
	IDirect3D9_GetAdapterIdentifier(direct, 0, 0, &card);
	IDirect3D9_GetDeviceCaps(direct, 0, D3DDEVTYPE_HAL, &caps);
	if ((code = report("d3d9", caps.PixelShaderVersion & 0xffff, card.Description, (IUnknown *)device, &IID_VkDevice9)))
		return code;
	while (go_on(start)) {
		IDirect3DDevice9_Clear(device, 0, NULL, D3DCLEAR_TARGET, D3DCOLOR_XRGB(0, 255, 0), 1, 0);
		if (FAILED(IDirect3DDevice9_Present(device, NULL, NULL, NULL, NULL)))
			return 21;
	}
	return 0;
}

int WINAPI WinMain(HINSTANCE instance, HINSTANCE before, LPSTR line, int show)
{
	WNDCLASSA type = {.lpfnWndProc = DefWindowProcA, .hInstance = instance, .lpszClassName = "OrdaXJogo"};
	char self[MAX_PATH];
	HWND window;

	GetModuleFileNameA(NULL, self, MAX_PATH);
	RegisterClassA(&type);
	window = CreateWindowA("OrdaXJogo", "Jogo", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 50, 50, 640, 480, NULL, NULL, instance, NULL);
	if (!window)
		return 3;
	return strstr(self, "nove") ? nine(window) : eleven(window);
}

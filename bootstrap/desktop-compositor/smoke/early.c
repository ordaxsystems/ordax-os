/* A program that asks for the whole screen before its first picture, and draws
 * only after the answer and after something inside the window was shown, as Wine
 * does for the window of a program with its own 3D view. As "early large" it is
 * larger than the area and stays so until it is told that it is maximized. */
#define _GNU_SOURCE
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>

#include "xdg-shell.h"

static struct wl_compositor *compositor;
static struct wl_subcompositor *subcompositor;
static struct wl_shm *shm;
static struct xdg_wm_base *base;
static struct wl_surface *surface;
static struct xdg_toplevel *window;
static int width, height, whole, filling, large, asked, shown;

static void global(void *data, struct wl_registry *registry, uint32_t name, const char *kind, uint32_t version)
{
	if (!strcmp(kind, wl_compositor_interface.name))
		compositor = wl_registry_bind(registry, name, &wl_compositor_interface, 1);
	else if (!strcmp(kind, wl_subcompositor_interface.name))
		subcompositor = wl_registry_bind(registry, name, &wl_subcompositor_interface, 1);
	else if (!strcmp(kind, wl_shm_interface.name))
		shm = wl_registry_bind(registry, name, &wl_shm_interface, 1);
	else if (!strcmp(kind, xdg_wm_base_interface.name))
		base = wl_registry_bind(registry, name, &xdg_wm_base_interface, 1);
}

static void gone(void *data, struct wl_registry *registry, uint32_t name) {}
static const struct wl_registry_listener registry_listener = {global, gone};

static void ping(void *data, struct xdg_wm_base *any, uint32_t serial)
{
	xdg_wm_base_pong(any, serial);
}
static const struct xdg_wm_base_listener base_listener = {ping};

static void sized(void *data, struct xdg_toplevel *any, int32_t w, int32_t h, struct wl_array *states)
{
	int full = 0, maximized = 0;
	uint32_t *state;

	width = w;
	height = h;
	wl_array_for_each(state, states) {
		full |= *state == XDG_TOPLEVEL_STATE_FULLSCREEN;
		maximized |= *state == XDG_TOPLEVEL_STATE_MAXIMIZED;
	}
	whole = full && !maximized;
	filling = maximized && !full;
}

static void closed(void *data, struct xdg_toplevel *any)
{
	_exit(0);
}
static const struct xdg_toplevel_listener window_listener = {.configure = sized, .close = closed};

static void draw(struct wl_surface *on, int width, int height)
{
	int bytes = width * height * 4, file = memfd_create("picture", 0);
	uint32_t *pixels;

	if (ftruncate(file, bytes))
		_exit(1);
	pixels = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_SHARED, file, 0);
	for (int i = 0; i < width * height; i++)
		pixels[i] = 0xff00ffff;
	wl_surface_attach(on, wl_shm_pool_create_buffer(wl_shm_create_pool(shm, file, bytes), 0, width, height,
							     width * 4, WL_SHM_FORMAT_XRGB8888), 0, 0);
	wl_surface_damage(on, 0, 0, width, height);
	wl_surface_commit(on);
}

static void draw_when_ready(void)
{
	if (shown && whole && width > 0 && height > 0)
		draw(surface, width, height);
}

static void next(void *data, struct wl_callback *callback, uint32_t time)
{
	shown = 1;
	draw_when_ready();
}
static const struct wl_callback_listener next_listener = {next};

static void draw_inside(void)
{
	struct wl_surface *inside = wl_compositor_create_surface(compositor);

	wl_subsurface_set_desync(wl_subcompositor_get_subsurface(subcompositor, inside, surface));
	wl_callback_add_listener(wl_surface_frame(inside), &next_listener, NULL);
	draw(inside, 1, 1);
}

static void configured(void *data, struct xdg_surface *any, uint32_t serial)
{
	xdg_surface_ack_configure(any, serial);
	if (large) {
		draw(surface, filling ? width : 1500, filling ? height : 800);
		return;
	}
	if (!asked++) {
		xdg_toplevel_set_fullscreen(window, NULL);
		draw_inside();
	}
	draw_when_ready();
}
static const struct xdg_surface_listener surface_listener = {configured};

int main(int count, char **words)
{
	struct wl_display *display = wl_display_connect(NULL);
	struct xdg_surface *role;

	large = count > 1 && !strcmp(words[1], "large");
	wl_registry_add_listener(wl_display_get_registry(display), &registry_listener, NULL);
	wl_display_roundtrip(display);
	xdg_wm_base_add_listener(base, &base_listener, NULL);
	surface = wl_compositor_create_surface(compositor);
	role = xdg_wm_base_get_xdg_surface(base, surface);
	xdg_surface_add_listener(role, &surface_listener, NULL);
	window = xdg_surface_get_toplevel(role);
	xdg_toplevel_add_listener(window, &window_listener, NULL);
	xdg_toplevel_set_app_id(window, "green");
	wl_surface_commit(surface);
	while (wl_display_dispatch(display) >= 0)
		;
	return 0;
}

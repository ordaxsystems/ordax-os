/* A window that holds the pointer, as a game with a camera does, and says what it
 * hears: "held", "free", "moved X" and "pressed". */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>

#include "constraints.h"
#include "relative.h"
#include "xdg-shell.h"

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct wl_seat *seat;
static struct xdg_wm_base *base;
static struct zwp_pointer_constraints_v1 *constraints;
static struct zwp_relative_pointer_manager_v1 *relative;
static struct wl_surface *surface;
static int width, height;

static void global(void *data, struct wl_registry *registry, uint32_t name, const char *kind, uint32_t version)
{
#define TAKE(what, type) \
	if (!strcmp(kind, type##_interface.name)) \
		what = wl_registry_bind(registry, name, &type##_interface, 1)
	TAKE(compositor, wl_compositor);
	TAKE(shm, wl_shm);
	TAKE(seat, wl_seat);
	TAKE(base, xdg_wm_base);
	TAKE(constraints, zwp_pointer_constraints_v1);
	TAKE(relative, zwp_relative_pointer_manager_v1);
}
static void gone(void *data, struct wl_registry *registry, uint32_t name) {}
static const struct wl_registry_listener registry_listener = {global, gone};

static void held(void *data, struct zwp_locked_pointer_v1 *any) { puts("held"); }
static void freed(void *data, struct zwp_locked_pointer_v1 *any) { puts("free"); }
static const struct zwp_locked_pointer_v1_listener lock_listener = {held, freed};

static void moved(void *data, struct zwp_relative_pointer_v1 *any, uint32_t high, uint32_t low, wl_fixed_t x,
		  wl_fixed_t y, wl_fixed_t plain_x, wl_fixed_t plain_y)
{
	printf("moved %d\n", wl_fixed_to_int(x));
}
static const struct zwp_relative_pointer_v1_listener moved_listener = {moved};

static void enter(void *data, struct wl_pointer *p, uint32_t serial, struct wl_surface *on, wl_fixed_t x, wl_fixed_t y) {}
static void leave(void *data, struct wl_pointer *p, uint32_t serial, struct wl_surface *on) {}
static void motion(void *data, struct wl_pointer *p, uint32_t time, wl_fixed_t x, wl_fixed_t y) {}
static void button(void *data, struct wl_pointer *p, uint32_t serial, uint32_t time, uint32_t which, uint32_t state)
{
	if (state)
		puts("pressed");
}
static void axis(void *data, struct wl_pointer *p, uint32_t time, uint32_t which, wl_fixed_t value) {}
static const struct wl_pointer_listener pointer_listener = {enter, leave, motion, button, axis};

static void ping(void *data, struct xdg_wm_base *any, uint32_t serial) { xdg_wm_base_pong(any, serial); }
static const struct xdg_wm_base_listener base_listener = {ping};
static void sized(void *data, struct xdg_toplevel *any, int32_t w, int32_t h, struct wl_array *states)
{
	width = w;
	height = h;
}
static void closed(void *data, struct xdg_toplevel *any) { _exit(0); }
static const struct xdg_toplevel_listener window_listener = {.configure = sized, .close = closed};

static void configured(void *data, struct xdg_surface *any, uint32_t serial)
{
	int bytes = width * height * 4, file = memfd_create("picture", 0);
	xdg_surface_ack_configure(any, serial);
	if (bytes <= 0 || ftruncate(file, bytes))
		return;
	memset(mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_SHARED, file, 0), 0x80, bytes);
	wl_surface_attach(surface, wl_shm_pool_create_buffer(wl_shm_create_pool(shm, file, bytes), 0, width, height,
							     width * 4, WL_SHM_FORMAT_XRGB8888), 0, 0);
	wl_surface_damage(surface, 0, 0, width, height);
	wl_surface_commit(surface);
}
static const struct xdg_surface_listener surface_listener = {configured};

int main(void)
{
	struct wl_display *display = wl_display_connect(NULL);
	setvbuf(stdout, NULL, _IOLBF, 0);
	wl_registry_add_listener(wl_display_get_registry(display), &registry_listener, NULL);
	wl_display_roundtrip(display);
	if (!constraints || !relative)
		return 1;
	xdg_wm_base_add_listener(base, &base_listener, NULL);
	surface = wl_compositor_create_surface(compositor);
	struct xdg_surface *role = xdg_wm_base_get_xdg_surface(base, surface);
	xdg_surface_add_listener(role, &surface_listener, NULL);
	struct xdg_toplevel *window = xdg_surface_get_toplevel(role);
	xdg_toplevel_add_listener(window, &window_listener, NULL);
	xdg_toplevel_set_app_id(window, "game");
	wl_surface_commit(surface);
	wl_display_roundtrip(display);
	struct wl_pointer *pointer = wl_seat_get_pointer(seat);
	wl_pointer_add_listener(pointer, &pointer_listener, NULL);
	zwp_relative_pointer_v1_add_listener(zwp_relative_pointer_manager_v1_get_relative_pointer(relative, pointer),
					     &moved_listener, NULL);
	zwp_locked_pointer_v1_add_listener(
		zwp_pointer_constraints_v1_lock_pointer(constraints, surface, pointer, NULL,
							ZWP_POINTER_CONSTRAINTS_V1_LIFETIME_PERSISTENT),
		&lock_listener, NULL);
	while (wl_display_dispatch(display) >= 0)
		;
	return 0;
}

/* A hand on the mouse, for the proofs: hand "to X Y" down up "wait MS" ...  (a 1280x720 screen) */
#include <linux/input-event-codes.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <wayland-client.h>
#include "virtual-pointer.h"

static struct zwlr_virtual_pointer_manager_v1 *manager;

static void global(void *data, struct wl_registry *registry, uint32_t name, const char *interface, uint32_t version) {
	if (strcmp(interface, zwlr_virtual_pointer_manager_v1_interface.name) == 0)
		manager = wl_registry_bind(registry, name, &zwlr_virtual_pointer_manager_v1_interface, 1);
}
static void gone(void *data, struct wl_registry *registry, uint32_t name) {}

int main(int count, char **steps) {
	struct wl_display *display = wl_display_connect(NULL);
	if (!display) return 1;
	static const struct wl_registry_listener listener = {global, gone};
	wl_registry_add_listener(wl_display_get_registry(display), &listener, NULL);
	wl_display_roundtrip(display);
	if (!manager) return 2;
	struct zwlr_virtual_pointer_v1 *hand = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(manager, NULL);
	for (int i = 1; i < count; i++) {
		unsigned x, y, pause = 60;
		if (sscanf(steps[i], "to %u %u", &x, &y) == 2) zwlr_virtual_pointer_v1_motion_absolute(hand, i, x, y, 1280, 720);
		else if (strcmp(steps[i], "down") == 0) zwlr_virtual_pointer_v1_button(hand, i, BTN_LEFT, WL_POINTER_BUTTON_STATE_PRESSED);
		else if (strcmp(steps[i], "up") == 0) zwlr_virtual_pointer_v1_button(hand, i, BTN_LEFT, WL_POINTER_BUTTON_STATE_RELEASED);
		else if (sscanf(steps[i], "wait %u", &pause) != 1) return 3;
		zwlr_virtual_pointer_v1_frame(hand);
		wl_display_roundtrip(display);
		nanosleep(&(struct timespec){pause / 1000, pause % 1000 * 1000000L}, NULL);
	}
	return 0;
}

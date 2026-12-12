################################################################################
# ordax-wl-clipboard: vendored wl-clipboard (not in pinned Buildroot 2026.08)
# Upstream: https://github.com/bugaevc/wl-clipboard tag v2.3.0,
# GPL-3.0-or-later. Verified absent from the pinned Buildroot 2026.08
# tarball (sha256 in bootstrap/independent-base/source.json): its
# package/ tree has wlr-randr and wlroots, but no wl-clipboard.
################################################################################
ORDAX_WL_CLIPBOARD_VERSION = 2.3.0
ORDAX_WL_CLIPBOARD_SITE = https://github.com/bugaevc/wl-clipboard/archive/refs/tags
ORDAX_WL_CLIPBOARD_SITE_METHOD = wget
# GitHub tag archive file name is v2.3.0.tar.gz.
ORDAX_WL_CLIPBOARD_SOURCE = v$(ORDAX_WL_CLIPBOARD_VERSION).tar.gz
ORDAX_WL_CLIPBOARD_LICENSE = GPL-3.0+
ORDAX_WL_CLIPBOARD_LICENSE_FILES = COPYING
# wayland-protocols (staging-only in Buildroot) enables the protocols
# feature: xdg-shell, primary selection and wlr/ext data-control.
# Without it wl-copy/wl-paste cannot work on compositors that dropped
# wl_shell, so it is a hard dependency, not an optional extra.
ORDAX_WL_CLIPBOARD_DEPENDENCIES = wayland wayland-protocols host-wayland
# No shell completions payload in the runtime image.
ORDAX_WL_CLIPBOARD_CONF_OPTS = -Dzshcompletiondir=no -Dfishcompletiondir=no
$(eval $(meson-package))

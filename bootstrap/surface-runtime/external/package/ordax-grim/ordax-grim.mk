################################################################################
# ordax-grim: vendored grim (not in pinned Buildroot 2026.08)
# Upstream: https://gitlab.freedesktop.org/emersion/grim tag v1.5.0, MIT.
################################################################################
ORDAX_GRIM_VERSION = 1.5.0
ORDAX_GRIM_SOURCE = grim-v$(ORDAX_GRIM_VERSION).tar.gz
ORDAX_GRIM_SITE = https://gitlab.freedesktop.org/emersion/grim/-/archive/v$(ORDAX_GRIM_VERSION)
ORDAX_GRIM_LICENSE = MIT
ORDAX_GRIM_LICENSE_FILES = LICENSE
ORDAX_GRIM_DEPENDENCIES = wayland libpng pixman host-wayland
# PNG only: MCP screenshot consumes PNG; no jpeg/man/completions payload.
# grim 1.5.0's meson_options.txt defines exactly jpeg, man-pages,
# fish-completions and bash-completions; there is no zsh-completions
# option (and no zsh payload) upstream -- passing one is a fatal
# "Unknown option" meson error at configure time.
ORDAX_GRIM_CONF_OPTS = -Djpeg=disabled -Dman-pages=disabled \
	-Dfish-completions=false -Dbash-completions=false
$(eval $(meson-package))

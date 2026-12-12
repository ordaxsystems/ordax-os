################################################################################
# ordax-wtype: vendored wtype (not in pinned Buildroot 2026.08)
# Upstream: https://github.com/atx/wtype tag v0.4, MIT.
################################################################################
ORDAX_WTYPE_VERSION = 0.4
ORDAX_WTYPE_SITE = https://github.com/atx/wtype/archive/refs/tags
ORDAX_WTYPE_SITE_METHOD = wget
# GitHub tag archive file name is v0.4.tar.gz.
ORDAX_WTYPE_SOURCE = v$(ORDAX_WTYPE_VERSION).tar.gz
ORDAX_WTYPE_LICENSE = MIT
ORDAX_WTYPE_LICENSE_FILES = LICENSE
ORDAX_WTYPE_DEPENDENCIES = wayland libxkbcommon host-wayland
$(eval $(meson-package))

################################################################################
# ordax-wlrctl: vendored wlrctl (not in pinned Buildroot 2026.08)
# Upstream: https://git.sr.ht/~brocellous/wlrctl tag v0.2.2, MIT.
################################################################################
ORDAX_WLRCTL_VERSION = 0.2.2
ORDAX_WLRCTL_SOURCE = v$(ORDAX_WLRCTL_VERSION).tar.gz
ORDAX_WLRCTL_SITE = https://git.sr.ht/~brocellous/wlrctl/archive
ORDAX_WLRCTL_LICENSE = MIT
ORDAX_WLRCTL_LICENSE_FILES = LICENSE
ORDAX_WLRCTL_DEPENDENCIES = wayland libxkbcommon host-wayland
ORDAX_WLRCTL_CONF_OPTS = -Dman-pages=disabled
$(eval $(meson-package))

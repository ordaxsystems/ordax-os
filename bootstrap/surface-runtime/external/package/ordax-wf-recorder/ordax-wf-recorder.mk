################################################################################
# ordax-wf-recorder: vendored wf-recorder (not in pinned Buildroot 2026.08)
# Upstream: https://github.com/ammen99/wf-recorder tag v0.6.0, MIT.
# Verified absent from the pinned Buildroot 2026.08 tarball (sha256 in
# bootstrap/independent-base/source.json): its package/ tree has no
# wf-recorder. Deps from upstream meson.build v0.6.0: wayland-client,
# wayland-protocols, libavutil/libavcodec/libavformat/libavfilter/
# libswresample (ffmpeg), gbm (mesa3d), libdrm; libpulse-simple is the
# optional audio backend and pulseaudio is already in the defconfig.
################################################################################
ORDAX_WF_RECORDER_VERSION = 0.6.0
ORDAX_WF_RECORDER_SITE = https://github.com/ammen99/wf-recorder/archive/refs/tags
ORDAX_WF_RECORDER_SITE_METHOD = wget
# GitHub tag archive file name is v0.6.0.tar.gz.
ORDAX_WF_RECORDER_SOURCE = v$(ORDAX_WF_RECORDER_VERSION).tar.gz
ORDAX_WF_RECORDER_LICENSE = MIT
ORDAX_WF_RECORDER_LICENSE_FILES = LICENSE
ORDAX_WF_RECORDER_DEPENDENCIES = wayland wayland-protocols ffmpeg libdrm mesa3d pulseaudio host-wayland
# Pulse is the audio backend present in the runtime; pipewire backend
# would need libpipewire >= 1.0.5 headers, not selected. No manpage or
# fish-completions payload is needed, but upstream installs them
# unconditionally; the runtime prune/required-paths contract only
# asserts usr/bin/wf-recorder.
ORDAX_WF_RECORDER_CONF_OPTS = -Dpulse=enabled -Dpipewire=disabled
$(eval $(meson-package))

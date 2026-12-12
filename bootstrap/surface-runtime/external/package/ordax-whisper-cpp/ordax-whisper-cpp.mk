################################################################################
# ordax-whisper-cpp: vendored whisper.cpp (not in pinned Buildroot 2026.08)
# Upstream: https://github.com/ggml-org/whisper.cpp tag v1.7.5, MIT.
################################################################################
ORDAX_WHISPER_CPP_VERSION = 1.7.5
ORDAX_WHISPER_CPP_SITE = https://github.com/ggml-org/whisper.cpp/archive/refs/tags
ORDAX_WHISPER_CPP_SITE_METHOD = wget
ORDAX_WHISPER_CPP_SOURCE = v$(ORDAX_WHISPER_CPP_VERSION).tar.gz
ORDAX_WHISPER_CPP_LICENSE = MIT
ORDAX_WHISPER_CPP_LICENSE_FILES = LICENSE
ORDAX_WHISPER_CPP_CONF_OPTS = -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF \
	-DWHISPER_SDL2=OFF -DWHISPER_FFMPEG=OFF -DWHISPER_CURL=OFF -DGGML_NATIVE=OFF
$(eval $(cmake-package))

################################################################################
# ordax-fonts: colour emoji and CJK fallback (neither is in pinned Buildroot
# 2026.08, whose only CJK font is the 16 MB wqy-zenhei).
# Emoji: https://github.com/mozilla/twemoji-colr release v0.7.0, code
# Apache-2.0, artwork CC-BY-4.0 (Twemoji). Emoji 14: newer ones fall back to
# an empty box; Noto-COLRv1 covers them for 2.6 MB more in the image.
# CJK: DroidSansFallback.ttf from AOSP 6.0.1_r16, Apache-2.0. Every CJK
# unified ideograph of the base block, kana and all Hangul syllables; one
# weight, with Chinese shapes for the ideographs Japanese draws differently.
################################################################################
ORDAX_FONTS_VERSION = 0.7.0
ORDAX_FONTS_SITE = https://github.com/mozilla/twemoji-colr/releases/download/v$(ORDAX_FONTS_VERSION)
ORDAX_FONTS_SOURCE = Twemoji.Mozilla.ttf
ORDAX_FONTS_EXTRA_DOWNLOADS = \
	https://raw.githubusercontent.com/aosp-mirror/platform_frameworks_base/android-6.0.1_r16/data/fonts/DroidSansFallback.ttf
ORDAX_FONTS_LICENSE = Apache-2.0 (code, Droid Sans Fallback), CC-BY-4.0 (emoji artwork)

# Plain data files: nothing to extract or build.
define ORDAX_FONTS_EXTRACT_CMDS
endef

define ORDAX_FONTS_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0644 $(ORDAX_FONTS_DL_DIR)/Twemoji.Mozilla.ttf \
		$(TARGET_DIR)/usr/share/fonts/ordax/Twemoji.Mozilla.ttf
	$(INSTALL) -D -m 0644 $(ORDAX_FONTS_DL_DIR)/DroidSansFallback.ttf \
		$(TARGET_DIR)/usr/share/fonts/ordax/DroidSansFallback.ttf
endef

$(eval $(generic-package))

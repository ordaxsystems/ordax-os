################################################################################
# ordax-tessdata-por: Portuguese Tesseract language data (not offered by
# pinned Buildroot 2026.08, whose tesseract-ocr Config.in lists only
# eng/fra/deu/spa/chi_sim/chi_tra).
# Upstream: https://github.com/tesseract-ocr/tessdata_fast por.traineddata
# at pinned commit below, Apache-2.0. tessdata_fast is the LSTM-only
# model set (~2 MB for por); the tessdata repo file Buildroot uses for
# eng/spa is legacy+LSTM (~15 MB for por) -- same engine, triple the
# stick space for a legacy engine owner_ocr never selects.
# Installed beside eng/spa in /usr/share/tessdata, where tesseract
# --list-langs finds it and owner_ocr prefers por by default.
################################################################################
ORDAX_TESSDATA_POR_VERSION = 87416418657359cb625c412a48b6e1d6d41c29bd
ORDAX_TESSDATA_POR_SITE = https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/$(ORDAX_TESSDATA_POR_VERSION)
ORDAX_TESSDATA_POR_SOURCE = por.traineddata
ORDAX_TESSDATA_POR_LICENSE = Apache-2.0
ORDAX_TESSDATA_POR_DEPENDENCIES = tesseract-ocr

# Single data file download: nothing to extract or build.
define ORDAX_TESSDATA_POR_EXTRACT_CMDS
endef

define ORDAX_TESSDATA_POR_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0644 $(ORDAX_TESSDATA_POR_DL_DIR)/por.traineddata \
		$(TARGET_DIR)/usr/share/tessdata/por.traineddata
endef

$(eval $(generic-package))

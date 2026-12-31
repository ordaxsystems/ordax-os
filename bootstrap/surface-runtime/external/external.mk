include $(sort $(wildcard $(BR2_EXTERNAL_ORDAX_SURFACE_PATH)/package/*/*.mk))

# What this image can draw with, for who decides before the desktop opens
# (ordax-dev-init): the drivers are inside one library that says nothing.
define ORDAX_SURFACE_GRAPHICS_DRIVERS
	mkdir -p $(TARGET_DIR)/usr/share/ordax
	sed -n 's/^BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_\(.*\)=y$$/\1/p' $(BR2_CONFIG) | tr A-Z a-z | \
		LC_ALL=C sort >$(TARGET_DIR)/usr/share/ordax/graphics-drivers
endef
TARGET_FINALIZE_HOOKS += ORDAX_SURFACE_GRAPHICS_DRIVERS

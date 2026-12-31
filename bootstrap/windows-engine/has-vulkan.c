/* Ends with 0 when this computer has a graphics card whose driver can run DXVK,
 * and with 1 otherwise: windows_launch.py then keeps Wine's own Direct3D, on
 * OpenGL. The processor pretending to be a card does not count, unless asked
 * for ("has-vulkan any"), which is how the proof runs without one. */
#include <stdio.h>
#include <string.h>
#include <vulkan/vulkan.h>

/* What DXVK 3 asks of a driver beyond Vulkan 1.3 and only newer ones have. */
static const char *const NEEDED[] = {
	"VK_KHR_swapchain", "VK_KHR_maintenance5", "VK_KHR_maintenance6",
	"VK_KHR_load_store_op_none", "VK_EXT_depth_clip_enable", "VK_EXT_robustness2",
};

static int has(const VkExtensionProperties *list, uint32_t count, const char *name)
{
	for (uint32_t i = 0; i < count; i++)
		if (!strcmp(list[i].extensionName, name))
			return 1;
	return 0;
}

static int fits(VkPhysicalDevice card, int any)
{
	static VkExtensionProperties list[1024];
	uint32_t count = 1024;
	VkPhysicalDeviceProperties about;
	VkPhysicalDeviceRobustness2FeaturesEXT robust = {.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_ROBUSTNESS_2_FEATURES_EXT};
	VkPhysicalDeviceFeatures2 features = {.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2, .pNext = &robust};

	vkGetPhysicalDeviceProperties(card, &about);
	if (about.apiVersion < VK_API_VERSION_1_3 || (about.deviceType == VK_PHYSICAL_DEVICE_TYPE_CPU && !any))
		return 0;
	if (vkEnumerateDeviceExtensionProperties(card, NULL, &count, list) < 0)
		return 0;
	for (size_t i = 0; i < sizeof(NEEDED) / sizeof(*NEEDED); i++)
		if (!has(list, count, NEEDED[i]))
			return 0;
	vkGetPhysicalDeviceFeatures2(card, &features);
	if (!robust.nullDescriptor || !robust.robustBufferAccess2)
		return 0;
	fprintf(stderr, "Direct3D on Vulkan: %s\n", about.deviceName);
	return 1;
}

int main(int count, char **arguments)
{
	VkApplicationInfo app = {.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO, .apiVersion = VK_API_VERSION_1_3};
	VkInstanceCreateInfo wanted = {.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app};
	VkInstance instance;
	VkPhysicalDevice cards[16];
	uint32_t found = 16;

	if (vkCreateInstance(&wanted, NULL, &instance) != VK_SUCCESS ||
	    vkEnumeratePhysicalDevices(instance, &found, cards) < 0)
		return 1;
	for (uint32_t i = 0; i < found; i++)
		if (fits(cards[i], count > 1 && !strcmp(arguments[1], "any")))
			return 0;
	return 1;
}

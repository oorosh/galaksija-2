// USB composite device for Galaksija 2.0 (RP2040 native USB):
//   interface 0/1: CDC ACM serial (video/keyboard protocol)
//   interface 2:   read-only USB Mass Storage (web app FAT12 drive)
#include "pico/unique_id.h"
#include "tusb.h"

#define USBD_VID 0x2E8A     // Raspberry Pi (RP2040)
#define USBD_PID 0x000A     // CDC + MSC composite

#define USBD_DESC_LEN (TUD_CONFIG_DESC_LEN + TUD_CDC_DESC_LEN + TUD_MSC_DESC_LEN)

enum { STR_LANG, STR_MANUF, STR_PRODUCT, STR_SERIAL, STR_CDC, STR_MSC, STR_COUNT };

static const tusb_desc_device_t desc_device = {
    .bLength = sizeof(tusb_desc_device_t),
    .bDescriptorType = TUSB_DESC_DEVICE,
    .bcdUSB = 0x0200,
    .bDeviceClass = TUSB_CLASS_MISC,
    .bDeviceSubClass = MISC_SUBCLASS_COMMON,
    .bDeviceProtocol = MISC_PROTOCOL_IAD,
    .bMaxPacketSize0 = CFG_TUD_ENDPOINT0_SIZE,
    .idVendor = USBD_VID,
    .idProduct = USBD_PID,
    .bcdDevice = 0x0100,
    .iManufacturer = STR_MANUF,
    .iProduct = STR_PRODUCT,
    .iSerialNumber = STR_SERIAL,
    .bNumConfigurations = 1,
};

static const uint8_t desc_cfg[USBD_DESC_LEN] = {
    TUD_CONFIG_DESCRIPTOR(1, 3, 0, USBD_DESC_LEN, 0, 100),
    TUD_CDC_DESCRIPTOR(0, STR_CDC, 0x81, 8, 0x02, 0x82, 64),
    TUD_MSC_DESCRIPTOR(2, STR_MSC, 0x03, 0x83, 64),
};

static char serial_str[PICO_UNIQUE_BOARD_ID_SIZE_BYTES * 2 + 1];

static const char *const desc_str[STR_COUNT] = {
    [STR_MANUF] = "Galaksija 2.0 project",
    [STR_PRODUCT] = "Galaksija 2.0",
    [STR_SERIAL] = serial_str,
    [STR_CDC] = "Galaksija 2.0 video/keyboard",
    [STR_MSC] = "Galaksija 2.0 web drive",
};

const uint8_t *tud_descriptor_device_cb(void) {
    return (const uint8_t *)&desc_device;
}

const uint8_t *tud_descriptor_configuration_cb(uint8_t index) {
    (void)index;
    return desc_cfg;
}

const uint16_t *tud_descriptor_string_cb(uint8_t index, uint16_t langid) {
    (void)langid;
    static uint16_t out[32];
    uint8_t len;

    if (!serial_str[0]) pico_get_unique_board_id_string(serial_str, sizeof(serial_str));

    if (index == STR_LANG) {
        out[1] = 0x0409;
        len = 1;
    } else {
        if (index >= STR_COUNT) return NULL;
        const char *s = desc_str[index];
        for (len = 0; len < 31 && s[len]; len++) out[1 + len] = (uint8_t)s[len];
    }

    out[0] = (uint16_t)((TUSB_DESC_STRING << 8) | (2 * len + 2));
    return out;
}

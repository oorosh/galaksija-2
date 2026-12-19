#ifndef TUSB_CONFIG_H
#define TUSB_CONFIG_H

#define CFG_TUSB_OS                 OPT_OS_PICO
#define CFG_TUSB_MEM_SECTION
#define CFG_TUSB_MEM_ALIGN          __attribute__((aligned(4)))

#define CFG_TUD_ENABLED             1
#define CFG_TUD_ENDPOINT0_SIZE      64

#define CFG_TUD_CDC                 1
#define CFG_TUD_CDC_RX_BUFSIZE      256
#define CFG_TUD_CDC_TX_BUFSIZE      8192
#define CFG_TUD_CDC_EP_BUFSIZE      64

// Read-only FAT12 USB drive exposing the self-contained web app.
#define CFG_TUD_MSC                 1
#define CFG_TUD_MSC_EP_BUFSIZE      512

#endif

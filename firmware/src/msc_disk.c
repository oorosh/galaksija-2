// Read-only USB Mass Storage: FAT12 image with the Galaksija 2.0 web app.
#include <string.h>

#include "tusb.h"
#include "webimg.h"

#define DISK_BLOCK_SIZE 512
#define DISK_BLOCK_NUM  (WEB_DISK_SIZE / DISK_BLOCK_SIZE)

void tud_msc_inquiry_cb(uint8_t lun, uint8_t vendor_id[8],
                        uint8_t product_id[16], uint8_t product_rev[4]) {
    (void)lun;
    const char vid[] = "EI NIS";
    const char pid[] = "GALAKSIJA 2.0";
    const char rev[] = "1.0";
    memcpy(vendor_id, vid, strlen(vid));
    memcpy(product_id, pid, strlen(pid));
    memcpy(product_rev, rev, strlen(rev));
}

bool tud_msc_test_unit_ready_cb(uint8_t lun) {
    (void)lun;
    return true;
}

void tud_msc_capacity_cb(uint8_t lun, uint32_t *block_count, uint16_t *block_size) {
    (void)lun;
    *block_count = DISK_BLOCK_NUM;
    *block_size = DISK_BLOCK_SIZE;
}

bool tud_msc_start_stop_cb(uint8_t lun, uint8_t power_condition,
                           bool start, bool load_eject) {
    (void)lun; (void)power_condition; (void)start; (void)load_eject;
    return true;
}

bool tud_msc_is_writable_cb(uint8_t lun) {
    (void)lun;
    return false;
}

int32_t tud_msc_read10_cb(uint8_t lun, uint32_t lba, uint32_t offset,
                          void *buffer, uint32_t bufsize) {
    (void)lun;
    uint32_t pos = lba * DISK_BLOCK_SIZE + offset;
    if (pos >= WEB_DISK_SIZE) return -1;
    uint32_t remain = WEB_DISK_SIZE - pos;
    uint32_t n = bufsize < remain ? bufsize : remain;
    memcpy(buffer, &WEB_DISK_IMG[pos], n);
    if (n < bufsize) memset((uint8_t *)buffer + n, 0, bufsize - n);
    return (int32_t)bufsize;
}

int32_t tud_msc_write10_cb(uint8_t lun, uint32_t lba, uint32_t offset,
                           uint8_t *buffer, uint32_t bufsize) {
    (void)lun; (void)lba; (void)offset; (void)buffer; (void)bufsize;
    return -1;   // read-only drive
}

int32_t tud_msc_scsi_cb(uint8_t lun, uint8_t const scsi_cmd[16],
                        void *buffer, uint16_t bufsize) {
    (void)buffer; (void)bufsize;
    // Let TinyUSB handle standard SCSI commands; refuse the rest cleanly.
    if (scsi_cmd[0] == 0x1E) return 0;   // PREVENT/ALLOW MEDIUM REMOVAL
    tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x20, 0x00);
    return -1;
}

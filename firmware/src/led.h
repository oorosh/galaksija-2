#ifndef GAL_LED_H
#define GAL_LED_H

// Onboard WS2812 RGB LED on the RP2040-Zero (GP16), driven by PIO.
// Colours report the machine state:
//   LED_WAIT    - slow blue breathing: waiting for the web app / USB serial
//   LED_BOOT    - rainbow cycle: boot animation is playing
//   LED_RUN     - green: emulator is running / ready
//   LED_LOADING - yellow blink: loading a .GTP program into memory

typedef enum {
    LED_WAIT = 0,
    LED_BOOT,
    LED_RUN,
    LED_LOADING
} led_mode_t;

void led_init(void);
void led_set_mode(led_mode_t mode);
void led_task(void);          // call from the main loop

#endif

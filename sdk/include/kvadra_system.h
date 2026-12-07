/*
 * Kvadra WASM SDK: read-only system state for installable apps.
 *
 * Everything here is available without any permission: it only reads what the system already
 * knows. The same values arrive as events (OS_EVT_BATTERY, OS_EVT_WIFI) — use the functions when
 * the app is created and the events to keep the screen fresh.
 */
#pragma once

#include <stdint.h>

/* Battery level and charger: percent in bits 0..7, bit 8 set while charging; -1 when the
 * battery monitor has not produced a reading yet. */
int kvadra_battery(void);

/* os_wifi_state_t of the station (OS_WIFI_OFF / CONNECTING / CONNECTED / FAILED / ...). */
int kvadra_wifi_state(void);

/*
 * Kvadra WASM SDK: persistent settings of one app.
 *
 * These are "env" imports provided by the firmware (wasm_apps.c). Values are int32 and live in
 * the app's own NVS namespace, derived from the app id, so keys never collide with another app's
 * or with the system settings (brightness, Wi-Fi, microphone are not reachable from an app).
 *
 * A key is 1..15 characters (UTF-8 bytes). kvadra_setting_get returns def when the key was never
 * written; kvadra_setting_set returns ESP_ERR_INVALID_ARG for an empty or too long key.
 */
#pragma once

#include <stdint.h>

#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Stored value for key, or def when it was never written */
int32_t kvadra_setting_get(const char *key, int32_t def);

/* Store value; ESP_OK, or ESP_ERR_INVALID_ARG for a bad key */
esp_err_t kvadra_setting_set(const char *key, int32_t value);

#ifdef __cplusplus
}
#endif

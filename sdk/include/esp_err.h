/* Kvadra SDK: the bits of ESP-IDF's esp_err.h that os.h uses */
#pragma once

typedef int esp_err_t;

#define ESP_OK      0
#define ESP_FAIL    -1
#define ESP_ERR_INVALID_ARG     0x102   /* kvadra_setting_set: empty or too long key */

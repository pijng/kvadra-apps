/*
 * Пример installable app: the reference for third-party authors.
 *
 * One compact kit screen with four live values and a network check button:
 *   - «Запусков» — a counter in the app's own NVS settings (kvadra_setting_*);
 *   - «Батарея» — kvadra_battery() decoded, refreshed by OS_EVT_BATTERY;
 *   - «Wi-Fi» — kvadra_wifi_state() as a word, refreshed by OS_EVT_WIFI;
 *   - «Окно сети» — kvadra_net_window(), refreshed every OS_EVT_TIME_TICK;
 *   - «Проверить сеть» — a GET to https://example.com/, read into a 256-byte app buffer and
 *     shown as «HTTP 200, N байт» or a short Russian error.
 *
 * Layout (compact page, no large title): header ends at 96, the button is (20, 104) 440x56, the
 * status caption sits at y 164, the values group starts at y 188 (four KIT_ROW_H rows). The button
 * ends at 160, above the home-gesture zone (440). Every value node is static and NULL-guarded so
 * events that arrive before create (or after destroy) are harmless.
 */
#include <stdio.h>

#include "os.h"
#include "os_assets.h"
#include "ui_kit.h"
#include "kvadra_net.h"
#include "kvadra_settings.h"
#include "kvadra_system.h"

#define BUTTON_Y    104
#define BUTTON_H    OS_TOUCH_MIN
#define STATUS_Y    164
#define VALUES_Y    188

static os_node_t *launch_value;
static os_node_t *battery_value;
static os_node_t *wifi_value;
static os_node_t *window_value;
static os_node_t *status_value;

static int request_id;              /* 0 = nothing in flight */
static char response[256];

static void set_value(os_node_t *node, const char *text)
{
    if (node) {
        os_node_set_text(node, text);
    }
}

static const char *wifi_word(os_wifi_state_t state)
{
    switch (state) {
    case OS_WIFI_OFF:
        return "выключен";
    case OS_WIFI_DISCONNECTED:
        return "нет сети";
    case OS_WIFI_CONNECTING:
        return "подключение";
    case OS_WIFI_CONNECTED:
        return "подключён";
    case OS_WIFI_FAILED:
        return "ошибка";
    }
    return "неизвестно";
}

static void refresh_launches(int32_t launches)
{
    char buf[32];
    snprintf(buf, sizeof buf, "%d", (int)launches);
    set_value(launch_value, buf);
}

static void refresh_battery(void)
{
    const int raw = kvadra_battery();
    char buf[48];
    if (raw < 0) {
        set_value(battery_value, "нет данных");
        return;
    }
    const int percent = raw & 0xFF;
    if (raw & OS_BATTERY_CHARGING) {
        snprintf(buf, sizeof buf, "%d%%, заряжается", percent);
    } else {
        snprintf(buf, sizeof buf, "%d%%", percent);
    }
    set_value(battery_value, buf);
}

static void refresh_wifi(void)
{
    set_value(wifi_value, wifi_word((os_wifi_state_t)kvadra_wifi_state()));
}

static void refresh_window(void)
{
    os_net_window_t w;
    kvadra_net_window(&w);
    char buf[48];
    if (w.ms_left < 0) {
        set_value(window_value, "без ограничений");
    } else if (w.open) {
        snprintf(buf, sizeof buf, "открыто, %d с", (w.ms_left + 999) / 1000);
        set_value(window_value, buf);
    } else if (w.ms_next > 0) {
        snprintf(buf, sizeof buf, "закрыто, через %d мин", (w.ms_next + 59999) / 60000);
        set_value(window_value, buf);
    } else {
        set_value(window_value, "закрыто");
    }
}

static void show_net_error(int status)
{
    const char *text = "ошибка сети";
    switch (status) {
    case OS_NET_ERR_PERM:
        text = "нет права на сеть";
        break;
    case OS_NET_ERR_STATE:
        text = "сеть недоступна";
        break;
    case OS_NET_ERR_WINDOW:
        text = "окно закрылось, повторите";
        break;
    case OS_NET_ERR_BUSY:
        text = "слишком много запросов";
        break;
    case OS_NET_ERR_CANCELED:
        text = "запрос отменён";
        break;
    default:
        break;
    }
    set_value(status_value, text);
}

static void check_tap(os_node_t *node, void *ctx)
{
    (void)node;
    (void)ctx;
    if (request_id > 0) {
        return;     /* one request at a time */
    }
    const int id = kvadra_net_request("GET", "https://example.com/", NULL, NULL, 0);
    if (id < 0) {
        show_net_error(id);
        return;
    }
    request_id = id;
    set_value(status_value, "запрос...");
}

static void net_done(const os_event_t *event)
{
    const int id = event->value;
    if (id <= 0 || id != request_id) {
        return;
    }
    kvadra_net_result_t result;
    if (kvadra_net_result(id, &result, response, (int)sizeof response)) {
        if (result.status > 0) {
            char buf[64];
            snprintf(buf, sizeof buf, "HTTP %d, %d байт", (int)result.status, (int)result.len);
            set_value(status_value, buf);
        } else {
            show_net_error(result.status);
        }
    } else {
        set_value(status_value, "нет ответа");
    }
    kvadra_net_free(id);
    request_id = 0;
}

static void event(const os_event_t *e)
{
    switch (e->id) {
    case OS_EVT_BATTERY:
        refresh_battery();
        break;
    case OS_EVT_WIFI:
        refresh_wifi();
        refresh_window();
        break;
    case OS_EVT_TIME_TICK:
        refresh_window();
        break;
    case OS_EVT_NET_DONE:
        net_done(e);
        break;
    default:
        break;
    }
}

static void create(os_node_t *root)
{
    os_node_t *page = kit_screen_build_in(root, "Пример", "Назад", kit_back_tap, NULL, false);

    /* Primary action first: it must stay above the home-gesture zone (y 440) */
    os_node_t *button = os_node_rect(page, KIT_MARGIN, BUTTON_Y, OS_SCREEN_W - 2 * KIT_MARGIN, BUTTON_H,
                                     OS_RADIUS_M, KIT_ACCENT);
    os_node_text(page, OS_SCREEN_W / 2, KIT_CENTER(OS_FONT_HEADLINE, BUTTON_Y, BUTTON_H), OS_FONT_HEADLINE,
                 OS_ALIGN_CENTER, KIT_TEXT, "Проверить сеть");
    os_node_on_tap(button, check_tap, NULL);

    status_value = os_node_text(page, KIT_MARGIN + KIT_INSET, STATUS_Y, OS_FONT_CAPTION, OS_ALIGN_LEFT,
                                KIT_SECONDARY, "не проверялась");

    kit_group(page, VALUES_Y, 4);
    launch_value = kit_value_row(page, VALUES_Y, "Запусков", "");
    battery_value = kit_value_row(page, VALUES_Y + KIT_ROW_H, "Батарея", "");
    wifi_value = kit_value_row(page, VALUES_Y + 2 * KIT_ROW_H, "Wi-Fi", "");
    window_value = kit_value_row(page, VALUES_Y + 3 * KIT_ROW_H, "Окно сети", "");

    const int32_t launches = kvadra_setting_get("launches", 0) + 1;
    kvadra_setting_set("launches", launches);
    refresh_launches(launches);
    refresh_battery();
    refresh_wifi();
    refresh_window();
}

static void destroy(void)
{
    if (request_id > 0) {
        kvadra_net_cancel(request_id);
        request_id = 0;
    }
    launch_value = NULL;
    battery_value = NULL;
    wifi_value = NULL;
    window_value = NULL;
    status_value = NULL;
}

const os_app_t kvadra_app = {
    .id = "sample",
    .name = "Пример",
    .color = OS_RGB(52, 120, 196),
    .create = create,
    .destroy = destroy,
    .event = event,
};

/*
 * Пример installable app №2: «Орб» — a thinking orb on the black screen.
 *
 * The orb itself is system-drawn (os_node_orb): a sphere of 760 grey glowing dots turning
 * on its own, animated inside the renderer's band pass, so the app needs no per-frame callback
 * and no timers.
 * Three states (os_orb_state_t) differ visually:
 *   - ORB_IDLE («Покой»): one turn in 6.5 s, a 4 s breath of the glow;
 *   - ORB_WORKING («Работа»): a turn in 3 s plus a band of light sweeping down the sphere every
 *     1.7 s, brightening and enlarging the dots it crosses;
 *   - ORB_SEARCHING («Поиск»): a soft lens of light travelling over the sphere, hopping to a new
 *     spot every 1.8 s.
 * A tap anywhere on the full-screen background cycles IDLE -> WORKING -> SEARCHING and updates
 * the caption under the orb.
 *
 * Layout: 480x480. The orb is 300x300 at (90, 70), so it ends at y 370; the state name is
 * OS_FONT_CAPTION centred at y 390. The background rect is the tap target (the orb has no tap
 * callback, so it never swallows the touch), and nothing interactive sits in the home-gesture
 * zone (y >= 440).
 */
#include "os.h"
#include "os_assets.h"
#include "kvadra_orb.h"

#define ORB_X       90
#define ORB_Y       70
#define ORB_SIZE    300
#define LABEL_Y     390

static os_node_t *orb;
static os_node_t *label;
static os_orb_state_t state;

static const char *const k_names[ORB_COUNT] = { "Покой", "Работа", "Поиск" };

static void orb_tap(os_node_t *node, void *ctx)
{
    (void)node;
    (void)ctx;
    state = (os_orb_state_t)((state + 1) % ORB_COUNT);
    if (orb) {
        os_node_orb_state(orb, state);
    }
    if (label) {
        os_node_set_text(label, k_names[state]);
    }
}

static void create(os_node_t *root)
{
    state = ORB_IDLE;
    orb = NULL;
    label = NULL;

    os_node_t *background = os_node_rect(root, 0, 0, OS_SCREEN_W, OS_SCREEN_H, 0, OS_COLOR_BG);
    if (background) {
        os_node_on_tap(background, orb_tap, NULL);      /* the whole screen is the tap target */
    }
    orb = os_node_orb(root, ORB_X, ORB_Y, ORB_SIZE, OS_RGB(168, 172, 180));
    label = os_node_text(root, OS_SCREEN_W / 2, LABEL_Y, OS_FONT_CAPTION, OS_ALIGN_CENTER,
                         OS_COLOR_SECONDARY, k_names[state]);
}

static void destroy(void)
{
    orb = NULL;
    label = NULL;
    state = ORB_IDLE;
}

const os_app_t kvadra_app = {
    .id = "orb",
    .name = "Орб",
    .color = OS_RGB(60, 64, 72),
    .create = create,
    .destroy = destroy,
};

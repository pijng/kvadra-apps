/*
 * Kvadra WASM SDK: the thinking orb.
 *
 * A sphere of glowing dots that keeps turning on its own. The system animates it per frame, so an
 * app only creates it, picks a state and never polls anything. Drawn additively inside its
 * size x size square; the rest of the screen is untouched.
 *
 * Every function in os.h is available to apps; this header names the orb part so that an app can
 * include one small file instead of remembering where it lives.
 */
#pragma once

#include "os.h"

#ifdef __cplusplus
extern "C" {
#endif

/* States (os_orb_state_t): ORB_IDLE slow turn and even glow, ORB_WORKING faster turn plus a band
 * of light sweeping down the sphere, ORB_SEARCHING a soft lens of light travelling over the
 * sphere, ORB_COUNT the number of states (not a state). */

/* A size x size orb at (x, y), relative to parent. Returns a node handle, 0 on failure. */
os_node_t *os_node_orb(os_node_t *parent, int x, int y, int size, os_color_t color);

/* Switch the effect; an invalid state is ignored. */
void os_node_orb_state(os_node_t *node, os_orb_state_t state);

#ifdef __cplusplus
}
#endif

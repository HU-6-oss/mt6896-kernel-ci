/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Z8 (MT6896, 5.10.246) stock ged.ko ABI values.
 *
 * The Android16 GED header in the source tree orders the enum as
 * OFF, SLEEP, ON (ON=2), but Z8's stock ged.ko tests bit0 of the argument in
 * ged_dvfs_gpu_clock_switch_notify (stock r38 kbase passes 1 for power-on,
 * 0 for power-off). Passing 2 takes the power-off branch and never arms
 * GED's sw-vsync DVFS hrtimer.
 */
#ifndef _Z8_GED_ABI_H_
#define _Z8_GED_ABI_H_

#undef GED_POWER_OFF
#undef GED_SLEEP
#undef GED_POWER_ON
#define GED_POWER_OFF 0
#define GED_POWER_ON 1
#define GED_SLEEP 2

#endif /* _Z8_GED_ABI_H_ */

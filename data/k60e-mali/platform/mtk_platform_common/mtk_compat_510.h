/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Compatibility shims for MTK GPU kernel interfaces that exist in the 6.12
 * MTK GPU stack but are absent from the 5.10 MTK GPU stack.
 *
 * These are intentionally conservative: query functions report "unavailable"
 * and tuning knobs become no-ops, so the 5.10 GED/GPUFREQ implementation stays
 * authoritative for DVFS decisions.
 *
 * Implemented as macros (not static inline) because the kernel's inline macro
 * makes static inline emit global symbols in these mixed-header builds.
 */
#ifndef _MTK_COMPAT_510_H_
#define _MTK_COMPAT_510_H_

#include <linux/types.h>
#include <ged_dvfs.h>
#include <mtk_gpufreq.h>
#include <gpufreq_v2.h>

/* 6.12 renamed the GPUFREQ power states; 5.10 uses POWER_OFF/POWER_ON */
#ifndef GPU_PWR_ON
#define GPU_PWR_OFF POWER_OFF
#define GPU_PWR_ON POWER_ON
#endif

/* The newer GED header in this tree orders the enum OFF, SLEEP, ON (ON=2),
 * but Z8's stock 5.10 ged.ko checks bit0 of the argument (stock r38 kbase
 * passes 1 for power-on). Passing 2 takes the power-off branch and never arms
 * GED's sw-vsync DVFS hrtimer. Force the Z8 5.10 ABI values. */
#undef GED_POWER_OFF
#undef GED_SLEEP
#undef GED_POWER_ON
#define GED_POWER_OFF 0
#define GED_POWER_ON 1
#define GED_SLEEP 2

/* 6.12 IRQ monitor (AEE) hook: not present on 5.10 */
#define irq_mon_aee_period_set(irq, period_ns) do { (void)(irq); (void)(period_ns); } while (0)

/* GPU utilization counters: 5.10 only exposes a single loading counter */
#define ged_dvfs_get_util_3d() (-1)
#define ged_dvfs_get_util_ta() (-1)
#define ged_dvfs_get_util_comp() (-1)
#define ged_dvfs_get_util_active() (-1)

/* last-commit bookkeeping: 5.10 has a single GPU commit index */
#define ged_dvfs_get_last_commit_top_idx() (ged_dvfs_get_last_commit_idx())
#define ged_dvfs_get_last_commit_stack_idx() (0UL)
#define ged_dvfs_write_sysram_last_commit_idx() (0UL)
#define ged_dvfs_write_sysram_last_commit_idx_test(commit_idx) ((void)(commit_idx), 0UL)
#define ged_dvfs_write_sysram_last_commit_top_idx() (0UL)
#define ged_dvfs_write_sysram_last_commit_top_idx_test(commit_idx) ((void)(commit_idx), 0UL)
#define ged_dvfs_write_sysram_last_commit_stack_idx() (0UL)
#define ged_dvfs_write_sysram_last_commit_stack_idx_test(commit_idx) ((void)(commit_idx), 0UL)
#define ged_dvfs_write_sysram_last_commit_dual() (0UL)
#define ged_dvfs_write_sysram_last_commit_dual_test(top_idx, stack_idx) \
	((void)(top_idx), (void)(stack_idx), 0UL)

/* DVFS governor knobs introduced after 5.10 */
#define ged_dvfs_get_gov_mask_enable() (0U)
#define ged_dvfs_set_gov_mask_enable(enable) do { (void)(enable); } while (0)
#define ged_dvfs_get_desire_mask() (0U)
#define ged_dvfs_get_dcs_enable() (-1)
#define ged_dvfs_update_step_size(low_step, med_step, high_step) \
	((void)(low_step), (void)(med_step), (void)(high_step), 0)
#define ged_set_apo_api_sync_status(apo_api_sync_status) \
	do { (void)(apo_api_sync_status); } while (0)

/* 5.10 has no gpufreq_dual_commit(). Commit the GPU domain only: the gpufreq
 * backend derives the STACK OPP itself under the hardware constraint
 * Fgpu >= 1.1 * Fstack, so passing the GPU index through TARGET_DEFAULT
 * (which dual-buck remaps to STACK) would index the 40-entry STACK table with
 * a 6-entry GPU index.
 */
#define gpufreq_dual_commit(gpu_oppidx, stack_oppidx) \
	((void)(stack_oppidx), gpufreq_commit(TARGET_GPU, (gpu_oppidx)))

#endif /* _MTK_COMPAT_510_H_ */

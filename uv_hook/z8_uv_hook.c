// SPDX-License-Identifier: GPL-2.0
/*
 * z8_uv_hook - Z8 (PD2314 / mt6895) kernel-side band voltage hook.
 *
 * kprobe on __cpufreq_driver_target (fallback cpufreq_driver_target).  When the
 * requested target frequency enters a different band, a workqueue item sends
 * EEM IPI ID7 cmd 0x0b (domain, offset) to mcupm via cpuhvfs' registered IPI
 * device, so the EEM voltage offset follows DVFS within ~a workqueue wakeup
 * instead of user-space 60 ms polling + 4-tick debounce.
 *
 * Depends on cpuhvfs.ko being loaded (it registers the mcupm IPI ID 7 pin and
 * exposes /proc/eem).  Band strings use the same "max_khz:offset,..." syntax
 * as /data/adb/z8_live_uv/config.json bands.
 */
#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/kprobes.h>
#include <linux/cpufreq.h>
#include <linux/kthread.h>
#include <linux/delay.h>
#include <linux/atomic.h>
#include <linux/err.h>
#include <linux/string.h>
#include <linux/ptrace.h>
#include <linux/soc/mediatek/mtk_tinysys_ipi.h>

#include <linux/mm.h>

/*
 * Legacy CFI on this kernel calls the module's __cfi_check from __cfi_slowpath.
 * Without this symbol any indirect call into the module (do_init_module,
 * kprobe handler, workqueue func) panics with "CFI failure".  Same empty,
 * page-aligned stub used by the r54 modules in this repo.
 */
#ifdef CONFIG_CFI_CLANG
void __cfi_check(uint64_t id, void *ptr, void *diag) __attribute__((aligned(PAGE_SIZE)));
void __cfi_check(uint64_t id, void *ptr, void *diag)
{
}
#endif

extern struct mtk_ipi_device *get_mcupm_ipidev(void);

static char *little_bands = "1200000:-3,1700000:-5,9999999:-6";
static char *middle_bands = "1500000:-5,2500000:-7,9999999:-9";
static char *big_bands = "1500000:-8,2600000:-10,9999999:-13";
module_param(little_bands, charp, 0644);
module_param(middle_bands, charp, 0644);
module_param(big_bands, charp, 0644);

static int hook_calls;
module_param(hook_calls, int, 0444);
static int ipi_sends;
module_param(ipi_sends, int, 0444);
static int ipi_errors;
module_param(ipi_errors, int, 0444);

#define UV_BANDS_MAX 6
#define UV_OFF_MIN (-30)

static int parse_band_str(const char *s, unsigned int *max_khz, int *off, int maxn)
{
	int n = 0;
	const char *p = s ? s : "";

	while (*p && n < maxn) {
		unsigned long khz = 0;
		int neg = 0, val = 0;

		while (*p == ' ' || *p == '\t')
			p++;
		if (!(*p >= '0' && *p <= '9'))
			break;
		while (*p >= '0' && *p <= '9') {
			khz = khz * 10 + (*p - '0');
			p++;
		}
		if (*p != ':')
			break;
		p++;
		if (*p == '-') {
			neg = 1;
			p++;
		}
		if (!(*p >= '0' && *p <= '9'))
			break;
		while (*p >= '0' && *p <= '9') {
			val = val * 10 + (*p - '0');
			p++;
		}
		max_khz[n] = (unsigned int)khz;
		off[n] = neg ? -val : val;
		n++;
		if (*p == ',')
			p++;
		else if (*p)
			break;
	}
	return n;
}

static int pick_off(const char *bands, unsigned int khz)
{
	unsigned int mk[UV_BANDS_MAX];
	int ofs[UV_BANDS_MAX];
	int n = parse_band_str(bands, mk, ofs, UV_BANDS_MAX);
	int i, sel = -1;

	if (n <= 0)
		return 0;
	for (i = 0; i < n; i++) {
		if (khz <= mk[i]) {
			sel = i;
			break;
		}
	}
	if (sel < 0)
		sel = n - 1;
	if (ofs[sel] > 0)
		return 0;
	if (ofs[sel] < UV_OFF_MIN)
		return UV_OFF_MIN;
	return ofs[sel];
}

static const char *bands_for_dom(int dom)
{
	if (dom == 0)
		return little_bands;
	if (dom == 1)
		return middle_bands;
	return big_bands;
}

static struct task_struct *uv_task;
static atomic_t uv_desired[3];
static atomic_t uv_sent[3];

static int enable = 1;
static int uv_set_enable(const char *val, const struct kernel_param *kp)
{
	int ret = kstrtoint(val, 0, &enable);

	if (ret)
		return ret;
	if (uv_task)
		wake_up_process(uv_task);
	return 0;
}
static int uv_get_enable(char *buf, const struct kernel_param *kp)
{
	return scnprintf(buf, PAGE_SIZE, "%d\n", enable);
}
static const struct kernel_param_ops uv_enable_ops = {
	.set = uv_set_enable,
	.get = uv_get_enable,
};
module_param_cb(enable, &uv_enable_ops, &enable, 0644);

static int uv_send_ipi(int dom, int off)
{
	struct mtk_ipi_device *idev;
	int buf[4];
	int ret;

	idev = get_mcupm_ipidev();
	if (IS_ERR_OR_NULL(idev))
		return -ENODEV;
	buf[0] = 0x0b;	/* EEM ID7 cmd11: set offset */
	buf[1] = dom;
	buf[2] = off;
	buf[3] = 0;
	ret = mtk_ipi_send_compl(idev, 7, 1, buf, 4, 2000);
	return ret;
}

/*
 * Deliberately NOT a workqueue: fast_switch probes run in scheduler context
 * (rq lock held, IRQs off); queue_work_on -> wake_up_process would recurse on
 * the same rq lock and hang the CPU.  The kprobe handler only stores the
 * desired offset; this kthread polls every 2ms and sends the EEM IPI from
 * sleepable context.  Caller latency: <= 2ms + ~1.5ms IPI.
 */
static int uv_thread(void *unused)
{
	int dom;
	int cand[3] = {0x7fffffff, 0x7fffffff, 0x7fffffff};
	int stable[3] = {0, 0, 0};
	int cool[3] = {0, 0, 0};

	while (!kthread_should_stop()) {
		int en = enable;

		for (dom = 0; dom < 3; dom++) {
			int want = en ? atomic_read(&uv_desired[dom]) : 0;
			int last = atomic_read(&uv_sent[dom]);

			if (want == last) {
				stable[dom] = 0;
				cand[dom] = want;
				continue;
			}
			if (!en) {
				/* screen off: drive offsets back to stock immediately */
				if (cool[dom] > 0) {
					cool[dom]--;
					continue;
				}
				if (uv_send_ipi(dom, 0) == 0) {
					atomic_set(&uv_sent[dom], 0);
					ipi_sends++;
					stable[dom] = 0;
					cand[dom] = 0;
					pr_info("z8_uv_hook: dom=%d off=0 (screen-off)\n", dom);
				} else {
					ipi_errors++;
					cool[dom] = 2;
				}
				continue;
			}
			if (want == cand[dom]) {
				if (stable[dom] < 1000)
					stable[dom]++;
			} else {
				cand[dom] = want;
				stable[dom] = 1;
			}
			if (cool[dom] > 0) {
				cool[dom]--;
				continue;
			}
			/* Debounce: same band must hold 10 ticks (~20ms) */
			if (stable[dom] < 10)
				continue;
			if (uv_send_ipi(dom, want) == 0) {
				atomic_set(&uv_sent[dom], want);
				ipi_sends++;
				stable[dom] = 0;
				pr_info("z8_uv_hook: dom=%d off=%d\n", dom, want);
			} else {
				ipi_errors++;
				cool[dom] = 15;
			}
		}
		/* screen off: 500ms poll (2 wakeups/s); awake: 2ms */
		msleep(en ? 2 : 500);
	}
	return 0;
}

static int uv_pre_handler(struct kprobe *p, struct pt_regs *regs)
{
	struct cpufreq_policy *policy;
	unsigned int target;
	int cpu, dom, off;

	if (!regs)
		return 0;
	hook_calls++;
	policy = (struct cpufreq_policy *)regs->regs[0];
	target = (unsigned int)regs->regs[1];
	if (!policy)
		return 0;
	cpu = (int)policy->cpu;
	if (cpu < 0 || cpu > 7)
		return 0;
	if (cpu <= 3)
		dom = 0;
	else if (cpu <= 6)
		dom = 1;
	else
		dom = 2;
	off = pick_off(bands_for_dom(dom), target);
	if (atomic_read(&uv_desired[dom]) == off)
		return 0;
	atomic_set(&uv_desired[dom], off);
	return 0;
}

static const char * const uv_probe_syms[] = {
	"__cpufreq_driver_target",
	"cpufreq_driver_fast_switch",
	"cpufreq_driver_target",
};
#define UV_NPROBES ((int)(sizeof(uv_probe_syms) / sizeof(uv_probe_syms[0])))
static struct kprobe uv_kps[UV_NPROBES];
static int uv_nkp;

static int __init uv_init(void)
{
	int i, ret, ok = 0;

	for (i = 0; i < 3; i++) {
		atomic_set(&uv_desired[i], 0x7fffffff);
		atomic_set(&uv_sent[i], 0x7fffffff);
	}
	uv_task = kthread_create(uv_thread, NULL, "z8_uv_hook");
	if (IS_ERR(uv_task)) {
		ret = PTR_ERR(uv_task);
		uv_task = NULL;
		return ret;
	}
	wake_up_process(uv_task);

	for (i = 0; i < UV_NPROBES; i++) {
		memset(&uv_kps[i], 0, sizeof(uv_kps[i]));
		uv_kps[i].symbol_name = uv_probe_syms[i];
		uv_kps[i].pre_handler = uv_pre_handler;
		ret = register_kprobe(&uv_kps[i]);
		if (ret == 0) {
			ok++;
			pr_info("z8_uv_hook: probe %s ok\n", uv_probe_syms[i]);
		} else {
			pr_info("z8_uv_hook: probe %s failed %d\n", uv_probe_syms[i], ret);
		}
	}
	if (!ok) {
		pr_info("z8_uv_hook: no probe registered, giving up\n");
		if (uv_task) {
			kthread_stop(uv_task);
			uv_task = NULL;
		}
		return -ENOENT;
	}
	uv_nkp = ok;
	pr_info("z8_uv_hook: ready probes=%d\n", ok);
	return 0;
}

static void __exit uv_exit(void)
{
	int i;

	for (i = 0; i < uv_nkp; i++)
		if (uv_kps[i].pre_handler)
			unregister_kprobe(&uv_kps[i]);
	if (uv_task) {
		kthread_stop(uv_task);
		uv_task = NULL;
	}
	/* best-effort: clear offsets so nothing lingers after unload */
	for (i = 0; i < 3; i++)
		uv_send_ipi(i, 0);
	pr_info("z8_uv_hook: unloaded\n");
}

module_init(uv_init);
module_exit(uv_exit);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Z8 Live UV kernel-side cpufreq band -> EEM offset hook");
MODULE_AUTHOR("清茶萝卜");

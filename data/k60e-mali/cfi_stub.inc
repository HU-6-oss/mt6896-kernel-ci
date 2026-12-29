
#ifdef CONFIG_CFI_CLANG
/* CFI shadow indexes modules by __cfi_check page; must be page aligned. */
void __cfi_check(uint64_t id, void *ptr, void *diag)
	__attribute__((aligned(PAGE_SIZE)));
void __cfi_check(uint64_t id, void *ptr, void *diag)
{
}
#endif

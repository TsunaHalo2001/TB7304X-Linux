// SPDX-License-Identifier: MIT
/*
 * Make the overlay layer the bootloader leaves on screen fully transparent. Display registers
 * are left alone, so the panel never underflows. No libc: this only needs the kernel's cross
 * compiler, and uses volatile 32-bit stores because memset's DC ZVA faults on /dev/mem mappings.
 */
#define OVERLAY_BASE	0x7fa10000UL
#define OVERLAY_BYTES	(2400UL * 1024)

static long sys(long nr, long a, long b, long c, long d, long e, long f)
{
	register long x8 __asm__("x8") = nr;
	register long x0 __asm__("x0") = a;
	register long x1 __asm__("x1") = b;
	register long x2 __asm__("x2") = c;
	register long x3 __asm__("x3") = d;
	register long x4 __asm__("x4") = e;
	register long x5 __asm__("x5") = f;

	__asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5)
			 : "memory");
	return x0;
}

void _start(void)
{
	/* openat(AT_FDCWD, "/dev/mem", O_RDWR | O_SYNC) */
	long fd = sys(56, -100, (long)"/dev/mem", 0x101002, 0, 0, 0);
	/* mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, base) */
	long map = fd < 0 ? -1 : sys(222, 0, OVERLAY_BYTES, 3, 1, fd, OVERLAY_BASE);
	long failed = map < 0 && map > -4096;

	if (fd >= 0 && !failed) {
		volatile unsigned int *p = (volatile unsigned int *)map;
		unsigned long i;

		for (i = 0; i < OVERLAY_BYTES / 4; i++)
			p[i] = 0;
	}
	sys(93, fd < 0 || failed, 0, 0, 0, 0, 0);	/* exit */
	__builtin_unreachable();
}

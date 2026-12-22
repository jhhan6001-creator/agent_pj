"""Core PR 3: Track 2 — 오픈 라이선스 arm-none-eabi-gcc GD32F310 미러 빌더.

IAR 9.2 가 없는 환경에서 같은 User/ C 소스를 GCC 로 컴파일해 .elf/.hex/.bin 을 만든다.
산출물과 배지는 항상 "arm_none_eabi_gcc_open" 으로 표시하고 IAR 성공으로 위장하지 않는다(TC01).
벤더 startup_gd32f3x0.s 가 프로젝트에 없으면 코어 예외 벡터만 가진 최소 startup 을 생성하고 그 사실을 기록한다.
"""
from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path
from typing import Optional

from .fw_verifier import load_catalog, part_info
from .iar_assembler import (_publish, map_delta, new_run_id, parse_gnu_size, pin_gate,
                            prepare_isolated_copy)

TOOLCHAIN = "arm_none_eabi_gcc_open"
GCC_BADGE = "오픈라이선스 ARM GCC 빌드 (.hex) · IAR 링크 미확인 · 실기 미검증"
DEFINE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(=[A-Za-z0-9_.]+)?$")
INCLUDE_DIRS = ("User", "CMSIS/Core/Include", "CMSIS/GD/GD32F3x0/Include", "GD32F3x0_standard_peripheral/Include")
PERIPH_SRC = "GD32F3x0_standard_peripheral/Source"

MIN_STARTUP = """\
/* RD-AX 생성 최소 startup: 코어 예외 벡터 16개만 포함한다. 주변장치 IRQ 벡터는 벤더 startup_gd32f3x0.s 로 대체해야 한다. */
#include <stdint.h>
extern uint32_t _sidata, _sdata, _edata, _sbss, _ebss, _estack;
int main(void);
void Reset_Handler(void) __attribute__((optimize("no-tree-loop-distribute-patterns")));
void Default_Handler(void);
void Default_Handler(void) { for (;;) { } }
void NMI_Handler(void) __attribute__((weak, alias("Default_Handler")));
void HardFault_Handler(void) __attribute__((weak, alias("Default_Handler")));
void MemManage_Handler(void) __attribute__((weak, alias("Default_Handler")));
void BusFault_Handler(void) __attribute__((weak, alias("Default_Handler")));
void UsageFault_Handler(void) __attribute__((weak, alias("Default_Handler")));
void SVC_Handler(void) __attribute__((weak, alias("Default_Handler")));
void DebugMon_Handler(void) __attribute__((weak, alias("Default_Handler")));
void PendSV_Handler(void) __attribute__((weak, alias("Default_Handler")));
void SysTick_Handler(void) __attribute__((weak, alias("Default_Handler")));
void Reset_Handler(void)
{
    uint32_t *src = &_sidata, *dst = &_sdata;
    while (dst < &_edata) { *dst++ = *src++; }
    for (dst = &_sbss; dst < &_ebss; ) { *dst++ = 0u; }
    (void)main();
    for (;;) { }
}
__attribute__((section(".isr_vector"), used))
void (* const rdax_vectors[16])(void) = {
    (void (*)(void))(&_estack), Reset_Handler, NMI_Handler, HardFault_Handler, MemManage_Handler,
    BusFault_Handler, UsageFault_Handler, 0, 0, 0, 0, SVC_Handler, DebugMon_Handler, 0, PendSV_Handler,
    SysTick_Handler
};
"""


def linker_script(part: str) -> str:
    info = part_info(part)
    if not info:
        raise ValueError(f"카탈로그에 없는 형번: {part}")
    cat = load_catalog()
    return f"""/* RD-AX 생성: {info['part']} ({info['package']}) — Flash {info['flash_kb']}K, SRAM {info['ram_kb']}K */
ENTRY(Reset_Handler)
MEMORY
{{
  FLASH (rx)  : ORIGIN = {cat['flash_origin']}, LENGTH = {info['flash_kb']}K
  RAM   (rwx) : ORIGIN = {cat['ram_origin']}, LENGTH = {info['ram_kb']}K
}}
_estack = ORIGIN(RAM) + LENGTH(RAM);
SECTIONS
{{
  .isr_vector : {{ KEEP(*(.isr_vector)) }} > FLASH
  .text : {{ *(.text*) *(.rodata*) . = ALIGN(4); }} > FLASH
  .ARM.exidx : {{ *(.ARM.exidx*) }} > FLASH
  _sidata = LOADADDR(.data);
  .data : {{ _sdata = .; *(.data*) . = ALIGN(4); _edata = .; }} > RAM AT > FLASH
  .bss (NOLOAD) : {{ _sbss = .; *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; }} > RAM
}}
"""


def _has_newlib(gcc: str) -> bool:
    try:
        out = subprocess.run([gcc, "-mcpu=cortex-m4", "-mthumb", "-print-file-name=libc_nano.a"],
                             capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return False
    return bool(out) and Path(out).is_absolute() and Path(out).is_file()


def build_gcc(project_dir: Path, *, manager, mcu_part: str, pin_states: dict[str, str], out_dir: Path,
              defines: list[str] | None = None, baseline: Optional[dict] = None, run_id: str | None = None,
              timeout_s: float = 300.0, pins_verified: Optional[bool] = None, work_base: Path | None = None) -> dict:
    """pins_verified 를 주면 REQ-07 전용 잠금 대신 호출부가 확인한 보드 전체 핀 확정 여부로 잠근다(4.23.0 검증 빌드)."""
    if pins_verified is None:
        gate = pin_gate(mcu_part, pin_states)
    elif not pins_verified or not part_info(mcu_part):
        gate = {"status": "blocked_unconfirmed_pin", "missing": ["pins"] if pins_verified is False else ["mcu_part"],
                "message": "핀 · 극성 · 형번이 모두 확인되지 않아 대상 빌드를 막았습니다.", "deployable": False}
    else:
        gate = None
    if gate:
        return {**gate, "toolchain": TOOLCHAIN}
    req = manager.require("arm_none_eabi_gcc")
    if req["status"] != "ok":
        return {**req, "toolchain": TOOLCHAIN, "deployable": False}
    tools = req["paths"]
    bad = [d for d in defines or [] if not DEFINE_RE.match(d)]
    if bad:
        return {"status": "build_failed", "code": "BAD_DEFINE", "detail": bad, "toolchain": TOOLCHAIN, "deployable": False}
    rid = run_id or new_run_id()
    work, removed = prepare_isolated_copy(Path(project_dir), rid, work_base)
    build = work / "build_gcc"
    build.mkdir()
    sources = sorted((work / "User").rglob("*.c")) if (work / "User").is_dir() else []
    if not sources:
        return {"status": "build_failed", "code": "NO_SOURCES", "toolchain": TOOLCHAIN, "deployable": False,
                "stale_removed": removed}
    if (work / PERIPH_SRC).is_dir():
        sources += sorted((work / PERIPH_SRC).glob("*.c"))
    vendor_startup = sorted(work.rglob("startup_gd32f3x0.s")) + sorted(work.rglob("startup_gd32f3x0.S"))
    if vendor_startup:
        startup, startup_kind = vendor_startup[0], "vendor"
    else:
        startup = build / "rdax_startup.c"
        startup.write_text(MIN_STARTUP, encoding="utf-8")
        startup_kind = "rdax_minimal_core_vectors_only"
    ld = build / f"{mcu_part.lower()}.ld"
    ld.write_text(linker_script(mcu_part), encoding="utf-8")
    cat = load_catalog()
    cflags = [*cat["gcc_flags"], "-O2", "-std=c99", "-Wall", "-Werror", "-ffunction-sections", "-fdata-sections",
              *[f"-D{d}" for d in defines or []]]
    for inc in INCLUDE_DIRS:
        if (work / inc).is_dir():
            cflags += ["-I", str(work / inc)]
    elf, hexf, binf, mapf = build / "firmware.elf", build / "firmware.hex", build / "firmware.bin", build / "firmware.map"
    newlib = _has_newlib(tools["gcc"])
    libs = ["--specs=nano.specs", "--specs=nosys.specs"] if newlib else ["-nostdlib", "-lgcc"]
    if not newlib:
        cflags.append("-fno-tree-loop-distribute-patterns")  # libc 없는 링크: memcpy/memset 자동 호출 방지
    cmd = [tools["gcc"], *cflags, "-nostartfiles", "-Wl,--gc-sections", f"-Wl,-Map={mapf}", "-T", str(ld),
           *[str(s) for s in sources], str(startup), "-o", str(elf), *libs]
    t0 = time.perf_counter()
    comp = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, cwd=str(work))
    log = (comp.stdout or "") + (comp.stderr or "")
    if comp.returncode != 0 or not elf.is_file():
        return {"status": "build_failed", "code": "GCC_BUILD_FAILED", "toolchain": TOOLCHAIN, "deployable": False,
                "log_tail": log[-3000:], "stale_removed": removed, "run_id": rid}
    for args in (["-O", "ihex", str(elf), str(hexf)], ["-O", "binary", str(elf), str(binf)]):
        conv = subprocess.run([tools["objcopy"], *args], capture_output=True, text=True, timeout=60)
        if conv.returncode != 0:
            return {"status": "build_failed", "code": "OBJCOPY_FAILED", "toolchain": TOOLCHAIN, "deployable": False,
                    "log_tail": conv.stderr[-2000:], "run_id": rid}
    size = subprocess.run([tools["size"], "--format=berkeley", str(elf)], capture_output=True, text=True, timeout=60)
    mem = parse_gnu_size(size.stdout)
    mem["warnings"] = len(re.findall(r"warning:", log))
    handlers: list[str] = []
    if tools.get("nm"):
        nm = subprocess.run([tools["nm"], "--defined-only", str(elf)], capture_output=True, text=True, timeout=60)
        handlers = sorted({ln.split()[-1] for ln in nm.stdout.splitlines()
                           if ln.split() and ln.split()[-1].endswith("_Handler")})
    info = part_info(mcu_part)
    fits = mem.get("parsed") and mem["flash_bytes"] <= info["flash_kb"] * 1024 and mem["ram_bytes"] <= info["ram_kb"] * 1024
    published = _publish({"hex": hexf, "bin": binf, "elf": elf, "map": mapf}, Path(out_dir) / rid)
    return {"status": "built", "toolchain": TOOLCHAIN, "verification_badge": GCC_BADGE, "run_id": rid,
            "mcu_part": info["part"], "startup": startup_kind,
            "hex_sha256": published["hex"]["sha256"], "elf_sha256": published["elf"]["sha256"],
            "bin_sha256": published["bin"]["sha256"], "flash_bytes": mem.get("flash_bytes"),
            "ram_bytes": mem.get("ram_bytes"), "memory_fits": bool(fits), "memory": mem, "handlers": handlers,
            **map_delta(mem, baseline), "artifacts": published, "stale_removed": removed,
            "elapsed_s": round(time.perf_counter() - t0, 2), "deployable": True, "iar_link_verified": False,
            "bench_verified": False}


def self_test(manager, out_dir: Path, mcu_part: str = "GD32F310C8T6") -> dict:
    """[점검] 버튼: 합성 최소 소스로 링크 · .hex 생성까지 확인한다(실기 펌웨어 아님)."""
    import tempfile

    from .fw_verifier import generate_safety_interlock

    tmp = Path(tempfile.mkdtemp(prefix="rdax_selftest_")) / "SelfTest_RevX"
    (tmp / "User").mkdir(parents=True)
    for rel, text in generate_safety_interlock().items():
        (tmp / rel).write_text(text, encoding="utf-8")
    (tmp / "User" / "main.c").write_text(SELFTEST_MAIN, encoding="utf-8")
    verified = {"SIG-CHG-PRESENT.pin": "verified", "SIG-CHG-PRESENT.asserted_level": "verified", "mcu_part": "verified"}
    res = build_gcc(tmp, manager=manager, mcu_part=mcu_part, pin_states=verified, out_dir=out_dir)
    res["self_test"] = True
    res["note"] = "합성 점검 소스(핀 확정 가정)로 만든 결과이며 배포 대상이 아닙니다."
    res["deployable"] = False
    return res


SELFTEST_MAIN = """\
#include "safety_interlock.h"
volatile si_inputs_t selftest_inputs;
volatile uint8_t selftest_drive;
int main(void)
{
    si_state_t s;
    si_init(&s, 3u);
    for (;;) {
        si_inputs_t in = selftest_inputs;
        si_step(&s, &in);
        selftest_drive = s.drive;
    }
}
"""

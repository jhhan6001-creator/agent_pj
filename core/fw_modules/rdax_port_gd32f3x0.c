/* RD-AX 기본 포트 모듈 gd32f3x0 1 (ADR 073): GPIO 와 SysTick 레지스터만 쓴다. 제조사 라이브러리는 필요 없다.
 * 주소는 GD32F3x0 사용자 설명서의 RCU · GPIO 표를 옮긴 값이다. 실보드에서 확인하기 전까지 「실보드 확인 전」으로 표시한다.
 * 클록: 보드 묶음의 system 파일이 SystemCoreClock 을 정의하면 그 값을, 없으면 리셋 직후 내부 8MHz 를 쓴다. */
#include <stdint.h>
#include "rdax_port.h"
#include "rdax_rules.h"

#define RDAX_REG(a) (*(volatile uint32_t *)(a))
#define RCU_AHBEN RDAX_REG(0x40021014u)
#define GPIO_PORT(p) (0x48000000u + 0x400u * (uint32_t)(p))
#define GPIO_CTL(p) RDAX_REG(GPIO_PORT(p) + 0x00u)
#define GPIO_OMODE(p) RDAX_REG(GPIO_PORT(p) + 0x04u)
#define GPIO_PUD(p) RDAX_REG(GPIO_PORT(p) + 0x0Cu)
#define GPIO_ISTAT(p) RDAX_REG(GPIO_PORT(p) + 0x10u)
#define GPIO_BOP(p) RDAX_REG(GPIO_PORT(p) + 0x18u)
#define SYST_CSR RDAX_REG(0xE000E010u)
#define SYST_RVR RDAX_REG(0xE000E014u)
#define SYST_CVR RDAX_REG(0xE000E018u)
#ifndef RDAX_CORE_HZ
#define RDAX_CORE_HZ 8000000u
#endif

extern uint32_t SystemCoreClock __attribute__((weak));
static volatile uint32_t rdax_ticks;

void SysTick_Handler(void);
void SysTick_Handler(void)
{
    rdax_ticks++;
}

static void drive(const rdax_pin_t *p, uint8_t high)
{
    GPIO_BOP(p->port) = high ? (1u << p->pin) : (1u << (p->pin + 16u));
}

void rdax_port_init(void)
{
    uint8_t i;
    uint32_t hz = (&SystemCoreClock != 0) ? SystemCoreClock : RDAX_CORE_HZ;
    for (i = 0u; i < rdax_pin_count; i++) {
        const rdax_pin_t *p = &rdax_pins[i];
        uint32_t two = 3u << (2u * p->pin);
        RCU_AHBEN |= 1u << (17u + p->port);
        if (p->output) {
            drive(p, rdax_level(i, 0u));             /* 출력으로 바꾸기 전에 꺼진 레벨부터 */
            GPIO_OMODE(p->port) &= ~(1u << p->pin);   /* 푸시풀 */
            GPIO_CTL(p->port) = (GPIO_CTL(p->port) & ~two) | (1u << (2u * p->pin));
        } else {
            GPIO_CTL(p->port) &= ~two;
            GPIO_PUD(p->port) = (GPIO_PUD(p->port) & ~two) | ((uint32_t)p->pull << (2u * p->pin));
        }
    }
    if (hz < 1000u) {
        hz = RDAX_CORE_HZ;
    }
    SYST_RVR = hz / 1000u - 1u;
    SYST_CVR = 0u;
    SYST_CSR = 7u;  /* 코어 클록 · 인터럽트 · 시작 */
}

uint32_t rdax_port_millis(void)
{
    return rdax_ticks;
}

void rdax_port_read(uint8_t *raw)
{
    uint8_t i;
    for (i = 0u; i < rdax_pin_count; i++) {
        const rdax_pin_t *p = &rdax_pins[i];
        raw[i] = p->output ? 0u : (uint8_t)((GPIO_ISTAT(p->port) >> p->pin) & 1u);
    }
}

void rdax_port_write(const uint8_t *on)
{
    uint8_t i;
    for (i = 0u; i < rdax_pin_count; i++) {
        if (rdax_pins[i].output) {
            drive(&rdax_pins[i], rdax_level(i, on[i]));
        }
    }
}

/* RD-AX 기본 모듈 rules 1 (Engine 4.20.0, ADR 073): 입력 흔들림 거르기 · 누름 시간 · 출력 규칙.
 * 순수 C99 이며 MCU 헤더를 쓰지 않는다. 보드마다 바뀌는 값은 rdax_config.c(조건표에서 생성)에만 있다. */
#ifndef RDAX_RULES_H
#define RDAX_RULES_H
#include <stdint.h>

#define RDAX_MAX_PINS 16u
#define RDAX_MAX_RULES 8u

#define RDAX_ACT_PULSE 0u   /* 켜고 정해진 시간 뒤 끔 */
#define RDAX_ACT_ON 1u
#define RDAX_ACT_OFF 2u
#define RDAX_ACT_TOGGLE 3u

#define RDAX_AFTER_WAIT 0u   /* 동작 뒤에도 누르고 있으면 뗄 때까지 기다림 */
#define RDAX_AFTER_REPEAT 1u /* 누르고 있으면 기준 시간마다 다시 동작 */

#define RDAX_PULL_NONE 0u
#define RDAX_PULL_UP 1u
#define RDAX_PULL_DOWN 2u

typedef struct {
    uint8_t port;        /* 0=A 1=B 2=C 3=D 5=F */
    uint8_t pin;         /* 0..15 */
    uint8_t active_high; /* 1: High 가 눌림 · 켜짐 */
    uint8_t output;      /* 1: 출력 */
    uint8_t pull;        /* 입력 내부 저항 */
} rdax_pin_t;

typedef struct {
    uint8_t in;      /* rdax_pins 의 번호 */
    uint8_t out;
    uint8_t action;
    uint8_t after;
    uint32_t hold_ms;
    uint32_t on_ms;
} rdax_rule_t;

extern const rdax_pin_t rdax_pins[];
extern const uint8_t rdax_pin_count;
extern const rdax_rule_t rdax_rules[];
extern const uint8_t rdax_rule_count;
extern const uint32_t rdax_debounce_ms;

/* 전원 투입 · 리셋. 모든 출력을 끈 값으로 두고, 입력이 뗀 상태로 확인될 때까지 동작하지 않는다. */
void rdax_rules_init(uint32_t now_ms);
/* 1ms 마다 한 번. raw: 핀 번호 순서의 실제 레벨(0/1). on: 핀 번호 순서의 켬 여부(논리값). */
void rdax_rules_step(uint32_t now_ms, const uint8_t *raw, uint8_t *on);
/* 논리값(켬 · 눌림) → 실제 레벨 */
uint8_t rdax_level(uint8_t pin, uint8_t on);
#endif

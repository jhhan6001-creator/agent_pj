/* RD-AX 기본 모듈 rules 1 (ADR 073). 조건표로 바뀌는 값은 없다. 고치면 모듈 판을 올리고 필수 시험을 다시 통과해야 한다. */
#include "rdax_rules.h"

enum { ST_BOOT = 0, ST_IDLE = 1, ST_TIMING = 2, ST_ON = 3, ST_WAIT = 4 };

static uint8_t stable[RDAX_MAX_PINS];  /* 확정한 논리값(눌림=1) */
static uint8_t moving[RDAX_MAX_PINS];  /* 확정값과 다른 값이 이어지는 중 */
static uint32_t since[RDAX_MAX_PINS];  /* 다른 값이 처음 보인 시각 */
static uint8_t level[RDAX_MAX_PINS];   /* 출력 논리값 */
static uint8_t state[RDAX_MAX_RULES];
static uint32_t mark[RDAX_MAX_RULES];  /* 시간 측정: 눌림 확정 시각 · 점등: 끌 시각 */

uint8_t rdax_level(uint8_t pin, uint8_t on)
{
    return (uint8_t)(rdax_pins[pin].active_high ? (on != 0u) : (on == 0u));
}

static uint8_t logical(uint8_t pin, uint8_t raw)
{
    return (uint8_t)(rdax_pins[pin].active_high ? (raw != 0u) : (raw == 0u));
}

void rdax_rules_init(uint32_t now_ms)
{
    uint8_t i;
    for (i = 0u; i < RDAX_MAX_PINS; i++) {
        stable[i] = 1u;  /* 눌린 것으로 두어, 뗀 상태가 확인돼야 규칙이 시작된다 */
        moving[i] = 0u;
        since[i] = now_ms;
        level[i] = 0u;
    }
    for (i = 0u; i < RDAX_MAX_RULES; i++) {
        state[i] = ST_BOOT;
        mark[i] = now_ms;
    }
}

static void settle(uint8_t r, uint32_t now_ms, uint8_t held)
{
    if (!held) {
        state[r] = ST_IDLE;
    } else if (rdax_rules[r].after == RDAX_AFTER_REPEAT) {
        state[r] = ST_TIMING;
        mark[r] = now_ms;
    } else {
        state[r] = ST_WAIT;
    }
}

static void fire(uint8_t r, uint32_t now_ms, uint8_t held)
{
    const rdax_rule_t *u = &rdax_rules[r];
    if (u->action == RDAX_ACT_PULSE) {
        level[u->out] = 1u;
        state[r] = ST_ON;
        mark[r] = now_ms + u->on_ms;
        return;
    }
    if (u->action == RDAX_ACT_ON) {
        level[u->out] = 1u;
    } else if (u->action == RDAX_ACT_OFF) {
        level[u->out] = 0u;
    } else {
        level[u->out] = (uint8_t)(level[u->out] ^ 1u);
    }
    settle(r, now_ms, held);
}

void rdax_rules_step(uint32_t now_ms, const uint8_t *raw, uint8_t *on)
{
    uint8_t pressed[RDAX_MAX_PINS];
    uint8_t released[RDAX_MAX_PINS];
    uint8_t i;
    for (i = 0u; i < rdax_pin_count && i < RDAX_MAX_PINS; i++) {
        uint8_t v;
        pressed[i] = 0u;
        released[i] = 0u;
        if (rdax_pins[i].output) {
            continue;
        }
        v = logical(i, raw[i]);
        if (v == stable[i]) {
            moving[i] = 0u;
            continue;
        }
        if (!moving[i]) {
            moving[i] = 1u;
            since[i] = now_ms;
        }
        if ((uint32_t)(now_ms - since[i]) >= rdax_debounce_ms) {
            stable[i] = v;
            moving[i] = 0u;
            if (v) {
                pressed[i] = 1u;
            } else {
                released[i] = 1u;
            }
        }
    }
    for (i = 0u; i < rdax_rule_count && i < RDAX_MAX_RULES; i++) {
        const rdax_rule_t *u = &rdax_rules[i];
        uint8_t held = stable[u->in];
        if (state[i] == ST_IDLE && pressed[u->in]) {
            state[i] = ST_TIMING;
            mark[i] = now_ms;
        }
        if (state[i] == ST_TIMING) {
            /* 기준 시간에 닿은 틱에 해제가 확정돼도 한 번 동작한다(「이상」 조건) */
            if ((held || released[u->in]) && (uint32_t)(now_ms - mark[i]) >= u->hold_ms) {
                fire(i, now_ms, held);
            } else if (!held) {
                state[i] = ST_IDLE;
            }
        } else if (state[i] == ST_ON) {
            if ((int32_t)(now_ms - mark[i]) >= 0) {
                level[u->out] = 0u;
                settle(i, now_ms, held);
            }
        } else if ((state[i] == ST_BOOT || state[i] == ST_WAIT) && !held) {
            state[i] = ST_IDLE;
        }
    }
    for (i = 0u; i < rdax_pin_count && i < RDAX_MAX_PINS; i++) {
        on[i] = rdax_pins[i].output ? level[i] : 0u;
    }
}

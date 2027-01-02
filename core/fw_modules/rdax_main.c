/* RD-AX 기본 모듈 main 1 (ADR 073): 포트 시작 → 규칙 시작 → 1ms 마다 읽기 · 규칙 · 쓰기. */
#include "rdax_port.h"
#include "rdax_rules.h"

int main(void)
{
    uint8_t raw[RDAX_MAX_PINS] = {0u};
    uint8_t on[RDAX_MAX_PINS] = {0u};
    uint32_t last;
    rdax_port_init();
    last = rdax_port_millis();
    rdax_rules_init(last);
    rdax_port_read(raw);
    rdax_rules_step(last, raw, on);
    rdax_port_write(on);
    for (;;) {
        uint32_t now = rdax_port_millis();
        if (now == last) {
            continue;
        }
        rdax_port_read(raw);
        while (last != now) {
            last++;
            rdax_rules_step(last, raw, on);
        }
        rdax_port_write(on);
    }
}

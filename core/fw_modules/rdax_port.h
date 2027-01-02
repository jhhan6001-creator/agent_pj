/* RD-AX 포트 약속 (ADR 073): 보드 묶음의 User/rdax_port.c 가 있으면 그것을, 없으면 RD-AX 기본 포트 모듈을 쓴다. */
#ifndef RDAX_PORT_H
#define RDAX_PORT_H
#include <stdint.h>

void rdax_port_init(void);                 /* 1ms 시간 기준 시작, 출력은 꺼진 레벨을 먼저 쓴 뒤 출력으로 바꾼다 */
uint32_t rdax_port_millis(void);
void rdax_port_read(uint8_t *raw);         /* 입력 핀의 실제 레벨 */
void rdax_port_write(const uint8_t *on);   /* 출력 핀의 논리값 → 실제 레벨 */
#endif

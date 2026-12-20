"""실무 준비 수준. 서버 검증 기록만 사용하고 첫 미충족 단계에서 멈춘다."""
GATES = {
    "hw": (("blocks",), ("parts", "pins", "nets", "V1", "V2a"),
           ("V4", "V5"), ("erc", "pcb_drc", "step"), ("lab_judge",)),
    "fw": tuple((k,) for k in ("source_ready", "pin_csp_ok", "host_bmc_passed",
                               "target_link_hex_ok", "bench_verified")),
    "me": (("envelope",), ("geometry", "M1", "M2"), ("M3", "M4", "M6", "pcb_fit"),
           ("export", "assembly"), ("dimensions", "temperature")),
    "research": (("claims",), ("sources",), ("anchors",), ("counter_review", "lead_approval"), ("decision",)),
}
LABELS = dict(blocks="블록 구성", parts="부품 확정", pins="핀 확정", nets="넷 확정",
              V4="SPICE 실측 대조", V5="조달 확인", source_ready="소스 준비", pin_csp_ok="핀 검증",
              host_bmc_passed="호스트 BMC", target_link_hex_ok="타깃 HEX 빌드", bench_verified="벤치 검증",
              envelope="외형 범위", geometry="형상 생성", pcb_fit="PCB 정합", export="출력 파일", assembly="조립 검사",
              claims="주장 정리", sources="출처", anchors="근거 일치율 80%", counter_review="반증 검토",
              lead_approval="팀장 승인", decision="의사결정 기록", lab_judge="실기 측정", dimensions="치수", temperature="온도")


def readiness(role, evidence):
    gates = GATES.get("research" if role in ("business", "prd") else role)
    if not gates:
        return None
    for index, gate in enumerate(gates):
        if index == 2 and evidence.get("estimate", True) is not False:
            return {"level": index, "next": "추정 가정 해소 및 확인"}
        for key in gate:
            value = evidence.get(key)
            ok = value is True or value in ("pass", "passed", "PASS")
            if key == "anchors":
                rows = evidence.get("anchor_results", [])
                ok = isinstance(rows, list) and rows and rows.count("match") * 5 >= 4 * len(rows)
            if key == "target_link_hex_ok":
                ok = ok or value in ("iar", "gcc", "arm-none-eabi-gcc", "IAR")
            if not ok:
                return {"level": index, "next": LABELS.get(key, key) + " 필요"}
    return {"level": 5, "next": ""}

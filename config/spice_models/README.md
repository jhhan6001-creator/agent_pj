# 사내 모델 반입
라이선스와 공급사·개정판·측정 범위를 담당자가 확인한다. 모델 파일은 저장소에 커밋하지 않는다. 운영자가 이 폴더에 경로 구분자 없는 이름의 UTF-8 NAME.lib를 두고 approved.json에 다음 형태로 등록한다.

    {"NAME":{"sha256":"<승인한 모델 파일의 64자리 SHA256>","pins":["3","1","2"]}}

NAME은 .SUBCKT 이름이다. pins는 하위 회로 인자 순서대로 적은 KiCad 기호 핀 번호다. 지시문은 .SUBCKT, .ENDS, .MODEL, .PARAM, .FUNC만 허용한다. 모델은 배포 ZIP에 넣지 않는다. PSpice 변환이 필요한 모델은 관리자가 호환성 시험 후 ngspice용으로 별도 승인한다. 사용자 .spiceinit을 읽지 않는다.

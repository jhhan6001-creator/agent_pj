# 002 Platform과 Engine 버전 분리

단일 버전만으로는 UX 수정과 엔진 품질 변화를 구분하기 어렵다. Platform 1.0.1과 Engine 2.0.0을 분리 기준점으로 채택했다. [원본](../../core/versions.toml)에서 두 버전을 관리하고 기존 API version은 Platform으로 유지한다. 등록 시점 정보는 과거 데이터에 소급하지 않는다. 독립 배포나 API 호환성 계약이 필요해지면 [정책](../VERSION_POLICY.md)을 재검토한다.

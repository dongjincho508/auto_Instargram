# 2026-W50 제작 결과

| 슬롯 | 앱 | 훅 | 훅 점수 | 훅 길이(초) | 길이(초) | 상태 | 실패 사유 |
|---|---|---|---|---|---|---|---|
| 0 mon | drugalert | 세 번 중 한 번 깜빡 | 100 | 3.0 | 26.6 | failed | 녹화 실패: Command '['maestro', 'test', 'scenarios/android/drugalert/scan_prescription.yaml']' returned non-zero exit status 1. |
| 1 tue | pickit | 점심 고민 10분, 그만 | 100 | 3.6 | 27.9 | failed | 녹화 실패: Page.click: Timeout 30000ms exceeded. Call log: - waiting for locator(".option:has-text(\"점심\")") |
| 2 wed | drugalert | 복용법, 아직 손으로 적나요? | 80 | 3.4 | 24.4 | failed | 녹화 실패: Command '['maestro', 'test', 'scenarios/android/drugalert/scan_prescription.yaml']' returned non-zero exit status 1. |
| 3 thu | pickit | 매번 아무거나, 그리고 침묵 | 80 | 2.7 | 26.5 | failed | 녹화 실패: Page.click: Timeout 30000ms exceeded. Call log: - waiting for locator(".option:has-text(\"점심\")") |
| 4 fri | drugalert | 아침 약, 먹었나? | 80 | 3.2 | 28.4 | failed | 녹화 실패: Command '['maestro', 'test', 'scenarios/android/drugalert/scan_prescription.yaml']' returned non-zero exit status 1. |

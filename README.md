# UF-200 Mock Server

UF-200 UHF RFID 리더 연동을 테스트하기 위한 **목(mock) 서버**입니다.
실제 운영 서버를 붙이기 전에, 리더가 호출하는 엔드포인트를 그대로 받아
요청을 로그로 확인하고 응답(설정값)을 원하는 대로 내려줄 수 있습니다.

- **의존성 없음** — Python 3 표준 라이브러리만 사용
- 리더가 호출하는 6개 엔드포인트 지원: `/config` `/login` `/alive` `/firmware` `/error` `/tags`
- 요청/응답을 사람이 보기 쉬운 로그로 출력
- 응답으로 설정값(동작 모드·주기·볼륨·등하원 구간 등)과 1회성 명령(재부팅/서버변경)을 내려줄 수 있음

> **요청별(엔드포인트별) 응답 예시와 필드 설명은 [RESPONSES.md](RESPONSES.md) 참고** —
> 각 요청이 언제 오는지, 서버가 어떻게 응답해야 하는지 정리되어 있습니다.

---

## 요구사항

- Python 3.7+

## 실행

```bash
python3 mock_server.py                      # 0.0.0.0:8080 (HTTP)
python3 mock_server.py --port 9000
python3 mock_server.py --mode immediate      # 즉시 전송 모드로 원격 전환
python3 mock_server.py --attendance "08:30-09:30" "15:00-16:30"   # 등하원 구간 내려줌
python3 mock_server.py --first 3 --repeat 300 --volume 5
python3 mock_server.py --send-time           # 로그인/alive 응답에 server_time 포함
python3 mock_server.py --cert server.pem     # HTTPS 로 기동(자체서명 인증서)
python3 mock_server.py --control ctrl.json   # 제어 파일로 실시간 명령 주입
```

### 주요 옵션

| 옵션 | 설명 |
|---|---|
| `--host` / `--port` | 바인드 주소 / 포트 (기본 `0.0.0.0:8080`) |
| `--keepalive` | `keepalive_interval` 초 (기본 600) |
| `--first` / `--repeat` | `tag_report_interval.first_seen` / `repeat_seen` 초 |
| `--mode` | `tag_report_mode` 원격 전환 (`attendance` / `immediate`) |
| `--attendance CHECK_IN CHECK_OUT` | 등하원 구간 `"HH:mm-HH:mm"` 두 개 |
| `--volume` | 볼륨 0~10 |
| `--send-time` | 응답에 `server_time` 포함 (**리더 시스템 시계가 변경됨 — 주의**) |
| `--cert` | HTTPS 자체서명 인증서(pem) |
| `--control` | 제어 파일(JSON) 경로 — 수정하면 다음 `/alive`에 명령 전달 |

---

## 리더(디바이스) 설정

리더의 `uhf-reader.ini` 에서 이 서버를 가리키도록 설정합니다.

```ini
SERVICE=HTTP
SERVER_URL=<이 서버가 실행 중인 PC의 IP 또는 도메인>
SERVER_PORT=<--port 값, 기본 8080>
```

> HTTPS로 테스트하려면 `--cert`로 자체서명 인증서를 주고 `SERVICE=HTTPS`로 설정하세요.
> (리더는 인증서 검증을 하지 않습니다 — `SSL_VERIFY_NONE`)

---

## 제어 파일로 실시간 명령 주입

`--control ctrl.json` 으로 실행한 뒤, 그 JSON 파일을 수정하면 다음 `/alive` 응답에 병합되어 리더에 전달됩니다.

```jsonc
// ctrl.json 예시
{
  "volume": 7,                 // 지속 설정 — 매 응답에 계속 반영
  "tag_report_mode": "immediate",
  "command": "reboot"          // 1회성 — 한 번 전달 후 파일에서 자동 제거
}
```

- 일반 설정 키(`volume`, `tag_report_mode`, `attendance_window` 등)는 매 응답에 계속 반영됩니다.
- `command` / `reset_info` 는 **1회성**으로, 한 번 내려간 뒤 파일에서 제거됩니다(재부팅 루프 방지).

---

## 엔드포인트 동작 요약

| 메서드 | 경로 | 동작 |
|---|---|---|
| GET | `/config` | `{result, serial_code}` 반환. `host` 미포함 → 리더는 현재 서버 유지 |
| GET | `/firmware` | 리더가 보낸 버전을 그대로 돌려줌 → **항상 "최신"**(펌웨어 다운로드 트리거 안 됨) |
| POST | `/login` | 런타임 설정 블록 반환(+제어 파일 병합) |
| POST | `/alive` | 런타임 설정 블록 반환(+제어 파일 병합) |
| POST | `/error` | 에러코드 수신·로그, `{result: ok}` 반환 |
| POST | `/tags` | 태그 배열 수신·로그, `{result: ok}` 반환(리더가 커밋/큐 제거) |

---

## 라이선스

[MIT](LICENSE)

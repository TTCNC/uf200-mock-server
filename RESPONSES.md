# 요청별 응답 레퍼런스 (서버 → 리더)

리더가 호출하는 각 요청이 **언제 오는지**, 서버가 **어떻게 응답해야 하는지**(예시 + 필드 설명)를 정리한다.
학원(운영) 서버를 구현할 때 이 응답 형식을 맞춰 주면 된다.

> 응답은 `Content-Type: application/json`, 본문은 UTF-8 JSON. 시각은 `"YYYY-MM-DD HH:MM:SS"`(서버 로컬, KST).

## 전체 흐름 (언제 어떤 요청이 오나)

```
[부팅 시]
  GET  /config    → 서버 도달 확인 + 식별자
  POST /login     → 설정값 + 초기 시각(server_time) 수신
  GET  /firmware  → 펌웨어 버전 확인(업데이트 여부)

[운영 중]
  POST /tags      → 태그 인식할 때마다 업로드
  POST /alive     → keepalive_interval 초마다 주기적(시간 동기 + 원격 명령)
  POST /error     → 오류 발생 시 보고
```

**핵심 구분:**
- **`/login`** = 부팅 시 **1회**. **설정값 + 초기 시각**을 받는다. (리더 설정 세팅용)
- **`/alive`** = 운영 중 **주기적**. **서버 시간으로 리더 시계 유지(동기)** + **원격 명령** 용도.

---

## GET `/config`

- **언제**: 부팅 시 1회(서버 도달 확인 겸 식별자 확인).
- **용도**: 리더가 서버에 닿는지 확인하고, 필요하면 접속 서버를 바꾼다.

**응답 예시**
```json
{ "result": "ok", "serial_code": "<리더ID>" }
```

| 필드 | 예시 | 설명 |
|---|---|---|
| `result` | `"ok"` | 처리 결과 |
| `serial_code` | `"<리더ID>"` | 리더 식별자. 요청 헤더 `uf-reader` 값을 그대로 돌려주면 된다 |
| `host` *(선택)* | `"reader.example.com"` | 내려주면 리더가 접속 서버를 이 값으로 변경. **생략 시 현재 서버 유지**(권장) |

---

## POST `/login`

- **언제**: 부팅/연결 직후 1회.
- **용도**: **설정값 + 초기 시각**을 받아 리더를 세팅한다. (여기서 받은 `server_time`으로 리더 시계를 처음 맞춘다)

**응답 예시**
```json
{
  "result": "ok",
  "server_time": "2026-01-01 09:00:00",
  "keepalive_interval": 600,
  "tag_report_mode": "immediate",
  "immediate_resend_sec": 10,
  "tag_report_interval": { "first_seen": 3, "repeat_seen": 300 },
  "attendance_window": { "check_in": "08:30-09:30", "check_out": "15:00-16:30" },
  "volume": 5,
  "antenna_power": 30
}
```

| 필드 | 타입/범위 | 설명 | 비고 |
|---|---|---|---|
| `result` | `"ok"` | 처리 결과 | |
| `server_time` | `"YYYY-MM-DD HH:MM:SS"` | **서버 현재 시각 — 부팅 시 리더 시계 초기 세팅** | |
| `keepalive_interval` | 초 (예 `600`) | 리더가 `/alive`를 몇 초마다 보낼지 | 리더 영구 저장 |
| `tag_report_mode` | `"attendance"` / `"immediate"` | 동작 모드(등하원 이중주기 / 즉시 전송) | |
| `immediate_resend_sec` | 초 (예 `10`) | **즉시 모드**에서 같은 태그 재전송 억제 시간(`0`=매번) | 리더 영구 저장 |
| `tag_report_interval` | `{first_seen, repeat_seen}` 초 | **등하원 모드**의 최초/중복 전송 주기 | |
| `attendance_window` | `{check_in, check_out}` `"HH:mm-HH:mm"` | 등원/하원 구간 | |
| `volume` | `0~10` | 부저 볼륨 | |
| `antenna_power` | dBm (예 `30`) | 안테나 출력 | 바뀌면 리더 재부팅하며 적용 |

> **바뀐 값이 있을 때만** 내려주면 된다. 생략한 필드는 리더가 현재 값을 유지한다.
> 모드에 맞는 필드만 주면 된다 — 즉시 모드: `immediate_resend_sec`, 등하원 모드: `tag_report_interval`/`attendance_window`.

---

## GET `/firmware`

- **언제**: 부팅 시(그리고 필요 시) 펌웨어 버전 확인.
- **용도**: 업데이트가 필요한지 판단. **같은 버전을 돌려주면 업데이트 안 함.**

**응답 예시 (업데이트 없음)**
```json
{ "version": "<리더가 보낸 uf-version 그대로>" }
```

| 필드 | 예시 | 설명 |
|---|---|---|
| `version` | `"1.0"` | 서버 보유 최신 버전. 리더 헤더 `uf-version`과 **같으면 업데이트 안 함** |

> 업데이트 안 할 때는 리더가 보낸 `uf-version`을 그대로 돌려준다(이 목 서버의 기본 동작). 업데이트시킬 때만 다른 `version` + 다운로드용 필드를 채운다.

---

## POST `/tags`

- **언제**: 리더가 태그를 인식할 때마다(운영 중).
- **용도**: 서버는 **정상 수신만 확인**한다.

**응답 예시**
```json
{ "result": "ok" }
```

| 필드 | 값 | 설명 |
|---|---|---|
| `result` | `"ok"` | 정상 수신. 이 응답을 받아야 리더가 해당 태그를 큐에서 제거(커밋) |

> `result`가 `"ok"`가 아니거나 응답이 없으면 리더는 큐에 남겨 **재전송**한다(seen_at은 최초 인식 시각 그대로 유지).

---

## POST `/alive`

- **언제**: 운영 중 `keepalive_interval` 초마다 주기적으로.
- **용도**: **서버 시간으로 리더 시계 유지(동기)** + **운영 중 원격 명령**.

**응답 예시 (평상시)**
```json
{ "result": "ok", "server_time": "2026-01-01 09:05:00" }
```

**응답 예시 (원격 명령 포함)**
```json
{ "result": "ok", "server_time": "2026-01-01 09:05:00", "command": "reboot" }
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `result` | `"ok"` | 처리 결과 |
| `server_time` | `"YYYY-MM-DD HH:MM:SS"` | **서버 현재 시각 — 리더 시계를 계속 맞춰 유지** |
| `command` *(선택)* | `"reboot"` / `"reset"` | 운영 중 리더 제어(1회성) |
| `reset_info` *(선택)* | `{ "host": "<주소>", "port": <번호> }` | `command="reset"`일 때만, 바꿀 서버 주소·포트 |

- `/login`의 설정값들도 `/alive` 응답에 함께 내려 **운영 중 변경**할 수 있다.

**원격 명령 `command` (1회성)**

| command | 동작 |
|---|---|
| `"reboot"` | 리더 재부팅 |
| `"reset"` + `reset_info:{host, port}` | 접속 서버 주소를 바꾸고 재시작 |

> 1회성이므로 **한 번만** 내려준다(계속 내려주면 재부팅 루프). 이 목 서버는 `--control` 파일의 `command`를 한 번 내보낸 뒤 자동 제거한다.

---

## POST `/error`

- **언제**: 리더에 오류가 발생했을 때.
- **용도**: 서버는 수신 확인만 하면 된다.

**응답 예시**
```json
{ "result": "ok", "rslt": "ok", "msg": "received" }
```

| 필드 | 값 | 설명 |
|---|---|---|
| `result` / `rslt` | `"ok"` | 수신 확인 |
| `msg` | `"received"` | 메시지(임의) |

---

# 파이썬 코드에서 응답을 어떻게 만드나 (`mock_server.py`)

이 목 서버가 위 응답들을 **어떻게 생성하는지** 정리한다. 운영 서버를 구현할 때 참고.

## 공통 — JSON 응답 전송 (`_send_json`)

dict 하나를 JSON으로 직렬화해 보낸다. 어떤 엔드포인트든 이 함수로 응답한다.

```python
def _send_json(self, obj, status=200):
    payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    self.send_response(status)
    self.send_header("Content-Type", "application/json")
    self.send_header("Content-Length", str(len(payload)))
    self.send_header("Connection", "close")
    self.end_headers()
    self.wfile.write(payload)
```

## GET — `/config`, `/firmware` (`do_GET`)

```python
if path == "/config":
    resp = {"result": "ok", "serial_code": dh["uf-reader"]}  # 헤더 uf-reader 를 그대로 에코
    self._send_json(resp)

if path == "/firmware":
    ver = dh["uf-version"] or CFG["fw_version"]              # 리더 버전 그대로 → "업데이트 없음"
    self._send_json({"version": ver})
```

- `dh` = 리더가 보낸 헤더(`uf-reader`, `uf-model`, `uf-version`).
- 접속 서버를 바꾸려면 `/config` 응답에 `resp["host"] = "reader.example.com"` 한 줄 추가.

## POST — `/login`, `/alive` 설정 블록 (`build_runtime_config`)

설정값 응답은 `build_runtime_config()` 가 실행 옵션(`CFG`)에서 조립한다.
**"값이 있을 때만 넣는다"** 규칙이 조건문으로 그대로 구현돼 있다.

```python
def build_runtime_config(uf_version):
    body = {"result": "ok", "keepalive_interval": CFG["keepalive"]}

    if CFG["first"] is not None or CFG["repeat"] is not None:
        tri = {}
        if CFG["first"]  is not None: tri["first_seen"]  = CFG["first"]
        if CFG["repeat"] is not None: tri["repeat_seen"] = CFG["repeat"]
        body["tag_report_interval"] = tri

    if CFG["mode"]:                         # --mode
        body["tag_report_mode"] = CFG["mode"]

    if CFG["check_in"] or CFG["check_out"]: # --attendance
        body["attendance_window"] = {
            "check_in":  CFG["check_in"]  or "",
            "check_out": CFG["check_out"] or "",
        }

    if CFG["volume"] is not None:           # --volume
        body["volume"] = CFG["volume"]

    if CFG["send_time"]:                    # --send-time
        body["server_time"] = now_str()

    return body
```

> 필드를 더 추가하려면 `body["새필드"] = 값` 한 줄이면 된다 (예: `body["antenna_power"] = 30`).

`/login`, `/alive` 핸들러는 이 블록을 만든 뒤 제어 파일을 병합해 응답한다.

```python
resp = build_runtime_config(dh["uf-version"])
apply_control(resp)          # ctrl.json 내용을 병합(실시간 명령)
self._send_json(resp)
```

## 실시간 명령 병합 (`apply_control`)

`--control ctrl.json` 로 준 JSON 파일을 읽어 응답 dict에 병합한다.

```python
for k, v in ctl.items():
    if k in ("command", "reset_info"):
        continue
    body[k] = v                          # 일반 설정 키는 매 응답에 계속 반영

if ctl.get("command"):                   # command/reset_info 는 1회성
    body["command"] = ctl["command"]
    if "reset_info" in ctl:
        body["reset_info"] = ctl["reset_info"]
    # 전송 후 파일에서 command/reset_info 를 제거해 재부팅 루프 방지
```

## POST — `/tags`, `/error`

```python
if path == "/tags":
    self._send_json({"result": "ok"})                                  # 정상 수신

if path == "/error":
    self._send_json({"result": "ok", "rslt": "ok", "msg": "received"}) # 수신 확인
```

## 실행 옵션(`CFG`) ↔ 응답 필드 매핑

| 실행 옵션 | 응답 필드 |
|---|---|
| `--keepalive` | `keepalive_interval` |
| `--first` / `--repeat` | `tag_report_interval.first_seen` / `repeat_seen` |
| `--mode` | `tag_report_mode` |
| `--attendance IN OUT` | `attendance_window.check_in` / `check_out` |
| `--volume` | `volume` |
| `--send-time` | `server_time` |
| `--control <파일>` | 파일 안의 키들(+ `command` / `reset_info`) |

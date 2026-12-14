#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
UF-200 리더 테스트용 목(mock) 서버.

실제 운영 서버 대신 디바이스(uhf-reader)를 붙여 동작을 확인하기 위한 서버다.
디바이스가 호출하는 6개 엔드포인트를 그대로 받아주고, 요청을 보기 좋게 로그로
찍는다. 특히 POST /tags 로 올라오는 태그를 코드/카운트/시각으로 정리해 보여준다.

의존성 없음(Python 3 표준 라이브러리만 사용).

사용법:
  python3 mock_server.py                 # 0.0.0.0:8080 HTTP 로 기동
  python3 mock_server.py --port 9000
  python3 mock_server.py --attendance "08:30-09:30" "15:00-16:30"   # 등하원 구간 내려줌
  python3 mock_server.py --first 3 --repeat 300 --volume 5
  python3 mock_server.py --send-time     # 로그인/alive 응답에 server_time 포함(디바이스 시계 변경 주의)

디바이스 ini 설정(uhf-reader.ini):
  SERVICE=HTTP
  SERVER_URL=<이 서버가 뜬 PC의 IP>
  SERVER_PORT=<--port 값, 기본 8080>

주의:
  - 기본 HTTP. HTTPS 가 필요하면 --cert server.pem 로 자체서명 인증서를 주면 된다
    (디바이스는 인증서 검증을 하지 않음 SSL_VERIFY_NONE).
  - /firmware 응답 version 은 디바이스가 보낸 uf-version 헤더를 그대로 돌려줘
    항상 "최신"으로 판정되게 한다 → 펌웨어 다운로드가 트리거되지 않는다.
  - server_time / antenna_power / command 는 기본 비활성(디바이스 시계·재부팅
    유발 방지). 필요할 때만 옵션으로 켠다.
"""

import argparse
import datetime
import json
import ssl
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# 전역 설정(기동 시 args 로 채움)
CFG = {}
# 간단한 수신 통계
STATS = {"login": 0, "alive": 0, "tags_requests": 0, "tags_total": 0, "error": 0}
STATS_LOCK = threading.Lock()


def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(tag, msg=""):
    print(f"[{now_str()}] {tag:<8} {msg}", flush=True)


def build_runtime_config(uf_version):
    """로그인/alive 응답에 실어 보내는 런타임 설정 블록을 만든다."""
    body = {"result": "ok", "keepalive_interval": CFG["keepalive"]}

    # 이중 주기(tag_report_interval)
    if CFG["first"] is not None or CFG["repeat"] is not None:
        tri = {}
        if CFG["first"] is not None:
            tri["first_seen"] = CFG["first"]
        if CFG["repeat"] is not None:
            tri["repeat_seen"] = CFG["repeat"]
        body["tag_report_interval"] = tri

    # 동작 모드 원격 전환(tag_report_mode)
    if CFG["mode"]:
        body["tag_report_mode"] = CFG["mode"]

    # 등하원 구간(attendance_window)
    if CFG["check_in"] or CFG["check_out"]:
        body["attendance_window"] = {
            "check_in": CFG["check_in"] or "",
            "check_out": CFG["check_out"] or "",
        }

    # 볼륨
    if CFG["volume"] is not None:
        body["volume"] = CFG["volume"]

    # 서버 시간(옵션: 디바이스 시스템 시계를 바꾸므로 기본 비활성)
    if CFG["send_time"]:
        body["server_time"] = now_str()

    return body


def apply_control(body):
    """제어 파일(JSON)을 읽어 응답에 병합한다. 실시간으로 서버 명령을 내리기 위한 용도.
    - 일반 설정 키(tag_report_mode/volume/attendance_window/... )는 매 응답에 계속 반영.
    - command/reset_info 는 1회성: 한 번 내려보낸 뒤 파일에서 제거(재부팅 루프 방지).
    """
    path = CFG.get("control")
    if not path:
        return
    try:
        with open(path, encoding="utf-8") as f:
            ctl = json.load(f)
    except FileNotFoundError:
        return
    except Exception as e:
        log("CTRL", f"제어파일 파싱 오류: {e}")
        return
    if not isinstance(ctl, dict):
        return
    # 지속 설정 키 병합
    for k, v in ctl.items():
        if k in ("command", "reset_info"):
            continue
        body[k] = v
    # 1회성 명령(command/reset_info)
    if ctl.get("command"):
        body["command"] = ctl["command"]
        if "reset_info" in ctl:
            body["reset_info"] = ctl["reset_info"]
        log("CTRL", f"1회성 명령 전송 command={ctl['command']} (파일에서 제거)")
        ctl.pop("command", None)
        ctl.pop("reset_info", None)
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(ctl, f, ensure_ascii=False, indent=2)
        except Exception as e:
            log("CTRL", f"제어파일 재기록 실패: {e}")
    return


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    # 기본 액세스 로그 억제(우리가 직접 찍는다)
    def log_message(self, fmt, *args):
        pass

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length <= 0:
            return b""
        return self.rfile.read(length)

    def _device_headers(self):
        return {
            "uf-reader": self.headers.get("uf-reader", ""),
            "uf-model": self.headers.get("uf-model", ""),
            "uf-version": self.headers.get("uf-version", ""),
        }

    def _send_json(self, obj, status=200):
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)

    # ---- GET: /config, /firmware ----
    def do_GET(self):
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        dh = self._device_headers()

        if path == "/config":
            # host 를 안 내려주면 디바이스는 현재 서버를 유지한다(엔드포인트 변경 안 함).
            resp = {"result": "ok", "serial_code": dh["uf-reader"]}
            log("CONFIG", f"reader={dh['uf-reader']} -> {resp}")
            self._send_json(resp)
            return

        if path == "/firmware":
            # 디바이스가 보낸 버전을 그대로 version 으로 돌려줘 '업데이트 없음'으로 만든다.
            ver = dh["uf-version"] or CFG["fw_version"]
            resp = {"version": ver}
            log("FIRMWARE", f"uf-version={dh['uf-version']} -> version={ver} (no update)")
            self._send_json(resp)
            return

        log("GET?", f"unknown path={path}")
        self._send_json({"result": "ok"}, status=404)

    # ---- POST: /login, /alive, /error, /tags ----
    def do_POST(self):
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        raw = self._read_body()
        dh = self._device_headers()

        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            data = {"_raw": raw.decode("utf-8", "replace")}

        if path == "/login":
            with STATS_LOCK:
                STATS["login"] += 1
            resp = build_runtime_config(dh["uf-version"])
            apply_control(resp)
            log("LOGIN", f"reader={dh['uf-reader']} model={dh['uf-model']} ver={dh['uf-version']}")
            log("LOGIN", f"  req body: {json.dumps(data, ensure_ascii=False)}")
            log("LOGIN", f"  resp    : {json.dumps(resp, ensure_ascii=False)}")
            self._send_json(resp)
            return

        if path == "/alive":
            with STATS_LOCK:
                STATS["alive"] += 1
            resp = build_runtime_config(dh["uf-version"])
            apply_control(resp)
            log("ALIVE", f"reader={dh['uf-reader']}  (#{STATS['alive']}) resp={json.dumps(resp, ensure_ascii=False)}")
            if CFG["verbose"]:
                log("ALIVE", f"  req body: {json.dumps(data, ensure_ascii=False)}")
                log("ALIVE", f"  resp    : {json.dumps(resp, ensure_ascii=False)}")
            self._send_json(resp)
            return

        if path == "/error":
            with STATS_LOCK:
                STATS["error"] += 1
            code = data.get("errorcode", "")
            log("ERROR", f"reader={dh['uf-reader']} errorcode={code} body={json.dumps(data, ensure_ascii=False)}")
            self._send_json({"result": "ok", "rslt": "ok", "msg": "received"})
            return

        if path == "/tags":
            tags = data.get("tags", []) if isinstance(data, dict) else []
            with STATS_LOCK:
                STATS["tags_requests"] += 1
                STATS["tags_total"] += len(tags)
                total = STATS["tags_total"]
            log("TAGS", f"reader={dh['uf-reader']} count={len(tags)} (누적 {total}건)")
            for t in tags:
                if isinstance(t, dict):
                    log("TAGS", f"    code={t.get('code','')} "
                               f"seen_count={t.get('seen_count','')} "
                               f"seen_at={t.get('seen_at','')}")
                else:
                    log("TAGS", f"    {t}")
            # 전부 정상 수신 처리(result ok 면 디바이스가 커밋/큐제거)
            self._send_json({"result": "ok"})
            return

        log("POST?", f"unknown path={path} body={raw!r}")
        self._send_json({"result": "ok"}, status=404)


def main():
    ap = argparse.ArgumentParser(description="UF-200 리더 테스트용 목 서버")
    ap.add_argument("--host", default="0.0.0.0", help="바인드 주소(기본 0.0.0.0)")
    ap.add_argument("--port", type=int, default=8080, help="포트(기본 8080)")
    ap.add_argument("--keepalive", type=int, default=600, help="keepalive_interval 초(기본 600)")
    ap.add_argument("--first", type=int, default=None, help="tag_report_interval.first_seen 초")
    ap.add_argument("--repeat", type=int, default=None, help="tag_report_interval.repeat_seen 초")
    ap.add_argument("--volume", type=int, default=None, help="volume 0~10")
    ap.add_argument("--mode", choices=["attendance", "immediate"], default=None,
                    help="tag_report_mode 원격 전환(attendance=등하원, immediate=즉시전송)")
    ap.add_argument("--attendance", nargs=2, metavar=("CHECK_IN", "CHECK_OUT"),
                    default=None, help='등하원 구간 "HH:mm-HH:mm" 두 개')
    ap.add_argument("--send-time", action="store_true",
                    help="로그인/alive 응답에 server_time 포함(디바이스 시계 변경됨, 주의)")
    ap.add_argument("--fw-version", default="1.0",
                    help="uf-version 헤더가 없을 때 쓸 펌웨어 version(기본 1.0)")
    ap.add_argument("--verbose", action="store_true", help="alive 요청/응답 본문도 모두 출력")
    ap.add_argument("--cert", default=None,
                    help="HTTPS 로 띄울 자체서명 인증서(pem, key 포함). 없으면 HTTP")
    ap.add_argument("--control", default=None,
                    help="제어 파일(JSON) 경로. 이 파일을 수정하면 다음 /alive 때 리더에 명령 전달")
    args = ap.parse_args()

    CFG.update({
        "keepalive": args.keepalive,
        "first": args.first,
        "repeat": args.repeat,
        "volume": args.volume,
        "mode": args.mode,
        "check_in": args.attendance[0] if args.attendance else "",
        "check_out": args.attendance[1] if args.attendance else "",
        "send_time": args.send_time,
        "fw_version": args.fw_version,
        "verbose": args.verbose,
        "control": args.control,
    })

    httpd = ThreadingHTTPServer((args.host, args.port), Handler)

    scheme = "http"
    if args.cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile=args.cert)
        httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
        scheme = "https"

    log("START", f"{scheme}://{args.host}:{args.port}  엔드포인트: /config /login /alive /firmware /error /tags")
    log("START", f"  keepalive={CFG['keepalive']}s first={CFG['first']} repeat={CFG['repeat']} "
                  f"volume={CFG['volume']} attendance={CFG['check_in']}/{CFG['check_out']} "
                  f"send_time={CFG['send_time']}")
    log("START", "  디바이스 ini: SERVICE=%s SERVER_URL=<이 PC IP> SERVER_PORT=%d" %
        (scheme.upper(), args.port))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log("STOP", f"종료. 누적 login={STATS['login']} alive={STATS['alive']} "
                    f"tags요청={STATS['tags_requests']} 태그={STATS['tags_total']} error={STATS['error']}")
        httpd.server_close()
        sys.exit(0)


if __name__ == "__main__":
    main()

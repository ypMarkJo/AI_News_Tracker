"""개인 채팅 명령 처리 및 구독 상태 암호화."""
import hmac
import json
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

import requests
from cryptography.fernet import Fernet, InvalidToken

DATA_FILE = Path(__file__).parent / "data" / "subscribers.enc"
API = "https://api.telegram.org/bot{token}/{method}"

WELCOME = (
    "🤖 <b>AI 핫이슈 데일리</b> 구독 완료!\n"
    "매일 아침 8시, 국내외 AI 핫이슈 원페이저와 신규 모델 비교표를 보내드려요.\n\n"
    "해지: /stop  ·  다시 구독: /start"
)
GOODBYE = "구독을 해지했어요. 언제든 /start 로 다시 받아볼 수 있어요."


def cipher() -> Fernet:
    try:
        return Fernet(os.environ["SUBSCRIBER_KEY"].strip())
    except (KeyError, ValueError):
        raise RuntimeError("SUBSCRIBER_KEY 설정을 확인하세요.") from None


def load() -> dict:
    key = cipher()
    if DATA_FILE.exists():
        try:
            return json.loads(key.decrypt(DATA_FILE.read_bytes()))
        except InvalidToken:
            raise RuntimeError("구독 명단 복호화 실패: 기존 SUBSCRIBER_KEY를 확인하세요.") from None
    return {"offset": 0, "subscribers": {}}


def save(state: dict) -> None:
    encrypted = cipher().encrypt(json.dumps(state, sort_keys=True).encode())
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_bytes(encrypted)


def tg(token: str, method: str, **params) -> dict:
    try:
        r = requests.post(API.format(token=token, method=method), json=params, timeout=30)
        return r.json()
    except (requests.RequestException, ValueError):
        return {"ok": False}


def dothome_url() -> str:
    url = os.getenv("DOTHOME_URL", "").strip().rstrip("/")
    if url:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or
                parsed.username or parsed.query or parsed.fragment):
            raise RuntimeError("DOTHOME_URL에는 HTTPS 폴더 주소를 입력하세요.")
    return url


def remote(action: str, **params) -> dict:
    key = os.getenv("DOTHOME_API_KEY", "").strip()
    if len(key) < 32:
        raise RuntimeError("DOTHOME_API_KEY를 확인하세요.")
    try:
        response = requests.post(
            dothome_url() + "/api.php", headers={"X-News-Key": key},
            json={"action": action, **params}, timeout=25, allow_redirects=False,
        )
        if response.status_code != 200:
            raise RuntimeError(f"닷홈 {action} 실패: HTTP {response.status_code}")
        ids = response.json()["ids"]
        if not isinstance(ids, list) or not all(isinstance(i, str) and i.isdecimal() for i in ids):
            raise ValueError
    except (requests.RequestException, KeyError, TypeError, ValueError):
        raise RuntimeError("닷홈 연결 또는 응답 형식을 확인하세요.") from None
    return {"subscribers": dict.fromkeys(ids, True), "remote": True}


def webhook_active(token: str) -> bool:
    url = dothome_url()
    if not url:
        return False
    info = tg(token, "getWebhookInfo")
    if not info.get("ok"):
        raise RuntimeError("Telegram 웹훅 상태 확인 실패")
    current = info["result"]["url"]
    if current and current != url + "/webhook.php":
        raise RuntimeError("다른 웹훅이 이미 등록되어 있습니다.")
    return bool(current)


def activate(token: str) -> dict:
    url = dothome_url()
    admin = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not url or not admin.isdecimal():
        raise RuntimeError("DOTHOME_URL과 관리자 TELEGRAM_CHAT_ID가 필요합니다.")
    key = os.getenv("DOTHOME_API_KEY", "").strip().encode()
    if len(key) < 32:
        raise RuntimeError("DOTHOME_API_KEY를 확인하세요.")
    secret = hmac.digest(key, b"telegram-webhook", "sha256").hex()
    challenge = secrets.token_hex(16)
    probe = requests.post(
        url + "/webhook.php", json={"check": challenge},
        headers={"X-Telegram-Bot-Api-Secret-Token": secret}, timeout=15, allow_redirects=False,
    )
    if probe.status_code != 200 or probe.content != hmac.digest(key, challenge.encode(), "sha256").hex().encode():
        raise RuntimeError("닷홈 웹훅 주소, 인증 헤더, DOTHOME_API_KEY를 확인하세요.")
    if webhook_active(token):
        return remote("list")
    state = load()
    ids = list(state["subscribers"])
    migrated = remote("migrate", ids=ids, admin_id=admin, bot_id=token.split(":")[0])
    if (migrated["subscribers"] != state["subscribers"] or
            remote("list")["subscribers"] != state["subscribers"]):
        raise RuntimeError("이전한 구독 명단이 달라 웹훅을 등록하지 않습니다.")
    # 이미 저장된 명령만 확인 처리하고 새 명령은 웹훅으로 넘긴다.
    if not tg(token, "getUpdates", offset=state["offset"], limit=1, timeout=0).get("ok"):
        raise RuntimeError("기존 명령 처리 위치 확인 실패")
    result = tg(token, "setWebhook", url=url + "/webhook.php", secret_token=secret,
                allowed_updates=["message"], max_connections=1, drop_pending_updates=False)
    if not result.get("ok") or not webhook_active(token):
        raise RuntimeError("웹훅 등록 실패: HTTPS 주소와 인증서를 확인하세요.")
    print("닷홈 명단 대조 및 웹훅 등록 완료")
    return migrated


def sync(token: str) -> dict:
    """대기 중인 명령을 처리하고 상태를 저장한다."""
    if webhook_active(token):
        return remote("list")
    state = load()
    res = tg(token, "getUpdates", offset=state["offset"], timeout=0, allowed_updates=["message"])
    if not res.get("ok"):
        raise RuntimeError("Telegram getUpdates 실패")
    if not res.get("result"):
        return state

    for upd in res.get("result", []):
        state["offset"] = upd["update_id"] + 1
        msg = upd.get("message") or {}
        chat = msg.get("chat") or {}
        text = (msg.get("text") or "").strip().lower()
        if chat.get("type") != "private" or not text:
            continue
        cid = str(chat["id"])
        cmd = text.split()[0].split("@")[0]
        if cmd in ("/start", "/subscribe"):
            state["subscribers"][cid] = True
            tg(token, "sendMessage", chat_id=cid, text=WELCOME, parse_mode="HTML")
        elif cmd in ("/stop", "/unsubscribe"):
            if state["subscribers"].pop(cid, None) is not None:
                tg(token, "sendMessage", chat_id=cid, text=GOODBYE)
        elif cmd in ("/admin", "/stats"):
            admin = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
            if not admin:
                reply = "관리자가 설정되지 않았어요. 운영자는 GitHub Secrets의 TELEGRAM_CHAT_ID를 확인하세요."
            elif cid != admin or str(msg.get("from", {}).get("id")) != admin:
                reply = "관리자만 사용할 수 있는 명령어예요."
            else:
                reply = (
                    "⚙️ AI 뉴스 알리미 관리자\n"
                    f"구독자: {len(state['subscribers'])}명\n"
                    f"발송 대상(관리자 포함): {len(recipients(state))}명\n\n"
                    "/stats 구독 현황 확인"
                )
            if not tg(token, "sendMessage", chat_id=cid, text=reply).get("ok"):
                print("[subscribers] 관리자 명령 응답 전송 실패")
    save(state)
    return state


def recipients(state: dict) -> list:
    ids = list(state["subscribers"])
    admin = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if admin and admin not in ids:
        ids.append(admin)
    return ids


def remove(chat_id: str, *, use_remote: bool = False) -> None:
    if use_remote:
        remote("remove", id=chat_id)
        return
    state = load()
    if state["subscribers"].pop(str(chat_id), None) is not None:
        save(state)


if __name__ == "__main__":
    run = activate if os.getenv("ACTIVATE_DOTHOME") == "true" else sync
    s = run(os.environ["TELEGRAM_BOT_TOKEN"])
    print(f"구독자 {len(s['subscribers'])}명")

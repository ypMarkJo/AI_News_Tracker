"""개인 채팅 명령 처리 및 구독 상태 암호화."""
import json
import os
from pathlib import Path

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


def sync(token: str) -> dict:
    """대기 중인 명령을 처리하고 상태를 저장한다."""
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


def remove(chat_id: str) -> None:
    state = load()
    if state["subscribers"].pop(str(chat_id), None) is not None:
        save(state)


if __name__ == "__main__":
    s = sync(os.environ["TELEGRAM_BOT_TOKEN"])
    print(f"구독자 {len(s['subscribers'])}명")

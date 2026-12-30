"""AI 핫이슈 데일리: 수집 → Gemini 큐레이션 → 한글 원페이저 + 신규 모델 비교표 이미지 → 텔레그램."""
import argparse
import calendar
import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser
import requests

import subscribers
from render_table import render_comparison

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).parent
HISTORY_FILE = ROOT / "data" / "history.json"
OUT_DIR = ROOT / "out"
HOURS = 36
UA = {"User-Agent": "Mozilla/5.0 (AI-News-Tracker)"}

DEFAULT_MODELS = [
    "gemini-flash-latest", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
]

FEEDS = [
    # 해외
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("VentureBeat AI", "https://venturebeat.com/category/ai/feed/"),
    ("OpenAI", "https://openai.com/news/rss.xml"),
    ("Google AI Blog", "https://blog.google/technology/ai/rss/"),
    ("Hugging Face Blog", "https://huggingface.co/blog/feed.xml"),
    ("Google News(EN)", "https://news.google.com/rss/search?q=new+AI+model+release+OR+launch+LLM&hl=en-US&gl=US&ceid=US:en"),
    # 국내
    ("AI타임스", "https://www.aitimes.com/rss/allArticle.xml"),
    ("Google News(KR)", "https://news.google.com/rss/search?q=AI+%EC%8B%A0%EA%B7%9C+%EB%AA%A8%EB%8D%B8+OR+%EC%83%9D%EC%84%B1%ED%98%95AI&hl=ko&gl=KR&ceid=KR:ko"),
    ("Google News(KR) 국산 LLM", "https://news.google.com/rss/search?q=%EB%84%A4%EC%9D%B4%EB%B2%84+%ED%95%98%EC%9D%B4%ED%8D%BC%ED%81%B4%EB%A1%9C%EB%B0%94X+OR+%EC%97%91%EC%86%8C%EB%A1%A0+OR+%EC%82%BC%EC%84%B1+%EA%B0%80%EC%9A%B0%EC%8A%A4+OR+%EC%97%85%EC%8A%A4%ED%85%8C%EC%9D%B4%EC%A7%80+%EC%86%94%EB%9D%BC%EB%8B%88&hl=ko&gl=KR&ceid=KR:ko"),
]

AI_KW = re.compile(
    r"\bAI\b|\bLLM|GPT|Claude|Gemini|Llama|Qwen|DeepSeek|Mistral|Grok|agent|model|OpenAI|Anthropic|"
    r"인공지능|생성형|에이전트|모델|거대언어|딥러닝", re.I)


# ----------------------------------------------------------------- 수집
def _clean(s: str, n: int = 300) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()[:n]


def fetch_feeds() -> list:
    cutoff = time.time() - HOURS * 3600
    items = []
    for name, url in FEEDS:
        try:
            resp = requests.get(url, headers=UA, timeout=20)
            parsed = feedparser.parse(resp.content)
        except Exception as e:  # 개별 소스 실패는 건너뜀
            print(f"[fetch] {name} 실패: {e}")
            continue
        n = 0
        for e in parsed.entries[:40]:
            ts = e.get("published_parsed") or e.get("updated_parsed")
            if ts and calendar.timegm(ts) < cutoff:
                continue
            title = _clean(e.get("title", ""), 200)
            if not title or not AI_KW.search(title + " " + _clean(e.get("summary", ""))):
                continue
            items.append({"src": name, "title": title, "url": e.get("link", ""),
                          "desc": _clean(e.get("summary", ""))})
            n += 1
        print(f"[fetch] {name}: {n}건")
    return items


def fetch_hn() -> list:
    try:
        hits = requests.get("https://hn.algolia.com/api/v1/search",
                            params={"tags": "front_page", "hitsPerPage": 80},
                            headers=UA, timeout=20).json()["hits"]
    except Exception as e:
        print(f"[fetch] HN 실패: {e}")
        return []
    out = [{"src": f"HackerNews({h.get('points', 0)}pts)", "title": h["title"],
            "url": h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
            "desc": ""} for h in hits if AI_KW.search(h.get("title", ""))]
    print(f"[fetch] HackerNews: {len(out)}건")
    return out


def fetch_hf_papers() -> list:
    try:
        data = requests.get("https://huggingface.co/api/daily_papers", headers=UA, timeout=20).json()
    except Exception as e:
        print(f"[fetch] HF papers 실패: {e}")
        return []
    data.sort(key=lambda d: d.get("paper", {}).get("upvotes", 0), reverse=True)
    out = [{"src": f"HF Papers(👍{d['paper'].get('upvotes', 0)})", "title": d["paper"]["title"],
            "url": f"https://huggingface.co/papers/{d['paper']['id']}",
            "desc": _clean(d["paper"].get("summary", ""))} for d in data[:8]]
    print(f"[fetch] HF Papers: {len(out)}건")
    return out


def dedupe(items: list) -> list:
    seen, out = set(), []
    for it in items:
        key = re.sub(r"\W+", "", it["title"].lower())[:50]
        if key and key not in seen:
            seen.add(key)
            out.append(it)
    return out


# ----------------------------------------------------------------- Gemini
PROMPT = """너는 AI 업계 전문 에디터다. 아래는 지난 {hours}시간 동안 수집한 국내외 AI 기사/글 목록이다.
(오늘 날짜: {today})

[작업]
1. '하이프(hype)' 기준으로 핫이슈를 최대 5개 고른다. 하이프 판단 기준:
   신규 프론티어/오픈 모델 출시, 큰 벤치마크 도약, 대형 투자·인수·제휴, 업계 판도를 바꾸는 제품/에이전트 공개,
   HN·HF에서의 높은 반응, 여러 매체 동시 보도, 국내 기업의 주목할 발표. 단순 칼럼·소소한 업데이트·중복 기사는 제외.
   국내 이슈는 가능하면 최소 1개 포함하되 억지로 넣지 말 것.
2. 새로 출시/공개된 AI 모델이 있으면(최대 1개 선정, 가장 중요한 것) 전작 및 주요 경쟁작 1~2개와 비교표를 만든다.
   이미 알고 있는 지식 + 기사 내용을 사용하되, 확실하지 않은 수치는 "미공개"/"-"로 쓴다. 수치를 지어내지 말 것.
   새 모델이 없으면 "new_model": null.
3. 이미 보낸 항목(아래 제외 목록)은 새 소식이 없는 한 다시 고르지 않는다.
제외 목록: {sent}

[출력] 반드시 아래 JSON만 출력(코드블록 금지). 모든 텍스트는 자연스러운 한국어(고유명사·모델명은 원문).
{{
 "headline": "오늘의 한 줄 요약(40자 이내)",
 "hot": [{{"title": "짧은 제목", "summary": "핵심 1~2문장(70자 내외)", "why": "왜 중요한가 1문장(50자 내외)", "region": "국내|해외", "url": "원문 링크(목록에 있는 것만)", "hype": 1~5 정수}}],
 "new_model": null 또는 {{
   "name": "모델명", "vendor": "회사", "verdict": "전작·경쟁작 대비 한 줄 평가(60자 내외)",
   "columns": ["신규 모델명", "전작명", "경쟁작명"],
   "rows": [{{"label": "항목", "values": ["...", "...", "..."]}}]   // 5~7행: 출시일, 컨텍스트, 가격, 주요 벤치마크, 강점, 약점/제약 등
 }},
 "watch": "내일 이후 지켜볼 포인트 1문장"
}}

[수집 목록]
{items}
"""


def call_gemini(prompt: str) -> dict:
    key = os.environ["GEMINI_API_KEY"]
    models = [m.strip() for m in os.environ.get("GEMINI_MODELS", "").split(",") if m.strip()] or DEFAULT_MODELS
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"}}
    last = None
    for delay in (0, 5, 15):
        if delay:
            print(f"[gemini] 일시 오류 모델 {len(models)}개, {delay}초 후 재시도")
            time.sleep(delay)
        retry = []
        for model in models:
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": key}, json=body, timeout=180)
                if r.status_code == 200:
                    text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
                    data = json.loads(text)
                    print(f"[gemini] {model} 성공")
                    return data
                last = f"{model}: HTTP {r.status_code}"
                if r.status_code in (429, 500, 502, 503, 504):
                    retry.append(model)
            except (requests.Timeout, requests.ConnectionError) as e:
                last = f"{model}: {type(e).__name__}"
                retry.append(model)
            except Exception as e:
                last = f"{model}: {e}"
            print(f"[gemini] 실패 ({last})")
        if not retry:
            break
        models = retry
    raise RuntimeError(f"모든 Gemini 모델 실패: {last}")


# ----------------------------------------------------------------- 메시지
def e(s) -> str:
    return html.escape(str(s or ""), quote=False)


def build_message(d: dict, today: str) -> str:
    stars = lambda n: "🔥" * max(1, min(5, int(n or 1)))
    L = [f"📰 <b>AI 핫이슈 데일리</b>  <i>{today}</i>", "", f"💡 <b>{e(d.get('headline'))}</b>", ""]
    for i, h in enumerate(d.get("hot", [])[:5], 1):
        flag = "🇰🇷" if h.get("region") == "국내" else "🌐"
        title = f"<a href=\"{html.escape(h['url'], quote=True)}\">{e(h.get('title'))}</a>" if h.get("url") else e(h.get("title"))
        L += [f"{i}. {flag} <b>{title}</b> {stars(h.get('hype'))}",
              f"   {e(h.get('summary'))}",
              f"   ▸ {e(h.get('why'))}", ""]
    nm = d.get("new_model")
    if nm:
        L += [f"🆕 <b>신규 모델: {e(nm.get('name'))}</b> ({e(nm.get('vendor'))})",
              f"   {e(nm.get('verdict'))}  → 비교표 이미지 첨부", ""]
    if d.get("watch"):
        L.append(f"👀 <b>Watch</b>: {e(d['watch'])}")
    return "\n".join(L).strip()


def send(token: str, chat_id: str, text: str, photo: Path = None, *, use_remote=False) -> bool:
    base = f"https://api.telegram.org/bot{token}"
    try:
        r = requests.post(f"{base}/sendMessage", json={
            "chat_id": chat_id, "text": text[:4096], "parse_mode": "HTML",
            "disable_web_page_preview": True}, timeout=30)
        if r.status_code == 403:  # 봇 차단/탈퇴 → 구독자에서 제거
            if str(chat_id) != os.environ.get("TELEGRAM_CHAT_ID", ""):
                subscribers.remove(chat_id, use_remote=use_remote)
            print("[send] 봇 차단됨")
            return False
        r.raise_for_status()
        if photo:
            with open(photo, "rb") as f:
                requests.post(f"{base}/sendPhoto", data={"chat_id": chat_id},
                              files={"photo": f}, timeout=60).raise_for_status()
        return True
    except Exception as ex:
        print(f"[send] 전송 실패: {type(ex).__name__}")
        return False


# ----------------------------------------------------------------- 이력
def load_history() -> list:
    return json.loads(HISTORY_FILE.read_text("utf-8")) if HISTORY_FILE.exists() else []


def save_history(hist: list) -> None:
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(hist[-60:], ensure_ascii=False, indent=1) + "\n", "utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="전송 없이 out/ 에 결과 저장")
    ap.add_argument("--from-json", help="Gemini 호출 대신 JSON 파일 사용(테스트)")
    args = ap.parse_args()

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    today = datetime.now(KST).strftime("%Y-%m-%d (%a)")
    OUT_DIR.mkdir(exist_ok=True)

    if args.from_json:
        data = json.loads(Path(args.from_json).read_text("utf-8"))
    else:
        items = dedupe(fetch_feeds() + fetch_hn() + fetch_hf_papers())
        print(f"[fetch] 총 {len(items)}건")
        if not items:
            print("수집된 기사가 없어 종료")
            return 1
        listing = "\n".join(f"- [{i['src']}] {i['title']} | {i['desc'][:140]} | {i['url']}" for i in items[:120])
        hist = load_history()
        data = call_gemini(PROMPT.format(hours=HOURS, today=today, items=listing,
                                         sent=", ".join(hist[-30:]) or "없음"))

    text = build_message(data, today)
    photo = None
    nm = data.get("new_model")
    if nm and nm.get("rows"):
        photo = render_comparison(nm, OUT_DIR / "compare.png", today)
    (OUT_DIR / "message.html").write_text(text, "utf-8")

    if args.dry_run:
        print(text)
        print(f"\n[dry-run] 이미지: {photo}")
        return 0

    state = subscribers.sync(token) if token else {"subscribers": {}}
    targets = subscribers.recipients(state)
    ok = sum(send(token, cid, text, photo, use_remote=state.get("remote", False)) for cid in targets)
    print(f"[send] {ok}/{len(targets)}명 전송 완료")

    if not args.from_json:
        hist = load_history()
        hist += [h.get("title", "") for h in data.get("hot", [])]
        if nm:
            hist.append(nm.get("name", ""))
        save_history(hist)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

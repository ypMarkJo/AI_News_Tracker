# 🤖 AI 핫이슈 데일리 (AI_News_Tracker)

매일 아침 8시(KST), 국내외 AI 소식 중 **하이프 높은 것만** 골라 **한글 원페이저**로 텔레그램에 전송합니다.
신규 모델이 나오면 **전작·경쟁작 비교표 이미지**가 함께 옵니다.

## 동작
1. 수집: TechCrunch/Verge/Google/AI타임스/Google News(KR·EN) RSS + HackerNews 프론트 + HuggingFace Daily Papers (최근 36시간)
2. Gemini가 하이프 기준(신규 모델, 벤치마크 도약, 대형 투자·제휴, 다수 매체 동시 보도 등)으로 Top 5 선별, 신규 모델 비교 데이터 생성 (모델 폴백 지원, 이미 보낸 항목 제외)
3. 원페이저 텍스트 + `render_table.py`로 만든 비교표 PNG 전송
4. 실행 상태(`data/`)는 Actions가 저장소에 커밋

## 설치
1. @BotFather로 봇 생성 → 토큰 / username 확인
2. Gemini API 키 발급 (https://aistudio.google.com/)
3. 저장소 **Settings → Secrets and variables → Actions → Secrets**에 `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `SUBSCRIBER_KEY` 등록. 봇에 `/start`를 보내 구독합니다. `TELEGRAM_CHAT_ID`는 선택 사항으로 등록하면 해지해도 항상 수신합니다.
   - macOS에서 아래 명령을 한 번 실행하면 새 `SUBSCRIBER_KEY`가 클립보드에 복사됩니다. 비밀번호 관리자에도 백업하세요.
   ```bash
   python3 -c 'import secrets; print(secrets.token_urlsafe(32) + "=", end="")' | pbcopy
   ```
4. Actions 탭에서 **Daily AI News** 수동 실행으로 테스트

모델 변경이 필요하면 Actions의 **Variables**에 `GEMINI_MODELS`를 쉼표로 구분해 지정합니다. 비워두면 `.env.example`의 기본 순서를 사용합니다. 과부하 등 일시 오류가 발생하면 다른 모델을 먼저 시도하고, 모두 실패하면 일시 오류가 난 모델만 5초, 15초 간격으로 재시도합니다.

> 구독자 이름은 저장하지 않습니다. Chat ID와 처리 위치는 Fernet으로 암호화한 `data/subscribers.enc`에만 저장합니다. 공개 저장소에는 과거 암호문도 남습니다. 키를 분실하거나 교체하면 기존 명단을 읽을 수 없습니다. 발송 기사 이력과 수신자 수는 공개됩니다.

## 👥 다른 사람 추가하기 (셀프 구독)
수동 작업 없이 **봇 링크 공유 → 상대가 `/start`** 만 누르면 끝입니다.
- 링크: `https://t.me/<봇username>` 를 지인에게 전달
- `/start` → 구독, `/stop` → 해지 (봇을 차단해도 자동 제거)
- 등록 처리: `Process Subscriptions` 워크플로가 매시간 처리(웰컴 메시지 포함), 매일 아침 발송 직전에도 처리하므로 **당일 아침 8시 전에 `/start` 하면 그날부터 수신**
- 즉시 등록이 필요하면 Actions 탭에서 *Process Subscriptions* 수동 실행
- 관리자 개인 채팅에서 `/admin` 또는 `/stats`를 보내면 구독자 수와 관리자 포함 발송 대상 수를 확인할 수 있습니다. `TELEGRAM_CHAT_ID`에 관리자 본인의 개인 Chat ID를 등록해야 합니다. 답장은 실시간이 아니라 다음 구독 처리 시점(매시 7분 예약 또는 수동 실행)에 옵니다.

## 로컬 테스트
```bash
pip install -r requirements.txt
python main.py --dry-run --from-json tests/sample.json   # API 키 없이 포맷/이미지 확인 (out/ 생성)
GEMINI_API_KEY=... python main.py --dry-run               # 실제 수집+Gemini, 전송 안 함
```

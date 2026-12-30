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

## 닷홈 실시간 모드 (선택, MySQL 불필요)

기본값은 위의 시간별 처리입니다. 실시간 모드에서는 닷홈이 구독 명단을 관리하고, Actions는 아침 발송 시 HTTPS로 명단을 읽습니다. PHP 8, cURL, Sodium, 정상적인 HTTPS 인증서, 웹 루트 밖에 PHP가 쓸 수 있는 폴더가 필요합니다.

1. `dothome/config.example.php`를 `dothome/config.php`로 복사합니다. `bot_token`과 `admin_id`에 각각 기존 `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` 값을 **따옴표 안에** 입력합니다. `api_key`에는 아래 명령으로 새로 만든 값을 넣고 안전하게 백업합니다. 기존 `SUBSCRIBER_KEY`와는 다른 키이며 바꾸면 닷홈 명단을 읽을 수 없습니다.
   ```bash
   python3 -c 'import secrets; print(secrets.token_hex(32), end="")' | pbcopy
   ```
2. 닷홈 웹 루트의 `ai_news/`에 `config.php`, `common.php`, `api.php`, `webhook.php`만 업로드합니다. 기본 저장 폴더는 웹 루트의 상위 폴더 아래 `ai_news_private/`입니다. 자동 생성이 불가능하면 `storage_dir`을 PHP가 쓸 수 있는 다른 비공개 절대 경로로 지정합니다. 공개 폴더나 다른 사이트의 웹 루트는 사용하지 마세요.
3. GitHub **Settings → Secrets and variables → Actions**에서 **Secrets**에 `DOTHOME_API_KEY`(위 `api_key`와 동일), **Variables**에 `DOTHOME_URL`(예: `https://example.dothome.co.kr/ai_news`)을 등록합니다. 봇 토큰, 관리자 ID, 기존 암호화 키는 유지합니다.
4. **Actions → Process Subscriptions → Run workflow**에서 `닷홈으로 기존 명단 이전 및 웹훅 등록`을 선택하고 `main`에서 한 번 실행합니다. 기존 명단을 복호화해 닷홈으로 이전하고, 저장된 명단과 원본이 일치할 때만 웹훅을 등록합니다. 기존 닷홈 파일은 덮어쓰지 않습니다.
5. 봇 개인 채팅에서 `/admin`을 보냅니다. `/start`, `/stop`, 관리자용 `/stats`, `/list`, `/remove ChatID 확인`을 실시간으로 처리합니다. 웹훅 등록 후에는 매시간 작업도 `getUpdates` 대신 닷홈 명단만 조회합니다.

닷홈 명단은 Chat ID와 가입 시각(이전 구독자는 0)을 암호화해 저장합니다. GitHub의 `data/subscribers.enc`는 전환 전 스냅샷이므로, **전환 후 수동으로 웹훅을 해제하거나 설정을 삭제하지 마세요.** 복귀하려면 최신 닷홈 명단을 먼저 내보내야 합니다.

## 로컬 테스트
```bash
pip install -r requirements.txt
python main.py --dry-run --from-json tests/sample.json   # API 키 없이 포맷/이미지 확인 (out/ 생성)
GEMINI_API_KEY=... python main.py --dry-run               # 실제 수집+Gemini, 전송 안 함
```

# AI·IT 뉴스 크롤링 + Gemini 묶음 번역 파이프라인

네이버뉴스, Google News, GeekNews, GitHub Trending, Hugging Face, arXiv, dev.to(기본 활성 7개 출처; Reddit AI는 기본 비활성화)에서 최신 뉴스를 수집하여 원문 그대로 SQLite에 우선 저장하고, 매일 새벽 시간대(01:00~06:00 KST)에 Google Gemini API 무료 티어를 통해 영문 기사의 제목과 본문을 한국어로 묶음 번역하는 파이프라인입니다.

---

## 목차

- [구조](#구조)
- [새벽 수집 및 번역 파이프라인 동작 로직](#새벽-수집-및-번역-파이프라인-동작-로직)
- [설정 및 무료 티어 가이드](#설정-및-무료-티어-가이드)
- [사용법](#사용법)
- [테스트 및 검증](#테스트-및-검증)
- [데이터베이스 명세](#데이터베이스-명세)

---

## 구조

```
news-crawling/
├── main.py                  # 진입점 (CLI: --run / --schedule)
├── config.py                # 환경 설정 (API 키, DB 경로, 스케줄, 무료 한도 등)
├── db.py                    # SQLite 스키마 초기화 및 CRUD 로직
├── crawlers/                # 뉴스 수집 어댑터
│   ├── __init__.py          # 전체 소스 통합 (get_all_articles)
│   ├── naver.py             # 네이버뉴스 크롤러 (HTML 파싱)
│   ├── google_news.py       # Google News 글로벌 크롤러 (RSS + trafilatura)
│   ├── geeknews.py          # GeekNews 크롤러 (Atom/RSS)
│   ├── reddit_ai.py         # Reddit AI 서브레딧 크롤러 (RSS, 기본 비활성화)
│   ├── github_trending.py   # GitHub Trending 오픈소스 크롤러 (HTML)
│   ├── huggingface.py       # Hugging Face 블로그/논문 크롤러 (RSS/HTML)
│   ├── arxiv.py             # arXiv API 크롤러
│   ├── devto.py             # dev.to API 크롤러
│   └── _rss.py              # RSS 공통 파서
├── translation/             # 번역 파이프라인 모듈
│   ├── __init__.py
│   ├── queue.py             # 신규 우선 번역 대기열 생성 및 정렬
│   ├── chunker.py           # 긴 본문 문단/문장 단위 분할
│   ├── translator.py        # 단건 Gemini 호출 및 조각별 재개(Resume)
│   ├── batcher.py           # 번역 대기열을 글자 수·건수 기준 묶음으로 분할
│   ├── batch_translator.py  # 묶음 단위 Gemini 요청·응답 검증·한도 오류 처리
│   └── rate_limiter.py      # RPM/일일 쿼터 통제 및 05:55 마감 제어
├── tests/                   # pytest 테스트 스위트
│   ├── conftest.py          # 임시 DB·공유 락·Gemini 모킹 공용 fixture
│   └── test_*.py            # 크롤러·보안·번역 파이프라인 테스트
├── news.db                  # SQLite DB 파일
├── pipeline.log             # 실행 로그 파일
├── pytest.ini               # pytest 설정 (testpaths, pythonpath)
├── requirements.txt         # 파이썬 런타임 의존성
├── requirements-dev.txt     # 파이썬 개발·테스트 의존성 (pytest, ruff)
└── ruff.toml                # Ruff 린터·포매터 설정
```

---

## 새벽 수집 및 번역 파이프라인 동작 로직

1. **원문 수집 및 DB 즉시 저장 (01:00 KST)**:
   - 기본 활성화된 7개 소스에서 기사를 수집하여 원문 그대로 `articles` 테이블에 우선 저장합니다. (`Reddit AI`는 `REDDIT_ENABLED=false` 기본값으로 비활성화되어 있으며 `1`/`true`/`yes` 설정 시 활성화됩니다.)
   - 허용 Category는 `AI`와 `IT` 두 가지뿐이며 각 Source의 수집 경로가 정합니다. (네이버뉴스 IT/과학 `105` → `IT`, Google News AI 검색어·GeekNews·GitHub Trending·Hugging Face·arXiv·dev.to·Reddit AI → `AI`. 경제·국제 수집 경로는 제거되었습니다.)
   - 이미 저장된 기사는 출처의 최신 정보로 갱신하며, 요약이나 재분류 호출은 전면 배제합니다.
2. **번역 대기열 큐 생성 및 정렬**:
   - 한국어 소스는 번역 대상에서 제외합니다. 판별 기준은 크롤러가 저장하는 실제 출처 문자열 `네이버뉴스`, `GeekNews`와 레거시 값 `naver`, `geeknews`이며 대소문자를 구분하지 않습니다(`translation/queue.py`의 `KOREAN_SOURCES`).
   - 크롤러의 `source` 문자열을 바꾸면 `KOREAN_SOURCES`와 백엔드의 한국어 출처 목록(`news-viewer/backend/main.py`)을 함께 갱신해야 합니다.
   - **우선순위 1**: 당일 새로 수집된 신규 영어 기사.
   - **우선순위 2**: 이전 실행의 미번역 영어 기사 및 원문 변경 기사.
   - 각 그룹 내에서는 정규화된 발행시각 내림차순, 수집시각 내림차순, ID 오름차순으로 정렬합니다.
3. **Gemini 묶음 번역 (01:00 ~ 05:55)**:
   - 무료 한도(일일 20회 요청)에 맞춰 여러 기사를 한 번의 요청으로 번역합니다(`BATCH_MAX_CHARS`, `BATCH_MAX_ARTICLES`).
   - 일일 한도 소진 시 남은 기사는 실패 처리하지 않고 다음 실행으로 보류합니다. 분당 한도·일시 오류가 1회 재시도 후에도 계속되면 해당 기사도 보류합니다. 응답 JSON 파싱 실패는 가능한 경우 묶음을 분할해 재시도하며, 복구되지 않은 기사를 보류합니다.
   - 영구 오류는 해당 기사의 실패 시도 횟수(`attempts`)와 오류를 기록하며, 영구 오류가 연속 2회 발생하면 파이프라인을 중단합니다.
   - 응답 검증을 통과한 기사만 `article_translations`를 `completed`로 전환합니다.
   - 원문 본문이 200자 이상이면 번역 본문/원문 본문 길이 비율을 검사합니다. `MIN_TRANSLATION_RATIO` 미달, 빈 번역 제목, 원문 본문이 있는데 번역 본문이 비어 있는 경우, 한글 미포함, 응답 ID 누락·중복 등으로 제외된 결과는 채택하지 않고 다음 실행의 재처리 대상으로 보류합니다. 보류 시 기존 DB 상태와 `attempts`는 변경하지 않습니다.
4. **마감 시간 통제 (05:55 ~ 06:00)**:
   - 매일 05:55 KST 이후에는 새로운 번역 요청을 시작하지 않습니다.
   - 진행 중인 트랜잭션을 정리하고 06:00 이전에 프로세스를 정상 종료합니다.

---

## 설정 및 무료 티어 가이드

`config.py` 또는 `.env` 파일을 통해 설정을 관리합니다.

```env
# Google Gemini API 키 (필수)
GEMINI_API_KEY="your-api-key-here"

# 무료 티어 모델 후보 설정
GEMINI_MODEL="gemini-2.5-flash"
REQUIRE_FREE_TIER=true

# 무료 한도 통제 설정
GEMINI_RPM_LIMIT=10
GEMINI_DAILY_LIMIT=20
GEMINI_TIMEOUT_MS=180000      # Gemini 요청 타임아웃(밀리초)
BATCH_MAX_CHARS=12000         # 묶음 1회 요청의 최대 글자 수
BATCH_MAX_ARTICLES=10         # 묶음 1회 요청의 최대 기사 수
KOREAN_RATIO_THRESHOLD=0.3    # 한글 비율이 이 값 이상이면 한국어 기사로 판단
MIN_TRANSLATION_RATIO=0.3     # 원문 본문 200자 이상일 때 번역 본문/원문 본문 길이 비율 하한(미달 결과는 보류)
REQUEST_INTERVAL_SECONDS=6.0

# 새벽 스케줄 및 마감 시간 설정 (KST 기준)
SCHEDULE_HOUR=1
SCHEDULE_MINUTE=0
CUTOFF_HOUR=5
CUTOFF_MINUTE=55
DEADLINE_HOUR=6
DEADLINE_MINUTE=0

# 수집 출처 제어
REDDIT_ENABLED=false          # Reddit AI 수집 활성화 여부 ("1"/"true"/"yes"일 때만 활성, 기본 false)
```

> **주의**: Google AI Studio에서 무료 티어로 발급된 API 키와 프로젝트를 사용하십시오. 유료 결제 계정이 연결된 프로젝트는 자동 과금이 발생할 수 있으므로 주의해야 합니다.

---

## 사용법

```bash
# 1회 즉시 실행 (수집 및 묶음 번역)
python main.py --run

# 새벽 01:00 KST 자동 스케줄러 실행
python main.py --schedule
```

---

## 테스트 및 검증

테스트는 `tests/conftest.py`의 임시 SQLite DB fixture와 모킹(`httpx.MockTransport`, `unittest.mock`)을 사용하여 실제 외부 네트워크·Gemini API 호출 없이 실행됩니다.

```bash
# 개발/테스트 의존성 설치
python -m pip install -r requirements-dev.txt

# 린트 검사 (Ruff)
python -m ruff check .

# 크롤러 전체 테스트 실행
python -m pytest -v

# 개별 테스트 파일 실행
python -m pytest tests/test_pipeline_integration.py -v
```

---

## 데이터베이스 명세

- `articles`: 수집 원문 보존
- `article_translations`: 기사 ID와 원문 해시별 한국어 번역문 및 상태 (아래 표 참고)
- `translation_chunks`: 구 청크 번역 방식의 분할 조각과 번역 상태를 보존하는 테이블. 기존 데이터·스키마 호환을 위해 유지하며, 현행 `main.py` → `translate_batch()` 묶음 번역 경로에서는 사용하지 않습니다.
- `translation_quota`: 일일 호출량 및 토큰 수 영속화
- `crawl_locks`: 단일 프로세스 실행 락
- `article_analysis`: 이전 분석 데이터 보존용

| 번역 상태 | 현행 묶음 번역 경로에서의 의미 |
| --- | --- |
| `pending` | 번역 레코드 생성 시 기본 상태. 영구 오류로 실패 시도를 기록해도 누적 `attempts`가 3회 미만이면 이 상태로 둡니다. |
| `completed` | 응답 검증을 통과한 제목·본문을 DB에 저장한 상태. 현재 원문 해시와 일치하는 완료 번역은 대기열에서 제외합니다. |
| `failed` | 영구 오류로 기록한 누적 `attempts`가 3회 이상인 상태. 대기열은 현재 원문 해시의 완료 번역만 제외하므로, `failed` 기사도 다음 실행에서 재처리할 수 있습니다. |

> [!NOTE]
> 실행 결과의 `pending_translation`은 보류 기사 수이며 DB의 `pending` 상태로 전환했다는 뜻은 아닙니다. `failed_translation`도 영구 오류로 실패 시도를 기록한 기사 수로, DB 상태가 모두 `failed`라는 뜻은 아닙니다.

### 기존 DB의 경제·국제 기사 정리

- `db.init_db()`(Docker 컨테이너 기동 시 `docker/entrypoint.sh` 또는 `python main.py --run` 실행 시 자동 호출)가 `db.cleanup_removed_categories()`를 멱등하게 실행해 `articles`의 기존 `경제`·`국제` 기사와 연관 `article_translations`·`translation_chunks` 레코드를 정리합니다. (`article_analysis` 테이블은 별도 이슈 범위이므로 건드리지 않습니다.)
- **운영(라즈베리파이 Docker) 환경**: 재배포로 크롤러 컨테이너가 다시 시작될 때 공유 볼륨(`/data/news.db`)의 대상 데이터가 자동 정리됩니다. 실행 중인 컨테이너에서 수동으로 즉시 정리하려면 다음 명령을 실행합니다:

```bash
docker compose exec crawler python -c "from db import cleanup_removed_categories; print(cleanup_removed_categories())"
```

- **로컬 개발 환경**: `python main.py --run` 또는 아래 명령으로 정리할 수 있으며, 테스트용 `news.db` 파일은 삭제한 뒤 다시 초기화해도 됩니다:

```bash
python -c "from db import cleanup_removed_categories; print(cleanup_removed_categories())"
```

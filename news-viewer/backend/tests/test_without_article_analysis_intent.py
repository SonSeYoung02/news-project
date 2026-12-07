"""article_analysis 테이블이 없는 DB에서도 모든 조회 API가 정상 동작함을 검증하는 의도 기반 테스트."""

from datetime import datetime, timezone

import main
from app.article.schemas import Article, ArticleListResponse
from app.briefing.schemas import BriefingResponse
from app.common.database import compute_content_hash
from app.meta.schemas import CategoryCount, SourceCount


def test_article_analysis_테이블이_없어도_기사_목록과_검색_필터가_정상_동작한다(
    client_without_analysis,
    seed_db_without_analysis,
):
    """article_analysis 테이블이 없어도 GET /articles 목록·카테고리·출처·요약 검색이 articles 값으로 동작한다."""
    title_en = "Agentic Engineering Update"
    content_en = "Detailed benchmark notes."
    aid1 = seed_db_without_analysis.article(
        article_id=1,
        source="devto",
        title=title_en,
        content=content_en,
        summary="에이전트 벤치마크 핵심 요약",
        major_category="AI",
        sub_category="Agents",
        tags='["AI", "Agents"]',
        crawled_at="2026-11-10T12:00:00",
    )
    seed_db_without_analysis.translation(
        article_id=aid1,
        content_hash=compute_content_hash(title_en, content_en),
        translated_title="에이전틱 엔지니어링 업데이트",
        translated_content="상세 벤치마크 노트.",
        status="completed",
    )
    seed_db_without_analysis.article(
        article_id=2,
        source="네이버뉴스",
        title="클라우드 인프라 동향",
        content="쿠버네티스 운영 사례",
        summary="클라우드 인프라 요약",
        major_category="IT",
        sub_category="Cloud",
        tags='["IT"]',
        crawled_at="2026-11-10T11:00:00",
    )

    list_resp = client_without_analysis.get("/articles", params={"page": 1, "size": 10})
    assert list_resp.status_code == 200
    payload = list_resp.json()
    ArticleListResponse.model_validate(payload)
    assert payload["total"] == 2
    assert [item["id"] for item in payload["articles"]] == [1, 2]
    assert payload["articles"][0]["title"] == "에이전틱 엔지니어링 업데이트"
    assert payload["articles"][0]["summary"] == "에이전트 벤치마크 핵심 요약"
    assert payload["articles"][0]["major_category"] == "AI"
    assert payload["articles"][0]["tags"] == ["AI", "Agents"]

    filtered_resp = client_without_analysis.get(
        "/articles",
        params={"category": "AI", "source": "devto", "q": "벤치마크 핵심 요약"},
    )
    assert filtered_resp.status_code == 200
    filtered = filtered_resp.json()
    assert filtered["total"] == 1
    assert [item["id"] for item in filtered["articles"]] == [1]


def test_article_analysis_테이블이_없어도_기사_상세_조회가_정상_동작한다(
    client_without_analysis,
    seed_db_without_analysis,
):
    """article_analysis 테이블이 없어도 GET /articles/{id}가 articles 값과 번역 상태·404 계약을 지킨다."""
    seed_db_without_analysis.article(
        article_id=7,
        source="네이버뉴스",
        title="한국어 원문 제목",
        content="한국어 원문 본문",
        summary="원문 기사 요약",
        major_category="IT",
        sub_category="개발",
        tags='["백엔드", "SQLite"]',
    )

    resp = client_without_analysis.get("/articles/7")
    assert resp.status_code == 200
    data = resp.json()
    Article.model_validate(data)
    assert data["id"] == 7
    assert data["title"] == "한국어 원문 제목"
    assert data["summary"] == "원문 기사 요약"
    assert data["major_category"] == "IT"
    assert data["sub_category"] == "개발"
    assert data["tags"] == ["백엔드", "SQLite"]
    assert data["translation_status"] == "not_needed"

    missing_resp = client_without_analysis.get("/articles/9999")
    assert missing_resp.status_code == 404
    assert missing_resp.json() == {"detail": "Article not found"}


def test_article_analysis_테이블이_없어도_브리핑_API가_정상_동작한다(
    client_without_analysis,
    seed_db_without_analysis,
    monkeypatch,
):
    """article_analysis 테이블이 없어도 GET /briefing이 최근 24시간 AI 기사를 정상 선정해 반환한다."""
    fixed_now = datetime(2026, 11, 10, 12, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(main, "_utc_now", lambda: fixed_now)

    seed_db_without_analysis.article(
        article_id=1,
        source="huggingface",
        title="Open Weights Release",
        content="Model card details.",
        published_at="2026-11-10T10:00:00Z",
        crawled_at="2026-11-10T19:05:00",
        summary="모델 공개 요약",
        major_category="AI",
        sub_category="LLM",
        tags='["AI"]',
    )
    seed_db_without_analysis.article(
        article_id=2,
        source="네이버뉴스",
        title="반도체 공정 기사",
        content="IT 기사 본문",
        published_at="2026-11-10T10:30:00Z",
        crawled_at="2026-11-10T19:35:00",
        summary="IT 요약",
        major_category="IT",
        sub_category="반도체",
        tags='["IT"]',
    )

    resp = client_without_analysis.get("/briefing")
    assert resp.status_code == 200
    payload = resp.json()
    BriefingResponse.model_validate(payload)
    assert [item["id"] for item in payload["articles"]] == [1]
    assert payload["articles"][0]["summary"] == "모델 공개 요약"
    assert payload["articles"][0]["major_category"] == "AI"
    assert payload["articles"][0]["tags"] == ["AI"]


def test_article_analysis_테이블이_없어도_카테고리와_출처_메타_API가_정상_동작한다(
    client_without_analysis,
    seed_db_without_analysis,
):
    """article_analysis 테이블이 없어도 GET /categories와 GET /sources가 articles 기준으로 집계한다."""
    seed_db_without_analysis.article(article_id=1, source="devto", major_category="AI")
    seed_db_without_analysis.article(article_id=2, source="devto", major_category="AI")
    seed_db_without_analysis.article(article_id=3, source="네이버뉴스", major_category="IT")
    seed_db_without_analysis.article(article_id=4, source="GeekNews", major_category=None)

    cat_resp = client_without_analysis.get("/categories")
    assert cat_resp.status_code == 200
    categories = [CategoryCount.model_validate(item) for item in cat_resp.json()]
    assert [(c.major_category, c.count) for c in categories] == [
        ("AI", 2),
        ("IT", 1),
    ]

    src_resp = client_without_analysis.get("/sources")
    assert src_resp.status_code == 200
    sources = [SourceCount.model_validate(item) for item in src_resp.json()]
    assert [(s.source, s.count) for s in sources] == [
        ("devto", 2),
        ("네이버뉴스", 1),
        ("GeekNews", 1),
    ]

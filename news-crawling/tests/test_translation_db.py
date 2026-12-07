import sqlite3

import db


def test_init_db_creates_all_tables(temp_db):
    """새 DB 초기화 시 기사·번역·청크·쿼터·락 테이블이 생성되고 article_analysis는 생기지 않는다."""
    with db._connect() as conn:
        tables = [row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    assert "articles" in tables
    assert "article_analysis" not in tables
    assert "article_translations" in tables
    assert "translation_chunks" in tables
    assert "translation_quota" in tables
    assert "crawl_locks" in tables


def test_기존_DB에_article_analysis가_있으면_init_db가_테이블을_제거하고_기사와_번역은_보존한다(tmp_path, monkeypatch):
    """article_analysis가 존재하는 기존 DB에서 init_db를 실행하면 해당 테이블만 제거되고 articles와 번역 데이터는 보존된다."""
    db_path = tmp_path / "legacy_news.db"
    monkeypatch.setenv("DB_PATH", str(db_path))

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE articles (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                url            TEXT UNIQUE NOT NULL,
                source         TEXT NOT NULL,
                title          TEXT NOT NULL,
                content        TEXT NOT NULL,
                published_at   TEXT,
                crawled_at     TEXT NOT NULL,
                summary        TEXT,
                major_category TEXT,
                sub_category   TEXT,
                tags           TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE article_analysis (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                article_id     INTEGER NOT NULL REFERENCES articles(id),
                summary        TEXT,
                major_category TEXT,
                sub_category   TEXT,
                tags           TEXT,
                analyzed_at    TEXT NOT NULL,
                UNIQUE(article_id)
            )
        """)
        conn.execute("""
            CREATE TABLE article_translations (
                id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                article_id         INTEGER NOT NULL REFERENCES articles(id),
                content_hash       TEXT NOT NULL,
                translated_title   TEXT,
                translated_content TEXT,
                language           TEXT NOT NULL DEFAULT 'ko',
                status             TEXT NOT NULL DEFAULT 'pending',
                attempts           INTEGER NOT NULL DEFAULT 0,
                completed_at       TEXT,
                model              TEXT,
                last_error         TEXT,
                created_at         TEXT NOT NULL,
                updated_at         TEXT NOT NULL,
                UNIQUE(article_id, content_hash)
            )
        """)
        conn.execute(
            """
            INSERT INTO articles
                (id, url, source, title, content, published_at, crawled_at, summary, major_category, sub_category, tags)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                1,
                "https://example.com/en-legacy",
                "devto",
                "Legacy English Title",
                "Legacy English Content",
                "2026-11-10T00:00:00Z",
                "2026-11-10T01:00:00",
                "Legacy summary",
                "AI",
                "LLM",
                '["AI"]',
            ),
        )
        conn.execute(
            """
            INSERT INTO article_analysis
                (article_id, summary, major_category, sub_category, tags, analyzed_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (1, "폐기될 분석 요약", "IT", "클라우드", '["old"]', "2026-11-10T01:05:00"),
        )
        content_hash = db.compute_content_hash("Legacy English Title", "Legacy English Content")
        conn.execute(
            """
            INSERT INTO article_translations
                (article_id, content_hash, translated_title, translated_content, language, status, attempts, completed_at, model, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'ko', 'completed', 0, ?, ?, ?, ?)
            """,
            (
                1,
                content_hash,
                "기존 한국어 제목",
                "기존 한국어 본문",
                "2026-11-10T01:10:00",
                "gemini-2.5-flash",
                "2026-11-10T01:05:00",
                "2026-11-10T01:10:00",
            ),
        )
        conn.commit()

    db.init_db()

    with db._connect() as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name != 'sqlite_sequence'"
            ).fetchall()
        }
        article_row = conn.execute("SELECT * FROM articles WHERE id = 1").fetchone()
        translation_row = conn.execute("SELECT * FROM article_translations WHERE article_id = 1").fetchone()

    assert "article_analysis" not in tables
    assert tables == {
        "articles",
        "article_translations",
        "translation_chunks",
        "translation_quota",
        "crawl_locks",
    }
    assert article_row is not None
    assert article_row["title"] == "Legacy English Title"
    assert article_row["content"] == "Legacy English Content"
    assert article_row["major_category"] == "AI"
    assert translation_row is not None
    assert translation_row["status"] == "completed"
    assert translation_row["translated_title"] == "기존 한국어 제목"
    assert translation_row["translated_content"] == "기존 한국어 본문"


def test_init_db를_여러_번_실행해도_article_analysis_없이_동일한_테이블과_데이터가_유지된다(tmp_path, monkeypatch):
    """init_db를 여러 번 반복 실행해도 멱등하게 article_analysis 없이 동일한 스키마와 데이터가 유지된다."""
    db_path = tmp_path / "idempotent_news.db"
    monkeypatch.setenv("DB_PATH", str(db_path))

    db.init_db()
    assert db.save_article(
        {
            "url": "https://example.com/idempotent-1",
            "source": "devto",
            "title": "Idempotent Title",
            "content": "Idempotent Content",
            "published_at": "2026-11-12T00:00:00Z",
            "crawled_at": "2026-11-12T01:00:00",
            "major_category": "AI",
            "tags": ["AI"],
        }
    )
    article_id = db.get_article_id_by_url("https://example.com/idempotent-1")
    content_hash = db.compute_content_hash("Idempotent Title", "Idempotent Content")
    db.get_or_create_translation(article_id, content_hash)
    assert db.complete_article_translation(
        article_id=article_id,
        content_hash=content_hash,
        translated_title="멱등 제목",
        translated_content="멱등 본문",
        model="gemini-2.5-flash",
    )

    def _snapshot() -> tuple[set[str], list[tuple], list[tuple]]:
        with db._connect() as conn:
            tables = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name != 'sqlite_sequence'"
                ).fetchall()
            }
            articles = [
                tuple(row)
                for row in conn.execute(
                    "SELECT url, title, content, major_category FROM articles ORDER BY id"
                ).fetchall()
            ]
            translations = [
                tuple(row)
                for row in conn.execute(
                    "SELECT article_id, status, translated_title, translated_content FROM article_translations ORDER BY id"
                ).fetchall()
            ]
        return tables, articles, translations

    first_snapshot = _snapshot()
    assert "article_analysis" not in first_snapshot[0]

    for _ in range(3):
        db.init_db()
        assert _snapshot() == first_snapshot


def test_compute_content_hash():
    """동일 제목·본문은 같은 64자리 SHA-256 해시를 만들고 내용이 바뀌면 해시도 달라진다."""
    h1 = db.compute_content_hash("Title 1", "Content 1")
    h2 = db.compute_content_hash("Title 1", "Content 1")
    h3 = db.compute_content_hash("Title 1", "Changed Content")
    assert h1 == h2
    assert h1 != h3
    assert len(h1) == 64


def test_translation_lifecycle_and_chunks(temp_db):
    """기사 저장부터 청크 번역 저장 및 전체 번역 완료 상태 전이까지 일관되게 기록된다."""
    article = {
        "url": "https://example.com/ai-1",
        "source": "devto",
        "title": "AI Revolution",
        "content": "Paragraph 1\n\nParagraph 2",
        "published_at": "2026-11-12T00:00:00Z",
        "crawled_at": "2026-11-12T01:00:00",
    }
    assert db.save_article(article)
    article_id = db.get_article_id_by_url(article["url"])
    assert article_id is not None

    content_hash = db.compute_content_hash(article["title"], article["content"])

    trans = db.get_or_create_translation(article_id, content_hash)
    assert trans["status"] == "pending"
    assert trans["content_hash"] == content_hash

    db.save_translation_chunk(
        article_id=article_id,
        content_hash=content_hash,
        chunk_index=0,
        total_chunks=2,
        original_chunk="Paragraph 1",
        translated_chunk="문단 1",
        status="completed",
    )
    db.save_translation_chunk(
        article_id=article_id,
        content_hash=content_hash,
        chunk_index=1,
        total_chunks=2,
        original_chunk="Paragraph 2",
        translated_chunk=None,
        status="pending",
    )

    chunks = db.get_translation_chunks(article_id, content_hash)
    assert len(chunks) == 2
    assert chunks[0]["status"] == "completed"
    assert chunks[0]["translated_chunk"] == "문단 1"
    assert chunks[1]["status"] == "pending"
    assert chunks[1]["translated_chunk"] is None

    db.save_translation_chunk(
        article_id=article_id,
        content_hash=content_hash,
        chunk_index=1,
        total_chunks=2,
        original_chunk="Paragraph 2",
        translated_chunk="문단 2",
        status="completed",
    )
    chunks = db.get_translation_chunks(article_id, content_hash)
    assert all(c["status"] == "completed" for c in chunks)

    ok = db.complete_article_translation(
        article_id=article_id,
        content_hash=content_hash,
        translated_title="AI 혁명",
        translated_content="문단 1\n\n문단 2",
        model="gemini-2.5-flash",
    )
    assert ok

    trans_after = db.get_or_create_translation(article_id, content_hash)
    assert trans_after["status"] == "completed"
    assert trans_after["translated_title"] == "AI 혁명"
    assert trans_after["translated_content"] == "문단 1\n\n문단 2"
    assert trans_after["model"] == "gemini-2.5-flash"
    assert trans_after["completed_at"] is not None


def test_daily_quota_persistence(temp_db):
    """일일 API 요청 수와 토큰 사용량이 누적 합산되어 DB에 영속화된다."""
    date_str = "2026-11-12"
    q0 = db.get_daily_quota(date_str)
    assert q0["request_count"] == 0
    assert q0["token_count"] == 0

    q1 = db.increment_daily_quota(date_str, requests=5, tokens=1200)
    assert q1["request_count"] == 5
    assert q1["token_count"] == 1200

    q2 = db.increment_daily_quota(date_str, requests=3, tokens=800)
    assert q2["request_count"] == 8
    assert q2["token_count"] == 2000

    q_check = db.get_daily_quota(date_str)
    assert q_check["request_count"] == 8
    assert q_check["token_count"] == 2000


def test_crawl_lock_mutual_exclusion(temp_db):
    """DB 기반 크롤 락은 중복 획득을 차단하고 해제 후 다시 획득을 허용한다."""
    lock_name = "test_nightly_crawl"
    assert db.acquire_crawl_lock(name=lock_name, timeout_minutes=60)
    assert not db.acquire_crawl_lock(name=lock_name, timeout_minutes=60)
    assert db.release_crawl_lock(name=lock_name)
    assert db.acquire_crawl_lock(name=lock_name, timeout_minutes=60)
    db.release_crawl_lock(name=lock_name)


def test_refresh_article_from_source(temp_db):
    """기존 기사를 동일 URL로 갱신하면 제목과 본문이 최신 값으로 덮어써진다."""
    article = {
        "url": "https://example.com/refresh-1",
        "source": "google_news",
        "title": "Original Title",
        "content": "Original Content",
        "published_at": "2026-11-12T00:00:00Z",
        "crawled_at": "2026-11-12T01:00:00",
        "major_category": "AI",
        "tags": ["AI"],
    }
    db.save_article(article)

    updated_article = {
        "url": "https://example.com/refresh-1",
        "source": "google_news",
        "title": "Updated Title",
        "content": "Updated Content",
        "published_at": "2026-11-12T00:00:00Z",
        "crawled_at": "2026-11-12T02:00:00",
        "major_category": "AI",
        "tags": ["AI", "Tech"],
    }
    refreshed = db.refresh_article_from_source(updated_article)
    assert refreshed

    fetched = db.get_article_by_url(article["url"])
    assert fetched["title"] == "Updated Title"
    assert fetched["content"] == "Updated Content"


def test_DB_기동_시_경제_국제_기사와_연관_번역_청크만_지워지고_AI_IT_기사와_그_번역은_보존된다(temp_db):
    """DB 기동(init_db) 시 경제·국제 기사와 연관 번역·청크만 지워지고 AI·IT 기사와 그 번역은 보존된다."""
    seed_articles = [
        ("https://example.com/econ-1", "Google News", "Markets Report", "Economy body", "경제"),
        ("https://example.com/world-1", "네이버뉴스", "세계 에너지 동향", "World body", "국제"),
        ("https://example.com/ai-1", "Google News", "AI Model Launch", "AI body", "AI"),
        ("https://example.com/it-1", "네이버뉴스", "클라우드 보안", "IT body", "IT"),
        ("https://example.com/legacy-null", "네이버뉴스", "과거 미분류 기사", "Legacy body", None),
    ]
    ids: dict[str, int] = {}
    for url, source, title, content, category in seed_articles:
        assert db.save_article(
            {
                "url": url,
                "source": source,
                "title": title,
                "content": content,
                "published_at": "2026-11-12T00:00:00Z",
                "crawled_at": "2026-11-12T01:00:00",
                "major_category": category,
            }
        )
        aid = db.get_article_id_by_url(url)
        assert aid is not None
        ids[url] = aid
        h = db.compute_content_hash(title, content)
        if category is not None:
            db.get_or_create_translation(aid, h)
            db.save_translation_chunk(aid, h, 0, 1, content, f"번역-{category}", status="completed")

    db.init_db()

    assert db.get_article_by_url("https://example.com/econ-1") is None
    assert db.get_article_by_url("https://example.com/world-1") is None
    assert db.get_article_by_url("https://example.com/ai-1") is not None
    assert db.get_article_by_url("https://example.com/it-1") is not None
    assert db.get_article_by_url("https://example.com/legacy-null") is not None

    with db._connect() as conn:
        trans_article_ids = {
            row["article_id"] for row in conn.execute("SELECT article_id FROM article_translations").fetchall()
        }
        chunk_article_ids = {
            row["article_id"] for row in conn.execute("SELECT article_id FROM translation_chunks").fetchall()
        }

    assert trans_article_ids == {ids["https://example.com/ai-1"], ids["https://example.com/it-1"]}
    assert chunk_article_ids == {ids["https://example.com/ai-1"], ids["https://example.com/it-1"]}


def test_cleanup_removed_categories_is_idempotent(temp_db):
    """경제·국제 기사가 없을 때 cleanup_removed_categories()를 반복 실행해도 0건을 반환하고 안전하다."""
    db.save_article(
        {
            "url": "https://example.com/ai-only",
            "source": "arXiv",
            "title": "AI Paper",
            "content": "Paper abstract",
            "published_at": "2026-11-12T00:00:00Z",
            "crawled_at": "2026-11-12T01:00:00",
            "major_category": "AI",
        }
    )
    assert db.cleanup_removed_categories() == 0
    assert db.cleanup_removed_categories() == 0
    assert db.get_article_by_url("https://example.com/ai-only") is not None

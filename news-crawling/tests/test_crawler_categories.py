"""모든 크롤러의 Category 부여 및 경제·국제 수집 제거 의도 테스트."""

import importlib
import json
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

import config
import crawlers
from crawlers import (
    arxiv,
    devto,
    geeknews,
    github_trending,
    google_news,
    huggingface,
    naver,
    reddit_ai,
)
from crawlers._http import create_safe_client


def _mock_client_factory(handler):
    transport = httpx.MockTransport(handler)
    return lambda **kw: create_safe_client(transport=transport, **kw)


def _naver_handler(requested_urls: list[str] | None = None):
    body = "국내 인공지능 기술 개발과 소프트웨어 보안 인프라 투자가 확대되고 있습니다. " * 5

    def respond(req: httpx.Request) -> httpx.Response:
        if requested_urls is not None:
            requested_urls.append(str(req.url))
        if req.url.path == "/section/105":
            html = (
                '<html><body><a class="sa_text_title" href="https://n.news.naver.com/mnews/article/001/105">'
                "차세대 클라우드 보안 기술 공개</a></body></html>"
            )
            return httpx.Response(200, text=html, headers={"Content-Type": "text/html"})
        if req.url.path == "/section/101":
            html = (
                '<html><body><a class="sa_text_title" href="https://n.news.naver.com/mnews/article/001/101">'
                "기준금리 동결 및 환율 전망</a></body></html>"
            )
            return httpx.Response(200, text=html, headers={"Content-Type": "text/html"})
        if req.url.path == "/section/104":
            html = (
                '<html><body><a class="sa_text_title" href="https://n.news.naver.com/mnews/article/001/104">'
                "국제 원유 공급망 변화 논의</a></body></html>"
            )
            return httpx.Response(200, text=html, headers={"Content-Type": "text/html"})
        return httpx.Response(
            200,
            text=f'<html><body><article id="dic_area">{body}</article></body></html>',
            headers={"Content-Type": "text/html"},
        )

    return respond


def _google_news_handler(requested_queries: list[str] | None = None):
    def respond(req: httpx.Request) -> httpx.Response:
        if req.url.host == "news.google.com" and req.url.path == "/rss/search":
            query = parse_qs(urlsplit(str(req.url)).query).get("q", [""])[0]
            if requested_queries is not None:
                requested_queries.append(query)
            if "economy" in query.lower() or "markets" in query.lower() or "business" in query.lower():
                rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
                <rss version="2.0"><channel><item>
                  <title>Global Markets Outlook</title>
                  <link>https://publisher.example/economy-news</link>
                  <description>Economy summary</description>
                </item></channel></rss>"""
                return httpx.Response(200, text=rss_xml, headers={"Content-Type": "application/xml; charset=utf-8"})
            rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
            <rss version="2.0"><channel><item>
              <title>OpenAI Introduces Reasoning Model</title>
              <link>https://publisher.example/ai-news</link>
              <description>AI summary</description>
            </item></channel></rss>"""
            return httpx.Response(200, text=rss_xml, headers={"Content-Type": "application/xml; charset=utf-8"})

        if req.url.path == "/economy-news":
            html = (
                "<html><body><article><h1>Global Markets Outlook</h1>"
                "<p>Central bank policy rates and sovereign bond yields shifted sharply across major financial centers this week as investors reassessed inflation forecasts.</p>"
                "<p>Equity benchmarks in Europe and Asia traded mixed while energy traders tracked shipping lane disruptions and quarterly industrial production numbers.</p>"
                "<p>Corporate treasurers reported tighter credit conditions for mid-sized exporters navigating currency volatility across emerging markets.</p>"
                "</article></body></html>"
            )
            return httpx.Response(200, text=html, headers={"Content-Type": "text/html; charset=utf-8"})

        html = (
            "<html><body><article><h1>OpenAI Introduces Reasoning Model</h1>"
            "<p>New generative artificial intelligence systems improve multi-step reasoning accuracy and tool-calling reliability across complex software engineering tasks.</p>"
            "<p>Researchers demonstrated strong gains on mathematical verification, code generation, and long-context retrieval evaluations compared with prior releases.</p>"
            "<p>Enterprise teams are evaluating inference latency and safety guardrails before deploying the updated foundation model in production workflows.</p>"
            "</article></body></html>"
        )
        return httpx.Response(200, text=html, headers={"Content-Type": "text/html; charset=utf-8"})

    return respond


def test_config_allows_only_ai_and_it_categories():
    """설정 모듈의 허용 Category 목록에는 AI와 IT만 포함되고 경제·국제는 제외된다."""
    assert config.MAJOR_CATEGORIES == ["AI", "IT"]


def test_naver_collects_only_it_section_and_assigns_it_category():
    """네이버뉴스 크롤러는 IT/과학(105) 섹션만 수집하고 모든 기사에 major_category='IT'를 부여한다."""
    requested_urls: list[str] = []

    with patch("crawlers.naver.create_safe_client", side_effect=_mock_client_factory(_naver_handler(requested_urls))):
        articles = naver.fetch()

    assert len(articles) == 1
    assert articles[0]["title"] == "차세대 클라우드 보안 기술 공개"
    assert articles[0]["major_category"] == "IT"
    assert "https://news.naver.com/section/105" in requested_urls
    assert not any("/section/101" in u or "/section/104" in u for u in requested_urls)


def test_google_news_collects_only_ai_query_and_excludes_economy():
    """Google News 크롤러는 경제 검색어를 제거하고 AI 검색어 결과만 major_category='AI'로 수집한다."""
    requested_queries: list[str] = []

    with patch(
        "crawlers.google_news.create_safe_client",
        side_effect=_mock_client_factory(_google_news_handler(requested_queries)),
    ):
        articles = google_news.fetch()

    assert len(requested_queries) == 1
    assert "economy" not in requested_queries[0].lower()
    assert "markets" not in requested_queries[0].lower()
    assert "business" not in requested_queries[0].lower()
    assert len(articles) == 1
    assert articles[0]["title"] == "OpenAI Introduces Reasoning Model"
    assert articles[0]["major_category"] == "AI"


def test_huggingface_papers_fallback_assigns_ai_category():
    """Hugging Face 블로그 피드 실패 시 Daily Papers 대체 경로로 수집한 기사에도 major_category='AI'가 부여된다."""
    papers_html = '<html><body><a href="/papers/2611.99999"><h3>Efficient Sparse Transformers</h3></a></body></html>'
    paper_html = (
        "<html><body><main><section><h1>Efficient Sparse Transformers</h1><h2>Abstract</h2>"
        "<p>We evaluate sparse attention routing across multi-node clusters and measure throughput gains during long-context decoding.</p>"
        "<p>Experiments demonstrate significant memory bandwidth reductions while preserving accuracy across reasoning and retrieval benchmarks.</p>"
        "</section></main></body></html>"
    )

    def respond(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/blog/feed.xml":
            return httpx.Response(503)
        if req.url.path == "/papers":
            return httpx.Response(200, text=papers_html, headers={"Content-Type": "text/html"})
        return httpx.Response(200, text=paper_html, headers={"Content-Type": "text/html"})

    with patch("crawlers.huggingface.create_safe_client", side_effect=_mock_client_factory(respond)):
        articles = huggingface.fetch()

    assert len(articles) == 1
    assert articles[0]["major_category"] == "AI"


def test_all_crawlers_return_only_ai_or_it_category_through_get_all_articles(monkeypatch: pytest.MonkeyPatch):
    """활성화된 모든 크롤러가 반환하는 기사는 예외 없이 AI 또는 IT 카테고리 중 하나를 가진다."""
    monkeypatch.setenv("REDDIT_ENABLED", "true")
    importlib.reload(config)
    importlib.reload(crawlers)

    try:
        geeknews_xml = (
            '<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
            "<title>GeekNews AI Agent Trend</title>"
            '<link href="https://news.hada.io/topic?id=100"/>'
            "<content type='text'>GeekNews 본문 요약 내용입니다.</content>"
            "</entry></feed>"
        )
        reddit_xml = (
            '<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
            "<title>Local LLM Quantization Guide</title>"
            '<link href="https://www.reddit.com/r/LocalLLaMA/comments/100"/>'
            "<content type='text'>Detailed quantization benchmark for open weights.</content>"
            "</entry></feed>"
        )
        github_html = (
            '<html><body><article class="Box-row">'
            '<h2><a href="/org/open-agent">org / open-agent</a></h2>'
            "<p>Open source AI coding assistant</p>"
            '<span itemprop="programmingLanguage">Python</span>'
            "</article></body></html>"
        )
        hf_feed_xml = (
            '<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><item>'
            "<title>Open Foundation Model Release</title>"
            "<link>https://huggingface.co/blog/open-model</link>"
            "<description>Model release summary</description>"
            "</item></channel></rss>"
        )
        hf_post_html = (
            "<html><body><main><div class='blog-content prose'>"
            "<p>Detailed evaluation of open-weight transformer architecture, quantization strategies, and distributed inference efficiency.</p>"
            "<p>Benchmarks across reasoning, coding, and multilingual understanding highlight steady improvements over baseline checkpoints.</p>"
            "<p>Training scripts, model weights, and reproducible evaluation suites are published for community developers and researchers.</p>"
            "</div></main></body></html>"
        )
        arxiv_xml = (
            '<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
            "<title>Scaling Reasoning in Language Models</title>"
            "<summary>We study scaling laws for reasoning tokens.</summary>"
            '<link rel="alternate" href="https://arxiv.org/abs/2612.00001"/>'
            "</entry></feed>"
        )

        def hf_respond(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/blog/feed.xml":
                return httpx.Response(200, text=hf_feed_xml, headers={"Content-Type": "application/xml"})
            return httpx.Response(200, text=hf_post_html, headers={"Content-Type": "text/html"})

        def devto_respond(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/api/articles":
                return httpx.Response(
                    200,
                    text=json.dumps(
                        [
                            {
                                "id": 501,
                                "title": "Building Agents with Python",
                                "url": "https://dev.to/example/building-agents",
                                "description": "Agent guide",
                                "tag_list": ["ai", "python"],
                            }
                        ]
                    ),
                    headers={"Content-Type": "application/json"},
                )
            return httpx.Response(
                200,
                text=json.dumps({"body_markdown": "Detailed AI agent tutorial body. " * 10}),
                headers={"Content-Type": "application/json"},
            )

        with (
            patch.object(naver, "create_safe_client", side_effect=_mock_client_factory(_naver_handler())),
            patch.object(google_news, "create_safe_client", side_effect=_mock_client_factory(_google_news_handler())),
            patch.object(
                geeknews,
                "create_safe_client",
                side_effect=_mock_client_factory(
                    lambda req: httpx.Response(200, text=geeknews_xml, headers={"Content-Type": "application/atom+xml"})
                ),
            ),
            patch.object(
                reddit_ai,
                "create_safe_client",
                side_effect=_mock_client_factory(
                    lambda req: httpx.Response(200, text=reddit_xml, headers={"Content-Type": "application/atom+xml"})
                ),
            ),
            patch.object(
                github_trending,
                "create_safe_client",
                side_effect=_mock_client_factory(
                    lambda req: httpx.Response(200, text=github_html, headers={"Content-Type": "text/html"})
                ),
            ),
            patch.object(huggingface, "create_safe_client", side_effect=_mock_client_factory(hf_respond)),
            patch.object(
                arxiv,
                "create_safe_client",
                side_effect=_mock_client_factory(
                    lambda req: httpx.Response(200, text=arxiv_xml, headers={"Content-Type": "application/atom+xml"})
                ),
            ),
            patch.object(devto, "create_safe_client", side_effect=_mock_client_factory(devto_respond)),
        ):
            all_articles = crawlers.get_all_articles()
    finally:
        monkeypatch.delenv("REDDIT_ENABLED", raising=False)
        importlib.reload(config)
        importlib.reload(crawlers)

    sources_seen = {article["source"] for article in all_articles}
    assert sources_seen == {
        "네이버뉴스",
        "Google News",
        "GeekNews",
        "Reddit AI",
        "GitHub Trending",
        "Hugging Face",
        "arXiv",
        "dev.to",
    }

    for article in all_articles:
        assert article.get("major_category") in {"AI", "IT"}

    by_source = {article["source"]: article["major_category"] for article in all_articles}
    assert by_source["네이버뉴스"] == "IT"
    assert by_source["Google News"] == "AI"
    assert by_source["GeekNews"] == "AI"
    assert by_source["Reddit AI"] == "AI"
    assert by_source["GitHub Trending"] == "AI"
    assert by_source["Hugging Face"] == "AI"
    assert by_source["arXiv"] == "AI"
    assert by_source["dev.to"] == "AI"

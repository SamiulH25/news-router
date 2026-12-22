from datetime import UTC, datetime, timedelta

import pytest

from newsrouter.ingest.parse import NotAFeed, canonicalize, clean_text, parse_feed

NOW = datetime(2026, 12, 21, 12, tzinfo=UTC)


def rss(*items: str, encoding="utf-8") -> bytes:
    return (
        f'<?xml version="1.0" encoding="{encoding}"?><rss version="2.0"><channel>'
        f"<title>T</title><link>https://news.test</link>{''.join(items)}</channel></rss>"
    ).encode(encoding)


DATED = "<pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate>"


def item(title="A perfectly good headline", link="https://news.test/a", extra="", date=DATED):
    return f"<item><title>{title}</title><link>{link}</link>{date}{extra}</item>"


def parse(body: bytes, content_type="application/rss+xml"):
    return parse_feed(
        body,
        content_type=content_type,
        url="https://news.test/feed",
        now=NOW,
        max_age=timedelta(hours=72),
    )


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://News.test/a/?utm_source=x&at_medium=RSS#top", "https://news.test/a"),
        ("https://news.test/a?id=2&b=1&cmp=rss", "https://news.test/a?b=1&id=2"),
        ("https://news.test:8443/a", "https://news.test:8443/a"),
        ("https://news.test", "https://news.test/"),
        ("mailto:a@news.test", None),
        ("https://news.test:notaport/a", None),
    ],
)
def test_canonicalize(url, expected):
    assert canonicalize(url) == expected


def test_same_article_with_different_tracking_is_one_entry():
    feed = parse(
        rss(
            item(link="https://news.test/a?utm_source=rss"),
            item(link="https://news.test/a?utm_source=twitter"),
        )
    )
    assert (feed.total, len(feed.entries)) == (2, 1)


def test_dates_old_future_and_missing():
    def dated(name, value):
        return item(link=f"https://news.test/{name}", date=f"<pubDate>{value}</pubDate>")

    feed = parse(
        rss(
            dated("fresh", "Mon, 21 Dec 2026 05:00:00 -0500"),
            dated("old", "Tue, 01 Dec 2026 10:00:00 GMT"),
            dated("future", "Fri, 25 Dec 2026 10:00:00 GMT"),
            item(link="https://news.test/undated", date=""),
        )
    )
    dates = {e.canonical_url.rsplit("/", 1)[1]: e.published_at for e in feed.entries}
    assert dates == {
        "fresh": datetime(2026, 12, 21, 10, tzinfo=UTC),
        "future": NOW,
    }


def test_abandoned_feed_reports_its_newest_date():
    feed = parse(rss(item(date="<pubDate>Tue, 18 Apr 2023 10:00:00 GMT</pubDate>")))
    assert feed.entries == []
    assert feed.newest_at == datetime(2023, 4, 18, 10, tzinfo=UTC)


def test_section_pages_and_unusable_titles_are_dropped():
    feed = parse(
        rss(
            item(link="https://news.test/topics/economy"),
            item(link="https://news.test/world/live/2026-storm"),
            item(title="Video", link="https://news.test/b"),
            item(title="https://news.test/c", link="https://news.test/c"),
            item(link="/relative/story"),
        )
    )
    assert [e.url for e in feed.entries] == ["https://news.test/relative/story"]


def test_summary_is_plain_text_and_not_a_copy_of_the_title():
    feed = parse(
        rss(
            item(
                link="https://news.test/a",
                extra="<description>&lt;p&gt;Rates &lt;b&gt;rose&lt;/b&gt; &amp;amp; fell"
                "&lt;/p&gt;</description>",
            ),
            item(
                link="https://news.test/b",
                extra="<description>A perfectly good headline</description>",
            ),
        )
    )
    assert [e.summary for e in feed.entries] == ["Rates rose & fell", None]


def test_encoding_comes_from_the_feed():
    body = rss(item(title="Élections à Montréal"), encoding="iso-8859-1")
    assert parse(body).entries[0].title == "Élections à Montréal"


def test_html_page_is_not_a_feed():
    with pytest.raises(NotAFeed):
        parse(b"<html><head><title>Hi</title></head><body>x</body></html>", "text/html")


def test_clean_text_removes_nul():
    assert clean_text("a&#0;\x00 b").replace("\ufffd", "") == "a b"

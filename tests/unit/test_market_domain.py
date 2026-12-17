# ruff: noqa: E501
from app.domain import market

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Kara raises $8.2M to cool AI chips</title><link>https://x.example.com/1</link><guid>g1</guid>
<pubDate>Wed, 17 Dec 2026 10:00:00 +0000</pubDate><description>&lt;p&gt;Round led by A&lt;/p&gt;</description></item>
<item><title>FincFriends raises Rs 393 Cr in debt</title><link>https://x.example.com/2</link></item>
<item><title>Nothing Joins Smartphone Price Hike Wave, Raises Rates By \xe2\x82\xb92,000</title><link>https://x.example.com/3</link></item>
<item><title>Vanta lays off 16% of staff</title><link>https://x.example.com/4</link></item>
<item><title>India and EU seal historic FTA</title><link>https://x.example.com/5</link></item>
<item><title>Acme secures Series B</title><link>javascript:alert(1)</link></item>
</channel></rss>"""


def test_only_funding_and_layoff_headlines_survive():
    items = market.parse_feed(RSS)

    assert [(i.kind, i.company_name) for i in items] == [
        ("funding", "Kara"),
        ("funding", "FincFriends"),
        ("layoff", "Vanta"),
    ]
    assert items[0].amount_text == "$8.2M"
    assert items[0].summary == "Round led by A"


def test_a_price_hike_is_not_a_funding_event():
    assert market.classify_headline("Nothing Raises Rates By \u20b92,000") is None


def test_a_feed_that_declares_entities_is_refused():
    assert market.parse_feed(b'<!DOCTYPE x [<!ENTITY a "b">]><rss><channel/></rss>') == []


def test_hn_hiring_comments_become_items_with_a_company():
    thread = {
        "children": [
            {
                "id": 7,
                "text": "Acme | Backend Engineer | Bengaluru | REMOTE<p>Apply at jobs@acme.example",
            },
            {"id": 8, "text": None},
        ]
    }

    [item] = market.parse_hn_hiring(thread)

    assert item.company_name == "Acme" and item.kind == "hiring"
    assert market.is_india_relevant(item.summary)

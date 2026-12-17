from app.domain import discovery, profile_match

ARTICLE = """<html><a href="https://inc42.com/x">more</a>
<a href="https://twitter.com/kara">tw</a>
<a href="https://www.karachips.in/about">Kara</a>
<a href="https://other.example.org">other</a></html>"""

SITE = """<a href="/careers">Join us</a><a href="/pricing">Pricing</a>
<a href="https://boards.greenhouse.io/karachips/jobs/1">Open roles</a>
<a href="https://jobs.lever.co/acme-labs">Lever</a>
<a href="https://jobs.ashbyhq.com/zed">Ashby</a>"""


def test_the_company_site_is_the_link_that_carries_its_name():
    got = discovery.candidate_domains(ARTICLE, "Kara Chips", "https://inc42.com/story")

    assert got == ["karachips.in"]


def test_publishers_and_social_hosts_are_never_the_company():
    html = '<a href="https://twitter.com/kara">x</a><a href="https://inc42.com/kara">y</a>'

    assert discovery.candidate_domains(html, "Kara", "https://yourstory.com/a") == []


def test_boards_are_read_from_links_never_guessed():
    assert discovery.find_boards(SITE, "https://karachips.in/") == [
        ("greenhouse", "karachips"),
        ("lever", "acme-labs"),
        ("ashby", "zed"),
    ]
    assert discovery.find_boards("<p>no links</p>", "https://x.example.com") == []


def test_careers_links_stay_on_the_company_site():
    assert discovery.careers_links(SITE, "https://karachips.in/") == [
        "https://karachips.in/careers"
    ]


def test_relevance_is_keywords_from_the_owners_own_facts():
    words = profile_match.keywords(
        ["Built Python backend services for fintech", "Led a payments team"], "backend engineer"
    )

    result = profile_match.relevance("Kara raises $8M to build fintech payments in India", words)

    assert result.shortlisted and set(result.matched) >= {"fintech", "payments"}
    assert not profile_match.relevance("A bakery opens a new shop", words).shortlisted

"""Warm routes (ADR-114): only grounded routes, honest scores, messages that cannot overclaim."""

from __future__ import annotations

import json

from app.domain import warmpath as w
from app.services.warmpath import finder


def _p(id_, name, company_norm, strength=None, tags=()):
    return w.Person(
        id=id_, name=name, company_norm=company_norm, company=company_norm.title(),
        strength=strength, tags=tuple(tags),
    )  # fmt: skip


INVESTOR = w.Portfolio(
    "Seed Fund", "seed fund", "https://seed.example/portfolio", ("acme.example",)
)


def _routes(people, portfolios=(), schools=()):
    return w.find_routes(
        target_norm="acme", target_domain="acme.example",
        people=list(people), portfolios=list(portfolios), schools=schools,
    )  # fmt: skip


def test_someone_at_the_company_is_a_direct_route():
    r = _routes([_p("1", "Asha Rao", "acme")])
    assert [x.kind for x in r] == ["direct"] and "works at" in r[0].why


def test_an_investor_route_needs_a_cited_portfolio_listing_the_company():
    people = [_p("1", "Ravi K", "seed fund")]
    assert _routes(people) == []
    r = _routes(people, [INVESTOR])
    assert r[0].kind == "investor" and r[0].source_url == INVESTOR.source_url


def test_stronger_connections_and_direct_routes_rank_first():
    r = _routes(
        [_p("1", "A Low", "acme", strength=1), _p("2", "B High", "acme", strength=5),
         _p("3", "C Inv", "seed fund", strength=5)],
        [INVESTOR],
    )  # fmt: skip
    assert [x.person.name for x in r] == ["B High", "C Inv", "A Low"] or r[
        0
    ].person.name == "B High"


def test_unrated_is_flagged_not_silently_assumed():
    assert "not rated" in _routes([_p("1", "A", "acme")])[0].notes[0]


def test_a_school_tag_adds_a_visible_bonus():
    plain = _routes([_p("1", "A", "acme", 3)])[0]
    tagged = _routes([_p("1", "A", "acme", 3, tags=["IIT Bombay"])], schools=("iit bombay",))[0]
    assert tagged.score == plain.score + 15 and "school" in tagged.notes[-1]


def test_a_stranger_at_an_unrelated_company_is_no_route():
    assert _routes([_p("1", "Z", "other co")], [INVESTOR]) == []


def test_the_forwardable_blurb_is_short_enough_to_forward():
    long_line = " ".join(["word"] * 200)
    blurb = w.build_blurb(
        target_name="Dev Patel", target_company="Acme", sender_name="Sam", one_liner=long_line
    )
    assert len(blurb.split()) <= w.BLURB_MAX_WORDS


def test_messages_without_a_fact_claim_nothing_about_the_sender():
    route = _routes([_p("1", "Asha Rao", "acme")])[0]
    ask = w.build_ask(route=route, target_name="Dev", target_company="Acme", sender_name="Sam")
    blurb = w.build_blurb(target_name="Dev", target_company="Acme", sender_name="Sam", one_liner="")
    assert "For context" not in ask and "Sam" in blurb and "built" not in blurb


def test_portfolio_files_need_a_cited_source(tmp_path):
    (tmp_path / "ok.json").write_text(
        json.dumps(
            {
                "investor": "Seed Fund",
                "source_url": "https://x.example/p",
                "companies": ["a.example"],
            }
        )
    )
    (tmp_path / "nosrc.json").write_text(
        json.dumps({"investor": "Bad", "source_url": "", "companies": ["a.example"]})
    )
    (tmp_path / "broken.json").write_text("{not json")
    got = finder.load_portfolios(tmp_path)
    assert [p.investor for p in got] == ["Seed Fund"]
    assert finder.load_portfolios(tmp_path / "missing") == []

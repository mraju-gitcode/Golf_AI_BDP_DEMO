"""Knowledge database: tables, page citations, audience and policy filtering."""
import sqlite3

from golfpm import knowledge
from golfpm.agents import tech_support


def test_database_tables_and_page_citations():
    con = knowledge.build(force=True)
    docs = con.execute("SELECT COUNT(*) FROM kb_documents").fetchone()[0]
    chunks = con.execute("SELECT COUNT(*) FROM kb_chunks").fetchone()[0]
    paged = con.execute("SELECT citation_url FROM kb_chunks WHERE doc_id='KB-ROTOR-TS' AND page=9").fetchone()
    con.close()
    assert docs >= 15 and chunks >= 50
    assert paged[0].startswith("https://www.rainbird.com/") and paged[0].endswith("#page=9")


def test_search_cites_title_page_and_url():
    hit = knowledge.search("fairway rotor pops up but stays in one position and doesn't rotate", k=1, audience="public")[0]
    assert (hit["doc_id"], hit["page"]) == ("KB-ROTOR-TS", 9)
    assert "page 9" in knowledge.cite(hit) and "#page=9" in knowledge.cite(hit)


def test_decoder_question_goes_to_decoder_guide():
    hit = knowledge.search("all the stations on hole 7 won't come on from CirrusPRO, decoder problem?", k=1, audience="public")[0]
    assert hit["doc_id"] == "KB-DECODER-TS"


def test_customer_search_excludes_internal_and_policy():
    for h in knowledge.search("warranty rotor years lot 2291 swing joint", k=10, audience="public"):
        assert h["audience"] == "public" and h["scope"] != "policy"


def test_off_topic_question_is_not_answered():
    body, sources = tech_support.answer_from_sources("Can the controller send text messages to my phone?")
    assert body is None and sources == []


def test_reply_carries_page_citation():
    body, sources = tech_support.answer_from_sources("Our 752 rotor on hole 9 pops up but does not rotate")
    assert sources[0]["page"] == 9 and "page 9" in body and "#page=9" in body

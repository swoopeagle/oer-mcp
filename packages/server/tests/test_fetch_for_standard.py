"""fetch_for_standard ranking + filtering, with seeded alignments (no Ollama)."""

import pytest

from oer_server import queries
from oer_shared.db import connect


def _book(conn, schema="main"):
    conn.execute(
        f"INSERT INTO {schema}.sources VALUES ('openstax','OpenStax','CC BY-NC-SA 4.0',"
        "'u','https://openstax.org','2026-06-10',datetime('now'))"
    )
    conn.execute(
        f"INSERT INTO {schema}.books (id, source_id, title, subject, grade_band, license, url)"
        " VALUES ('b','openstax','Prealgebra 2e','mathematics','6-8','CC BY-NC-SA 4.0','u')"
    )


def _chunk(conn, cid, ctype="exposition", schema="main"):
    conn.execute(
        f"INSERT INTO {schema}.chunks (id, book_id, source_id, title, content, content_type,"
        " word_count, source_url, attribution, last_verified)"
        f" VALUES (?,'b','openstax',?, 'body text','{ctype}',2,'u','OpenStax attr','2026-06-10')",
        (cid, f"title {cid}"),
    )


def _align(conn, cid, score, src, schema="main"):
    conn.execute(
        f"INSERT INTO {schema}.standard_alignments (chunk_id, standard_id, standard_system,"
        " alignment_score, alignment_source) VALUES (?,?,'ccss',?,?)",
        (cid, "CCSS.MATH.6.RP.A.3", score, src),
    )


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "core.db", create=True)
    _book(c)
    yield c
    c.close()


def test_no_content_returns_envelope_with_empty_results(conn):
    out = queries.fetch_for_standard(conn, "CCSS.MATH.6.RP.A.3")
    assert out["count"] == 0
    assert out["results"] == []
    assert "reason" in out
    assert out["available_sources"] == ["openstax"]


def test_confidence_hierarchy_beats_raw_score(conn):
    # a publisher_guide at 0.90 must outrank an embedding at 0.98
    _chunk(conn, "emb"); _align(conn, "emb", 0.98, "embedding")
    _chunk(conn, "pub"); _align(conn, "pub", 0.90, "publisher_guide")
    conn.commit()
    out = queries.fetch_for_standard(conn, "CCSS.MATH.6.RP.A.3", limit=2)
    assert [r["chunk_id"] for r in out["results"]] == ["pub", "emb"]
    assert out["results"][0]["alignment_source"] == "publisher_guide"
    assert out["count"] == 2


def test_worked_example_outranks_facilitation_exposition(conn):
    # Content usefulness leads the sort (D-retrieval): a worked example surfaces
    # above a publisher_guide exposition, even though its alignment confidence is
    # lower. Without this, IM facilitation prose (publisher_guide exposition)
    # buried worked examples that are far better grounding material.
    _chunk(conn, "expo", ctype="exposition"); _align(conn, "expo", 0.95, "publisher_guide")
    _chunk(conn, "we", ctype="worked_example"); _align(conn, "we", 0.72, "embedding")
    conn.commit()
    out = queries.fetch_for_standard(conn, "CCSS.MATH.6.RP.A.3", limit=2)
    assert [r["chunk_id"] for r in out["results"]] == ["we", "expo"]
    assert out["results"][0]["content_type"] == "worked_example"


def test_llm_verified_tier_serializes_and_ranks(conn):
    # regression: llm_verified must be a valid alignment_source (D20) and
    # outrank raw embedding even at a lower score
    _chunk(conn, "emb"); _align(conn, "emb", 0.95, "embedding")
    _chunk(conn, "ver"); _align(conn, "ver", 0.90, "llm_verified")
    conn.commit()
    out = queries.fetch_for_standard(conn, "CCSS.MATH.6.RP.A.3", limit=2)
    assert [r["chunk_id"] for r in out["results"]] == ["ver", "emb"]
    assert out["results"][0]["alignment_source"] == "llm_verified"


def test_filters_and_include_content(conn):
    _chunk(conn, "expo", "exposition"); _align(conn, "expo", 0.9, "embedding")
    _chunk(conn, "ex", "worked_example"); _align(conn, "ex", 0.95, "embedding")
    conn.commit()
    only = queries.fetch_for_standard(
        conn, "CCSS.MATH.6.RP.A.3", content_type="worked_example"
    )
    assert [r["chunk_id"] for r in only["results"]] == ["ex"]
    light = queries.fetch_for_standard(
        conn, "CCSS.MATH.6.RP.A.3", include_content=False
    )
    assert all(r["content"] is None for r in light["results"])
    assert all(r["attribution"] for r in light["results"])  # attribution always present (D4)


def test_either_ccss_id_spelling_finds_the_stored_one(conn, tmp_path):
    import sqlite3

    _chunk(conn, "c1"); _align(conn, "c1", 0.9, "embedding")  # stored WITH letter: 6.RP.A.3
    conn.commit()
    assert queries.fetch_for_standard(conn, "CCSS.MATH.6.RP.3")["count"] == 1

    conn.execute("UPDATE standard_alignments SET standard_id = 'CCSS.MATH.6.RP.3'")
    conn.commit()  # stored WITHOUT letter
    assert queries.fetch_for_standard(conn, "CCSS.MATH.6.RP.A.3")["count"] == 1
    # both spellings stored for one standard (publisher rows vs embedding rows): get both
    _chunk(conn, "c2"); _align(conn, "c2", 0.8, "publisher_guide")
    conn.commit()
    assert queries.fetch_for_standard(conn, "CCSS.MATH.6.RP.3")["count"] == 2

    # a typo is 'unknown_standard', a real standard with no content is not
    sg_path = tmp_path / "sg.db"
    sg = sqlite3.connect(sg_path)
    sg.execute("CREATE TABLE standards (id TEXT PRIMARY KEY)")
    sg.execute("INSERT INTO standards VALUES ('CCSS.MATH.7.NS.1')")
    sg.commit(); sg.close()
    typo = queries.fetch_for_standard(conn, "CCSS.MATH.9.ZZ.1", sg_db_path=sg_path)
    assert typo["result"] == "unknown_standard" and typo["count"] == 0
    gap = queries.fetch_for_standard(conn, "CCSS.MATH.7.NS.A.1", sg_db_path=sg_path)
    assert "result" not in gap and gap["standard_id"] == "CCSS.MATH.7.NS.1"


def test_failed_embedder_is_not_retried_for_a_while(monkeypatch):
    import httpx
    from oer_server import embedding

    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise httpx.ConnectError("down")

    monkeypatch.setattr(embedding.httpx, "post", boom)
    monkeypatch.setattr(embedding, "_down_until", 0.0)
    for _ in range(3):
        with pytest.raises(Exception):
            embedding.embed_query("x")
    assert len(calls) == 1

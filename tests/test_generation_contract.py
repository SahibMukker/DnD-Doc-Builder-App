"""The request contract (generation/contract.py): today's prompts build the request that was last
recorded for Wren's guide.intro, and its replay is committed. When a prompt change is meant, this is
the one test that fails: re-record it on purpose (`dnd-doc-builder claude contract --record`)."""
from __future__ import annotations

from dnd_doc_builder.generation import contract as T
from dnd_doc_builder.generation.client import Client, text_of
from dnd_doc_builder.generation.replay import COMMITTED, Store, request_key
from dnd_doc_builder.generation.schema import parse_output


def test_todays_request_is_the_recorded_one():
    _, req = T.build(Client("test", mode="replay"))
    want = T.stored()
    assert request_key(req) == want["request_sha256"], (
        "the prompts changed: if that's meant, re-record with `dnd-doc-builder claude contract --record`")
    out, why = parse_output(text_of(Store(COMMITTED, COMMITTED).load(want["request_sha256"])["response"]))
    assert out is not None, why

"""Offline tests of the tools alone, on the stand-in API (conftest.py): the schema aisuite reads from them, every call,
its cut, every refusal."""

import json

import pytest
from aisuite.utils.tools import Tools

import aisuite_datacircle
from aisuite_datacircle import TOOL_NAMES, datacircle_tools, run


def test_schema_as_aisuite_reads_it():
    specs = Tools(datacircle_tools()).tools()
    assert [spec["function"]["name"] for spec in specs] == TOOL_NAMES
    for spec in specs:
        function = spec["function"]
        assert spec["type"] == "function" and "https://datacircle.dev" in function["description"]
        assert "Args:" not in function["description"] and "Returns:" not in function["description"]
        assert all(prop["description"] for prop in function["parameters"]["properties"].values())
        for prop in function["parameters"]["properties"].values():  # a provider refuses any other (0.1.12's "typing.Optional[str]")
            assert {part["type"] for part in prop.get("anyOf", [prop])} <= {"string", "integer", "null"}, prop
    best = specs[1]["function"]["parameters"]
    assert best["required"] == ["slug"] and list(best["properties"]) == ["slug", "limit"]
    assert list(specs[2]["function"]["parameters"]["properties"]) == ["api", "query", "sort", "limit", "offset"]
    assert not specs[2]["function"]["parameters"].get("required")
    assert [f.__name__ for f in datacircle_tools(["datacircle_provider"])] == ["datacircle_provider"]
    with pytest.raises(ValueError, match="no tool 'nope'"):
        datacircle_tools(["nope"])
    with pytest.raises(TypeError):
        datacircle_tools("datacircle_provider")
    assert aisuite_datacircle.__version__ == "0.1.0"


def test_each_tool(stub):
    apis = run("datacircle_list_apis", {"query": "email"})
    assert apis == {"total": 1, "apis": [{"api": "Employee email", "slug": "email-finder", "plans": 9, "providers": 3}]}
    assert run("datacircle_list_apis", "{}")["total"] == 2
    best = run("datacircle_best_plans", '{"slug": "Email Finder", "limit": "1"}')
    assert best["plans"] == [{"api": "Employee email", "rank": 1, "provider": "Hunter", "plan": "Starter", "score": 80.1,
                              "perThousand": 4.9, "page": "https://datacircle.dev/x"}]
    assert stub.seen[-1] == ("/v1/apis/email-finder/best", {"limit": "1"}, "aisuite-datacircle/0.1.0")
    plans = run("datacircle_search_plans", {"api": "email-finder", "sort": "Price", "limit": 5, "offset": 0})
    assert plans["total"] == 1
    assert stub.seen[-1][1] == {"api": "email-finder", "sort": "price", "limit": "5", "offset": "0"}
    provider = run("datacircle_provider", {"slug": "Bright Data", "unknown": 1})
    assert provider["apis"][0]["best"]["plan"] == "Pro" and provider["apis"][0]["plans"] == 2
    json.dumps(provider)  # what aisuite does with it


def test_refusals(stub):
    assert "the slugs: email-finder, linkedin-profile" in run("datacircle_best_plans", {"slug": "nope"})["error"]
    assert "Give an API's slug" in run("datacircle_best_plans", {})["error"]
    assert "limit must be from 1 to 50" in run("datacircle_best_plans", {"slug": "x", "limit": 99})["error"]
    assert "whole number" in run("datacircle_search_plans", {"limit": 2.5})["error"]
    assert "sort must be" in run("datacircle_search_plans", {"sort": "cheap"})["error"]
    assert "answered 503: down for a minute" in run("datacircle_search_plans", {"query": "down"})["error"]
    assert "no JSON object" in run("datacircle_provider", "{not json")["error"]
    assert "Give a provider's slug" in run("datacircle_provider", "[1]")["error"]
    assert "no provider" in run("datacircle_provider", {"slug": "nope"})["error"]
    with pytest.raises(ValueError):
        run("nope", {})


def test_one_wait_on_429(stub):
    assert run("datacircle_search_plans", {"query": "busy"})["total"] == 1
    assert "429 twice" in run("datacircle_search_plans", {"query": "always-busy"})["error"]


def test_out_of_reach(monkeypatch):
    monkeypatch.setattr(aisuite_datacircle._api, "BASE_URL", "http://127.0.0.1:9/v1")
    assert "could not be reached" in run("datacircle_list_apis")["error"]

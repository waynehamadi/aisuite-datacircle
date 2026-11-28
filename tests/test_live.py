"""Each tool on the live API, https://api.datacircle.dev/v1: run with DATACIRCLE_LIVE=1."""

import os

import pytest
from aisuite.utils.tools import Tools

from aisuite_datacircle import _api, datacircle_tools, run

pytestmark = pytest.mark.skipif(os.environ.get("DATACIRCLE_LIVE") != "1", reason="DATACIRCLE_LIVE=1 calls the live API")


def test_live(monkeypatch):
    monkeypatch.setattr(_api, "BASE_URL", "https://api.datacircle.dev/v1")
    apis = run("datacircle_list_apis", {"query": "email finder", "limit": 3})
    assert apis["total"] >= 1 and apis["apis"][0]["slug"] and len(apis["apis"]) <= 3
    best = run("datacircle_best_plans", {"slug": "email-finder", "limit": 3})
    assert 1 <= len(best["plans"]) <= 3 and all(plan["provider"] and plan.get("page") for plan in best["plans"])
    plans = run("datacircle_search_plans", {"api": "email-finder", "sort": "price", "limit": 2})
    assert plans["total"] >= 1 and len(plans["plans"]) <= 2
    slug = _api.slug(best["plans"][0]["provider"])
    provider = run("datacircle_provider", {"slug": best["plans"][0]["provider"]})
    assert provider["slug"] == slug and provider["apis"] and "plans" in provider["apis"][0]
    refused = run("datacircle_best_plans", {"slug": "no-such-api"})
    assert "answered 404" in refused["error"] and "email-finder" in refused["error"]
    _, messages = Tools(datacircle_tools()).execute_tool(
        [{"id": "c", "function": {"name": "datacircle_list_apis", "arguments": "{}"}}])
    assert messages[0]["tool_call_id"] == "c" and '"total": ' in messages[0]["content"]

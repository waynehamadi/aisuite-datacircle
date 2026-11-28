"""Tools for aisuite on Datacircle's open API, https://api.datacircle.dev/v1: no key, no account.

Each tool is a plain typed function with a docstring. aisuite reads its schema from them (the types from the
signature, the description and each argument's from the Google-style docstring), checks the model's arguments with
pydantic and runs it: in chat.completions.create(tools=[...], max_turns=...), its async acreate, an Agent's Runner, or
an app's own loop through aisuite.utils.tools.Tools. A tool makes one HTTPS GET and returns the API's answer as a dict,
which aisuite gives the model as JSON text. A refusal (an unknown slug, an argument out of range, the API out of reach)
is the dict {"error": the API's words}, never an exception, which would end aisuite's loop: the model can call again
and the chat goes on.

No `from __future__ import annotations` here: aisuite builds each tool's pydantic model from its signature's types.
Each optional argument is Optional[...] = None, so a model's null for it passes pydantic; aisuite writes it as its type
from 0.1.13 (0.1.12 and before give it the type "typing.Optional[int]", which providers refuse).
"""

import json
import urllib.parse
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from aisuite_datacircle import _api


def _answer(function: Callable[..., Any], *args: Any) -> Dict[str, Any]:
    """What a tool gives the model: its answer, or {"error": ...} when the API or its checks refused."""
    try:
        return function(*args)
    except _api.DatacircleError as error:
        return {"error": str(error)}


def _best(plans: Any) -> Optional[Dict[str, Any]]:
    """A provider's best plan on an API: its lowest rank, a plan with no score having none."""
    ranked = sorted(plans, key=lambda plan: plan.get("rank") if isinstance(plan.get("rank"), (int, float)) else float("inf"))
    return _api.brief(ranked[0], ["plan", "score", "perThousand", "page"]) if ranked else None


def _list_apis(query: Any, limit: Any) -> Dict[str, Any]:
    count = _api.whole("limit", limit, 1, 200) or 20
    apis = _api.get("/apis")
    words = [word for word in str(query or "").lower().replace("-", " ").split() if word]
    held = []
    for index, api in enumerate(apis):
        name = f"{api.get('api', '')} {str(api.get('slug', '')).replace('-', ' ')}".lower()
        matched = sum(word in name for word in words)
        if matched or not words:
            held.append((-matched, index, api))
    found = [_api.brief(api, _api.API_KEYS) for _, _, api in sorted(held, key=lambda h: h[:2])]
    return {"total": len(found), "apis": found[:count]}


def _best_plans(slug: Any, limit: Any) -> Dict[str, Any]:
    made = _api.slug(slug)
    if not made:
        raise _api.DatacircleError("Give an API's slug, like 'email-finder': datacircle_list_apis gives every slug")
    answer = _api.get(f"/apis/{urllib.parse.quote(made)}/best", {"limit": _api.whole("limit", limit, 1, 50)})
    return {**answer, "plans": [_api.brief(plan) for plan in answer.get("plans") or []]}


def _search_plans(api: Any, query: Any, sort: Any, limit: Any, offset: Any) -> Dict[str, Any]:
    order = str(sort).strip().lower() if sort not in (None, "") else None
    if order is not None and order not in ("score", "provider", "price"):
        raise _api.DatacircleError(f"sort must be score, provider or price, not {sort!r}")
    params = {"api": api, "query": query, "sort": order, "limit": _api.whole("limit", limit, 1, 50),
              "offset": _api.whole("offset", offset, 0)}
    answer = _api.get("/plans", params)
    return {**answer, "plans": [_api.brief(plan) for plan in answer.get("plans") or []]}


def _provider(slug: Any) -> Dict[str, Any]:
    made = _api.slug(slug)
    if not made:
        raise _api.DatacircleError("Give a provider's slug or name, like 'bright-data' or 'Bright Data'")
    answer = _api.get(f"/providers/{urllib.parse.quote(made)}")
    apis = [{**_api.brief(entry, ["api", "slug", "rank", "bestPage"]), "plans": len(entry.get("plans") or []),
             "best": _best(entry.get("plans") or [])} for entry in answer.get("apis") or []]
    return {**answer, "apis": apis}


# The tools. aisuite's parser of a docstring (docstring_parser) takes its first line as the short description and the
# rest before "Args:" as the long one, and joins them with a blank line: so each description is one line, then what
# it gives after a blank line. sort is a str, not a Literal: a value pydantic refuses ends aisuite's loop with an
# exception, while the tool's own check gives the model its words.

def datacircle_list_apis(query: Optional[str] = None, limit: Optional[int] = None) -> Dict[str, Any]:
    """Lists the GTM APIs on Datacircle's sheet (https://datacircle.dev), with each API's slug, how many plans and providers it has and its best plan. Call it to find an API's slug when you don't know it.

    Gives total, the APIs found, and apis, up to limit of them.

    Args:
        query: Words of the API's name or slug, like 'email' or 'linkedin profile'. The APIs that hold the most of them come first, in the sheet's order when left out.
        limit: How many APIs to give, 1 to 200. 20 when left out, of about 160.

    Returns:
        The API's answer, or {"error": ...} in its words.
    """
    return _answer(_list_apis, query, limit)


def datacircle_best_plans(slug: str, limit: Optional[int] = None) -> Dict[str, Any]:
    """Gives an API's plans best first by their score out of 100 on Datacircle's benchmark (https://datacircle.dev), each with its rank, provider, plan, $ per 1,000 calls and its page: the best providers of an API.

    perThousand is a plan's price of 1,000 items in dollars, pay the plan's whole price in its currency.

    Args:
        slug: The API's slug, like 'email-finder' or 'linkedin-profile', as datacircle_list_apis gives it.
        limit: How many plans to give, 1 to 50. 10 when left out.

    Returns:
        The API's answer, or {"error": ...} in its words.
    """
    return _answer(_best_plans, slug, limit)


def datacircle_search_plans(api: Optional[str] = None, query: Optional[str] = None, sort: Optional[str] = None,
                            limit: Optional[int] = None, offset: Optional[int] = None) -> Dict[str, Any]:
    """Searches every plan on Datacircle's sheet (https://datacircle.dev), or one API's, by provider or plan name, sorted by score, provider or price.

    Gives total, offset and up to limit plans. perThousand is a plan's price of 1,000 items in dollars, pay the plan's whole price in its currency.

    Args:
        api: Only this API's plans, by its name or slug, like 'email-finder'. A provider's name goes in query, never here. Every API when left out.
        query: Words that must all appear in the provider's or plan's name, like 'bright data'.
        sort: score (best first, the default), provider (A to Z) or price ($ per 1,000, lowest first).
        limit: How many plans to give, 1 to 50. 10 when left out.
        offset: How many found plans to skip first. 0 when left out.

    Returns:
        The API's answer, or {"error": ...} in its words.
    """
    return _answer(_search_plans, api, query, sort, limit, offset)


def datacircle_provider(slug: str) -> Dict[str, Any]:
    """Gives each API one provider sells and its rank on each on Datacircle's benchmark (https://datacircle.dev), with its best plan there.

    Args:
        slug: The provider's slug, like 'bright-data', or its name, like 'Bright Data', which is made a slug.

    Returns:
        The API's answer, or {"error": ...} in its words.
    """
    return _answer(_provider, slug)


FUNCTIONS: Dict[str, Callable[..., Dict[str, Any]]] = {function.__name__: function for function in (
    datacircle_list_apis, datacircle_best_plans, datacircle_search_plans, datacircle_provider)}
TOOL_NAMES = list(FUNCTIONS)
_ARGUMENTS = {"datacircle_list_apis": ("query", "limit"), "datacircle_best_plans": ("slug", "limit"),
              "datacircle_search_plans": ("api", "query", "sort", "limit", "offset"),
              "datacircle_provider": ("slug",)}


def datacircle_tools(tool_names: Optional[Sequence[str]] = None) -> List[Callable[..., Dict[str, Any]]]:
    """The tools, for client.chat.completions.create(model, messages, tools=datacircle_tools(), max_turns=5), an
    Agent's tools, or beside one's own: tools=[*datacircle_tools(), my_tool]. tool_names keeps some of them only, in
    their order here; all four when left out."""
    if isinstance(tool_names, str):
        raise TypeError("tool_names is a list of names, like ['datacircle_best_plans']")
    for name in tool_names or []:
        if name not in FUNCTIONS:
            raise ValueError(f"Datacircle has no tool {name!r}: its tools are {', '.join(TOOL_NAMES)}")
    return [FUNCTIONS[name] for name in (TOOL_NAMES if tool_names is None else tool_names)]


def run(name: str, arguments: Any = None) -> Dict[str, Any]:
    """What a tool gives the model for these arguments: the API's answer, or {"error": its words}. arguments is a
    mapping or its JSON text; the ones the tool doesn't take are left out."""
    if name not in FUNCTIONS:
        raise ValueError(f"Datacircle has no tool {name!r}: its tools are {', '.join(TOOL_NAMES)}")
    if isinstance(arguments, (str, bytes)):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            return {"error": f"the arguments are no JSON object: {arguments[:200]!r}"}
    given = arguments if isinstance(arguments, Mapping) else {}
    return FUNCTIONS[name](**{key: given.get(key) for key in _ARGUMENTS[name]})


__all__: List[str] = ["FUNCTIONS", "TOOL_NAMES", "datacircle_best_plans", "datacircle_list_apis", "datacircle_provider",
                      "datacircle_search_plans", "datacircle_tools", "run"]

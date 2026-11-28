"""The tools through aisuite itself, offline: the stand-in model (conftest.py) calls the four tools and the app's own
add_two_numbers in one turn, aisuite runs them, and the model's next request carries their results. Each path aisuite
calls a tool by: create(max_turns=...) on its openai, anthropic and ollama providers, an app's own loop through
aisuite's Tools, a streamed turn, acreate, an Agent's Runner (sync and async), with a tool policy."""

import asyncio
from importlib.metadata import version

import aisuite as ai
import pytest
from aisuite.utils.tools import Tools

from aisuite_datacircle import TOOL_NAMES, datacircle_tools
from conftest import add_two_numbers

AISUITE = tuple(int(part) for part in version("aisuite").split(".")[:3])
since_0_2 = pytest.mark.skipif(AISUITE < (0, 2), reason="aisuite 0.2.0 or later")
# 0.1.14's anthropic provider reads usage.cache_read_input_tokens, which the anthropic<0.31 it pins lacks: every call fails
anthropic_works = pytest.mark.skipif((0, 1, 13) <= AISUITE < (0, 2), reason="aisuite 0.1.14 fails on every Anthropic call")
QUESTION = [{"role": "user", "content": "Who is best for email-finder?"}]


def client(stub):
    return ai.Client(provider_configs={"openai": {"base_url": stub.url + "/v1", "api_key": "test"},
                                       "anthropic": {"base_url": stub.url, "api_key": "test"},
                                       "ollama": {"api_url": stub.url}})


def check(stub, text):
    """The model's last request carried each tool's answer, and its reply is the text it read."""
    got = stub.results()
    assert got[0]["apis"][0]["slug"] == "email-finder"
    assert got[1]["plans"][0]["provider"] == "Hunter" and "terms" not in got[1]["plans"][0]
    assert got[2]["total"] == 1 and stub.seen[2][1] == {"api": "email-finder", "sort": "price", "limit": "2"}
    assert got[3]["apis"][0]["best"]["plan"] == "Pro"
    assert got[4] == 3
    assert text.startswith("read: ") and "Hunter" in text
    assert [path for path, _, _ in stub.seen] == ["/v1/apis", "/v1/apis/email-finder/best", "/v1/plans",
                                                  "/v1/providers/bright-data"]


@pytest.mark.parametrize("model", ["openai:stand-in", pytest.param("anthropic:stand-in", marks=anthropic_works),
                                   pytest.param("ollama:stand-in", marks=since_0_2)])
def test_max_turns(stub, model):
    response = client(stub).chat.completions.create(model=model, messages=list(QUESTION), max_turns=6,
                                                     tools=[*datacircle_tools(), add_two_numbers],
                                                     **({"max_tokens": 500} if model.startswith("anthropic") else {}))
    check(stub, response.choices[0].message.content)
    tools = stub.bodies[0][1]["tools"]
    names = [tool.get("name") or tool["function"]["name"] for tool in tools]
    assert names == [*TOOL_NAMES, "add_two_numbers"]


def test_refusal_goes_on(stub):
    stub.calls = [{"name": "datacircle_best_plans", "arguments": {"slug": "nope"}}]
    response = client(stub).chat.completions.create(model="openai:stand-in", messages=list(QUESTION), max_turns=3,
                                                     tools=datacircle_tools())
    assert "the slugs: email-finder" in stub.results()[0]["error"]
    assert "the slugs: email-finder" in response.choices[0].message.content


@since_0_2  # 0.1.12 to 0.1.14 drop the tools of a call without max_turns (aisuite's #266)
def test_own_loop_through_tools(stub):
    # the functions themselves: a schema dict without max_turns needs aisuite's mcp extra (its NameError)
    own, messages, model = [*datacircle_tools(), add_two_numbers], list(QUESTION), client(stub)
    message = model.chat.completions.create(model="openai:stand-in", messages=messages, tools=own).choices[0].message
    _, tool_messages = Tools(own).execute_tool(message.tool_calls)
    messages += [message, *tool_messages]
    answer = model.chat.completions.create(model="openai:stand-in", messages=messages, tools=own)
    check(stub, answer.choices[0].message.content)


@since_0_2
def test_streamed_turn(stub):
    model, messages, own = client(stub), list(QUESTION), [*datacircle_tools(), add_two_numbers]
    calls = {}
    for chunk in model.chat.completions.create(model="openai:stand-in", messages=messages, tools=own, stream=True):
        for delta in chunk.choices[0].delta.tool_calls or [] if chunk.choices else []:
            made = calls.setdefault(delta.index, {"id": None, "type": "function", "function": {"name": "", "arguments": ""}})
            made["id"] = delta.id or made["id"]
            made["function"]["name"] += delta.function.name or ""
            made["function"]["arguments"] += delta.function.arguments or ""
    tool_calls = [calls[index] for index in sorted(calls)]
    _, tool_messages = Tools(own).execute_tool(tool_calls)
    messages += [{"role": "assistant", "content": None, "tool_calls": tool_calls}, *tool_messages]
    text = "".join(chunk.choices[0].delta.content or "" for chunk in
                   model.chat.completions.create(model="openai:stand-in", messages=messages, tools=own, stream=True)
                   if chunk.choices)
    check(stub, text)


@since_0_2
def test_acreate(stub):
    response = asyncio.run(client(stub).chat.completions.acreate(
        model="openai:stand-in", messages=list(QUESTION), tools=[*datacircle_tools(), add_two_numbers], max_turns=3))
    check(stub, response.choices[0].message.content)


@since_0_2
@pytest.mark.parametrize("mode", ["sync", "async"])
def test_agent_runner(stub, mode):
    from aisuite.agents import Agent, Runner

    agent = Agent(name="gtm", model="openai:stand-in", instructions="Answer from the tools.",
                  tools=[*datacircle_tools(), add_two_numbers])
    if mode == "sync":
        result = Runner.run_sync(agent, "Who is best for email-finder?", client=client(stub))
    else:
        result = asyncio.run(Runner.run(agent, "Who is best for email-finder?", client=client(stub)))
    check(stub, result.final_output)


@since_0_2
def test_tool_policy(stub):
    from aisuite.agents import Agent, AllowToolsPolicy, Runner

    agent = Agent(name="gtm", model="openai:stand-in", tools=[*datacircle_tools(), add_two_numbers])
    result = Runner.run_sync(agent, "Who is best?", client=client(stub), tool_policy=AllowToolsPolicy(TOOL_NAMES))
    assert stub.results()[1]["plans"][0]["provider"] == "Hunter"
    assert stub.results()[4]["error"] == "Tool call denied by policy"
    assert result.final_output.startswith("read: ")

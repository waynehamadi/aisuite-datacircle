# aisuite-datacircle

Find the best GTM APIs. We benchmark all the GTM APIs and we put the results on our website.

Our website: https://datacircle.dev

This package gives [aisuite](https://github.com/andrewyng/aisuite) four tools that call Datacircle's open API, https://api.datacircle.dev/v1. Each tool is a plain Python function with type hints and a docstring. aisuite reads each tool's schema from the type hints and the docstring. aisuite runs each tool call from the model, on any aisuite provider. You need no key and no account.

| Tool | What the tool gives | Call |
| --- | --- | --- |
| `datacircle_list_apis` | Every GTM API on Datacircle, with the API's slug, number of plans, number of providers and best plan | `GET /apis` |
| `datacircle_best_plans` | One API's plans, sorted by score out of 100, best first. Each plan comes with a rank and a price per 1,000 calls | `GET /apis/{slug}/best` |
| `datacircle_search_plans` | Plans that match a provider or plan name, on all APIs or on one API. You can sort them by score, provider or price | `GET /plans` |
| `datacircle_provider` | The APIs a provider sells, and the provider's rank on each API | `GET /providers/{slug}` |

## Install

```bash
pip install aisuite-datacircle
```

aisuite-datacircle works with aisuite 0.1.13 and later, on Python 3.10 and later. The package does not import `aisuite`.

## Use the tools with max_turns

Pass the tools to `client.chat.completions.create()` with `max_turns`. aisuite runs each tool call and sends each tool result back to the model:

```python
import aisuite as ai
from aisuite_datacircle import datacircle_tools

client = ai.Client()
response = client.chat.completions.create(
    model="anthropic:claude-haiku-5-5",
    messages=[{"role": "user", "content": "Who are the 3 best providers for the email-finder API?"}],
    tools=datacircle_tools(),
    max_turns=5,
)
print(response.choices[0].message.content)
```

With aisuite 0.2.0 and later, `await client.chat.completions.acreate(...)` takes the same arguments as `client.chat.completions.create()`. aisuite runs each tool in a thread. Your event loop keeps running.

## Use the tools in an agent

With aisuite 0.2.0 and later, give the tools to an `Agent`:

```python
from aisuite.agents import Agent, Runner
from aisuite_datacircle import datacircle_tools

agent = Agent(
    name="gtm",
    model="anthropic:claude-haiku-5-5",
    instructions="Answer from the tools.",
    tools=datacircle_tools(),
)
result = Runner.run_sync(agent, "Who are the 3 best providers for the email-finder API?")
print(result.final_output)
```

To limit the agent, name the allowed tools in a tool policy. This call lets the agent run only `datacircle_best_plans`: `Runner.run_sync(agent, question, tool_policy=AllowToolsPolicy(["datacircle_best_plans"]))`

## Use the Datacircle tools beside your own tools

You can put the Datacircle tools in the same list as yours: `tools=[*datacircle_tools(), my_tool]`.

To give the model only some of the tools, list their names: `datacircle_tools(["datacircle_best_plans"])`.

## Use the tools in your own loop

With aisuite 0.2.0 and later, you can leave out `max_turns`. Then run the tool calls yourself with aisuite's `Tools`:

```python
import aisuite as ai
from aisuite.utils.tools import Tools
from aisuite_datacircle import datacircle_tools

client, tools = ai.Client(), datacircle_tools()
messages = [{"role": "user", "content": "Who are the 3 best providers for the email-finder API?"}]
message = client.chat.completions.create(model="anthropic:claude-haiku-5-5", messages=messages, tools=tools).choices[0].message

while message.tool_calls:
    _, tool_messages = Tools(tools).execute_tool(message.tool_calls)
    messages += [message, *tool_messages]
    message = client.chat.completions.create(model="anthropic:claude-haiku-5-5", messages=messages, tools=tools).choices[0].message

print(message.content)
```

Pass the list from `datacircle_tools()` as `tools`. aisuite turns the functions into each provider's format. On aisuite 0.2.0, a schema dict in `tools` with no `max_turns` needs one more install: `pip install 'aisuite[mcp]'`.

With `stream=True`, put the `delta.tool_calls` parts together into tool calls. Then give the tool calls to `Tools(tools).execute_tool()`.

## Call a tool yourself

You can call each tool without a model. You get the tool's answer as a dict:

```python
from aisuite_datacircle import datacircle_best_plans, run

print(datacircle_best_plans("email-finder", limit=3)["plans"])
print(run("datacircle_provider", {"slug": "Bright Data"}))
```

## What the model reads

Each tool returns a dict. aisuite gives the model the dict as JSON text. Each plan comes with a rank, provider, plan, score, price per 1,000 (`perThousand`, in dollars) and a page on datacircle.dev. That page lists every field.

You can give a provider's name in place of a slug. The tool turns `Bright Data` into `bright-data`.

The tool returns `{"error": "..."}` with the API's message when the API gives no data, such as for an unknown slug. The error for an unknown API slug lists every valid slug. The tool checks each number from the model first. For a number out of range, the tool returns `{"error": "..."}` and makes no API call. If the network fails, the tool returns `{"error": "..."}` with the network error's message. The tool never raises an error. aisuite's loop keeps running, and the model can call the tool again.

## Network

Each tool call makes one HTTPS GET request to https://api.datacircle.dev/v1 and nothing else. The request holds only the tool's own arguments: no key and nothing from your chats. The API takes up to 60 calls a minute from one IP address. The API can ask the tool to wait. The tool then waits once, for a minute at most. Each call uses only Python's standard library. Nothing goes to disk.

## Links

- Datacircle: https://datacircle.dev
- The API: https://datacircle.dev/api
- The API's spec: https://api.datacircle.dev/v1/openapi.json
- Every field of a plan: https://datacircle.dev/fields

MIT license.

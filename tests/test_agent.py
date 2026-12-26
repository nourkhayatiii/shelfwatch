"""The MCP server and the agent loop, with a scripted stand-in for Claude."""
import asyncio
from types import SimpleNamespace

from mcp import Client

from shelfwatch import agent, server


def test_server_tools(app, monkeypatch):
    monkeypatch.setattr(server, "app", lambda: app)

    async def go():
        async with Client(server.mcp) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            hits = await c.call_tool("search_products", {"store": "bazario", "query": "lamp"})
            bad = await c.call_tool("get_product", {"url": "http://example.com/x"})
            return names, hits, bad

    names, hits, bad = asyncio.run(go())
    assert {"list_stores", "search_products", "get_product", "read_page", "track_product",
            "refresh_tracked", "get_changes", "price_history"} == names
    assert len(hits.structured_content["result"]) == 2
    assert bad.is_error and "stores.json" in bad.content[0].text


def test_agent_loop_returns_results_and_errors_to_claude(app, monkeypatch):
    monkeypatch.setattr(server, "app", lambda: app)
    url = app.search("northmart", "kettle")[0].url

    def use(i, name, args):
        return SimpleNamespace(type="tool_use", id=i, name=name, input=args)

    script = [
        SimpleNamespace(stop_reason="tool_use", content=[
            use("a", "get_product", {"url": url}), use("b", "get_product", {"url": "http://evil.test/"})]),
        SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="done")]),
    ]
    sent = []

    async def create(**kwargs):
        sent.append(list(kwargs["messages"]))
        return script[len(sent) - 1]

    claude = SimpleNamespace(messages=SimpleNamespace(create=create))
    answer = asyncio.run(agent.run("price?", claude, server.mcp, log=lambda *_: None))
    results = sent[1][-1]["content"]
    assert answer == "done"
    assert [r["tool_use_id"] for r in results] == ["a", "b"]
    assert [r["is_error"] for r in results] == [False, True]
    assert "Brew Gooseneck Kettle" in results[0]["content"]

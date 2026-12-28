"""Synchronous facade over one MCP session.

The session lives in a background thread with its own event loop (anyio context managers must be
entered and exited in the same task), so agents stay plain synchronous code.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import sys
import threading

from mcp import Client, StdioServerParameters

from qa_agents.llm import ROOT


class ToolCallError(RuntimeError):
    pass


class MCPTools:
    def __init__(self, server=None):
        """server: an MCPServer instance (in-process, tests) or None to spawn `python -m qa_mcp.server` over stdio."""
        self.target = server or StdioServerParameters(command=sys.executable, args=["-m", "qa_mcp.server"],
                                                      env=dict(os.environ), cwd=str(ROOT))
        self.loop = asyncio.new_event_loop()
        self.ready = concurrent.futures.Future()
        self.thread = threading.Thread(target=self.loop.run_until_complete, args=(self._serve(),), daemon=True)
        self.thread.start()
        self.ready.result(timeout=60)
        self.calls: list[str] = []

    async def _serve(self):
        self.queue = asyncio.Queue()
        try:
            async with Client(self.target) as client:
                self.ready.set_result(True)
                while (item := await self.queue.get()) is not None:
                    name, args, fut = item
                    try:
                        fut.set_result(await client.call_tool(name, args))
                    except Exception as e:
                        fut.set_exception(e)
        except Exception as e:
            if not self.ready.done():
                self.ready.set_exception(e)

    def call(self, name: str, **args):
        fut = concurrent.futures.Future()
        self.calls.append(name)
        self.loop.call_soon_threadsafe(self.queue.put_nowait, (name, args, fut))
        r = fut.result(timeout=300)
        text = r.content[0].text if r.content else ""
        if r.is_error:
            raise ToolCallError(f"{name}: {text}")
        sc = r.structured_content  # list returns arrive as {"result": [...]}; content holds one item per element
        if sc is not None:
            return sc["result"] if set(sc) == {"result"} else sc
        return json.loads(text) if text else None

    def close(self):
        self.loop.call_soon_threadsafe(self.queue.put_nowait, None)
        self.thread.join(timeout=10)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class ScriptedTools:
    """Test double with the same call() API: handlers maps tool name -> value or callable(**args)."""

    def __init__(self, **handlers):
        self.handlers = handlers
        self.calls: list[tuple[str, dict]] = []

    def call(self, name: str, **args):
        self.calls.append((name, args))
        h = self.handlers[name]
        return h(**args) if callable(h) else h

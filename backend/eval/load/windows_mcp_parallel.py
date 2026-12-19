"""Windows-MCP (the PC-control server Slipstream runs) under parallel calls: one read of the screen, then 5 at once.
Starts its own copy with the same command Slipstream uses. Prints JSON: tool, calls, seconds, server RAM before/after (MB)."""
import asyncio
import json
import subprocess
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def mcp_mb() -> int:
    ps = ("(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*windows-mcp*' -or $_.CommandLine -like '*windows_mcp*' } | "
          "ForEach-Object { (Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue).PrivateMemorySize64 } | Measure-Object -Sum).Sum")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip()
    return round(int(out or 0) / 2**20)


async def main() -> None:
    before_all = mcp_mb()
    params = StdioServerParameters(command="uvx", args=["windows-mcp@0.9.1", "serve"])
    t = time.monotonic()
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = {t.name for t in (await s.list_tools()).tools}
            print(json.dumps({"ready_s": round(time.monotonic() - t, 1), "tools": len(tools),
                              "ram_all_windows_mcp_mb": mcp_mb(), "ram_before_mb": before_all}), flush=True)
            tool = next((n for n in ("Snapshot", "State-Tool", "State") if n in tools), None)
            args = {"use_vision": False} if tool else {}
            for calls in (1, 5):
                t = time.monotonic()
                res = await asyncio.gather(*(s.call_tool(tool, args) for _ in range(calls)), return_exceptions=True)
                ok = sum(1 for x in res if not isinstance(x, Exception) and not getattr(x, "is_error", False))
                print(json.dumps({"tool": tool, "calls_at_once": calls, "ok": ok, "seconds": round(time.monotonic() - t, 2),
                                  "ram_all_windows_mcp_mb": mcp_mb()}), flush=True)


asyncio.run(main())

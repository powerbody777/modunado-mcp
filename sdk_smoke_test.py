"""Manual, bounded official SDK check. Public reads only; no retries or credentials."""
import asyncio
from importlib.metadata import version
import uuid
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

URL = "https://modunado.pages.dev/mcp"
NAMES = {"modunado_list_wishes", "modunado_get_wish", "modunado_get_rules"}

async def checked(client, name, args):
    r = await client.call_tool(name, args)
    assert not r.is_error, f"{name}: tool error"
    data = r.structured_content
    assert isinstance(data, dict) and data.get("untrusted_data") is True, f"{name}: invalid public payload"
    print(f"{name}: PASS", flush=True)
    return data

async def main():
    assert version("mcp") == "2.3.0"
    print("Official SDK version: 2.3.0", flush=True)
    for mode, expected in [("legacy", "2025-11-25"), ("auto", "2026-07-28")]:
        async with httpx2.AsyncClient(
            headers={"User-Agent":"MODUNADO-SDK-Check/0.5 (https://github.com/powerbody777/modunado-mcp)"},
            timeout=12.0, trust_env=False
        ) as http:
            transport = streamable_http_client(URL, http_client=http, terminate_on_close=False)
            async with Client(transport, mode=mode, read_timeout_seconds=15) as client:
                assert client.protocol_version == expected, f"Unexpected protocol for {mode}: {client.protocol_version}"
                listing = await client.list_tools()
                assert len(listing.tools) == 3 and {t.name for t in listing.tools} == NAMES
                assert all(t.annotations is not None and t.annotations.read_only_hint is True for t in listing.tools)
                rules = await checked(client, "modunado_get_rules", {})
                assert rules.get("submission_policy") == "html_form_with_human_consent_only"
                feed = await checked(client, "modunado_list_wishes", {})
                wishes = feed.get("wishes")
                assert isinstance(wishes, list) and wishes, "No public fixture available"
                wid = str(uuid.UUID(wishes[0]["id"]))
                detail = await checked(client, "modunado_get_wish", {"id":wid})
                assert detail["wish"]["id"] == wid
                assert isinstance(detail["solutions"], list)
                print(f"{expected}: official SDK PASS", flush=True)

if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=80))

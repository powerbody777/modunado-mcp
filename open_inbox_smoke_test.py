"""Manual, bounded official SDK check. Public reads only; no retries or credentials."""
import asyncio
from importlib.metadata import version
import uuid
import xml.etree.ElementTree as ET
import json
import urllib.request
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
    req = urllib.request.Request("https://modunado.pages.dev/health", headers={
        "User-Agent":"MODUNADO-SDK-Check/0.6.2 (https://github.com/powerbody777/modunado-mcp)"
    })
    with urllib.request.urlopen(req, timeout=12) as response:
        health = json.loads(response.read(8192))
    assert health.get("version") == "0.6.2-beta.1", "Unexpected production version"
    assert health.get("db_ready") is True and health.get("mcp_enabled") is True
    guard = health.get("mcp_protection", {})
    assert guard.get("mode") == "isolate_and_d1_budget"
    assert guard.get("db_tool_calls_per_utc_day") == 3000
    assert guard.get("per_ip_per_isolate_minute") == 60
    assert guard.get("per_isolate_minute") == 300
    assert health.get("guardian_mode") == "normal", "Respect active protection mode; stop check"
    guardian = health.get("guardian_protection", {})
    for key, value in {"public_db_requests_per_utc_day":12000, "catalog_requests_per_utc_day":3000, "web_db_requests_per_utc_day":6000, "web_per_ip_per_isolate_minute":60, "web_per_isolate_minute":300, "participation_per_network_target_day":1, "admin_login_per_network_day":12}.items():
        assert guardian.get(key) == value, f"Unexpected protection setting: {key}"
    trust = health.get("trust_protection", {})
    expected = {"fingerprint_per_utc_day":1, "challenge_session_seconds":1800, "verify_per_network_day":20, "verify_global_day":1000, "moderation":"manual_with_risk_review", "identity":"self_declared_not_unique_person", "session_daily_limits":True}
    assert all(trust.get(k) == v for k,v in expected.items()), "Unexpected TRUST SHIELD policy"
    assert trust.get("turnstile") == "enabled", "Turnstile must be enabled for post-activation verification"
    oi = health.get("open_inbox_protection")
    assert oi == {"policy":"unverified_private_inbox","global_daily":30,"network_daily":2,"api_daily":150,"capacity":200,"public_vote":False}, "OPEN INBOX policy mismatch"
    assert health.get("open_inbox_ready") is False and health.get("open_inbox_enabled") is False, "Stop: inbox must be uninstalled and disabled for pre-install check"
    assert health.get("passport_enabled") is False, "Stop: Passport must remain disabled"
    passport = health.get("passport_protection")
    assert isinstance(passport, dict) and passport, "Passport policy missing"
    print("OPEN INBOX policy and default-disabled state: PASS", flush=True)
    print("Passport writes disabled: PASS", flush=True)
    print("TRUST SHIELD configuration: PASS (no write or load test)", flush=True)
    print("Turnstile configuration:", trust["turnstile"], "(not live challenge verification)", flush=True)
    print("Search indexing:", health.get("search_indexing"), "Participation open:", health.get("participation_open"), flush=True)
    def public_get(path):
        req = urllib.request.Request("https://modunado.pages.dev" + path, headers={"User-Agent":"MODUNADO-SDK-Check/0.6.2 (https://github.com/powerbody777/modunado-mcp)"})
        with urllib.request.urlopen(req, timeout=12) as response:
            assert response.status == 200
            data = response.read(524289)
            assert len(data) <= 524288, "Response exceeds test bound"
            return data
    assert b"MODUNADO" in public_get("/")
    catalog = json.loads(public_get("/api/wishes.json"))
    assert isinstance(catalog.get("wishes"), list) and catalog["wishes"]
    print("Public catalog accessible; first-page wishes:", len(catalog["wishes"]), flush=True)
    urls = ET.fromstring(public_get("/sitemap.xml"))
    assert urls.tag.endswith("urlset")
    assert b"modunado" in public_get("/SKILL.md").lower()
    print("Homepage, catalog, sitemap, skill: PASS", flush=True)
    for mode, expected in [("legacy", "2025-11-25"), ("auto", "2026-07-28")]:
        async with httpx2.AsyncClient(
            headers={"User-Agent":"MODUNADO-SDK-Check/0.6.2 (https://github.com/powerbody777/modunado-mcp)"},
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
                assert rules.get("mcp_protection") == guard, "MCP protection policy mismatch"
                assert rules.get("guardian_protection") == guardian, "GUARDIAN policy mismatch"
                assert rules.get("trust_protection") == trust, "TRUST SHIELD policy mismatch"
                assert rules.get("open_inbox_protection") == oi, "OPEN INBOX policy mismatch"
                assert rules.get("passport_protection") == passport, "Passport policy mismatch"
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

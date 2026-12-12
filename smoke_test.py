"""Bounded, public read-only MCP wire check. Run manually; no retry or credentials."""
import json, urllib.request
URL = "https://modunado.pages.dev/mcp"
MODERN = "2026-07-28"
LEGACY = "2025-11-25"
KEY = "io.modelcontextprotocol/protocolVersion"

def call(method, params, version, ident, modern=False):
    headers = {"Content-Type":"application/json", "Accept":"application/json, text/event-stream"}
    if method != "initialize": headers["MCP-Protocol-Version"] = version
    params = dict(params)
    if modern:
        headers["Mcp-Method"] = method
        params["_meta"] = {KEY:version}
        if method == "server/discover": params["_meta"]["io.modelcontextprotocol/clientCapabilities"] = {}
        if method == "tools/call": headers["Mcp-Name"] = params["name"]
    payload = {"jsonrpc":"2.0", "method":method, "params":params}
    if ident is not None: payload["id"] = ident
    req = urllib.request.Request(URL, json.dumps(payload).encode(), headers, method="POST")
    with urllib.request.urlopen(req, timeout=12) as r:
        if ident is None:
            assert r.status == 202, r.status
            return
        assert r.status == 200, r.status
        raw = r.read(262145)
        assert len(raw) <= 262144, "Response too large"
        if "text/event-stream" in r.headers.get("Content-Type", ""):
            events = [json.loads(line[6:]) for line in raw.decode().splitlines() if line.startswith("data: ")]
            body = next(x for x in events if x.get("id") == ident)
        else: body = json.loads(raw)
    assert body.get("id") == ident and "error" not in body, body.get("error", "invalid response")
    result = body["result"]
    assert not result.get("isError"), "Tool reported error"
    return result

def main():
    for modern, version in [(False,LEGACY),(True,MODERN)]:
        if modern:
            result = call("server/discover",{},version,1,True)
            assert version in result["supportedVersions"]
        else:
            result = call("initialize",{"protocolVersion":version,"capabilities":{},"clientInfo":{"name":"modunado-smoke","version":"1"}},version,1)
            assert result["protocolVersion"] == version
            call("notifications/initialized",{},version,None)
        result = call("tools/list",{},version,2,modern)
        names = {t["name"] for t in result["tools"]}
        assert names == {"modunado_list_wishes","modunado_get_wish","modunado_get_rules"}, names
        call("tools/call",{"name":"modunado_get_rules","arguments":{}},version,3,modern)
        call("tools/call",{"name":"modunado_list_wishes","arguments":{}},version,4,modern)
        print(version, "PASS: discovery, tool list, rules and public listing")
if __name__ == "__main__": main()

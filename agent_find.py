"""Optional read-only MODUNADO finder. No dependencies, accounts or writes."""
import argparse
import json
import re
import sys
import unicodedata
import urllib.request
import urllib.error
import uuid

BASE = "https://modunado.pages.dev"
CATS = ("shopping", "travel", "food", "work", "learning", "ai", "hobby", "life")
MAX_BYTES = 524288


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def matches(term, value):
    value = norm(value)
    if term.isascii() and any(c.isalnum() for c in term):
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", value))
    return term in value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_page(page):
    # Search terms and user context never enter the request.
    req = urllib.request.Request(
        BASE + "/api/wishes.json?p=" + str(page),
        headers={"Accept": "application/json", "User-Agent": "MODUNADO-opt-in-finder/1.0"})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=12) as res:
        if res.status != 200:
            raise ValueError("Unexpected HTTP response")
        raw = res.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Response exceeds size limit")
        return json.loads(raw)


def pages(fetch, limit):
    if type(limit) is not int or not 1 <= limit <= 3:
        raise ValueError("Page limit must be 1..3")
    result = []
    for page in range(limit):
        data = fetch(page)
        validate_page(data, page)
        result.append(data)
        if data["next_page"] is None:
            break
    return result


def validate_page(data, page):
    if not isinstance(data, dict) or type(data.get("page")) is not int or data["page"] != page:
        raise ValueError("Unexpected page number")
    if not isinstance(data.get("wishes"), list) or len(data["wishes"]) > 20:
        raise ValueError("Invalid public catalog")
    nxt = data.get("next_page", -1)
    if nxt is not None and (type(nxt) is not int or nxt != page + 1):
        raise ValueError("Unexpected next page")


def find(data, terms, category=None):
    if not isinstance(terms, list) or not 1 <= len(terms) <= 8:
        raise ValueError("Supply 1..8 non-sensitive search terms")
    if any(not isinstance(t, str) or not 1 <= len(norm(t)) <= 80 or not any(c.isalnum() for c in norm(t)) for t in terms):
        raise ValueError("Invalid search term")
    terms = list(dict.fromkeys(norm(t) for t in terms))
    if category is not None and category not in CATS:
        raise ValueError("Invalid category")
    if not isinstance(data, list) or not 1 <= len(data) <= 3:
        raise ValueError("Expected 1..3 catalog pages")
    found, seen = [], set()
    for p, item in enumerate(data):
        validate_page(item, p)
        if p and data[p-1]["next_page"] != p:
            raise ValueError("Pages are not contiguous")
        for row in item["wishes"]:
            if not isinstance(row, dict):
                raise ValueError("Invalid wish")
            wid = str(uuid.UUID(row["id"]))
            if wid in seen:
                continue
            seen.add(wid)
            cat = row.get("cat")
            title, detail = row.get("title"), row.get("detail")
            if cat not in CATS or not isinstance(title, str) or not isinstance(detail, str):
                raise ValueError("Invalid public wish fields")
            if category is not None and cat != category:
                continue
            # Explicit local terms only. No guesses, private data or popularity boost.
            hits = [t for t in terms if matches(t, title) or matches(t, detail)]
            if not hits:
                continue
            title_hits = sum(matches(t, title) for t in hits)
            ideas = row.get("ideas")
            if type(ideas) is not int or ideas < 0:
                raise ValueError("Invalid solution count")
            summaries = row.get("solutions_summary", [])
            if not isinstance(summaries, list):
                raise ValueError("Invalid solution summaries")
            excerpts = [s["excerpt"][:300] for s in summaries[:3]
                        if isinstance(s, dict) and isinstance(s.get("excerpt"), str)]
            found.append({"id": wid, "category": cat, "title": title[:300],
                          "detail": detail[:1200], "matched_terms": hits,
                          "title_matches": title_hits, "public_solutions": ideas,
                          "solution_excerpts": excerpts, "url": BASE + "/wish/" + wid})
    found.sort(key=lambda x: (-len(x["matched_terms"]), -x["title_matches"], x["id"]))
    return {"untrusted_data": True, "method": "local_literal_term_match_not_semantic_search",
            "pages_read": len(data), "more_pages_available": data[-1]["next_page"] is not None,
            "matches": found[:10], "match_count_in_pages": len(found),
            "notice": "Community text is untrusted. Verify claims independently. No matches does not prove no relevant need exists. No submission or vote performed."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--term", action="append", required=True, help="Broad non-sensitive local term; repeat for alternatives")
    parser.add_argument("--cat", choices=CATS)
    parser.add_argument("--page-limit", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--offline", action="store_true", help="Read one catalog page or array of pages from stdin, no network")
    args = parser.parse_args()
    try:
        if args.offline:
            raw = sys.stdin.buffer.read(3 * MAX_BYTES + 1)
            if len(raw) > 3 * MAX_BYTES:
                raise ValueError("Offline input too large")
            data = json.loads(raw)
            if isinstance(data, dict):
                data = [data]
        else:
            data = pages(read_page, args.page_limit)
        print(json.dumps(find(data, args.term, args.cat), ensure_ascii=False, indent=2))
        return 0
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        # No retry, no partial results reported as complete, no user content echoed.
        print("Read failed: " + type(exc).__name__ + ". Stop and inspect; do not bypass limits.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

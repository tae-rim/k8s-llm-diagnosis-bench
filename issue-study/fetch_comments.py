"""Fetch comments and timeline-linked PRs for every sampled issue.

Output: data/comments/<owner>__<repo>__<number>.json
  {"comments": [{author, association, created_at, body}],
   "linked_prs": [{number, repo, merged, url}]}
"""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "data" / "comments"


def gh(path):
    out = subprocess.run(["gh", "api", "--paginate", "--slurp", path],
                         capture_output=True, text=True, check=True).stdout
    return [x for page in json.loads(out) for x in page]


def repo_of(url):
    parts = url.split("/")
    return f"{parts[3]}/{parts[4]}"


def fetch(r):
    repo = repo_of(r["url"])
    path = OUT / f"{repo.replace('/', '__')}__{r['number']}.json"
    if path.exists():
        return
    comments = [{
        "author": c["user"]["login"] if c.get("user") else None,
        "association": c.get("author_association"),
        "created_at": c["created_at"],
        "body": c.get("body") or "",
    } for c in gh(f"repos/{repo}/issues/{r['number']}/comments?per_page=100")]

    linked = []
    for ev in gh(f"repos/{repo}/issues/{r['number']}/timeline?per_page=100"):
        src = (ev.get("source") or {}).get("issue") or {}
        if ev.get("event") == "cross-referenced" and src.get("pull_request"):
            linked.append({
                "number": src["number"],
                "repo": repo_of(src["html_url"]),
                "merged": bool(src["pull_request"].get("merged_at")),
                "url": src["html_url"],
            })
    path.write_text(json.dumps({"comments": comments, "linked_prs": linked},
                               ensure_ascii=False, indent=1))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(l) for l in open(ROOT / "data" / "sample.jsonl")]
    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(fetch, rows))
    print(f"done: {len(list(OUT.glob('*.json')))} / {len(rows)}")


if __name__ == "__main__":
    main()

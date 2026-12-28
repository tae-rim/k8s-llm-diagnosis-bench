"""Collect GitHub issues from Kubernetes-native LLM serving projects.

Usage:
    python3 collect.py            # collect all targets
    python3 collect.py llm-d/llm-d  # collect a single target

Auth: uses $GITHUB_TOKEN, or falls back to `gh auth token`.
Output: data/raw/<owner>__<repo>[__<tag>].jsonl  (one issue per line, PRs excluded)
"""

import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

# Study window (fixed for reproducibility)
CREATED_FROM = "2023-01-01"
CREATED_TO = "2026-11-30"

# Full-repo targets: every issue in the window is collected, filtering happens later.
FULL_REPOS = [
    "llm-d/llm-d",
    "vllm-project/production-stack",
    "kserve/kserve",
    "kubernetes-sigs/lws",
    "NVIDIA/gpu-operator",
    "kuberay-project/kuberay",
]

# Keyword targets: large repos where only K8s-related issues are relevant.
# Search API returns at most 1000 results per query, so keywords are split.
KEYWORD_TARGETS = {
    "vllm-project/vllm": ["kubernetes", "k8s", "helm", "kserve", "pod", "kubectl"],
}

OUT_DIR = Path(__file__).parent / "data" / "raw"
API = "https://api.github.com"


def get_token():
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        return tok
    try:
        return subprocess.check_output(["gh", "auth", "token"], text=True).strip()
    except Exception:
        sys.exit("No GitHub token. Run `gh auth login` or set GITHUB_TOKEN.")


TOKEN = get_token()


def request(url):
    """GET with auth; waits on rate limit and retries transient errors."""
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "failure-study-collector",
    })
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                link = resp.headers.get("Link", "")
                return json.load(resp), link
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                reset = int(e.headers.get("X-RateLimit-Reset", time.time() + 60))
                wait = max(reset - time.time(), 5) + 1
                print(f"  rate limited, waiting {wait:.0f}s", flush=True)
                time.sleep(wait)
            elif e.code >= 500:
                time.sleep(2 ** attempt)
            else:
                raise
        except urllib.error.URLError:
            time.sleep(2 ** attempt)
    raise RuntimeError(f"failed: {url}")


def next_link(link):
    for part in link.split(","):
        if 'rel="next"' in part:
            return part[part.find("<") + 1:part.find(">")]
    return None


def slim(issue, repo):
    return {
        "repo": repo,
        "number": issue["number"],
        "title": issue["title"],
        "body": issue.get("body") or "",
        "labels": [l["name"] for l in issue.get("labels", [])],
        "state": issue["state"],
        "state_reason": issue.get("state_reason"),
        "created_at": issue["created_at"],
        "closed_at": issue.get("closed_at"),
        "comments": issue.get("comments", 0),
        "author_association": issue.get("author_association"),
        "url": issue["html_url"],
    }


def in_window(issue):
    return CREATED_FROM <= issue["created_at"][:10] <= CREATED_TO


def collect_full(repo):
    url = f"{API}/repos/{repo}/issues?state=all&per_page=100&sort=created&direction=desc"
    rows = []
    while url:
        data, link = request(url)
        for it in data:
            if "pull_request" in it:
                continue
            if it["created_at"][:10] < CREATED_FROM:
                url = None  # sorted desc by created: stop early
                break
            if in_window(it):
                rows.append(slim(it, repo))
        else:
            url = next_link(link)
    return rows


def collect_keywords(repo, keywords):
    seen = {}
    for kw in keywords:
        q = f'repo:{repo} is:issue "{kw}" created:{CREATED_FROM}..{CREATED_TO}'
        url = f"{API}/search/issues?q={urllib.parse.quote(q)}&per_page=100"
        n = 0
        while url:
            data, link = request(url)
            for it in data.get("items", []):
                row = seen.setdefault(it["number"], slim(it, repo))
                row.setdefault("matched_keywords", []).append(kw)
                n += 1
            url = next_link(link)
            time.sleep(2)  # search API: 30 req/min
        print(f"  '{kw}': {n} hits (total {data.get('total_count')})", flush=True)
    return list(seen.values())


def save(rows, name):
    path = OUT_DIR / f"{name}.jsonl"
    with path.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"  saved {len(rows)} issues -> {path.name}", flush=True)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    only = sys.argv[1] if len(sys.argv) > 1 else None
    for repo in FULL_REPOS:
        if only and repo != only:
            continue
        print(f"[full] {repo}", flush=True)
        save(collect_full(repo), repo.replace("/", "__"))
    for repo, kws in KEYWORD_TARGETS.items():
        if only and repo != only:
            continue
        print(f"[keyword] {repo}", flush=True)
        save(collect_keywords(repo, kws), repo.replace("/", "__") + "__k8s")


if __name__ == "__main__":
    main()

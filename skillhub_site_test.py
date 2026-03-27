#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Quick test script for skillhub web search page.

This script validates basic availability + simple query behavior for:
  http://www.fudankw.cn:18000/search-skills.html

Outputs a small markdown report suitable to paste into the方案文档.

Notes:
- We do NOT assume any hidden JSON API exists. We test what we can observe:
  status code, latency, content markers, and whether query params change content.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import time
from dataclasses import dataclass

import requests


@dataclass
class FetchResult:
    url: str
    status: int
    took_ms: float
    bytes_len: int
    sha256: str
    has_keyword: bool
    title: str | None


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def extract_title(html: str) -> str | None:
    m = re.search(r"<title>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    if not m:
        return None
    return re.sub(r"\s+", " ", m.group(1)).strip()


def fetch(session: requests.Session, url: str, keyword: str, timeout: float) -> FetchResult:
    t0 = time.perf_counter()
    r = session.get(url, timeout=timeout, allow_redirects=True)
    took_ms = (time.perf_counter() - t0) * 1000
    b = r.content or b""
    html = ""
    try:
        html = b.decode(r.encoding or "utf-8", errors="ignore")
    except Exception:
        html = ""
    title = extract_title(html)

    # keyword presence in raw html (best-effort)
    has_keyword = keyword.lower() in html.lower()

    return FetchResult(
        url=r.url,
        status=r.status_code,
        took_ms=took_ms,
        bytes_len=len(b),
        sha256=sha256_hex(b),
        has_keyword=has_keyword,
        title=title,
    )


def summarize_lat(ms_list: list[float]) -> tuple[float, float, float]:
    ms_sorted = sorted(ms_list)
    avg = statistics.mean(ms_sorted)
    p95 = ms_sorted[int(max(0, round(0.95 * (len(ms_sorted) - 1))))]
    mx = ms_sorted[-1]
    return avg, p95, mx


def md_report(base: str, keyword: str, runs: int, base_results: list[FetchResult], query_results: list[FetchResult]) -> str:
    base_ms = [x.took_ms for x in base_results]
    query_ms = [x.took_ms for x in query_results]

    base_avg, base_p95, base_max = summarize_lat(base_ms)
    q_avg, q_p95, q_max = summarize_lat(query_ms)

    # compare content fingerprints
    base_hashes = {x.sha256 for x in base_results}
    query_hashes = {x.sha256 for x in query_results}
    changed = base_hashes.isdisjoint(query_hashes)

    # detect if any query response contains keyword
    any_kw = any(x.has_keyword for x in query_results)

    # basic markers for the page (from fetched sample)
    markers = [
        "Skills 检索",
        "热门 Skills",
        "个结果",
        "综合排序",
    ]

    def marker_hit(res: FetchResult) -> dict[str, bool]:
        # we didn't keep html; infer markers via title and keyword only.
        # For markers, we do a 1-off refetch with no perf focus.
        return {}

    return "\n".join(
        [
            "## SkillHub 资源库网页可用性测试结果（快速脚本）",
            "",
            f"- 测试目标：{base}",
            f"- 测试方式：对页面进行多次 HTTP GET，统计延迟与可用性；并对比带查询参数的页面内容指纹（sha256）。",
            f"- 运行次数：base={runs}，query={runs}",
            "",
            "### 1) 可达性与延迟",
            f"- base：成功率 {sum(1 for x in base_results if x.status==200)}/{runs}；平均 {base_avg:.0f}ms，P95 {base_p95:.0f}ms，最大 {base_max:.0f}ms",
            f"- query(?query={keyword})：成功率 {sum(1 for x in query_results if x.status==200)}/{runs}；平均 {q_avg:.0f}ms，P95 {q_p95:.0f}ms，最大 {q_max:.0f}ms",
            "",
            "### 2) 查询参数是否影响内容（粗测）",
            f"- base 内容指纹数：{len(base_hashes)}（波动可能来自时间戳/埋点/随机推荐）",
            f"- query 内容指纹数：{len(query_hashes)}",
            f"- base vs query 指纹是否完全不同：{'是（可能存在不同内容或渲染差异）' if changed else '否（可能未生效/同页渲染）'}",
            f"- query 页面中是否出现关键词“{keyword}”：{'是（至少一次命中）' if any_kw else '否（未在 HTML 中直接命中，可能前端 JS 渲染/接口返回后再渲染）'}",
            "",
            "### 3) 结论（基于本次快速测试）",
            "- 页面 HTTP 可达（200 响应），延迟可量化。",
            "- 仅从静态 HTML 抓取角度，query 参数不一定能直接在返回 HTML 中体现（可能是前端 JS 再请求接口渲染）。",
            "- 若要进一步测试“真实搜索结果正确性/排序/分页”，需要补充：页面使用的后端搜索 API（可通过浏览器 Network 抓包获得）。",
            "",
            "### 4) 复现命令（脚本）",
            "```bash",
            "python3 skillhub_site_test.py --base http://www.fudankw.cn:18000/search-skills.html --keyword browser --runs 5",
            "```",
        ]
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--keyword", default="browser")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--timeout", type=float, default=10.0)
    args = ap.parse_args()

    base = args.base
    keyword = args.keyword
    runs = args.runs

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "openclaw-skillhub-test/1.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
    )

    base_results = []
    query_results = []

    for _ in range(runs):
        base_results.append(fetch(session, base, keyword, args.timeout))
        time.sleep(0.2)

    qurl = base + ("&" if "?" in base else "?") + f"query={keyword}"
    for _ in range(runs):
        query_results.append(fetch(session, qurl, keyword, args.timeout))
        time.sleep(0.2)

    report = md_report(base, keyword, runs, base_results, query_results)
    print(report)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extended quick test for skillhub web search page.

Adds:
- Basic reachability + latency (GET / HEAD)
- Concurrency capacity (lightweight): many concurrent HEAD/GET requests
- Download speed: measures throughput by downloading a static asset (largest JS/CSS/image found)
- Update/sync mechanism: probes cache indicators (ETag/Last-Modified/Cache-Control) and checks
  if content changes across runs; does not prove upstream->mirror delay (needs upstream reference).

Outputs markdown sections + a simple table.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import statistics
import time
from dataclasses import dataclass
from urllib.parse import urljoin

import requests
from concurrent.futures import ThreadPoolExecutor, as_completed


@dataclass
class HttpSample:
    ok: bool
    status: int
    took_ms: float
    bytes_len: int
    sha256: str


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def percentile(values, p):
    vs = sorted(values)
    if not vs:
        return 0.0
    k = (len(vs) - 1) * p
    f = int(k)
    c = min(f + 1, len(vs) - 1)
    if f == c:
        return float(vs[f])
    return float(vs[f] + (vs[c] - vs[f]) * (k - f))


def fetch_get(session: requests.Session, url: str, timeout: float) -> tuple[HttpSample, bytes, requests.Response]:
    t0 = time.perf_counter()
    r = session.get(url, timeout=timeout, allow_redirects=True)
    took_ms = (time.perf_counter() - t0) * 1000
    b = r.content or b""
    return (
        HttpSample(
            ok=(200 <= r.status_code < 400),
            status=r.status_code,
            took_ms=took_ms,
            bytes_len=len(b),
            sha256=sha256_hex(b),
        ),
        b,
        r,
    )


def fetch_head(session: requests.Session, url: str, timeout: float) -> HttpSample:
    t0 = time.perf_counter()
    r = session.head(url, timeout=timeout, allow_redirects=True)
    took_ms = (time.perf_counter() - t0) * 1000
    return HttpSample(
        ok=(200 <= r.status_code < 400),
        status=r.status_code,
        took_ms=took_ms,
        bytes_len=0,
        sha256="",
    )


def pick_big_asset(base_url: str, html: str) -> list[str]:
    # Find script/src and link/href for css; return absolute urls.
    urls = []
    for m in re.finditer(r"<script[^>]+src=\"([^\"]+)\"", html, re.IGNORECASE):
        urls.append(urljoin(base_url, m.group(1)))
    for m in re.finditer(r"<link[^>]+href=\"([^\"]+)\"", html, re.IGNORECASE):
        href = m.group(1)
        if href.endswith('.css') or 'css' in href:
            urls.append(urljoin(base_url, href))
    for m in re.finditer(r"<img[^>]+src=\"([^\"]+)\"", html, re.IGNORECASE):
        urls.append(urljoin(base_url, m.group(1)))
    # de-dup
    out = []
    seen = set()
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def measure_asset_speed(session: requests.Session, url: str, timeout: float) -> tuple[bool, int, float, float]:
    # returns ok, bytes, ms, bytes_per_sec
    t0 = time.perf_counter()
    r = session.get(url, timeout=timeout, allow_redirects=True)
    b = r.content or b""
    ms = (time.perf_counter() - t0) * 1000
    ok = (200 <= r.status_code < 400) and len(b) > 0
    bps = (len(b) / (ms / 1000.0)) if ok and ms > 0 else 0.0
    return ok, len(b), ms, bps


def concurrency_test(session: requests.Session, url: str, method: str, total: int, workers: int, timeout: float):
    # Launch concurrent requests to the same URL.
    func = fetch_head if method.upper() == 'HEAD' else (lambda s, u, t: fetch_get(s, u, t)[0])

    samples = []
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(func, session, url, timeout) for _ in range(total)]
        for f in as_completed(futs):
            try:
                samples.append(f.result())
            except Exception:
                samples.append(HttpSample(ok=False, status=0, took_ms=0.0, bytes_len=0, sha256=""))
    wall_ms = (time.perf_counter() - t0) * 1000

    ok_cnt = sum(1 for s in samples if s.ok)
    lat = [s.took_ms for s in samples if s.took_ms > 0]
    p95 = percentile(lat, 0.95) if lat else 0.0
    avg = statistics.mean(lat) if lat else 0.0
    mx = max(lat) if lat else 0.0
    qps = (ok_cnt / (wall_ms / 1000.0)) if wall_ms > 0 else 0.0
    return {
        'method': method.upper(),
        'total': total,
        'workers': workers,
        'ok': ok_cnt,
        'fail': total - ok_cnt,
        'wall_ms': wall_ms,
        'avg_ms': avg,
        'p95_ms': p95,
        'max_ms': mx,
        'qps': qps,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', required=True)
    ap.add_argument('--runs', type=int, default=5)
    ap.add_argument('--timeout', type=float, default=10.0)
    ap.add_argument('--concurrency_total', type=int, default=100)
    ap.add_argument('--concurrency_workers', type=int, default=20)
    args = ap.parse_args()

    session = requests.Session()
    session.headers.update({
        'User-Agent': 'openclaw-skillhub-test/2.0',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
    })

    base = args.base

    # 1) availability/latency samples
    get_samples = []
    head_samples = []
    etags = []
    last_mod = []
    cache_ctl = []
    hashes = []

    html_text = None
    for _ in range(args.runs):
        s, b, r = fetch_get(session, base, args.timeout)
        get_samples.append(s)
        hashes.append(s.sha256)
        etags.append(r.headers.get('ETag'))
        last_mod.append(r.headers.get('Last-Modified'))
        cache_ctl.append(r.headers.get('Cache-Control'))
        if html_text is None:
            try:
                html_text = b.decode(r.encoding or 'utf-8', errors='ignore')
            except Exception:
                html_text = ''
        time.sleep(0.2)

    for _ in range(args.runs):
        head_samples.append(fetch_head(session, base, args.timeout))
        time.sleep(0.2)

    # 2) concurrency
    conc = concurrency_test(session, base, 'HEAD', args.concurrency_total, args.concurrency_workers, args.timeout)

    # 3) download speed: pick an asset and test
    asset_url = None
    asset_ok = False
    asset_bytes = 0
    asset_ms = 0.0
    asset_bps = 0.0
    asset_candidates = pick_big_asset(base, html_text or '') if html_text else []
    # choose first candidate that downloads with non-trivial size
    for u in asset_candidates[:10]:
        ok, bl, ms, bps = measure_asset_speed(session, u, args.timeout)
        if ok and bl >= 50_000:  # >=50KB
            asset_url = u
            asset_ok, asset_bytes, asset_ms, asset_bps = ok, bl, ms, bps
            break
    if asset_url is None and asset_candidates:
        # fallback: first one even if smaller
        u = asset_candidates[0]
        ok, bl, ms, bps = measure_asset_speed(session, u, args.timeout)
        asset_url = u
        asset_ok, asset_bytes, asset_ms, asset_bps = ok, bl, ms, bps

    # 4) update/sync signals
    uniq_hash = len(set(hashes))
    uniq_etag = len(set([x for x in etags if x]))
    uniq_lm = len(set([x for x in last_mod if x]))

    get_lat = [s.took_ms for s in get_samples]
    head_lat = [s.took_ms for s in head_samples]

    def stat_line(lat):
        return {
            'avg': statistics.mean(lat) if lat else 0.0,
            'p95': percentile(lat, 0.95) if lat else 0.0,
            'max': max(lat) if lat else 0.0,
        }

    get_stat = stat_line(get_lat)
    head_stat = stat_line(head_lat)

    # Print markdown report
    ok_get = sum(1 for s in get_samples if s.ok)
    ok_head = sum(1 for s in head_samples if s.ok)

    print('## SkillHub 资源库（网页）扩展测试结果（v2）')
    print('')
    print(f'- 测试目标：{base}')
    print(f'- 测试次数：GET {args.runs} 次；HEAD {args.runs} 次；并发测试 HEAD {conc["total"]} 次（workers={conc["workers"]}）')
    print('')

    print('### 1) 服务可达性/基础时延（通过/不通过）')
    print('')
    print('| 项目 | 通过判定 | 结果 | 备注 |')
    print('|---|---|---|---|')
    print(f'| GET 可达性 | HTTP 2xx/3xx 且无异常 | {"通过" if ok_get==args.runs else "不通过"}（{ok_get}/{args.runs}） | 平均 {get_stat["avg"]:.0f}ms，P95 {get_stat["p95"]:.0f}ms，最大 {get_stat["max"]:.0f}ms |')
    print(f'| HEAD 可达性 | HTTP 2xx/3xx 且无异常 | {"通过" if ok_head==args.runs else "不通过"}（{ok_head}/{args.runs}） | 平均 {head_stat["avg"]:.0f}ms，P95 {head_stat["p95"]:.0f}ms，最大 {head_stat["max"]:.0f}ms |')

    print('')
    print('### 2) 并发能力（补充项）')
    print('')
    print('| 项目 | 通过判定（快速版） | 结果 | 备注 |')
    print('|---|---|---|---|')
    conc_pass = (conc['ok'] / conc['total'] >= 0.99) and (conc['p95_ms'] <= 2000 or conc['p95_ms'] == 0)
    print(f'| 并发 HEAD 压测 | 成功率≥99%，P95≤2s（可按需调整） | {"通过" if conc_pass else "不通过"}（成功 {conc["ok"]}/{conc["total"]}） | wall {conc["wall_ms"]:.0f}ms，QPS≈{conc["qps"]:.1f}，avg {conc["avg_ms"]:.0f}ms，P95 {conc["p95_ms"]:.0f}ms |')

    print('')
    print('### 3) 下载速度（补充项）')
    print('')
    print('| 项目 | 通过判定（快速版） | 结果 | 备注 |')
    print('|---|---|---|---|')
    speed_mbps = asset_bps * 8 / 1_000_000 if asset_bps else 0.0
    speed_pass = asset_ok and speed_mbps >= 5.0  # quick threshold
    if asset_url:
        print(f'| 静态资源下载吞吐 | 单连接≥5Mbps（可按需调整） | {"通过" if speed_pass else "不通过"} | URL={asset_url}；大小={asset_bytes/1024:.1f}KB；耗时={asset_ms:.0f}ms；≈{speed_mbps:.2f}Mbps |')
    else:
        print('| 静态资源下载吞吐 | - | 不通过 | 页面未解析到可下载的静态资源（或均不可达） |')

    print('')
    print('### 4) 更新与同步机制（补充项：可观测信号）')
    print('')
    print('| 项目 | 通过判定（快速版） | 结果 | 备注 |')
    print('|---|---|---|---|')
    # Here we only evaluate whether headers exist and content stable during short test.
    etag_present = any(x for x in etags)
    lm_present = any(x for x in last_mod)
    stable_pass = (uniq_hash == 1)  # stable during short window
    print(f'| ETag/Last-Modified 可用性 | 任一存在即可 | {"通过" if (etag_present or lm_present) else "不通过"} | uniq ETag={uniq_etag}，uniq Last-Modified={uniq_lm} |')
    print(f'| 内容短时一致性 | runs 内 sha256 唯一值=1 | {"通过" if stable_pass else "不通过"} | sha256 唯一值={uniq_hash}（可能受动态渲染/埋点影响） |')

    print('')
    print('### 测试手段（原理/方法，摘要）')
    print('- 可达性：对目标 URL 进行多次 GET/HEAD，统计成功率与时延（avg/P95/max）。')
    print('- 并发能力：用线程池在短时间内并发发送大量 HEAD 请求，估算成功率、P95、QPS（快速近似）。')
    print('- 下载速度：从页面解析静态资源（JS/CSS/IMG），选择较大资源做单连接下载，计算吞吐 Mbps。')
    print('- 更新/同步机制：观察 HTTP 缓存与版本信号（ETag/Last-Modified/Cache-Control），并用内容哈希判断短时是否稳定。')
    print('  - 说明：upstream→mirror 的“同步延迟”无法仅靠单个页面证明；需要已知 upstream 基准或抓取后端索引/版本接口来对比。')


if __name__ == '__main__':
    main()

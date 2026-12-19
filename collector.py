#!/usr/bin/env python3
"""林草系统「互动留言 / 信件选登」采集器。

用法：
    python3 collector.py               # 增量采集（默认）
    python3 collector.py --full        # 全量重扫
    python3 collector.py --pages 2     # 每个来源只抓前 2 页（调试用）
    python3 collector.py --no-export   # 只入库不导出

产出：
    data/letters.sqlite3              # 去重后的主库（按 source+item_id 唯一）
    output/林草互动留言_YYYYMMDD.xlsx  # 汇总 + 分来源两个 sheet
    output/*.csv                      # 同内容的 CSV 版本
    logs/collect.log / logs/alerts.log
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
import random
import sqlite3
import sys
import time
import traceback
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from sources import SOURCES, Item, SourceError

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "output"
LOGS = ROOT / "logs"
for p in (DATA, OUT, LOGS):
    p.mkdir(exist_ok=True)

DB = DATA / "letters.sqlite3"

UA_POOL = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
]


# ---------------------------------------------------------------- 日志

def log(msg: str, *, alert: bool = False) -> None:
    line = f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOGS / "collect.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")
    if alert:
        with open(LOGS / "alerts.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")


# ---------------------------------------------------------------- 会话

def build_session() -> requests.Session:
    s = requests.Session()
    retry = Retry(total=3, backoff_factor=1.2,
                  status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=frozenset(["GET"]))
    adapter = HTTPAdapter(max_retries=retry, pool_maxsize=8)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    s.headers.update({
        "User-Agent": random.choice(UA_POOL),
        "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Connection": "keep-alive",
    })
    return s


# ---------------------------------------------------------------- 存储

SCHEMA = """
CREATE TABLE IF NOT EXISTS letters (
    source        TEXT NOT NULL,
    item_id       TEXT NOT NULL,
    title         TEXT NOT NULL,
    url           TEXT NOT NULL,
    publish_date  TEXT NOT NULL,
    dept          TEXT,
    content       TEXT,
    reply         TEXT,
    status        TEXT,
    content_hash  TEXT,
    first_seen    TEXT NOT NULL,
    last_seen     TEXT NOT NULL,
    PRIMARY KEY (source, item_id)
);
CREATE INDEX IF NOT EXISTS idx_date ON letters(publish_date);

CREATE TABLE IF NOT EXISTS run_log (
    ts         TEXT,
    source     TEXT,
    pages      INTEGER,
    fetched    INTEGER,
    inserted   INTEGER,
    updated    INTEGER,
    ok         INTEGER,
    note       TEXT
);
"""


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB)
    conn.executescript(SCHEMA)
    return conn


def hash_of(it: Item, content: str | None = None, reply: str | None = None) -> str:
    h = hashlib.sha256()
    for part in (it.title, content if content is not None else it.content,
                 reply if reply is not None else it.reply, it.status):
        h.update((part or "").encode("utf-8"))
    return h.hexdigest()[:16]


def save(conn: sqlite3.Connection, it: Item) -> str:
    """返回 inserted / updated / unchanged。

    列表接口给的是"标题+摘要"，正文与答复常年为空（陕西站尤其是），全量内容在详情接口。
    所以任何一次空值都不允许覆盖库里已有的正文/答复，否则每轮全量重扫都会把
    已经补全的答复清空、下一轮又要重新补 1282 条详情。
    """
    now = dt.datetime.now().isoformat(timespec="seconds")
    row = conn.execute(
        "SELECT content_hash, title, status, content, reply FROM letters WHERE source=? AND item_id=?",
        (it.source, it.item_id)).fetchone()

    if row is None:
        conn.execute(
            "INSERT INTO letters (source,item_id,title,url,publish_date,dept,content,reply,status,"
            "content_hash,first_seen,last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (it.source, it.item_id, it.title, it.url, it.publish_date.isoformat(), it.dept,
             it.content, it.reply, it.status, hash_of(it), now, now))
        return "inserted"

    old_hash, old_title, old_status, old_content, old_reply = row
    new_content = it.content or old_content or ""       # 空值不覆盖已有内容
    new_reply = it.reply or old_reply or ""
    h = hash_of(it, new_content, new_reply)

    if h == old_hash:
        # 内容没变就不写库：保持 sqlite 文件字节稳定，避免每天产生一个 6MB 的提交
        return "unchanged"

    conn.execute(
        "UPDATE letters SET title=?,url=?,publish_date=?,dept=?,content=?,reply=?,status=?,"
        "content_hash=?,last_seen=? WHERE source=? AND item_id=?",
        (it.title, it.url, it.publish_date.isoformat(), it.dept, new_content, new_reply,
         it.status, h, now, it.source, it.item_id))
    return "updated"


# ---------------------------------------------------------------- 详情补全

def backfill_replies(conn: sqlite3.Connection, sess: requests.Session,
                     delay: float = 0.35, limit: int | None = None) -> int:
    """陕西站列表接口不含答复正文，用详情接口补齐（只补空缺，幂等）。"""
    src = next(s for s in SOURCES if hasattr(s, "fetch_detail"))
    sql = ("SELECT item_id FROM letters WHERE source=? AND (reply IS NULL OR reply='') "
           "ORDER BY publish_date DESC")
    ids = [r[0] for r in conn.execute(sql, (src.name,))]
    if limit:
        ids = ids[:limit]
    if not ids:
        log("  · 无待补全答复的条目")
        return 0

    done, fail = 0, 0
    for i, iid in enumerate(ids, 1):
        try:
            content, reply, kind = src.fetch_detail(iid, sess)
        except Exception as e:                                    # noqa: BLE001
            fail += 1
            if fail <= 3:
                log(f"  ! 补全 {iid} 失败：{e}", alert=fail == 1)
            time.sleep(delay)
            continue
        if reply or content:
            conn.execute(
                "UPDATE letters SET reply=CASE WHEN ?<>'' THEN ? ELSE reply END,"
                "content=CASE WHEN (content IS NULL OR content='') AND ?<>'' THEN ? ELSE content END,"
                "content_hash=? WHERE source=? AND item_id=?",
                (reply, reply, content, content,
                 hashlib.sha256((reply + content).encode()).hexdigest()[:16], src.name, iid))
            done += 1
        if i % 100 == 0:
            conn.commit()
            log(f"  · 已补全 {i}/{len(ids)}，成功 {done}")
        time.sleep(delay)
    conn.commit()
    log(f"  = 答复补全完成：成功 {done} / 失败 {fail} / 待补 {len(ids)}")
    return done


# ---------------------------------------------------------------- 采集

def crawl_source(conn, src, sess, *, full: bool, max_pages: int | None,
                 delay: float = 0.6) -> dict:
    stats = {"pages": 0, "fetched": 0, "inserted": 0, "updated": 0,
             "ok": False, "note": "", "page_errors": 0}
    page, total_pages = 1, 1
    seen_on_run: set[str] = set()
    consecutive_known = 0

    while page <= total_pages and (max_pages is None or page <= max_pages):
        try:
            res = src.fetch_page(page, sess)
        except Exception as e:                                    # noqa: BLE001
            stats["note"] = f"page {page} 失败: {e}"
            stats["page_errors"] += 1
            log(f"  ! {src.name} 第 {page} 页失败：{e}", alert=True)
            break
        total_pages = res.total_pages or total_pages
        stats["pages"] = page
        stats["fetched"] += res.raw_count

        new_count = 0
        for it in res.items:
            if it.item_id in seen_on_run:
                continue
            seen_on_run.add(it.item_id)
            state = save(conn, it)
            if state == "inserted":
                stats["inserted"] += 1
                new_count += 1
            elif state == "updated":
                stats["updated"] += 1

        # 增量早停：连续两页没有新条目，说明已经追平历史
        consecutive_known = consecutive_known + 1 if new_count == 0 else 0
        if not full and consecutive_known >= 2 and page >= 2:
            log(f"  · {src.name} 第 {page} 页后已追平历史，停止翻页")
            break

        page += 1
        time.sleep(delay + random.random() * 0.4)

    conn.commit()
    # 抓到数据但中途有页失败 = 本轮数据不完整，同样按失败处理（会告警并退出码 2）
    stats["ok"] = stats["fetched"] > 0 and stats["page_errors"] == 0
    log(f"  = {src.name}: {stats['pages']} 页 / {stats['fetched']} 条 / 新增 {stats['inserted']} / 更新 {stats['updated']}")
    return stats


# ---------------------------------------------------------------- 导出

def export(conn: sqlite3.Connection, day: str) -> tuple[Path, list[Path]]:
    df = pd.read_sql_query(
        "SELECT source AS 来源, publish_date AS 发布日期, title AS 标题, url AS 原文链接, "
        "dept AS 办理部门, status AS 状态, content AS 留言内容, reply AS 官方答复 FROM letters", conn)
    if df.empty:
        raise SystemExit("库内无数据，跳过导出")
    df["发布日期"] = pd.to_datetime(df["发布日期"]).dt.strftime("%Y-%m-%d")
    df = df.sort_values(["来源", "发布日期"], ascending=[True, False]).reset_index(drop=True)
    df.insert(0, "序号", range(1, len(df) + 1))

    csvs = []
    xlsx = OUT / "林草互动留言.xlsx"
    with pd.ExcelWriter(xlsx, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="全部", index=False)
        for name, g in df.groupby("来源", sort=False):
            g.to_excel(w, sheet_name=name[:31], index=False)
        # 简易统计页
        stat = (df.groupby("来源")["发布日期"].agg(条数="count", 最早="min", 最新="max")
                  .reset_index())
        stat.to_excel(w, sheet_name="统计", index=False)
        for ws in w.book.worksheets:
            widths = {"序号": 6, "来源": 20, "发布日期": 12, "标题": 60,
                      "原文链接": 58, "办理部门": 22, "状态": 10,
                      "留言内容": 60, "官方答复": 60}
            for col, wd in widths.items():
                if col in ws.column_dimensions or True:
                    for cell in ws[1]:
                        if cell.value == col:
                            ws.column_dimensions[cell.column_letter].width = wd
            ws.freeze_panes = "A2"

    for name, g in df.groupby("来源", sort=False):
        p = OUT / f"{name}_互动留言.csv"
        g.to_csv(p, index=False, encoding="utf-8-sig")
        csvs.append(p)
    p = OUT / "林草互动留言_全部.csv"
    df.to_csv(p, index=False, encoding="utf-8-sig")
    csvs.append(p)
    return xlsx, csvs


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="全量重扫历史")
    ap.add_argument("--pages", type=int, default=None, help="每个来源最多抓多少页")
    ap.add_argument("--no-export", action="store_true")
    ap.add_argument("--delay", type=float, default=0.6)
    ap.add_argument("--backfill", action="store_true", help="用详情接口补齐缺失的官方答复")
    ap.add_argument("--backfill-done", action="store_true", help="补全后立即重新生成网页")
    args = ap.parse_args()

    day = dt.date.today().strftime("%Y%m%d")
    conn = db()
    sess = build_session()
    log(f"===== 开始采集 {day} =====")

    failures, results, run_rows = [], [], []
    for src in SOURCES:
        log(f"-- {src.name}")
        try:
            st = crawl_source(conn, src, sess, full=args.full, max_pages=args.pages,
                              delay=args.delay)
        except SourceError as e:
            st = {"pages": 0, "fetched": 0, "inserted": 0, "updated": 0,
                  "ok": False, "note": str(e)}
            log(f"  ! {src.name} 放弃本次采集：{e}", alert=True)
        except Exception as e:                                    # noqa: BLE001
            st = {"pages": 0, "fetched": 0, "inserted": 0, "updated": 0,
                  "ok": False, "note": f"未预期异常: {e}"}
            log(f"  ! {src.name} 未预期异常：{e}\n{traceback.format_exc()}", alert=True)
        results.append((src, st))
        if not st["ok"]:
            failures.append(src.name)
        run_rows.append((dt.datetime.now().isoformat(timespec="seconds"), src.name,
                         st["pages"], st["fetched"], st["inserted"], st["updated"],
                         int(st["ok"]), st["note"]))

    bf_done = 0
    if args.backfill:
        log("-- 补齐官方答复（陕西站详情接口）")
        try:
            bf_done = backfill_replies(conn, sess, delay=0.35)
        except Exception as e:                                    # noqa: BLE001
            log(f"  ! 答复补全异常：{e}", alert=True)

    # 日志表只在「真有变化」或「有失败」时落库，无变化的日子整个库保持字节不变，
    # 这样工作流就不会每天提交一个 6MB 的 sqlite。
    if bf_done:
        run_rows.append((dt.datetime.now().isoformat(timespec="seconds"), "答复补全",
                         0, 0, 0, bf_done, 1, ""))
    changed = bool(bf_done) or any(r[4] or r[5] for r in run_rows) or any(not r[6] for r in run_rows)
    if changed and run_rows:
        conn.executemany("INSERT INTO run_log VALUES (?,?,?,?,?,?,?,?)", run_rows)
        conn.commit()

    total = conn.execute("SELECT COUNT(*) FROM letters").fetchone()[0]
    log(f"库内合计 {total} 条")

    # 全天无变化就不重新导出：报表里带生成时间戳，重导会让仓库多出 12MB 二进制差异
    if not args.no_export:
        if not changed and (OUT / "林草互动留言.xlsx").exists():
            log("数据无变化，沿用已有报表（未重新导出）")
        else:
            try:
                xlsx, csvs = export(conn, day)
                log(f"已导出：{xlsx.name} + {len(csvs)} 个 CSV")
            except SystemExit as e:
                log(str(e), alert=True)
                failures.append("导出")

    if failures:
        # 有来源失败时不静默：写告警并用非 0 退出码让 cron / Actions 报警
        log(f"本次采集存在失败来源：{'、'.join(failures)}（已保留历史数据，未覆盖）", alert=True)
        conn.close()
        return 2
    conn.close()
    log("===== 采集完成 =====")
    return 0


if __name__ == "__main__":
    sys.exit(main())

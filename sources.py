"""数据源适配层。

每个数据源实现同样的接口，collector.py 不关心站点差异：
    fetch_page(page: int, sess) -> PageResult(items, total_pages, raw_count)

容错思路（三层）：
  1) 主通道：站点自带的 JSON 列表接口（结构最稳定，字段齐全）
  2) 备通道：备用域名 / http 协议 / 备用参数组合，逐个尝试
  3) 兜底：HTML 列表页解析（接口全挂时仍有残值），失败则抛 SourceError 交给上层告警
"""

from __future__ import annotations

import datetime as dt
import html
import json
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any

import requests


class SourceError(RuntimeError):
    """数据源不可用或结构变更，需要人工介入。"""


@dataclass
class Item:
    source: str
    item_id: str
    title: str
    url: str
    publish_date: dt.date
    dept: str = ""
    content: str = ""
    reply: str = ""
    status: str = ""


@dataclass
class PageResult:
    items: list[Item] = field(default_factory=list)
    total_pages: int = 1
    raw_count: int = 0


# ---------------------------------------------------------------- 工具函数

TAG_RE = re.compile(r"<[^>]+>")


def strip_tags(s: str | None) -> str:
    if not s:
        return ""
    s = re.sub(r"<br\s*/?>|</p>", "\n", s, flags=re.I)
    s = TAG_RE.sub("", s)
    s = html.unescape(s).replace("\u3000", " ").replace("\r\n", "\n")
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def ts_to_date(value: Any) -> dt.date | None:
    """兼容毫秒/秒时间戳与 'YYYY-MM-DD HH:MM:SS' 字符串。"""
    if value in (None, "", 0, "0"):
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        v = int(value)
        if v > 10_000_000_000:          # 毫秒
            v /= 1000
        # 站方时间戳按北京时间存储
        return dt.datetime.fromtimestamp(v, dt.timezone(dt.timedelta(hours=8))).date()
    m = re.match(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", str(value))
    if m:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


# ---------------------------------------------------------------- 国家林业和草原局

class ForestryGovCn:
    """国家林业和草原局 · 互动留言（留言与回复全量选登）。

    列表接口：GET https://www.forestry.gov.cn/letter/page?page=1&size=20&orderBy=3
    详情页：  https://www.forestry.gov.cn/lyDetail.htm?id=<id>
    """

    key = "forestry"
    name = "国家林业和草原局"
    api_path = "/letter/page"
    bases = [
        "https://www.forestry.gov.cn",
        "http://www.forestry.gov.cn",
    ]
    page_size = 20
    detail_tpl = "https://www.forestry.gov.cn/lyDetail.htm?id={id}"
    list_page = "https://www.forestry.gov.cn/hdly.jhtml"

    def fetch_page(self, page: int, sess: requests.Session) -> PageResult:
        payload, last_err = None, None
        # 站方 WAF 会间歇性 502（尤其连续翻页时），这里做页级重试：
        # 第 1 次带 orderBy，之后去掉 orderBy 再试，每轮之间指数退避。
        for attempt in range(4):
            params = {"page": page, "size": self.page_size}
            if attempt == 0:
                params["orderBy"] = 3
            for base in self.bases:                               # 备通道
                try:
                    r = sess.get(base + self.api_path, params=params, timeout=20)
                    r.raise_for_status()
                    payload = r.json()
                    break
                except Exception as e:                            # noqa: BLE001
                    last_err = e
            if payload is not None:
                break
            if attempt < 3:
                wait = 3 * (2 ** attempt) + random.random() * 2
                print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}]  … {self.name} 第 {page} 页"
                      f"第 {attempt + 1} 次失败，{wait:.1f}s 后重试：{last_err}", flush=True)
                time.sleep(wait)
        if payload is None:
            try:                                                  # 兜底通道
                return self._html_fallback(sess)
            except Exception:                                     # noqa: BLE001
                raise SourceError(f"{self.name} 接口与兜底解析均失败: {last_err}") from last_err

        # 结构校验：字段不对就当作结构变更，不要产出脏数据
        if payload.get("code") != 200 or not isinstance(payload.get("data"), dict):
            raise SourceError(f"{self.name} 返回结构异常: {str(payload)[:200]}")
        data = payload["data"]
        rows = data.get("content")
        if not isinstance(rows, list):
            raise SourceError(f"{self.name} content 字段缺失或类型变化: {list(data)}")

        items, bad = [], 0
        for row in rows:
            try:
                d = ts_to_date(row.get("createTime"))
                title = strip_tags(row.get("title")).strip()
                if not d or not title:
                    bad += 1
                    continue
                items.append(
                    Item(
                        source=self.name,
                        item_id=str(row["id"]),
                        title=title,
                        url=self.detail_tpl.format(id=row["id"]),
                        publish_date=d,
                        dept="国家林业和草原局",
                        content=strip_tags(row.get("content")),
                        reply=strip_tags(row.get("replyContent")),
                        status="已回复" if row.get("replyContent") else "待回复",
                    )
                )
            except (KeyError, TypeError):
                bad += 1
        if rows and not items:
            raise SourceError(f"{self.name} 第 {page} 页 {len(rows)} 条全部解析失败，判定为结构变更")
        return PageResult(items, int(data.get("totalPages") or 1), len(rows))

    def _html_fallback(self, sess: requests.Session) -> PageResult:
        """接口挂掉时，尽量从静态 HTML 里捞出条目（本页仅限首页）。"""
        r = sess.get(self.list_page, timeout=20)
        r.raise_for_status()
        pairs = re.findall(r'href="(/lyDetail\.htm\?(\d+))"[^>]*>(.*?)</a>', r.text, re.S)
        items = []
        for href, pid, raw in pairs:
            title = strip_tags(raw).strip()
            if title:
                items.append(Item(self.name, pid, title,
                                  "https://www.forestry.gov.cn" + href, dt.date.today()))
        if not items:
            raise SourceError(f"{self.name} HTML 兜底未解析到任何条目（页面可能改为脚本渲染）")
        return PageResult(items, 1, len(items))


# ---------------------------------------------------------------- 陕西省林业局

class ShaanxiForestry:
    """陕西省林业局 · 政民互动 / 领导信箱 · 信件选登。

    列表接口：GET https://lyj.shaanxi.gov.cn/IGI/nbhd/openGovmsgbox.do
              ?method=listGovmsgboxs&siteId=15&pageIndex=1&pageSize=16
              &orderBy=submitTime_desc&appId=8&groupId=53
    详情页：  https://lyj.shaanxi.gov.cn/ggbf/xjzj/xjxq/xjxq.html?id=<METADATAID>
    """

    key = "shaanxi"
    name = "陕西省林业局"
    api_path = "/IGI/nbhd/openGovmsgbox.do"
    bases = ["https://lyj.shaanxi.gov.cn"]
    page_size = 16
    detail_tpl = "https://lyj.shaanxi.gov.cn/ggbf/xjzj/xjxq/xjxq.html?id={id}"
    list_page = "https://lyj.shaanxi.gov.cn/hdjl/ldxx/xjxd/"

    detail_api = "/IGI/nbhd/openGovmsgbox.do"

    def fetch_detail(self, item_id: str, sess: requests.Session) -> tuple[str, str, str]:
        """详情接口补全正文与官方答复：返回 (content, reply, 信件类型)。"""
        r = sess.get(
            "https://lyj.shaanxi.gov.cn" + self.detail_api,
            params={"method": "viewGovmsgbox", "metadataId": item_id},
            timeout=20,
            headers={"Referer": self.detail_tpl.format(id=item_id)},
        )
        r.raise_for_status()
        data = (json.loads(r.text) or {}).get("datas") or {}
        content = strip_tags(data.get("HTMLCONTENT") or data.get("CONTENT"))
        replies = data.get("REPLYS") or []
        reply = ""
        if isinstance(replies, list):
            for rp in replies:
                txt = strip_tags((rp or {}).get("REPLYHTMLCONTENT") or "")
                if txt:
                    reply = (reply + "\n\n" + txt).strip() if reply else txt
        kind = strip_tags(data.get("GOVMSGBOXTYPE") or "")
        return content, reply, kind

    def fetch_page(self, page: int, sess: requests.Session) -> PageResult:
        params = {
            "method": "listGovmsgboxs",
            "siteId": "15",
            "pageIndex": page,
            "pageSize": self.page_size,
            "orderBy": "submitTime_desc",
            "appId": "8",
            "groupId": "53",
        }
        last_err = None
        for base in self.bases:
            try:
                r = sess.get(base + self.api_path, params=params, timeout=20,
                             headers={"Referer": self.list_page})
                r.raise_for_status()
                payload = json.loads(r.text)
                break
            except Exception as e:                                # noqa: BLE001
                last_err = e
        else:
            raise SourceError(f"{self.name} 接口不可用: {last_err}")

        if payload.get("statusCode") != 200 or not isinstance(payload.get("datas"), dict):
            raise SourceError(f"{self.name} 返回结构异常: {str(payload)[:200]}")
        block = payload["datas"]
        rows = block.get("data")
        page_info = block.get("pageInfo") or {}
        if not isinstance(rows, list):
            raise SourceError(f"{self.name} data 字段缺失或类型变化: {list(block)}")

        items, bad = [], 0
        for row in rows:
            try:
                d = ts_to_date(row.get("SUBMITTIME") or row.get("CRTIME"))
                title = strip_tags(row.get("TITLE")).strip()
                if not d or not title:
                    bad += 1
                    continue
                replied = str(row.get("ISREPLY")) == "1"
                items.append(
                    Item(
                        source=self.name,
                        item_id=str(row["METADATAID"]),
                        title=title,
                        url=self.detail_tpl.format(id=row["METADATAID"]),
                        publish_date=d,
                        dept=strip_tags(row.get("REPLYDEPT") or row.get("DEALDEPTNAME")),
                        content=strip_tags(row.get("HTMLCONTENT") or row.get("CONTENT")),
                        reply=strip_tags(row.get("REPLYCONTENT") or ""),
                        status="已办结" if replied else "办理中",
                    )
                )
            except (KeyError, TypeError):
                bad += 1
        if rows and not items:
            raise SourceError(f"{self.name} 第 {page} 页 {len(rows)} 条全部解析失败，判定为结构变更")
        return PageResult(items, int(page_info.get("totalPages") or 1), len(rows))


SOURCES = [ForestryGovCn(), ShaanxiForestry()]

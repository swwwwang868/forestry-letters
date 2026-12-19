#!/usr/bin/env python3
"""把库里的留言数据渲染成一个自包含的单文件网页（看板）。"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "letters.sqlite3"
OUT = ROOT / "index.html"   # 同时可作为 GitHub Pages 首页

SHORT = {"国家林业和草原局": "国家林草局", "陕西省林业局": "陕西省林业局"}


def load() -> list[dict]:
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT source,item_id,title,url,publish_date,dept,status,content,reply "
        "FROM letters ORDER BY publish_date DESC"
    ).fetchall()
    out = []
    for r in rows:
        out.append({
            "s": SHORT.get(r["source"], r["source"]),
            "t": r["title"],
            "u": r["url"],
            "d": r["publish_date"],
            "p": r["dept"] or "",
            "st": r["status"] or "",
            "c": (r["content"] or "").strip(),
            "r": (r["reply"] or "").strip(),
        })
    conn.close()
    return out


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>林草互动留言资料库</title>
<link rel="stylesheet" href="https://miaoda.feishu.cn/fonts/css2?family=Noto+Serif+SC:wght@500;700;900&family=Noto+Sans+SC:wght@300;400;500;700&display=swap">
<style>
:root{
  --ink:#16241c; --ink-2:#4a5b52; --ink-3:#7d8c84;
  --green:#1c5c3b; --green-2:#2f7d55; --green-soft:#e8f1ea;
  --clay:#9a5b2c; --clay-soft:#f7ece1;
  --line:#e2e8e3; --bg:#f6f8f5; --card:#ffffff;
  --serif:"Noto Serif SC","Songti SC",Songti,SimSun,serif;
  --sans:"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--sans);
  -webkit-font-smoothing:antialiased;line-height:1.6}
a{color:inherit}

/* ===== 顶部 ===== */
.top{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.94);
  backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
.top-in{max-width:1180px;margin:0 auto;padding:12px 20px;display:flex;align-items:center;
  justify-content:space-between;gap:16px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;min-width:0}
.mark{width:30px;height:30px;border-radius:8px;background:var(--green);color:#fff;
  display:flex;align-items:center;justify-content:center;font-family:var(--serif);
  font-weight:700;font-size:15px;flex:none}
.brand-t{font-family:var(--serif);font-weight:700;font-size:17px;letter-spacing:.5px;white-space:nowrap}
.brand-s{font-size:12px;color:var(--ink-3);white-space:nowrap}
.top-meta{display:flex;gap:18px;font-size:12px;color:var(--ink-3)}
.top-meta b{color:var(--green);font-weight:600}

/* ===== 头图区 ===== */
.hero{max-width:1180px;margin:0 auto;padding:34px 20px 10px}
.hero h1{font-family:var(--serif);font-size:30px;line-height:1.35;margin:0 0 10px;
  font-weight:900;letter-spacing:.5px}
.hero p{margin:0;color:var(--ink-2);font-size:13.5px;max-width:760px}
.hero .rule{width:56px;height:3px;background:var(--green);margin:16px 0 14px;border-radius:2px}

/* ===== 统计 ===== */
.stats{max-width:1180px;margin:22px auto 0;padding:0 20px;display:grid;
  grid-template-columns:repeat(4,1fr);gap:12px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.stat .k{display:block;font-size:12px;color:var(--ink-3);margin-bottom:6px}
.stat .v{display:block;font-family:var(--serif);font-size:24px;font-weight:700;color:var(--green)}
.stat .v.clay{color:var(--clay)}
.stat .v.small{font-size:15px;font-weight:600;color:var(--ink)}

/* ===== 工具条 ===== */
.wrap{max-width:1180px;margin:0 auto;padding:20px}
.bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;
  background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px}
.search{flex:1 1 240px;min-width:200px;position:relative}
.search input{width:100%;height:38px;border:1px solid var(--line);border-radius:9px;
  background:#fbfcfa;padding:0 12px 0 34px;font-size:13.5px;font-family:var(--sans);color:var(--ink)}
.search input:focus{outline:none;border-color:var(--green-2);background:#fff}
.search svg{position:absolute;left:11px;top:11px;width:16px;height:16px;stroke:var(--ink-3)}
.seg{display:flex;background:#f3f6f2;border-radius:9px;padding:3px;gap:2px}
.seg button{border:0;background:transparent;padding:7px 13px;border-radius:7px;cursor:pointer;
  font-size:13px;color:var(--ink-2);font-family:var(--sans);white-space:nowrap}
.seg button.on{background:#fff;color:var(--green);font-weight:600;box-shadow:0 1px 3px rgba(0,0,0,.07)}
.sel{height:38px;border:1px solid var(--line);border-radius:9px;background:#fbfcfa;
  font-size:13px;color:var(--ink-2);padding:0 8px;font-family:var(--sans)}
.hint{font-size:12px;color:var(--ink-3);margin:10px 2px 14px}
.hint b{color:var(--green)}

/* ===== 列表 ===== */
.list{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden}
.row{display:grid;grid-template-columns:96px 112px 1fr 132px 84px;gap:14px;align-items:start;
  padding:14px 18px;border-bottom:1px solid #eef2ee;cursor:pointer;transition:background .12s}
.row:last-child{border-bottom:0}
.row:hover{background:#f8fbf7}
.row.head{background:#f4f7f2;cursor:default;
  font-size:12px;color:var(--ink-3);padding-top:10px;padding-bottom:10px;letter-spacing:.5px}
.row.head:hover{background:#f4f7f2}
.cell{min-width:0}
.date{font-size:13px;color:var(--ink-2);font-variant-numeric:tabular-nums}
.tag{display:inline-block;font-size:11.5px;padding:2px 8px;border-radius:20px;white-space:nowrap}
.tag.n{background:var(--green-soft);color:var(--green)}
.tag.x{background:var(--clay-soft);color:var(--clay)}
.title{font-family:var(--serif);font-size:15px;font-weight:500;color:var(--ink);line-height:1.5;
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.row:hover .title{color:var(--green)}
.excerpt{font-size:12px;color:var(--ink-3);margin-top:4px;display:-webkit-box;
  -webkit-line-clamp:1;-webkit-box-orient:vertical;overflow:hidden}
.dept{font-size:12.5px;color:var(--ink-2)}
.status{font-size:12px;color:var(--ink-3);white-space:nowrap}
.status.ok{color:var(--green-2)}
.empty{padding:60px 20px;text-align:center;color:var(--ink-3);font-size:14px}

/* ===== 分页 ===== */
.pager{display:flex;align-items:center;justify-content:center;gap:6px;margin:22px 0 8px;flex-wrap:wrap}
.pager button{min-width:34px;height:34px;border:1px solid var(--line);background:#fff;border-radius:8px;
  font-size:13px;color:var(--ink-2);cursor:pointer;font-family:var(--sans)}
.pager button:hover:not(:disabled){border-color:var(--green-2);color:var(--green)}
.pager button.on{background:var(--green);border-color:var(--green);color:#fff;font-weight:600}
.pager button:disabled{opacity:.4;cursor:not-allowed}
.pager .gap{color:var(--ink-3);padding:0 2px}
.pager .info{font-size:12px;color:var(--ink-3);margin:0 8px}

/* ===== 详情抽屉 ===== */
.mask{position:fixed;inset:0;background:rgba(16,30,22,.42);opacity:0;pointer-events:none;
  transition:opacity .2s;z-index:40}
.mask.on{opacity:1;pointer-events:auto}
.drawer{position:fixed;right:0;top:0;bottom:0;width:min(620px,100%);background:#fff;z-index:50;
  transform:translateX(102%);transition:transform .26s ease;display:flex;flex-direction:column;
  box-shadow:-8px 0 32px rgba(0,0,0,.12)}
.drawer.on{transform:translateX(0)}
.drawer-h{padding:20px 22px 14px;border-bottom:1px solid var(--line);display:flex;gap:14px;
  align-items:flex-start;justify-content:space-between}
.drawer-h h2{font-family:var(--serif);font-size:19px;line-height:1.5;margin:6px 0 0;font-weight:700}
.close{border:0;background:#f2f5f1;width:30px;height:30px;border-radius:8px;cursor:pointer;
  color:var(--ink-2);font-size:16px;line-height:1;flex:none}
.drawer-b{padding:20px 22px 30px;overflow:auto}
.kv{display:flex;gap:10px;font-size:12.5px;color:var(--ink-3);margin-bottom:8px;flex-wrap:wrap}
.kv span{background:#f6f8f5;border-radius:6px;padding:2px 8px}
.sec{margin-top:18px}
.sec h3{font-size:12.5px;color:var(--ink-3);font-weight:500;margin:0 0 8px;letter-spacing:1px}
.body{font-size:14px;line-height:1.85;color:var(--ink);white-space:pre-wrap;word-break:break-word}
.body.reply{background:#f7faf6;border-left:3px solid var(--green-2);padding:12px 14px;border-radius:0 8px 8px 0;
  font-size:13.5px;color:var(--ink-2)}
.open-orig{display:inline-flex;align-items:center;gap:6px;margin-top:22px;background:var(--green);
  color:#fff;text-decoration:none;font-size:13px;padding:10px 16px;border-radius:9px}
.open-orig:hover{background:var(--green-2)}
.foot{max-width:1180px;margin:0 auto;padding:26px 20px 50px;font-size:12px;color:var(--ink-3);
  border-top:1px solid var(--line);margin-top:26px;line-height:1.9}
.foot b{color:var(--ink-2);font-weight:500}

@media(max-width:860px){
  .stats{grid-template-columns:repeat(2,1fr)}
  .row{grid-template-columns:1fr;gap:6px;padding:14px 16px}
  .row.head{display:none}
  .date{font-size:12px;color:var(--ink-3)}
  .dept,.status{display:inline-block;margin-right:10px}
  .hero h1{font-size:23px}
}
</style>
</head>
<body>

<!-- ===== 顶部 ===== -->
<div class="top">
  <div class="top-in">
    <div class="brand">
      <div class="mark">林</div>
      <div>
        <div class="brand-t">林草互动留言资料库</div>
        <div class="brand-s">国家林业和草原局 · 陕西省林业局</div>
      </div>
    </div>
    <div class="top-meta">
      <span>数据更新：<b>__UPDATED__</b></span>
      <span>最近检查：<b id="chk">—</b></span>
      <span>收录：<b>__TOTAL__</b> 条</span>
    </div>
  </div>
</div>

<!-- ===== 头图 ===== -->
<section class="hero">
  <h1>群众来信与官方答复，一页看全</h1>
  <div class="rule"></div>
  <p>收录两个官方渠道公开的互动留言 / 信件选登：每条含发布日期、标题、办理部门、办理状态、留言原文与官方答复，并可跳转原文核对。按来源分类、按发布日期倒序排列，每日自动增量更新、按内部 ID 去重。</p>
</section>

<!-- ===== 统计 ===== -->
<div class="stats">
  <div class="stat"><span class="k">收录总数</span><span class="v">__TOTAL__</span></div>
  <div class="stat"><span class="k">国家林业和草原局</span><span class="v">__N1__</span></div>
  <div class="stat"><span class="k">陕西省林业局</span><span class="v clay">__N2__</span></div>
  <div class="stat"><span class="k">最新一条发布日期</span><span class="v small">__LATEST__</span></div>
</div>

<!-- ===== 工具条 ===== -->
<div class="wrap">
  <div class="bar">
    <div class="search">
      <svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
      <input id="q" type="text" placeholder="搜索标题、留言内容或办理部门…" autocomplete="off">
    </div>
    <div class="seg" id="seg">
      <button data-src="all" class="on">全部</button>
      <button data-src="国家林草局">国家林草局</button>
      <button data-src="陕西省林业局">陕西省林业局</button>
    </div>
    <select class="sel" id="status">
      <option value="all">全部状态</option>
      <option value="已回复">已回复</option>
      <option value="已办结">已办结</option>
      <option value="待回复">待回复</option>
      <option value="办理中">办理中</option>
    </select>
    <select class="sel" id="order">
      <option value="desc">发布日期：新→旧</option>
      <option value="asc">发布日期：旧→新</option>
    </select>
  </div>
  <div class="hint" id="hint"></div>

  <div class="list" id="list"></div>
  <div class="pager" id="pager"></div>
</div>

<div class="foot">
  <div><b>数据来源：</b>国家林业和草原局「互动留言」（forestry.gov.cn/hdly.jhtml）、陕西省林业局「政民互动·信件选登」（lyj.shaanxi.gov.cn）。均为官方公开发布内容，仅作资料索引。</div>
  <div><b>去重规则：</b>以「来源 + 站点内部 ID」为主键，官方修改答复时更新原条目而非重复收录。</div>
  <div><b>免责：</b>页面为本地静态快照，答复内容以官方网站原文为准。</div>
</div>

<!-- ===== 详情抽屉 ===== -->
<div class="mask" id="mask"></div>
<aside class="drawer" id="drawer">
  <div class="drawer-h">
    <div style="min-width:0">
      <span class="tag" id="d-tag">—</span>
      <h2 id="d-title"></h2>
    </div>
    <button class="close" id="d-close">×</button>
  </div>
  <div class="drawer-b">
    <div class="kv">
      <span id="d-date"></span>
      <span id="d-dept"></span>
      <span id="d-status"></span>
    </div>
    <div class="sec">
      <h3>留言内容</h3>
      <div class="body" id="d-content"></div>
    </div>
    <div class="sec" id="d-reply-sec">
      <h3>官方答复</h3>
      <div class="body reply" id="d-reply"></div>
    </div>
    <a class="open-orig" id="d-url" href="#" target="_blank" rel="noopener">查看官方原文 ↗</a>
  </div>
</aside>

<script>
const DATA = __DATA__;
const PAGE_SIZE = 30;
let state = { src:'all', q:'', status:'all', order:'desc', page:1 };

const $ = s => document.querySelector(s);
const esc = s => String(s||'').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

function filtered(){
  const q = state.q.trim().toLowerCase();
  let arr = DATA.filter(it => {
    if(state.src !== 'all' && it.s !== state.src) return false;
    if(state.status !== 'all' && it.st !== state.status) return false;
    if(q){
      const hay = (it.t + ' ' + it.c + ' ' + it.p).toLowerCase();
      if(!hay.includes(q)) return false;
    }
    return true;
  });
  arr.sort((a,b) => state.order === 'desc' ? (a.d < b.d ? 1 : a.d > b.d ? -1 : 0)
                                           : (a.d > b.d ? 1 : a.d < b.d ? -1 : 0));
  return arr;
}

function render(){
  const arr = filtered();
  const pages = Math.max(1, Math.ceil(arr.length / PAGE_SIZE));
  if(state.page > pages) state.page = pages;
  const start = (state.page - 1) * PAGE_SIZE;
  const slice = arr.slice(start, start + PAGE_SIZE);

  $('#hint').innerHTML = arr.length
    ? `共 <b>${arr.length}</b> 条结果${state.q ? `，关键词「${esc(state.q)}」` : ''}`
    : '没有匹配的条目，试试换个关键词或切回「全部」。';

  const head = `<div class="row head">
      <div class="cell"><span>发布日期</span></div>
      <div class="cell"><span>来源</span></div>
      <div class="cell"><span>标题 / 留言摘要</span></div>
      <div class="cell"><span>办理部门</span></div>
      <div class="cell"><span>状态</span></div>
    </div>`;

  if(!slice.length){
    $('#list').innerHTML = head + `<div class="empty">暂无数据</div>`;
  } else {
    $('#list').innerHTML = head + slice.map((it, i) => {
      const idx = start + i;
      const tagCls = it.s === '国家林草局' ? 'n' : 'x';
      const okCls = (it.st === '已回复' || it.st === '已办结') ? ' ok' : '';
      return `<div class="row" data-i="${idx}">
        <div class="cell"><span class="date">${esc(it.d)}</span></div>
        <div class="cell"><span class="tag ${tagCls}">${esc(it.s)}</span></div>
        <div class="cell">
          <div class="title"><span>${esc(it.t)}</span></div>
          ${it.c ? `<div class="excerpt"><span>${esc(it.c.slice(0, 70))}</span></div>` : ''}
        </div>
        <div class="cell"><span class="dept">${esc(it.p || '—')}</span></div>
        <div class="cell"><span class="status${okCls}">${esc(it.st || '—')}</span></div>
      </div>`;
    }).join('');
    $('#list').querySelectorAll('.row[data-i]').forEach(el => {
      el.addEventListener('click', () => openDetail(arr[+el.dataset.i]));
    });
  }
  renderPager(pages, arr.length);
}

function renderPager(pages, total){
  if(total <= PAGE_SIZE){ $('#pager').innerHTML = ''; return; }
  const p = state.page;
  let nums = [];
  for(let i = 1; i <= pages; i++){
    if(i === 1 || i === pages || Math.abs(i - p) <= 2) nums.push(i);
    else if(nums[nums.length-1] !== '…') nums.push('…');
  }
  $('#pager').innerHTML =
    `<button data-go="${p-1}" ${p===1?'disabled':''}>上一页</button>` +
    nums.map(n => n === '…' ? `<span class="gap">…</span>`
      : `<button data-go="${n}" class="${n===p?'on':''}">${n}</button>`).join('') +
    `<button data-go="${p+1}" ${p===pages?'disabled':''}>下一页</button>` +
    `<span class="info">第 ${p} / ${pages} 页</span>`;
  $('#pager').querySelectorAll('button[data-go]').forEach(b => {
    b.addEventListener('click', () => {
      const n = +b.dataset.go;
      if(n < 1 || n > pages) return;
      state.page = n; render();
      window.scrollTo({top: 0, behavior: 'smooth'});
    });
  });
}

function openDetail(it){
  $('#d-tag').textContent = it.s;
  $('#d-tag').className = 'tag ' + (it.s === '国家林草局' ? 'n' : 'x');
  $('#d-title').textContent = it.t;
  $('#d-date').textContent = '发布日期 ' + it.d;
  $('#d-dept').textContent = '办理部门 ' + (it.p || '—');
  $('#d-status').textContent = '状态 ' + (it.st || '—');
  $('#d-content').textContent = it.c || '（官方列表未提供正文，请查看原文）';
  const hasReply = !!it.r;
  $('#d-reply-sec').style.display = hasReply ? 'block' : 'none';
  $('#d-reply').textContent = it.r || '';
  $('#d-url').href = it.u;
  $('#mask').classList.add('on');
  $('#drawer').classList.add('on');
  document.body.style.overflow = 'hidden';
}
function closeDetail(){
  $('#mask').classList.remove('on');
  $('#drawer').classList.remove('on');
  document.body.style.overflow = '';
}

$('#mask').addEventListener('click', closeDetail);
$('#d-close').addEventListener('click', closeDetail);
document.addEventListener('keydown', e => { if(e.key === 'Escape') closeDetail(); });

$('#q').addEventListener('input', e => { state.q = e.target.value; state.page = 1; render(); });
$('#status').addEventListener('change', e => { state.status = e.target.value; state.page = 1; render(); });
$('#order').addEventListener('change', e => { state.order = e.target.value; state.page = 1; render(); });
$('#seg').addEventListener('click', e => {
  const b = e.target.closest('button'); if(!b) return;
  $('#seg').querySelectorAll('button').forEach(x => x.classList.remove('on'));
  b.classList.add('on');
  state.src = b.dataset.src; state.page = 1; render();
});

render();

// 最近检查时间放在独立的 status.json 里：每天只变这几百字节，
// 网页本身（5MB）只有数据真的变化时才重新提交。
fetch('data/status.json', {cache: 'no-store'})
  .then(r => r.ok ? r.json() : null)
  .then(s => { if (s && s.checked_at) $('#chk').textContent = s.checked_at; })
  .catch(() => {});
</script>
</body>
</html>
"""


def last_change() -> str:
    """数据最后一次真正发生变化的时间（没有变化记录时退回最早收录时间）。"""
    conn = sqlite3.connect(DB)
    row = conn.execute("SELECT MAX(ts) FROM run_log WHERE inserted>0 OR updated>0").fetchone()
    if not row or not row[0]:
        row = conn.execute("SELECT MAX(first_seen) FROM letters").fetchone()
    conn.close()
    ts = (row[0] or "")[:16].replace("T", " ")
    return ts or dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def write_status(total: int, n1: int, n2: int) -> None:
    """每天都会变的一点点内容写进 status.json（几百字节），避免为刷新时间提交 5MB 网页。"""
    st = {
        "checked_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "last_change": last_change(),
        "total": total,
        "by_source": {"国家林草局": n1, "陕西省林业局": n2},
    }
    p = ROOT / "data" / "status.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    rows = load()
    if not rows:
        raise SystemExit("库内无数据")
    dates = [r["d"] for r in rows]
    n1 = sum(1 for r in rows if r["s"] == "国家林草局")
    n2 = len(rows) - n1
    html = (HTML
            .replace("__DATA__", json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
            .replace("__TOTAL__", f"{len(rows):,}")
            .replace("__N1__", f"{n1:,}")
            .replace("__N2__", f"{n2:,}")
            .replace("__LATEST__", max(dates))
            .replace("__UPDATED__", last_change()))
    OUT.write_text(html, encoding="utf-8")
    write_status(len(rows), n1, n2)
    print(f"已生成 {OUT.name}（{OUT.stat().st_size / 1024:.0f} KB，{len(rows)} 条），"
          f"数据更新 {last_change()}，检查时间已写入 data/status.json")


if __name__ == "__main__":
    main()

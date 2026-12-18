# 林草互动留言 / 信件选登采集系统

采集 **国家林业和草原局**（互动留言）与 **陕西省林业局**（政民互动·信件选登）两个来源的留言条目，
入库去重、按来源分类、按发布日期倒序，输出 Excel / CSV，并生成一个可交互的单文件网页；每日由 GitHub Actions 自动增量更新。

首次全量实测：国家林草局 34 页 / 672 条；陕西 81 页 / 1282 条，合计 **1954 条**，答复覆盖 100%。

## 一、GitHub 上有没有现成方案

结论：**没有开箱即用**的。RSSHub 有 `gov/forestry` 路由，但只覆盖「林草科技大讲堂」一档栅目，互动留言与陕西站均无路由；其余项目是通用框架，需要自己写适配。

| 项目 | Star | 定位 | 用在哪个环节 |
| --- | --- | --- | --- |
| [DIYgod/RSSHub](https://github.com/DIYgod/RSSHub) | 47.7k | 把任意站点转成 RSS | 无这两个站的互动留言路由 |
| [dgtlmoon/changedetection.io](https://github.com/dgtlmoon/changedetection.io) | 36.5k | 网页变更监测 + 选择器 + 告警 | 推荐做「结构变更哨兵」 |
| [unclecode/crawl4ai](https://github.com/unclecode/crawl4ai) | 89.1k | 面向 LLM 的抓取 / 抽取 | 纯 JS 渲染时兜底 |
| [apify/crawlee](https://github.com/apify/crawlee) | 26.8k | 生产级爬虫框架 | 站点数量变多时再上 |
| [RSS-Bridge/rss-bridge](https://github.com/RSS-Bridge/rss-bridge) | 9.4k | 给没 RSS 的站点造 Feed | 需自写 bridge |
| [thp/urlwatch](https://github.com/thp/urlwatch) | 3.2k | 极简网页变更通知 | 轻量替代监测 |

**关键发现**：两个站点都已前后端分离，列表由 JSON 接口渲染，因此不需要硬爬 HTML：

| 来源 | 列表接口 | 详情页 |
| --- | --- | --- |
| 国家林业和草原局 | `GET https://www.forestry.gov.cn/letter/page?page=1&size=20&orderBy=3` | `https://www.forestry.gov.cn/lyDetail.htm?id={id}` |
| 陕西省林业局 | `GET https://lyj.shaanxi.gov.cn/IGI/nbhd/openGovmsgbox.do?method=listGovmsgboxs&siteId=15&pageIndex=1&pageSize=16&orderBy=submitTime_desc&appId=8&groupId=53` | `https://lyj.shaanxi.gov.cn/ggbf/xjzj/xjxq/xjxq.html?id={METADATAID}` |

陕西站列表接口不带答复正文，另调详情接口 `method=viewGovmsgbox&metadataId=` 补齐。

## 二、项目结构

```
.
├── collector.py          # 主程序：调度 / 去重入库 / 导出 / 告警
├── sources.py            # 数据源适配层（新增站点只改这里）
├── render_html.py        # 把库里的数据渲染成单文件网页 index.html
├── index.html            # 生成的可交互看板（GitHub Pages 首页）
├── data/letters.sqlite3  # 主库，(source,item_id) 唯一；首次运行自动创建
├── output/               # 每日 Excel + 分来源 CSV
├── logs/                 # collect.log 运行日志、alerts.log 告警
└── .github/workflows/daily.yml   # 每日任务
```

## 三、用法

```bash
pip install -r requirements.txt
python3 collector.py              # 增量采集（默认，追平历史后自动早停）
python3 collector.py --full       # 全量重扫
python3 collector.py --backfill   # 补齐陕西站官方答复
python3 render_html.py            # 由库渲染网页 index.html
```

输出字段：`序号 | 来源 | 发布日期 | 标题 | 原文链接 | 办理部门 | 状态 | 留言内容 | 官方答复`

网页能力：来源切换、关键词搜索、状态筛选、日期升降序、分页；点任意一行弹出留言原文与官方答复，可一键跳官方原文。数据全部内联，单文件即可打开。

## 四、每日自动更新（GitHub Actions）

1. 仓库 Settings → Actions → General → Workflow permissions 选 **Read and write permissions**，保存。
2. 顶部 Actions → 左栏「每日采集林草互动留言」→ Run workflow → 分支 `main` → 运行。
3. 之后每天北京时间 08:00 自动：采集 → 补答复 → 重新生成 `index.html` → commit 回仓库。
4. 想挂公网：Settings → Pages → Deploy from a branch → `main` / `(root)`，地址为 `https://<用户名>.github.io/<仓库名>/`。

> 仓库里未提交 `data/letters.sqlite3` 时，首次运行会全量拉历史（约 2~3 分钟）并补齐 1282 条答复（约 10 分钟），单次任务约 13 分钟；之后每天仅几秒。

## 五、容错设计

1. **分层取数**：JSON 接口（主）→ 备用域名/协议重试 → HTML 列表正则兜底 → 抛 `SourceError`。
2. **强校验不写脏数据**：校验 `code/statusCode`、关键字段、日期能否解析；某页有数据但全解析失败则判定结构变更，保留历史库不覆盖，只告警。
3. **增量早停**：连续 2 页无新条目即停，日常只打 2~4 个请求。
4. **幂等去重**：以「来源+站点内部 ID」为主键；再用标题/正文/答复哈希做版本比对；列表接口拿到的空正文不会覆盖详情接口已补全的内容。
5. **失败可见**：非 0 退出码 + `logs/alerts.log`；建议再挂 changedetection.io 盯列表页。
6. **限速与反爬**：请求间隔 0.6~1s 随机抖动 + 3 次指数退避重试；陕西站对 UA 敏感，已固定带浏览器 UA + Referer。

## 六、扩展新来源

在 `sources.py` 新增一个类，实现 `fetch_page(page, sess) -> PageResult`，把标题/日期/详情链接/正文/答复映射成 `Item`，再加入 `SOURCES` 列表即可；入库、去重、导出、网页、告警全部复用。

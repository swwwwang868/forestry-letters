# 林草互动留言 / 信件选登采集系统

采集 **国家林业和草原局**（互动留言）与 **陕西省林业局**（政民互动·信件选登）两个来源的留言条目，
入库去重、按来源分类、按发布日期倒序，输出 Excel / CSV，由 GitHub Actions 每天定时自动更新。

## 一、GitHub 上有没有现成方案？

结论：**没有开箱即用**的。RSSHub 有 `gov/forestry` 路由，但只覆盖「林草科技大讲堂」一档栏目，
互动留言与陕西站均无路由；其余项目是通用框架，需要自己写适配。

| 项目 | Star | 定位 | 用在哪个环节 |
| --- | --- | --- | --- |
| [DIYgod/RSSHub](https://github.com/DIYgod/RSSHub) | 47.7k | 把任意站点转成 RSS | ❌ 无这两个站的互动留言路由，需要自己提 PR 加路由 |
| [dgtlmoon/changedetection.io](https://github.com/dgtlmoon/changedetection.io) | 36.5k | 网页变更监测 + 选择器 + 变化告警（自带 REST API / RSS 输出） | ✅ 推荐做「结构变更哨兵」：页面改版或采集断流时告警 |
| [unclecode/crawl4ai](https://github.com/unclecode/crawl4ai) | 89.1k | 面向 LLM 的抓取/抽取（Playwright 内核） | ⚠️ 可选：纯 JS 渲染页面时兜底抽取 |
| [apify/crawlee](https://github.com/apify/crawlee) / [crawlee-python](https://github.com/apify/crawlee-python) | 26.8k / 9.7k | 生产级爬虫框架（重试、队列、代理轮换） | ⚠️ 数据源变多、需要排队调度时再上 |
| [RSS-Bridge/rss-bridge](https://github.com/RSS-Bridge/rss-bridge) | 9.4k | 给没 RSS 的站点造 Feed | ⚠️ 同上，需自写 bridge |
| [thp/urlwatch](https://github.com/thp/urlwatch) | 3.2k | 极简网页变更通知 | ✅ 轻量替代 changedetection.io |
| [casual-silva/NewsCrawl](https://github.com/casual-silva/NewsCrawl) | 690 | Scrapy + ScrapydWeb 的新闻采集平台 | ⚠️ 重，适合几十个站点的大规模场景 |
| [xxl-crawler](https://github.com/xuxueli/xxl-crawler) | 756 | Java 爬虫框架 | ❌ 技术栈不符 |
| [Alpha-su/dbpolicy_crawl](https://github.com/Alpha-su/dbpolicy_crawl) | 45 | 政策类新闻多站监控 | ⚠️ 可参考它的调度与过滤思路 |

**关键发现（比选框架更重要）**：两个站点都已经前后端分离，列表是 JSON 接口渲染的，
所以不需要硬爬 HTML，直接打接口即可，稳定性和容错成本都低一个量级：

| 来源 | 列表接口 | 详情页 |
| --- | --- | --- |
| 国家林业和草原局 | `GET https://www.forestry.gov.cn/letter/page?page=1&size=20&orderBy=3` | `https://www.forestry.gov.cn/lyDetail.htm?id={id}` |
| 陕西省林业局 | `GET https://lyj.shaanxi.gov.cn/IGI/nbhd/openGovmsgbox.do?method=listGovmsgboxs&siteId=15&pageIndex=1&pageSize=16&orderBy=submitTime_desc&appId=8&groupId=53` | `https://lyj.shaanxi.gov.cn/ggbf/xjzj/xjxq/xjxq.html?id={METADATAID}` |

首次全量实测：国家林草局 34 页 / 672 条；陕西 81 页 / 1282 条，合计 **1954 条**，无重复。

## 二、项目结构

```
林草互动留言采集/
├── collector.py          # 主程序：调度 / 去重入库 / 导出 / 告警
├── sources.py            # 数据源适配层（新增站点只改这里）
├── render_html.py        # 把库里的数据渲染成单文件网页 index.html
├── index.html            # 生成的可交互看板（GitHub Pages 首页）
├── requirements.txt
├── data/letters.sqlite3  # 主库，(source,item_id) 唯一
├── data/status.json      # 每日「最近检查时间」（几百字节，天天更新）
├── output/               # 汇总 Excel + 分来源 CSV（固定文件名，数据变了才重写）
├── logs/                 # collect.log 运行日志、alerts.log 告警
└── .github/workflows/daily.yml   # 用 GitHub Actions 跑每日任务
```

## 三、用法

```bash
pip install -r requirements.txt
python3 collector.py              # 增量采集（默认，追平历史后自动早停）
python3 collector.py --full       # 全量重扫
python3 collector.py --backfill   # 补齐陕西站官方答复（列表接口不带答复正文）
python3 render_html.py            # 由库渲染网页 index.html
```

网页（index.html）能力：按来源切换、关键词搜索、状态筛选、日期升降序、分页、
点任意一行右侧抽屉展示留言原文与官方答复，并可一键跳官方原文；数据全部内联，
单文件双击即可打开，也可直接丢到 GitHub Pages 当静态站。

输出字段：`序号 | 来源 | 发布日期 | 标题 | 原文链接 | 办理部门 | 状态 | 留言内容`

### 仓库体积控制

- 页面上的「数据更新」是**数据最后一次真正变化**的时间；「最近检查」来自 `data/status.json`，每天由任务刷新。
- 采集结果没有新增/更新时：不写库、不重新导出报表、不重写网页 → 当天只提交 `data/status.json`（约 200 字节）。
- 报表用固定文件名覆盖写（`output/林草互动留言.xlsx` 等），不再按日期堆副本。
- 实测：连续两次全量重扫后 `data/letters.sqlite3` 的 md5 完全一致，`git diff` 为空。

每天自动跑：任务固定跑在**自建 runner** 上（GitHub 托管机器在美国机房，两个政务站点会拦境外 IP：国家林草局 502、陕西站连接不可达）。

1. 仓库 Settings → Actions → General → **Workflow permissions** 选 **Read and write permissions**。
2. 自建 runner：Settings → Actions → Runners → New self-hosted runner，按页面给的命令在**能访问两个站的机器**上装好并常驻，注册名 `doubao-vm`、标签含 `self-hosted`。
3. 之后每天北京时间 08:00 自动执行：**全量重扫**两个站点的全部列表页（约 115 个请求 / 6 分钟）
   → 只补缺口答复 → 重新生成 index.html → commit 回仓库。
   全量重扫是刻意的：增量早停在历史页没抓全时会漏页，全量跑每天成本也不高。
4. 想把网页挂到公网：Settings → Pages → Build and deployment 选 `Deploy from a branch`，
   分支 `main`、目录 `/ (root)`，站点地址即 `https://<用户名>.github.io/<仓库名>/`。

runner 是后台进程，机器重启后要拉起来（linux，无 systemd 时）：

```bash
cd ~/actions-runner && setsid nohup ./run.sh >> runner.out 2>&1 < /dev/null &
# 或者直接跑封装好的：bash ~/actions-runner/start.sh
tail -f runner.out          # 看到 "Listening for Jobs" 即上线
```

安全提醒：自建 runner 不要在公开仓库上接受来自 PR 的代码执行。本项目工作流只挂 `schedule` 和
`workflow_dispatch`，没有 `pull_request` 触发，外部 fork 的 PR 不会在 runner 上执行。

其它备选（不用时忽略）：

```bash
# 本机 / 服务器 cron：每天 08:10，完全绕开 GitHub
10 8 * * * cd /path/to/林草互动留言采集 && /usr/bin/python3 collector.py --backfill && /usr/bin/python3 render_html.py >> logs/cron.log 2>&1
```

退出码：`0` 全部成功；`2` 有来源失败（cron 会把 stderr 发邮件，Actions 会标红）。

## 四、容错设计（网页结构变了怎么办）

1. **分层取数**：JSON 接口（主）→ 备用域名/协议重试 → HTML 列表页正则兜底 → 抛 `SourceError`。
2. **强校验、不写脏数据**：每页校验 `code/statusCode`、关键字段是否存在、日期能否解析；
   若某页有数据但全解析失败，判定为「结构变更」，**保留历史库不覆盖**，只告警。
3. **增量早停**：连续 2 页无新条目即停，既省流量也天然抗「历史翻页失效」。
4. **幂等去重**：以「来源 + 站点内部 ID」作主键；再用 title/content/reply 的哈希做版本比对，
   同一条留言被官方修改回复时标注为 `updated`，不会重复收录。
5. **失败可见**：非 0 退出码 + `logs/alerts.log`；建议再接一层 changedetection.io 盯列表页，
   页面改版当天就能发现，而不是等到数据断了三天。
6. **限速与页级重试**：请求间隔 0.6~1.0s 随机抖动 + 3 次指数退避重试；国家林草局 WAF 会间歇性
   502，单页再额外重试 4 次（第二次起去掉 `orderBy` 参数换通道），仍失败才判定本轮失败。
7. **中途失败不再静默**：抓到一部分数据但有页失败，也会按来源失败处理（退出码 2、Actions 标红），
   避免「只抓到前 4 页却显示成功」这种悄悄截断。
8. **反爬适配**：陕西站对 UA 敏感，必须带浏览器 UA + Referer（代码里已处理）。
9. **空值不覆盖**：列表接口没有正文/答复，空值永远不覆盖库里已补全的内容，
   否则每轮全量重扫都会把 1282 条陕西答复清空、又得重补一遍。

## 五、扩展新来源

在 `sources.py` 里新增一个类，实现 `fetch_page(page, sess) -> PageResult`，
把站点的标题 / 日期 / 详情链接 / 正文映射成 `Item`，然后加进 `SOURCES` 列表即可，
入库、去重、导出、告警全部复用。

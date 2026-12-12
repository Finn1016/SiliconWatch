# SiliconWatch · 硬件价格观察

个人采购工具，Python 3.11+ 标准库实现。支持 Windows 和 Ubuntu。服务器部署见 [DEPLOY.md](DEPLOY.md)。本地仓库不包含运行数据和凭据。

## 运行

在仓库根目录执行。Ubuntu 将 python 换成 python3。

```bash
python -B -X utf8 main.py check
python -B -X utf8 -m unittest -v
python -B -X utf8 main.py run --discover yes
python -B -X utf8 main.py report
```

- check 只检查配置。测试使用内存 SQLite 和模拟网页，不访问网络。
- run 始终采样固定清单。--discover yes 同时搜促销，no 只取固定清单。默认 auto 只在北京时间 08 和 20 时跑搜索。
- report 从最近已结束批次再生成一份，不发网络请求。最后一行打印可直接打开的 HTML 路径。当天明细显示最多八批。各次导出互不覆盖。
- --config watch.local.toml 可切换到私有配置，--data 可选独立应用数据目录。默认 data/prices.sqlite3，报表放在 data/reports 下。CSV 的 price_fen 为人民币分，时间戳为 Unix 秒。
- 固定报价低于或等于分组目标时，看板标注并输出 TARGET 日志。无外发。没有启用自动下单、自动登录或消息推送。

## 设计与口径

| 文件 | 职责 |
| --- | --- |
| watch.toml | 固定 SKU、标题正则、可比组、搜索词、目标价与时间窗口 |
| sources.py | 公开网页解析、价格校验、五类硬件的线索识别 |
| engine.py | 串行访问、来源冷却、批次、SQLite、冲突标记和达标日志 |
| report.py | 日内对照、30 日 SVG、商品链接、分类筛选和 CSV |
| main.py | 命令行入口、配置检查和同一数据目录的进程互斥 |
| test_watch.py | 离线回归 |

默认直采使用京东公开商品页的主商品标题、SKU 和标价区。按页面 SKU 与标题双重核对，缺少标价或命中风控不猜价。公开标价可能滞后，不确认有货、含运费、地区、会员优惠和最终成交。CPU 清单中的 12400F 无核显，与 12400 分开。

慢慢买使用折扣搜索页的单张商品卡片。相同爆料 ID 跨关键词合并，记录所有命中关系。原始金额描述及不含年份的发布时间单独保存。已结束活动折叠。即便线索中写着京东、天猫或淘宝，也不会进入直采曲线。搜索按关键词发现，可能包含主机、套装和不完全匹配的商品。分类标签仅供筛选。未授权的登录接口、掩码价格和平台验证不会被绕过。

其他站点可用公开 JSON-LD 通用适配器，需要单一 Product、确定的 sku 和 name、一个 Offer、CNY 币种和 InStock 明示库存。不接受价格区间。它仅做过样本测试。淘宝、天猫、拼多多并未验证直采，不默认开启。请使用获准访问的可信地址；配置文件控制出站请求，不接收外部用户上传配置。

## 增加固定商品

在 watch.toml 末尾追加一项，或在独立的 watch.local.toml 完整配置中维护。以下示例须换成真实页面、标题和精确 SKU。

```toml
[[watch]]
category = "ram"
group = "DDR4 3200 16G×2 台式"
url = "https://shop.example/product/123"
match = '16GB[x×*]2.*DDR4 3200.*台式'
sku = "123"
```

品类可选 ram、cpu、board、gpu、ssd。京东页面使用 /product/ 形式的公开链接，SKU 取主商品 J-follow 的 data-id。match 在 Unicode NFKC 和空格规范化后不区分大小写。避免用 .* 单独匹配所有变体。group 是历史统计的身份字段，不要把旧组名重新用于不同规格。首次加入后手工点回商品核对。targets 键与组名完全一致，单位元。

## 数据库

- runs 每次采集一批，保存开始、结束和状态。attempts 保存任务、来源、链接、状态、数量和时间。
- samples 主键为批次、来源域名、SKU 或爆料 ID。direct 表示页面直采，lead 表示聚合线索，review 表示标题、SKU 或同批报价冲突。hits 记录关键词关联。
- health 持久保存来源的冷却截止时间。网络认证会影响所有来源。超时和限流不在本轮重试，按后续计划恢复。拒绝访问或验证至少冷却一天，限流至少六小时，服从更长的 Retry-After。遇持续验证请停用来源并检查授权。
- 当前卡片只读当前批次。日线按北京时间每个 SKU 每天最后一次有效观测，计算分组最低与中位，每个 SKU 等权。历史点可能含当天早先观测，不能当作即时库存。不同样本量会改变中位数，样本中位数不代表全市场。缺采日期断线。只有一个日期时只有一个点。
- 全部任务无成功响应时标 failed，生成空状态看板后退出 1。部分任务失败或需复核时标 partial，仍正常导出，需关注日志。进程被强制中断时 running 批次不会加入历史趋势。
- 不自动清理数据或旧快照。建议按月检查 data 目录大小。旧 Beta 的缺少 SKU 的历史不自动导入。

## 平台与边界

[京东样例](https://item.jd.com/product/Xcubd9luKjzdaNt_19I8uA.html) · [慢慢买价格口径](https://tool.manmanbuy.com/HistoryLowest.aspx) · [HTTP 429](https://www.rfc-editor.org/rfc/rfc6585.html#section-4)

每轮按来源读取 robots.txt，同域默认至少相隔三秒，禁止跳转跟随，不自动尝试登录。站点改版时先用脱敏样本修改解析器，并添加测试。个人使用也要遵守来源的访问及数据使用条件。

# SiliconWatch · 个人硬件报价与采购

Python 3.11+，只用标准库。默认追踪 112 件京东商品，按组轮换，并收集慢慢买的促销线索。原 Beta 的存储和项目相互独立。服务器部署见 [DEPLOY.md](DEPLOY.md)。

## 先运行一次

在仓库目录执行。Ubuntu 将 python 改为 python3。

```bash
python -B -X utf8 main.py check --universe full
python -B -X utf8 -m unittest
python -B -X utf8 main.py run --discover yes --bundle
python -B -X utf8 main.py report --bundle
```

run 采集，report 只读最近已结束批次并生成新快照。解压 ZIP 后打开 index.html。所有 HTML、CSV、ZIP 均保留在 data/reports，文件名按批次编号和随机后缀区分。静态报表之间用同目录相对链接，单独传输主页面时子页不可用。私有配置可指定 --config watch.local.toml，独立数据库目录用 --data 指定。

### 采样计划

- core 只跑 watch.toml 和个人订阅。full 跑所有商品。使用 --universe core 或 --universe full 临时切换。check 默认显示当前时段的计划。
- rotate 默认只将 watch.toml 的 12 个核心 SKU 和个人订阅固定在每一轮。100 个扩展 SKU 按比较组分配，每日各采一次。北京时间 08:10 / 14:10 / 20:10 / 23:10 各 37 个 SKU，早、晚两轮各带 6 个搜索。每日计划 148 次详情请求，较 v0.8 的 205 次减少约 28%。规则检查和搜索另算。自定义订阅会改变数量。
- run 和 check 按北京时间最近已到的计划时刻选轮次。14:09 仍属第一轮，14:10 进入第二轮，凌晨到 08:10 前属于前一天第四轮。--discover auto 按该轮计划小时匹配 discover_hours，yes 强制开启，no 关闭。错过多轮只补最近一次，不伪造历史记录。
- 用 `python -B main.py check --slot 1` 预览，`python -B main.py run --slot 1` 指定补跑，轮次范围 1–4。采样时间始终记录真实时间。自定义定时器时同步调整 settings.slot_times，按升序填写四个不加引号的 TOML 本地时间，以及 discover_hours。旧配置未设置 slot_times 时沿用默认时刻。
- 若服务器保留原版 watch.toml，缺少 universe 时行为保持 core。切换新版轮换需在 settings 添加 universe = "rotate"。保持 catalog.tsv 与源码同一目录。

## 读懂报表

- 主看板按本批次样本显示同组最低和中位报价。日线按北京时间每个 SKU 每日末次有效价格，同 SKU 等权。未采样日断线，不以旧价填补本轮空缺。首次运行图上只有一个点。只有本轮安排的比较组会显示。
- 单品走势与趋势 CSV 以来源域名和 SKU 对比。上次为前一次有效采样。7 日均价、30 日中位、90 日最低和价格分位均从此前自然日取每日末次观测，跳过缺采日。中位需至少 3 天，分位需至少 7 天。分位为低于当前价的比例，加一半平价比例。历史不满 90 天时用已有天数。
- 选件与预算只列本批直采，选数量可汇总、按价格排序、输入预算、复制清单。刷新不保留选择，未做装机兼容性判断。候选页只列未经确认的链接，不混入行情。筛选框可用多个空格分隔的词。
- direct 指主商品详情页公开标价。SKU 与标题须匹配。库存、运费、地区、会员和最终结算价未核实。lead 来自聚合促销搜索，可能是套装、旧爆料、限时或有门槛的价格，已结束的活动折叠。review 表示规格变化或同批报价冲突。二者都不进主图。
- 线索明确率只统计本轮标题未标记“已结束”的 lead。能从标题识别型号和关键规格、未命中待查条件的优先展示。疑似整机和套装等折叠待核实。旧批次重导时也会检查这类混杂标题，明细 CSV 保留原始分类。明确率不代表实际可购买比例。
- 主 CSV 保留逐条明细。新增 `*-groups.csv` 按批次、品类和组名列出计划数、有效直采数、最低价、中位价及最高价。无有效直采时价格留空。扩展 SKU 轮换会使同组样本构成变化，比较时请核对样本数。
- 完整 ZIP 包含主页面、明细、分组汇总、趋势、预算和候选共六件。无直采时不生成趋势和预算，无未订阅候选时不生成候选页。缺件时终端标准错误和包内 missing.txt 均列出缺少的文件。
- HTML 显示人民币元，CSV 金额列单位为分，时间戳单位秒。各批次导出互不覆盖。报告及数据库只留在本地，注意定期检查磁盘空间。

## 筛选新商品

```bash
python -B main.py candidates --category ram
python -B main.py inspect --url "https://item.jd.com/product/实际链接.html"
python -B main.py subscribe --url "https://item.jd.com/product/实际链接.html" --sku 具体编号 --category ram --group "DDR4 3200 16G×2 台式"
```

候选来自已访问的京东详情页推荐区，不额外打开推荐链接。命令示例里的 URL 和编号要换成实际值。inspect 与 subscribe 分别访问一次商品页，按来源规则合理间隔操作。先核实选中的 SKU、容量、根数、后缀、成色及售卖条件。subscribe 会核验传入的数字 SKU，保存到 data/subscriptions/编号.json，随后每轮采集。可直接在 watch.toml 中管理长期跟踪的商品。个人订阅优先于扩展目录，勿重复订阅核心 SKU。

品类为 ram、cpu、board、gpu、ssd。group 是可比组，请分开 12400 与 12400F、单条与套条、D4 与 D5、不同显存以及盒装与散片。watch.toml 用 match 正则核对标题，catalog.tsv 根据 SKU 和标题末段校验，标题变动可能触发复核。选项混杂时以原商品页为准。其他域名支持公开 JSON-LD 单 Product、单个有货 CNY Offer，只有样本测试。配置仅接受可信的公开 HTTPS 页面。

## 导入其他平台和闲鱼

复制 [offers-template.csv](offers-template.csv) 表头创建自己的 UTF-8 CSV，示意数据如下。

```csv
observed,platform,id,category,group,condition,price,shipping,title,url
2026-12-12 18:00,闲鱼,123,ram,DDR4 3200 16G×2 台式,used,600,10,一套内存,https://example.org/123
```

```bash
python -B main.py import --csv data/my-offers.csv
python -B main.py report --bundle
```

observed 为北京时间，price 和 shipping 输入元，包邮填 0，运费未知留空。condition 支持 new、used、defect、off、sold。下架或售出时保留最近报价并追加更晚的状态行。以平台、商品 ID 和时间去重，冲突回滚整份导入。看板叠加最近 24 小时的最新有效记录，以同品类和组名计算直采最低标价减导入含运价。运费未知、瑕疵或触发风险词时不计算差额。风险词仅作提醒。导入记录不参与直采统计。没有自动登录闲鱼、淘宝、天猫或拼多多，聚合线索与导入记录都不等同于这些平台的一手直采。

## 价格信号和通知

targets 的键是完整组名，值为元。首次低于或等于目标、从目标上方下穿、有效历史至少 7 天且低于历史日末最低并低于前一次报价时会触发提示。低于 30 日中位的一半时优先提示复核。默认只写本地日志和看板。可选 [Telegram Bot API](https://core.telegram.org/bots/api#sendmessage) 只在 run 中生效，report 不会发送。显式在 settings 中配置 telegram = true，并通过服务环境提供 SILICONWATCH_BOT_TOKEN 与 SILICONWATCH_CHAT_ID。不要将凭据写入 Git。每批最多一条，摘要前十项，失败保留本地记录，无后台重发。

## 维护

入口 main.py，来源 sources.py，串行采集与 SQLite 存储 engine.py，候选和排程 catalog.py，统计 market.py，外部报价 offers.py，摘要 alerts.py，离线页面 report.py 与 picker.py，打包 delivery.py。数据库增加表和索引，不要求清空旧数据。

每域默认至少间隔三秒，检查 robots.txt，不跟随未知跳转。429 遵循 Retry-After 且至少冷却六小时，认证拒绝、验证页和登录要求冷却一天，网络认证全局暂停，运行状态持久化。全部失败时输出 failed 并退出 1；部分来源失效或出现待复核记录时仍保留有效结果并标 partial。请按平台允许的方式使用。详情参考[慢慢买口径](https://tool.manmanbuy.com/HistoryLowest.aspx)与[HTTP 限流](https://www.rfc-editor.org/rfc/rfc6585.html#section-4)。

# SiliconWatch 服务器交接

此版本在 Windows 本机已测试。此轮没有连接或更改服务器的部署状态，以下步骤由部署者执行。不要修改旧仓库、数据库或历史报表。新版为独立 systemd 系统单元，模板预设 siliconwatch 用户。若主机、用户名或目录变化，先调整模板。

## 升级现有 SiliconWatch

先核实服务器上的实际版本、定时器、私有 watch.toml 和数据路径。若已部署，不直接覆盖运行目录。建议在独立的版本目录解压，使用现有数据的 SQLite 一致性备份副本试跑；保护原库、私有配置及个人 data/subscriptions。测试使用 --data 指定独立验收目录。报告内容含个人选品，不对外开放。

- 先运行 main.py check --universe full 和离线测试，再进行一次轮换实采。确认本机时区参数解析、网络、站点状态、峰值内存和文件权限后再决定切换。
- 已有定时器时只保留一个实际执行者。模板内 WorkingDirectory、ExecStart、ReadWritePaths 必须匹配版本和数据目录。若沿用旧配置，请明确设置 universe = "rotate"。原库打开前先备份，首次启动会增建表及索引。
- 需要取回本期完整页面时，在程序目录运行 python3 -B main.py report --bundle，通过 SSH 取回输出的 ZIP 后解压打开 index.html。完整包应有六件，包含分组汇总 *-groups.csv。缺件时查看标准错误和包内 missing.txt。候选页取自库内累计未订阅的候选，未开启搜索的批次也可能有此页。
- 通知默认关闭。未获用户单独同意不要启用 Telegram。若检查失败，保留原运行服务，记录具体失败状态。

## 1. 准备

仅发布本仓库提交的文件。可使用 git archive 或随附 ZIP。不要复制本机 data、.git、个人配置或 SSH 密钥。确认目标机 /home/siliconwatch/SiliconWatch 不存在，在此独立目录放入源码，使 main.py 直接位于目录下。已有同名项目时先检查内容，避免覆盖，另选版本目录并修改服务模板。

预检时确认 /etc/systemd/system/siliconwatch.service 和 .timer 不存在。以下为目标 Ubuntu 上要执行的命令。先以 siliconwatch 用户操作。

```bash
cd /home/siliconwatch/SiliconWatch
/usr/bin/python3 --version
/usr/bin/python3 -B main.py check
/usr/bin/python3 -B -m unittest -v
systemd-analyze calendar '*-*-* 08,14,20,23:10:00 Asia/Shanghai'
systemd-analyze verify deploy/siliconwatch.service deploy/siliconwatch.timer
mkdir -m 700 data
/usr/bin/python3 -B main.py run --discover yes
```

要求 Python ≥3.11。无需 pip、Playwright 或 Docker。data 目录需归 siliconwatch 所有，先建立才能应用只读服务沙箱。旧版本若正在抓取，错开测试。站点可能因运行网络不同返回验证、登录页或校园网认证。先检查最新 HTML 采集状态、SKU 及原页样本。不要在失效时短时间反复重跑。

## 2. 核验后切换

仅在用户决定切换、目标文件未占用且实测通过时进行。模板使用系统级服务，不依赖用户登录。先核对 systemctl cat price-scraper.timer 与 service，记录原启用状态，保留旧文件以便恢复。

```bash
sudo cp --no-clobber deploy/siliconwatch.service deploy/siliconwatch.timer /etc/systemd/system/
sudo systemctl daemon-reload
systemctl cat siliconwatch.service siliconwatch.timer
sudo systemctl disable --now price-scraper.timer
sudo systemctl enable --now siliconwatch.timer
systemctl list-timers siliconwatch.timer
```

不需要重启主机。若旧任务还在运行，让它自然完成。若新定时器启用失败，及时恢复原定时器。北京时间 08:10、14:10、20:10、23:10 四次固定标价，每次附加至多约两分钟随机延迟以分散负载。第一和第三轮附带促销搜索。Persistent=true 在机器错过调度后补触发，程序按启动时最近已到的计划时刻选轮次和搜索策略。若延迟跨过下一次计划，无法从启动时间还原原轮次，可用 python3 -B main.py check --slot 1 预览，再用 run --slot 1 指定补跑。轮次为 1–4。若修改日程，保持 watch.toml 的 slot_times、discover_hours 与定时器一致，默认无需更改 timer。

## 3. 验收与维护

```bash
journalctl -u siliconwatch.service -n 60 --no-pager
systemctl show siliconwatch.service -p Result
journalctl -u siliconwatch.service --no-pager -g 'peak_rss_kib=' -n 8
du -sh /home/siliconwatch/SiliconWatch/data
```

Linux 下 run 在 Python 正常退出时向标准错误记录 peak_rss_kib，单位 KiB，表示当前进程的峰值常驻内存。oneshot 结束后 cgroup 可能已回收，MemoryPeak 可能为空。进程被强制终止时可能没有这行日志，需同时查看退出状态和系统日志。若已安装 GNU time，独立验收时也可将第 1 节的采集命令改为 `/usr/bin/time -v /usr/bin/python3 -B main.py run --discover yes`，查看 Maximum resident set size。两者都只用于评估进程内存，不能代替整个服务 cgroup 的用量。

每轮日志输出状态和 HTML 文件路径。用 SSH 文件传输取回 HTML 即可，页面可离线筛选。没有长期监听的服务端口。建议首周检查内存峰值、覆盖率与原价差异。服务模板的内存软硬限制分别为 256M 和 512M。报告使用独立文件名，按批次编号选择最近的完成批次。报告会累积，不自动删除。数据库使用 SQLite 持久回滚日志，备份时使用 SQLite 备份功能。

切回旧定时器时先停新 timer，再按之前记录的启用状态恢复旧 timer。保留双方应用和数据。不要同时持续运行两套定时采集。

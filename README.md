# steam-python-tools

> **生态整合说明（2027-01）**：本仓库的 Python 数据访问与核心分析能力已作为 Python 实现迁入统一数据层 SDK **[`steamplus-kit/steam-sdk`（`python/` 目录，`steam_sdk`）](https://github.com/steamplus-kit/steam-sdk/tree/main/python)**（纯标准库零依赖，含价格分析、SteamDB HTML 解析、游戏库统计及 12 个统一数据 API，MIT 许可证归属保留）。新项目建议优先使用 `steam-sdk` 统一接口；本仓库继续保留原有 CLI 工具（ITAD 深度分析、云存档清理、封面下载、下架/禁售查询等）的独立用法。

一组面向日常 Steam 使用的 Python 命令行工具，整理并独立重构自 SteamPlus 工具链中的 Python 脚本合集。仓库不包含任何硬编码 API Key 或个人库数据。

## 工具一览

| 子命令 | 功能 | 所需密钥 |
| --- | --- | --- |
| `steamdb-html` | 将本地保存的 SteamDB 表格 HTML 解析为 CSV（`steam_id,name,release_date`） | 无 |
| `price` | 通过 IsThereAnyDeal API 查询价格概览、折扣历史与首次折扣到达天数矩阵 | `ITAD_API_KEY` |
| `cloud-storage` | 离线清理 `NewContentRollup` 等冗余云存储条目、合并不同存档的 `user-collections` 分类 | 无 |
| `covers` | 从 SteamGridDB 下载 600×900 竖版封面到本地 `userdata/<SteamID3>/config/grid` | `SGDB_API_KEY` |
| `delisted` | 抓取/离线解析 steam-tracker 下架与绝版游戏列表（按稀缺度合并两个表格） | 无 |
| `blocked` | 抓取 steam-tracker 禁售/封禁应用列表，支持自定义区域特供页面、CSV 人工补充与去重合并 | 无 |
| `search` | 分页抓取 Steam 官方商店搜索（按关键词、标签 ID、排序），输出 JSON 或 CSV | 无 |
| `appdetails` | 批量抓取 Steam `appdetails` 精简详情，支持锁区区服回退、并发限速与断点续传 | 无 |
| `library-stats` | 统计 Steam 游戏库时长分布、未游玩/低时长占比，并生成可复制的 LLM 画像 Prompt | 在线拉取需 `STEAM_API_KEY`（离线读本地 JSON 则不需要） |

## 安装

要求 Python 3.10+。

```bash
git clone https://github.com/steamplus-kit/steam-python-tools.git
cd steam-python-tools
python -m pip install -e .
```

安装后会提供 `steam-python-tools` 命令；也可以不安装直接用源码运行：

```bash
PYTHONPATH=src python -m steam_python_tools --help
```

## API Key 配置

密钥一律通过环境变量或 `--api-key` 参数传入，切勿写进源码或提交到仓库。

```bash
# IsThereAnyDeal API Key: https://isthereanydeal.com/dev/app/
export ITAD_API_KEY="your_itad_api_key"

# SteamGridDB API Key: https://www.steamgriddb.com/profile/preferences/api
export SGDB_API_KEY="your_sgdb_api_key"

# Steam Web API Key（仅 library-stats 在线拉取需要）: https://steamcommunity.com/dev/apikey
export STEAM_API_KEY="your_steam_api_key"
export STEAM_ID="7656119xxxxxxxxxx"   # 或自定义个人链接名
```

Windows PowerShell 可使用 `$env:ITAD_API_KEY = "..."` 设置。

## 使用示例

### 1. 解析 SteamDB 导出的 HTML

从 SteamDB 发行商/标签列表页保存网页 HTML 后运行：

```bash
steam-python-tools steamdb-html ./pages/ -o ./csv_out
# 单文件也可直接指定 CSV 文件名
steam-python-tools steamdb-html 2K.html -o 2k.csv
```

输出 CSV 包含 `steam_id,name,release_date` 三列（UTF-8 BOM，可直接用 Excel 打开），可直接传给 `price` 或 `covers`。

### 2. 价格与折扣分析

```bash
# 查询几款游戏的价格概览与首次达到各折扣所需天数（矩阵 CSV 输出到 out/）
steam-python-tools price 730 570 440 --country CN --years 10

# 输入 CSV 批量分析
steam-python-tools price --csv csv_out/2K_games.csv -o out/2k_discounts.csv

# 导出全部折扣历史明细（--include-base 可包含原价记录）
steam-python-tools price 1245620 --history --years 5
```

### 3. 云存储 JSON 清理与分类合并

> 操作前请完全退出 Steam 客户端。原文件路径为 `Steam/userdata/<SteamID3>/760/remote/cloud-storage-namespace-1.json`。本工具只处理本地 JSON 文件，不会自动上传或修改 Steam 客户端目录。

```bash
# 预览清理结果（不写入）
steam-python-tools cloud-storage clean -n cloud-storage-namespace-1.json

# 实际清理（默认自动创建不重名的 .bak 备份，原子写入紧凑 JSON）
steam-python-tools cloud-storage clean cloud-storage-namespace-1.json

# 将 source 中的分类合并进 target（未在 source 中出现的 target 自定义分类会被标记删除）
steam-python-tools cloud-storage merge --target target.json --source source.json -y --preview
```

### 4. 下载缺失竖版封面

```bash
# 自动检测 Steam 路径（单账号时自动识别 userdata 目录）并查询缺失封面
steam-python-tools covers 730 570 440

# 多账号或自定义路径时显式指定
steam-python-tools covers --csv csv_out/2K_games.csv \
  --steam-path "/path/to/Steam" --user-id 12345678 --min-score 10

# 先预览将下载哪些封面，不写入磁盘
steam-python-tools covers 1245620 --grid-dir ./test-grid --dry-run
```

已存在的 `<appid>p.png/jpg/webp` 默认跳过，使用 `--overwrite` 覆盖。本工具只写入自定义封面文件，不会删除官方封面或已有的本地封面。

### 5. 绝版与锁区游戏数据（steam-tracker.com）

```bash
# 抓取绝版/下架列表 -> JSON（也可加 -o games.csv 输出 CSV，或用 --from-html 解析本地 HTML）
steam-python-tools delisted -o out/steam_delisted_apps.json

# 抓取锁区/禁售（category_id 3=禁购、20=封禁，可自定义）
steam-python-tools blocked --category-ids 3,20 -o out/steam_blocked_apps.json

# 合并你自己的分类页面、本地 HTML 和人工 CSV 补充（含 appid 列）
steam-python-tools blocked \
  --regional-html my_regional.html \
  --manual-csv manual_games.csv \
  --merge-existing \
  -o out/steam_blocked_apps.json
```

`--merge-existing` 会在重新抓取时保留输出文件中已有的 `source=manual` 人工维护条目；在线源全部无数据时不会覆盖已有文件。`--strict` 可要求任何在线源失败时都不写入。

### 6. 商店搜索与批量详情（官方商店接口，无需 API Key）

```bash
# 按标签 ID 抓取搜索结果（全动态影像标签示例 tag 18594；也可配合 --term 关键词）
steam-python-tools search --tags 18594 --max-items 200 -o out/fmv_search.json

# 直接用搜索结果 JSON 批量抓取精简详情（名称、开发商、发行日期、类型、平台、价格等）
steam-python-tools appdetails --input-json out/fmv_search.json --workers 4 -o out/fmv_details.json

# 也可直接传 AppID 或 CSV，并输出 Excel 友好的 CSV
steam-python-tools appdetails 730,570,440 -o out/details.csv
```

`appdetails` 默认在主区服（`--cc cn`）无数据时按 `--cc-fallbacks jp,us` 回退查询（适合锁区/锁国区游戏），自动精简冗长 HTML 描述字段。默认通过 `<output>.partial.json` 缓存断点续传，重新运行只抓取未完成项；全部成功后用 `--clean-cache` 删除缓存文件。

### 7. 游戏库统计与 LLM 画像 Prompt

```bash
# 在线拉取（需 STEAM_API_KEY 与 STEAM_ID，支持 SteamID64 或自定义链接名）
steam-python-tools library-stats --steam-id your_vanity_name -o out/library_report.json

# 离线分析本地导出的 GetOwnedGames JSON（无需 API Key）
steam-python-tools library-stats --from-json my_owned_games.json --recent-json my_recent.json

# 查看生成的 Prompt（位于 out/library_report_prompt.txt）
steam-python-tools library-stats --from-json my_owned_games.json --print-prompt
```

指标口径说明：`dust-collectors`（低时长搁置）指 `0 < 时长 < --dust-hours`（默认 10 小时）的游戏；`0 小时` 未游玩的游戏单独统计为 `never_played_count`，不重复计入吃灰数。

## 开发与测试

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
# 或安装开发依赖后
python -m pip install -e '.[dev]'
pytest
```

## 免责声明

本仓库为社区工具集，与 Valve 或 Steam 无官方关联。修改 Steam 云存储文件前请务必自行备份；抓取 steam-tracker.com 或 Steam 商店页面时请控制频率、遵守对应站点的 `robots.txt` 与服务条款，数据仅供个人分析研究使用。

## License

MIT

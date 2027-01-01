# steam-python-tools

一组面向日常 Steam 使用的 Python 命令行工具，整理并独立重构自 SteamPlus 工具链中的 Python 脚本合集。仓库不包含任何硬编码 API Key 或个人库数据。

## 工具一览

| 子命令 | 功能 | 所需密钥 |
| --- | --- | --- |
| `steamdb-html` | 将本地保存的 SteamDB 表格 HTML 解析为 CSV（`steam_id,name,release_date`） | 无 |
| `price` | 通过 IsThereAnyDeal API 查询价格概览、折扣历史与首次折扣到达天数矩阵 | `ITAD_API_KEY` |
| `cloud-storage` | 离线清理 `NewContentRollup` 等冗余云存储条目、合并不同存档的 `user-collections` 分类 | 无 |
| `covers` | 从 SteamGridDB 下载 600×900 竖版封面到本地 `userdata/<SteamID3>/config/grid` | `SGDB_API_KEY` |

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

## 开发与测试

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
# 或安装开发依赖后
python -m pip install -e '.[dev]'
pytest
```

## 免责声明

本仓库为社区工具集，与 Valve 或 Steam 无官方关联。修改 Steam 云存储文件前请务必自行备份；调用第三方 API 时请遵守其服务条款与速率限制。

## License

MIT

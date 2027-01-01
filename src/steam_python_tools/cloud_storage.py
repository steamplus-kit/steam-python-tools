"""Clean and merge Steam cloud-storage-namespace JSON snapshots offline."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

JUNK_PREFIXES = ("NewContentRollup_",)
JUNK_FIELDS = {"conflictResolutionMethod", "strMethodId"}
COLLECTION_PREFIX = "user-collections."
INTERACTIVE_FILES = ("cloud-storage-namespace-1.json", "cloud-storage-namespace-2.json")


def load_entries(path: Path) -> list[list[Any]]:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    validate_entries(data, source=str(path))
    return data


def validate_entries(data: Any, source: str = "input") -> None:
    if not isinstance(data, list):
        raise ValueError(f"{source}: 云存储文件顶层应为 [[key, value], ...] 列表")
    for item in data:
        if (
            not isinstance(item, list)
            or len(item) != 2
            or not isinstance(item[0], str)
            or not isinstance(item[1], dict)
        ):
            raise ValueError(f"{source}: 包含非法条目结构")


def atomic_write_json(path: Path, data: Any, compact: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    kwargs: dict[str, Any] = {"ensure_ascii": False}
    if compact:
        kwargs["separators"] = (",", ":")
    else:
        kwargs["indent"] = 2

    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, **kwargs)
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def backup_file(path: Path) -> Path:
    candidate = path.with_name(path.name + ".bak")
    counter = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak.{counter}")
        counter += 1
    candidate.write_bytes(path.read_bytes())
    return candidate


def clean_entries(
    data: list[list[Any]],
    junk_prefixes: tuple[str, ...] = JUNK_PREFIXES,
    remove_deleted: bool = True,
) -> tuple[list[list[Any]], dict[str, int]]:
    stats = {
        "original_count": len(data),
        "removed_rollup": 0,
        "removed_deleted": 0,
        "removed_fields": 0,
    }
    cleaned: list[list[Any]] = []
    for key, value in data:
        if any(key.startswith(prefix) for prefix in junk_prefixes):
            stats["removed_rollup"] += 1
            continue
        if remove_deleted and value.get("is_deleted"):
            stats["removed_deleted"] += 1
            continue
        filtered = {k: v for k, v in value.items() if k not in JUNK_FIELDS}
        if len(filtered) != len(value):
            stats["removed_fields"] += 1
        cleaned.append([key, filtered])
    stats["clean_count"] = len(cleaned)
    return cleaned, stats


def _entry_value(entry: dict) -> Any:
    raw = entry.get("value")
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw
    return raw


class _StampGenerator:
    def __init__(self, entries_by_key: dict[str, dict]) -> None:
        timestamps = [int(e.get("timestamp", 0)) for e in entries_by_key.values()]
        versions = [int(e.get("version", 0)) for e in entries_by_key.values() if str(e.get("version", "")).isdigit()]
        self._ts = max(int(time.time()), max(timestamps, default=0) + 1)
        self._ver = max(versions, default=0) + 1

    def stamp(self, entry: dict) -> dict:
        stamped = dict(entry)
        stamped["timestamp"] = self._ts
        stamped["version"] = str(self._ver)
        stamped.pop("conflictResolutionMethod", None)
        stamped.pop("strMethodId", None)
        self._ts += 1
        self._ver += 1
        return stamped


def merge_collections(
    target: list[list[Any]], source: list[list[Any]]
) -> tuple[list[list[Any]], dict[str, int]]:
    """Copy user-collections.* from source into target and tombstone extra target collections."""
    target_map: dict[str, dict] = {k: dict(v) for k, v in target}
    source_map: dict[str, dict] = {k: v for k, v in source}
    stamps = _StampGenerator(target_map)

    stats = {"added": 0, "updated": 0, "deleted": 0, "unchanged": 0}
    source_keys: set[str] = set()

    for key, entry in source_map.items():
        if not key.startswith(COLLECTION_PREFIX) or entry.get("is_deleted"):
            continue
        source_keys.add(key)
        current = target_map.get(key)
        if current is not None and not current.get("is_deleted") and _entry_value(current) == _entry_value(entry):
            stats["unchanged"] += 1
            continue
        new_entry = {k: v for k, v in entry.items() if k not in JUNK_FIELDS}
        target_map[key] = stamps.stamp(new_entry)
        if current is None or current.get("is_deleted"):
            stats["added"] += 1
        else:
            stats["updated"] += 1

    for key in list(target_map.keys()):
        if not key.startswith(COLLECTION_PREFIX) or key in source_keys:
            continue
        if not target_map[key].get("is_deleted"):
            target_map[key] = stamps.stamp({"is_deleted": True})
            stats["deleted"] += 1

    return [[k, v] for k, v in target_map.items()], stats


def run_clean(args) -> int:
    files = [Path(p).expanduser() for p in args.files] or [Path(p) for p in INTERACTIVE_FILES]
    ok = 0
    for path in files:
        if not path.is_file():
            print(f"跳过（文件不存在）: {path}", file=sys.stderr)
            continue
        try:
            original = load_entries(path)
            cleaned, stats = clean_entries(original)
            print(f"\n文件: {path}")
            print(f"条目: {stats['original_count']} -> {stats['clean_count']}")
            print(
                f"移除通知追踪: {stats['removed_rollup']}, "
                f"移除已删除占位: {stats['removed_deleted']}, "
                f"清理冲突字段条目: {stats['removed_fields']}"
            )
            if args.dry_run:
                print("预览模式，未写入文件")
            elif stats["original_count"] != stats["clean_count"] or stats["removed_fields"]:
                if not args.no_backup:
                    print(f"备份已保存: {backup_file(path)}")
                atomic_write_json(path, cleaned, compact=True)
                print("已原子写回紧凑格式 JSON")
            else:
                print("文件无需修改")
            ok += 1
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"处理失败 {path}: {exc}", file=sys.stderr)
    return 0 if ok == len(files) else 1


def run_merge(args) -> int:
    target_path = Path(args.target).expanduser()
    source_path = Path(args.source).expanduser()
    if not target_path.is_file() or not source_path.is_file():
        print("目标文件或源文件不存在", file=sys.stderr)
        return 1

    try:
        target_data = load_entries(target_path)
        source_data = load_entries(source_path)
        merged, stats = merge_collections(target_data, source_data)
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"读取失败: {exc}", file=sys.stderr)
        return 1

    if args.output:
        output_path = Path(args.output).expanduser()
    elif args.in_place:
        output_path = target_path
    else:
        output_path = target_path.parent / "merged" / target_path.name

    print(f"新增分类: {stats['added']}，更新分类: {stats['updated']}，标记删除: {stats['deleted']}，未变更: {stats['unchanged']}")
    print(f"输出文件: {output_path}")

    if not args.yes and sys.stdin.isatty():
        answer = input("确认写入？(y/N): ").strip().lower()
        if answer != "y":
            print("已取消")
            return 0

    try:
        if output_path.exists() and not args.no_backup:
            print(f"覆盖前备份: {backup_file(output_path)}")
        atomic_write_json(output_path, merged, compact=True)
        if args.preview:
            preview_path = output_path.with_name(output_path.stem + "-preview.json")
            atomic_write_json(preview_path, merged, compact=False)
            print(f"可读预览: {preview_path}")
    except OSError as exc:
        print(f"写入失败: {exc}", file=sys.stderr)
        return 1

    print(
        "写入完成。请在完全退出 Steam 客户端后备份并替换 "
        "userdata/<SteamID3>/760/remote/cloud-storage-namespace-1.json，再重新启动 Steam。"
    )
    return 0

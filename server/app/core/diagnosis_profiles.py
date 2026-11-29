"""按数据来源加载显式诊断配置；字典递归合并，列表与 null 整体替换。"""

from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
from typing import Any

import yaml


DEFAULT_CONFIG_DIR = Path(__file__).resolve().parents[3] / "configs" / "diagnosis"


def _merge(base: dict, override: dict) -> dict:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def _read(path: Path, ancestors: tuple[Path, ...]) -> tuple[dict, list[str]]:
    path = path.resolve()
    if path in ancestors:
        raise ValueError(f"配置循环继承: {' -> '.join(map(str, (*ancestors, path)))}")
    with path.open(encoding="utf-8") as source:
        values = yaml.safe_load(source)
    if not isinstance(values, dict):
        raise ValueError(f"YAML 顶层必须是字典: {path}")
    parents = values.get("extends", [])
    if isinstance(parents, str):
        parents = [parents]
    if not isinstance(parents, list) or any(not isinstance(item, str) for item in parents):
        raise ValueError(f"extends 必须是路径字符串或路径列表: {path}")
    merged: dict[str, Any] = {}
    source_files: list[str] = []
    for parent in parents:
        inherited, files = _read(path.parent / parent, (*ancestors, path))
        merged = _merge(merged, inherited)
        source_files.extend(item for item in files if item not in source_files)
    merged = _merge(merged, values)
    source_files.append(path.as_posix())
    return merged, source_files


def load_yaml(path: str | Path) -> dict[str, Any]:
    """加载任意 YAML 及其 extends；相对继承路径以声明文件所在目录为准。

    缺文件、无效 YAML 和继承环直接报错。每次读取文件，返回独立字典；
    source_files 按父配置到当前配置顺序记录绝对路径。
    """
    source = Path(path).resolve()
    values, source_files = _read(source, ())
    values["profile_name"] = values.get("id", source.stem)
    values["source_files"] = source_files
    return values


def config_directory(config_dir: str | Path | None = None) -> Path:
    """显式目录优先，其次 DIAGNOSIS_CONFIG_DIR，最后仓库内置配置目录。"""
    selected = config_dir if config_dir is not None else os.environ.get("DIAGNOSIS_CONFIG_DIR")
    return Path(selected).resolve() if selected is not None else DEFAULT_CONFIG_DIR


def load_profile(name: str | Path, *, config_dir: str | Path | None = None) -> dict[str, Any]:
    """按配置名、精确 dataset_id 或 YAML 路径加载数据来源配置。

    裸名称首先对应 datasets/<name>.yaml；未使用文件名命名的数据身份
    按 YAML 顶层 id/dataset_id 精确定位。显式相对 YAML 路径以配置根目录为准。
    """
    root = config_directory(config_dir)
    requested = Path(name)
    if requested.is_absolute():
        return load_yaml(requested)
    if requested.suffix in {".yaml", ".yml"}:
        return load_yaml(root / requested)
    named = root / "datasets" / f"{name}.yaml"
    if named.is_file():
        return load_yaml(named)
    matches = [
        profile for profile in list_profiles(config_dir=root)
        if name in (profile["id"], profile.get("dataset_id"))
    ]
    if len(matches) != 1:
        raise ValueError(f"数据配置名必须唯一且已定义: {name}")
    return matches[0]


def list_profiles(*, config_dir: str | Path | None = None) -> list[dict[str, Any]]:
    """列出 datasets 目录全部已解析配置，供选择器与来源身份查询使用。"""
    root = config_directory(config_dir)
    return [load_yaml(path) for path in sorted((root / "datasets").glob("*.yaml"))]

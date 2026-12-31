from collections.abc import Mapping
from typing import Any


def get_path_from_dict(root: Mapping, path: str, sep=".", default=None) -> Any:
    """Recursively walk through `root`, checking each part of `path` separated by `sep`.
    If at any point a dict does not exist, return default"""
    walk: Any = root
    for comp in path.split(sep):
        if isinstance(walk, Mapping) and comp in walk:
            walk = walk.get(comp)
        else:
            return default
    return walk


def set_path_in_dict(root: dict, path: str, value: Any, sep="."):
    """Recursively walk through `root`, checking each part of `path` separated by `sep`
    and setting the last value to `value`"""
    # Walk each component of the path
    path_parts = path.split(sep)
    for comp in path_parts[:-1]:
        if comp not in root:
            root[comp] = {}
        root = root.get(comp, {})
    root[path_parts[-1]] = value


def delete_path_in_dict(root: dict, path: str, sep="."):
    """Recursively walk through `root`, checking each part of `path` separated by `sep`
    and delete the last value"""
    # Walk each component of the path
    path_parts = path.split(sep)
    for comp in path_parts[:-1]:
        if comp not in root:
            return
        root = root.get(comp, {})
    last_path_part = path_parts[-1]
    if last_path_part in root:
        del root[last_path_part]

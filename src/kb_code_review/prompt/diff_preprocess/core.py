# core.py
from __future__ import annotations

from typing import Dict, Set, List, Optional

from pydantic import BaseModel
from unidiff import PatchSet
from tree_sitter import Parser

from ...git.base import GitService, ResourceNotFoundError
from ...git.models import ChangeType, Diff
from .languages import get_language_config


# ---------- 数据模型 ----------

class FunctionInfo(BaseModel):
    name: str
    start_line: int
    end_line: int
    code: str
    parent: Optional[str] = None
    language: str = ""

    # 方便直接拿 dict / json
    def to_dict(self) -> dict:
        return self.model_dump()

    def to_json(self) -> str:
        return self.model_dump_json(ensure_ascii=False, indent=2)


# ---------- parser 缓存 ----------

_PARSER_CACHE: Dict[str, Parser] = {}


def _get_parser(lang_cfg: dict) -> Parser:
    key = lang_cfg["name"]
    if key not in _PARSER_CACHE:
        parser = Parser()
        parser.language = lang_cfg["language"]
        _PARSER_CACHE[key] = parser
    return _PARSER_CACHE[key]


# ---------- diff ----------

def _collect_lines(file_patch) -> tuple[Set[int], Dict[int, tuple]]:
    added: Set[int] = set()
    lines: Dict[int, tuple] = {}
    for hunk in file_patch:
        for line in hunk:
            if line.is_added:
                added.add(line.target_line_no)
                lines[line.target_line_no] = ("+", line.value.rstrip("\n"))
            elif not line.is_removed:
                lines[line.target_line_no] = (" ", line.value.rstrip("\n"))
    return added, lines


def parse_git_diff(diff_text: str) -> Dict[str, dict]:
    result = {}
    patch = PatchSet(diff_text.splitlines())

    for f in patch:
        if f.is_removed_file or f.is_binary_file:
            continue
        added, lines = _collect_lines(f)
        result[f.path] = {"added": added, "lines": lines}

    return result


def parse_service_diff(diff: Diff) -> Dict[str, dict]:
    """把 ``GitService.compare`` 返回的 ``Diff`` 转成与 ``parse_git_diff`` 相同的结构。

    ``FileDiff.patch`` 可能是完整的 git diff（含 ``diff --git``/``---``/``+++`` 头），
    也可能只有从 ``@@`` 开始的 hunk（如 Gitee 的 compare 接口），后者补上文件头再解析。
    """
    result: Dict[str, dict] = {}

    for file in diff.files:
        if file.change_type is ChangeType.DELETED or file.is_binary or not file.patch:
            continue

        path = file.path
        patch_text = file.patch
        if not patch_text.lstrip().startswith(("diff ", "--- ")):
            patch_text = f"--- a/{path}\n+++ b/{path}\n{patch_text}"

        try:
            patch = PatchSet(patch_text.splitlines())
        except Exception:
            continue

        added: Set[int] = set()
        lines: Dict[int, tuple] = {}
        for f in patch:
            if f.is_removed_file or f.is_binary_file:
                continue
            part_added, part_lines = _collect_lines(f)
            added |= part_added
            lines.update(part_lines)

        result[path] = {"added": added, "lines": lines}

    return result


# ---------- tree-sitter ----------

def _node_text(source: bytes, node) -> str:
    return source[node.start_byte:node.end_byte].decode(errors="ignore")


def extract_functions(file_path: str, source: bytes) -> List[FunctionInfo]:
    lang_cfg = get_language_config(file_path)
    if not lang_cfg:
        return []

    parser = _get_parser(lang_cfg)
    tree = parser.parse(source)
    root = tree.root_node

    functions: List[FunctionInfo] = []

    def walk(node, parent=None):
        if node.type in lang_cfg["functions"]:
            name_node = node.child_by_field_name("name")
            name = _node_text(source, name_node) if name_node else "<anonymous>"
            functions.append(FunctionInfo(
                name=name,
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                code="",
                parent=parent,
                language=lang_cfg["name"],
            ))
            return

        if node.type in lang_cfg["classes"]:
            name_node = node.child_by_field_name("name")
            parent = _node_text(source, name_node) if name_node else None

        for child in node.children:
            walk(child, parent)

    walk(root)
    return functions


# ---------- 渲染 ----------

def _render_code_with_diff(src_lines, start, end, diff_lines):
    out = []
    for ln in range(start, end + 1):
        if ln in diff_lines:
            mark, text = diff_lines[ln]
            if mark == "+":
                out.append(f"{ln} + |{text}")
            else:
                out.append(f"{ln}   |{text}")
        else:
            out.append(f"{ln}   |{src_lines[ln - 1]}")
    return "\n".join(out)


# ---------- API ----------
# 三个 API 统一通过 GitService 读取源码，仓库可以是本地（LocalGitService）
# 或任意代码托管平台（GiteeGitService 等），与具体来源解耦。


def _extract_from_source(file_path: str, source: bytes, diff_info: dict) -> Dict[str, FunctionInfo]:
    if not get_language_config(file_path):
        return {}

    src_lines = source.decode(errors="ignore").splitlines()
    functions = extract_functions(file_path, source)
    result: Dict[str, FunctionInfo] = {}

    changed = diff_info["added"] | set(diff_info["lines"].keys())

    for func in functions:
        if changed & set(range(func.start_line, func.end_line + 1)):
            key = f"{func.parent}.{func.name}" if func.parent else func.name
            func.code = _render_code_with_diff(
                src_lines, func.start_line, func.end_line, diff_info["lines"]
            )
            result[key] = func

    return result


async def extract_changed_functions_from_file(
    service: GitService,
    file_path: str,
    diff_info: dict,
    *,
    ref: str | None = None,
) -> Dict[str, FunctionInfo]:
    """读取 ``file_path``（``ref`` 默认由实现决定，通常是默认分支或 HEAD）并提取被 diff 命中的函数。

    ``diff_info`` 为 ``parse_git_diff`` / ``parse_service_diff`` 产出的单文件条目；
    文件不存在（如已删除）时返回空字典。
    """
    try:
        content = await service.get_file_content(file_path, ref=ref)
    except ResourceNotFoundError:
        return {}

    return _extract_from_source(file_path, content.encode("utf-8"), diff_info)


async def _extract_from_diff_map(
    service: GitService,
    diff_map: Dict[str, dict],
    *,
    ref: str | None = None,
) -> Dict[str, Dict[str, FunctionInfo]]:
    result: Dict[str, Dict[str, FunctionInfo]] = {}

    for rel_path, info in diff_map.items():
        funcs = await extract_changed_functions_from_file(service, rel_path, info, ref=ref)
        if funcs:
            result[rel_path] = funcs

    return result


async def extract_changed_functions_from_diff(
    service: GitService,
    diff_text: str,
    *,
    ref: str | None = None,
) -> Dict[str, Dict[str, FunctionInfo]]:
    """解析 unified diff 文本，并通过 ``service`` 读取各文件当前内容提取变更函数。"""
    return await _extract_from_diff_map(service, parse_git_diff(diff_text), ref=ref)


async def extract_changed_functions_from_git(
    service: GitService,
    base: str,
    *,
    head: str = "HEAD",
    use_merge_base: bool = True,
) -> Dict[str, Dict[str, FunctionInfo]]:
    """比较 ``base`` 与 ``head`` 并提取变更函数，源码统一从 ``service`` 读取。

    Args:
        service: 任意 ``GitService`` 实现。
        base: 基线引用（分支 / 标签 / sha）。
        head: 目标引用，默认 ``HEAD``；平台实现若不支持 ``HEAD`` 字面量，
            可传实际分支名（如 ``"master"``）。
        use_merge_base: 是否按三点 diff（base...head）计算，默认 ``True``。
    """
    diff = await service.compare(
        base,
        head,
        use_merge_base=use_merge_base,
        include_patch=True,
    )
    return await _extract_from_diff_map(service, parse_service_diff(diff), ref=head)
"""手动验证 diff_preprocess 的三个 API（统一传入 LocalGitService）。

用法：
    python tests/check_diff_preprocess.py
    python tests/check_diff_preprocess.py --base HEAD~2 --head HEAD
    python tests/check_diff_preprocess.py --repo /path/to/repo --base main --head feature

不依赖 pytest，结果直接打印到终端；同时兼容平台实现（如 GiteeGitService）时
只需把 ``LocalGitService`` 换成对应服务即可。
"""

import argparse
import asyncio
from pathlib import Path

from kb_code_review.git.models import ChangeType, Diff
from kb_code_review.git.providers.local import LocalGitService
from kb_code_review.prompt.diff_preprocess import (
    extract_changed_functions_from_diff,
    extract_changed_functions_from_file,
    extract_changed_functions_from_git,
)
from kb_code_review.prompt.diff_preprocess.core import parse_git_diff, parse_service_diff

DEFAULT_REPO = Path(__file__).resolve().parent.parent


def _print_title(title: str) -> None:
    print()
    print("=" * 72)
    print(title)
    print("=" * 72)


def _to_diff_text(diff: Diff) -> str:
    """把 ``Diff`` 拼回 unified diff 文本，供 ``extract_changed_functions_from_diff`` 使用。"""
    parts: list[str] = []
    for file in diff.files:
        if file.is_binary or not file.patch or file.change_type is ChangeType.DELETED:
            continue
        patch = file.patch
        if not patch.lstrip().startswith(("diff ", "--- ")):
            patch = f"--- a/{file.path}\n+++ b/{file.path}\n{patch}"
        parts.append(patch)
    return "\n".join(parts)


def _preview(code: str, max_lines: int = 12) -> str:
    lines = code.splitlines()
    if len(lines) <= max_lines:
        return code
    return "\n".join(lines[:max_lines]) + f"\n...（共 {len(lines)} 行）"


def _print_functions(files: dict, *, show_code: bool = False) -> None:
    for path, funcs in files.items():
        print(f"  [{path}] {len(funcs)} 个函数")
        for name, func in funcs.items():
            print(f"    - {name}  (L{func.start_line}-L{func.end_line}, {func.language})")
        if show_code:
            first = next(iter(funcs.values()))
            print(f"  -- 示例渲染（{first.name}）：")
            for line in _preview(first.code).splitlines():
                print(f"     {line}")


async def main() -> int:
    parser = argparse.ArgumentParser(description="用 LocalGitService 验证 diff_preprocess 三个 API")
    parser.add_argument("--repo", type=Path, default=DEFAULT_REPO, help="本地仓库路径")
    parser.add_argument("--base", default="HEAD~1", help="基线引用")
    parser.add_argument("--head", default="HEAD", help="目标引用")
    args = parser.parse_args()

    service = LocalGitService(args.repo)
    try:
        repo = await service.get_repository()
        base_sha = await service.get_merge_base(args.base, args.head)
        print(f"仓库: {service.repository_ref.full_name}  ({args.repo})")
        print(f"默认分支: {repo.default_branch} | base={args.base} head={args.head} merge-base={base_sha[:8]}")

        # 1) from_git：compare + 平台/本地 diff 模型
        _print_title("1. extract_changed_functions_from_git(service, base, head=...)")
        from_git = await extract_changed_functions_from_git(service, args.base, head=args.head)
        print(f"命中文件数: {len(from_git)}")
        _print_functions(from_git, show_code=bool(from_git))

        # 2) from_file：单文件 diff_info + service.get_file_content
        _print_title("2. extract_changed_functions_from_file(service, path, diff_info)")
        diff = await service.compare(args.base, args.head, use_merge_base=False)
        diff_map = parse_service_diff(diff)
        sample_path = next(iter(diff_map), None)
        from_file: dict = {}
        if sample_path is None:
            print("没有可用的变更文件")
        else:
            info = diff_map[sample_path]
            print(f"文件: {sample_path} | 变更行: {sorted(info['added'])[:8]} | 上下文行数: {len(info['lines'])}")
            from_file = await extract_changed_functions_from_file(service, sample_path, info, ref=args.head)
            _print_functions({sample_path: from_file} if from_file else {})

        # 3) from_diff：原始 unified diff 文本
        _print_title("3. extract_changed_functions_from_diff(service, diff_text)")
        diff_text = _to_diff_text(diff)
        print(f"diff 文本长度: {len(diff_text)} 字符")
        from_diff = await extract_changed_functions_from_diff(service, diff_text, ref=args.head)
        print(f"命中文件数: {len(from_diff)}")
        _print_functions(from_diff)

        # 一致性检查
        _print_title("一致性检查")
        raw_diff_map = parse_git_diff(diff_text)
        print(f"parse_service_diff 与 parse_git_diff 文件集合一致: {set(diff_map) == set(raw_diff_map)}")
        print(f"from_git 与 from_diff 文件集合一致: {sorted(from_git) == sorted(from_diff)}")
        if sample_path is not None:
            expected = from_git.get(sample_path, {})
            print(f"from_file 与 from_git 中 {sample_path} 的函数一致: {sorted(from_file) == sorted(expected)}")
        if not from_git and not from_diff:
            print("提示: 该区间没有命中受支持语言的文件，可用 --base/--head 指定别的提交范围")
        return 0
    finally:
        await service.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

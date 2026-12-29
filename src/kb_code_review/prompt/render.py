"""Jinja2 渲染接口封装。

设计目标：
1. 简单：一行调用即可渲染模板。
2. 可移植：模板固定放在项目内某目录，源码运行 / wheel 安装 / Docker 部署都能定位到。
3. 可复用：Environment 单例复用，享受模板编译缓存。

加载器选择策略（_resolve_loader）：
- 显式传入 package_name           -> PackageLoader（打包部署场景，最高优先级）
- 否则若 template_dir 是存在的目录 -> FileSystemLoader（源码 / Docker 挂载）
- 都不满足                         -> FileSystemLoader 兜底，让 TemplateNotFound 在渲染时暴露
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from jinja2 import Environment, FileSystemLoader, PackageLoader, select_autoescape


def _is_absolute_path(value: str | os.PathLike[str]) -> bool:
    """判断是否是绝对路径，同时兼容 Windows / POSIX 风格。"""
    try:
        return Path(value).is_absolute()
    except (TypeError, ValueError):
        return False


def _resolve_loader(
    template_dir: str | os.PathLike[str] | None,
    package_name: str | None,
):
    """按优先级选择模板加载器。

    优先级：
    1. 若 template_dir 指向真实存在的目录 -> 用 FileSystemLoader（开发态 / Docker 挂载）。
    2. 否则若提供了 package_name -> 用 PackageLoader（打包成 wheel / zipapp 部署）。
    两者都失败时，FileSystemLoader 会在渲染时抛出 TemplateNotFound，便于定位问题。
    """
    if package_name:
        # 打包部署：从已安装的 Python 包内读取模板
        if template_dir is None:
            pkg_path = "templates"
        else:
            if _is_absolute_path(template_dir):
                raise ValueError(
                    "使用 PackageLoader 时 template_dir 必须是包内相对路径"
                    f"（如 'templates'），不能是绝对路径：{template_dir!r}"
                )
            pkg_path = str(template_dir).replace(os.sep, "/").strip("/")
        return PackageLoader(package_name, package_path=pkg_path or "templates")

    # 非打包场景：走文件系统
    if template_dir is None:
        template_dir = Path(__file__).resolve().parent / "templates"

    template_path = Path(template_dir)
    if not template_path.is_absolute():
        # 相对路径以本文件位置为基准，避免受 cwd 影响
        template_path = Path(__file__).resolve().parent / template_path

    # template_dir 现在支持：
    # - 绝对路径（如 "/opt/app/templates"、r"D:\app\templates"）
    # - 相对路径（相对 renderer.py 所在目录）
    # 只要最终解析为一个目录，就交给 FileSystemLoader。
    return FileSystemLoader(template_path)


@lru_cache(maxsize=None)
def get_environment(
    template_dir: str | os.PathLike[str] | None = None,
    package_name: str | None = None,
    autoescape: bool | None = None,
) -> Environment:
    """获取 Jinja2 Environment（按参数组合缓存）。

    注意：由于用了 lru_cache(maxsize=None)，不同 (template_dir, package_name,
    autoescape) 组合会各自缓存一份 Environment。绝大多数应用只用一组配置，
    实际上就是单例。

    Args:
        template_dir:
            - 不传 package_name 时：模板目录，支持绝对路径或相对路径。
            - 传了 package_name 时：包内相对路径（如 "templates"），不能是绝对路径。
        package_name: 打包部署时的导入包名，用于 PackageLoader。默认 None。
        autoescape: 是否自动转义。默认按文件后缀智能判断（html/xml 开启）。

    Returns:
        配置好的 jinja2.Environment 实例。
    """
    # 归一化成可哈希类型，保证 lru_cache key 稳定
    template_dir_key: str | None = (
        os.fspath(template_dir) if template_dir is not None else None
    )

    env = Environment(
        loader=_resolve_loader(template_dir_key, package_name),
        autoescape=select_autoescape() if autoescape is None else autoescape,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    return env


def clear_cache() -> None:
    """清空 Environment 缓存。

    适合在测试或热更新模板目录的场景调用。
    """
    get_environment.cache_clear()


def render(template_name: str, **context: Any) -> str:
    """渲染指定模板并返回字符串（使用默认 Environment）。

        html = render("user.j2", username="alice", age=28)

    Args:
        template_name: 模板文件名，相对于模板目录，例如 "user.j2"。
        **context: 传递给模板的变量。

    Returns:
        渲染后的字符串。
    """
    env = get_environment()
    template = env.get_template(template_name)
    return template.render(**context)


def render_to_file(
    template_name: str,
    output_path: str | os.PathLike[str],
    **context: Any,
) -> Path:
    """渲染模板并写入文件，父目录不存在会自动创建。"""
    content = render(template_name, **context)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    return out


class TemplateRenderer:
    """面向对象风格的渲染器，适合需要自定义配置或避免全局状态的场景。

    与模块级 render() 的区别：本类持有独立的 Environment 实例，**不共享** lru_cache，
    因此可以同时存在多个指向不同模板目录的渲染器。

    用法：
        # 源码 / Docker 部署：直接传目录（绝对路径或相对路径均可）
        r = TemplateRenderer(template_dir="/opt/app/my_templates")
        html = r.render("page.j2", {"title": "首页"})

        # wheel / zipapp 打包部署：传包名 + 包内相对路径
        r = TemplateRenderer(package_name="my_render_tool", template_dir="templates")
        html = r.render("page.j2", {"title": "首页"})
    """

    def __init__(self, template_dir=None, package_name=None, autoescape=None):
        self._env = get_environment(template_dir, package_name, autoescape)

    def render(self, template_name, context=None):
        return self._env.get_template(template_name).render(**(context or {}))

    def render_to_file(self, template_name, output_path, context=None):
        content = self.render(template_name, context)
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")
        return out

    def has_template(self, template_name):
        try:
            self._env.get_template(template_name)
            return True
        except Exception:
            return False
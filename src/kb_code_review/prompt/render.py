"""Jinja2 渲染接口封装。

设计目标：
1. 简单：一行调用即可渲染模板。
2. 可移植：模板固定放在项目内的某个目录，无论是源码运行、
   wheel 打包安装、还是 Docker 容器部署，都能稳定定位到模板目录。
3. 可复用：Environment 作为单例复用，享受模板编译缓存。
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from jinja2 import Environment, FileSystemLoader, PackageLoader, select_autoescape


def _resolve_loader(template_dir: str | os.PathLike[str], package_name: str | None):
    """按优先级选择模板加载器。

    优先级：
    1. 若 template_dir 指向真实存在的目录 -> 用 FileSystemLoader（开发态 / Docker 挂载）。
    2. 否则若提供了 package_name -> 用 PackageLoader（打包成 wheel / zipapp 部署）。
    两者都失败时，FileSystemLoader 会在渲染时抛出 TemplateNotFound，便于定位问题。
    """
    template_path = Path(template_dir)
    if template_path.is_dir():
        return FileSystemLoader(template_path)

    if package_name:
        # PackageLoader 从已安装的 Python 包内查找模板，适合打包分发场景。
        return PackageLoader(package_name, package_path=str(template_path))

    # 兜底：目录此时不存在，但仍返回 FileSystemLoader，让错误在渲染时以 TemplateNotFound 暴露。
    return FileSystemLoader(template_path)


@lru_cache(maxsize=1)
def get_environment(
    template_dir: str | os.PathLike[str] | None = None,
    package_name: str | None = None,
    autoescape: bool | None = None,
) -> Environment:
    """获取全局唯一的 Jinja2 Environment（单例，带缓存）。

    Args:
        template_dir: 模板目录。默认取项目内 ``<项目根>/templates``。
        package_name: 打包部署时的包名，用于 PackageLoader。默认 None。
        autoescape: 是否自动转义。默认按文件后缀智能判断（html/xml 开启）。

    Returns:
        配置好的 jinja2.Environment 实例。
    """
    if template_dir is None:
        # 以本文件所在目录为基准定位项目内的 templates 目录，避免受运行 cwd 影响。
        template_dir = Path(__file__).resolve().parent / "templates"

    env = Environment(
        loader=_resolve_loader(template_dir, package_name),
        autoescape=select_autoescape() if autoescape is None else autoescape,
        trim_blocks=True,      # 移除 {% %} 块后的换行，输出更干净
        lstrip_blocks=True,    # 移除 {% %} 块前的空白
        keep_trailing_newline=True,
    )
    return env


def render(template_name: str, **context: Any) -> str:
    """渲染指定模板并返回字符串。

    这是最常用的一行式接口：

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
    """渲染模板并写入文件，常用于生成配置文件 / 静态 HTML。

    Args:
        template_name: 模板文件名。
        output_path: 输出文件路径，父目录不存在会自动创建。
        **context: 传递给模板的变量。

    Returns:
        实际写入的文件 Path。
    """
    content = render(template_name, **context)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    return out


class TemplateRenderer:
    """面向对象风格的渲染器，适合需要自定义模板目录 / 复用配置的场景。

    用法：
        renderer = TemplateRenderer(template_dir="my_templates")
        html = renderer.render("page.j2", title="首页")
    """

    def __init__(
        self,
        template_dir: str | os.PathLike[str] | None = None,
        package_name: str | None = None,
        autoescape: bool | None = None,
    ) -> None:
        self._env = get_environment(
            template_dir=template_dir,
            package_name=package_name,
            autoescape=autoescape,
        )

    def render(self, template_name: str, context: Mapping[str, Any] | None = None) -> str:
        template = self._env.get_template(template_name)
        return template.render(**(context or {}))

    def render_to_file(
        self,
        template_name: str,
        output_path: str | os.PathLike[str],
        context: Mapping[str, Any] | None = None,
    ) -> Path:
        content = self.render(template_name, context)
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")
        return out

# languages.py
import os
from importlib import import_module
from tree_sitter import Language


# ---------- 稳定语言：直接加载 ----------
# 每项: (module, attr, name, functions, classes)
_STABLE = {
    ".py":   ("tree_sitter_python",     "language", "python",
              {"function_definition"}, {"class_definition"}),
    ".java": ("tree_sitter_java",       "language", "java",
              {"method_declaration", "constructor_declaration"},
              {"class_declaration"}),
    ".c":    ("tree_sitter_c",          "language", "c",
              {"function_definition"}, {"struct_specifier"}),
    ".h":    ("tree_sitter_c",          "language", "c",
              {"function_definition"}, {"struct_specifier"}),
    ".cpp":  ("tree_sitter_cpp",        "language", "cpp",
              {"function_definition"}, {"class_specifier"}),
    ".cc":   ("tree_sitter_cpp",        "language", "cpp",
              {"function_definition"}, {"class_specifier"}),
    ".cxx":  ("tree_sitter_cpp",        "language", "cpp",
              {"function_definition"}, {"class_specifier"}),
    ".hpp":  ("tree_sitter_cpp",        "language", "cpp",
              {"function_definition"}, {"class_specifier"}),
    ".go":   ("tree_sitter_go",         "language", "go",
              {"function_declaration", "method_declaration"},
              {"type_declaration"}),
    ".rs":   ("tree_sitter_rust",       "language", "rust",
              {"function_item"}, {"impl_item", "struct_item"}),
    ".js":   ("tree_sitter_javascript", "language", "javascript",
              {"function_declaration", "function_expression",
               "arrow_function", "method_definition"},
              {"class_declaration"}),
    ".jsx":  ("tree_sitter_javascript", "language", "javascript",
              {"function_declaration", "arrow_function", "method_definition"},
              {"class_declaration"}),
    ".ts":   ("tree_sitter_typescript", "language_typescript", "typescript",
              {"function_declaration", "arrow_function", "method_definition"},
              {"class_declaration"}),
    ".tsx":  ("tree_sitter_typescript", "language_tsx", "tsx",
              {"function_declaration", "arrow_function", "method_definition"},
              {"class_declaration"}),
    ".cs":   ("tree_sitter_c_sharp",    "language", "csharp",
              {"method_declaration", "constructor_declaration"},
              {"class_declaration"}),
    ".rb":   ("tree_sitter_ruby",       "language", "ruby",
              {"method", "singleton_method"}, {"class", "module"}),
    ".php":  ("tree_sitter_php",        "language_php", "php",
              {"function_definition", "method_declaration"},
              {"class_declaration"}),
    ".swift":("tree_sitter_swift",      "language", "swift",
              {"function_declaration", "init_declaration"},
              {"class_declaration", "struct_declaration"}),
}

# ---------- 可选语言：装了 grammar 才启用 ----------
# 结构同上，加载失败会被静默跳过
_OPTIONAL = {
    ".kt":   ("tree_sitter_kotlin",     "language", "kotlin",
              {"function_declaration"}, {"class_declaration"}),
    ".kts":  ("tree_sitter_kotlin",     "language", "kotlin",
              {"function_declaration"}, {"class_declaration"}),
    ".scala":("tree_sitter_scala",      "language", "scala",
              {"function_definition"}, {"class_definition", "object_definition"}),
    ".lua":  ("tree_sitter_lua",        "language", "lua",
              {"function_declaration"}, {}),
    ".zig":  ("tree_sitter_zig",        "language", "zig",
              {"function_declaration"}, {}),
}


def _load_language(module_name: str, attr: str):
    mod = import_module(module_name)
    return Language(getattr(mod, attr)())


def _build_entry(module, attr, name, funcs, classes):
    try:
        lang = _load_language(module, attr)
    except Exception:
        return None
    return {"name": name, "language": lang,
            "functions": set(funcs), "classes": set(classes)}


# ---------- 构建最终表（惰性/安全） ----------
LANGUAGES: dict = {}
for _ext, (_m, _a, _n, _f, _c) in _STABLE.items():
    _entry = _build_entry(_m, _a, _n, _f, _c)
    if _entry:
        LANGUAGES[_ext] = _entry

for _ext, (_m, _a, _n, _f, _c) in _OPTIONAL.items():
    _entry = _build_entry(_m, _a, _n, _f, _c)
    if _entry:  # 没装就跳过，不影响其它语言
        LANGUAGES[_ext] = _entry


def get_language_config(file_path: str):
    _, ext = os.path.splitext(file_path)
    return LANGUAGES.get(ext.lower())


def supported_extensions():
    return sorted(LANGUAGES.keys())
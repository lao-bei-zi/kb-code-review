"""渲染接口使用演示。"""

from kb_code_review.prompt.render import TemplateRenderer, render, render_to_file

# 方式 1：一行式函数（最常用）
# html = render(
#     "user.j2",
#     title="Alice 的空间",
#     username="Alice",
#     age=28,
#     hobbies=["读书", "跑步", "摄影"],
# )
# print("===== 方式1：render() 函数 =====")
# print(html)

# # 方式 2：渲染配置文件并落盘
# print("\n===== 方式2：render_to_file() 生成 Nginx 配置 =====")
# out = render_to_file(
#     "nginx.conf.j2",
#     "output/nginx.conf",
#     server_name="api.example.com",
#     listen_port=443,
#     ssl_enabled=True,
#     cert_path="/etc/ssl/api.crt",
#     key_path="/etc/ssl/api.key",
#     upstream_host="127.0.0.1",
#     upstream_port=8000,
# )
# print(f"已生成配置文件：{out}")

# 方式 3：面向对象风格，适合自定义模板目录
print("\n===== 方式3：TemplateRenderer 类 =====")
renderer = TemplateRenderer(package_name="kb_code_review.prompt")  # 默认加载项目内 templates/
conf = renderer.render(
    "nginx.conf.j2",
    {
        "server_name": "web.example.com",
        "ssl_enabled": False,
        "upstream_host": "10.0.0.1",
        "upstream_port": 9000,
    },
)
print(conf)

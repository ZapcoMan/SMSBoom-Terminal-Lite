#!/usr/bin/env python3
"""从 git 历史中的旧版 interfaces_complete.json 回填 .env 凭据。

背景：29f18dc 提交把 interfaces_complete.json 里的明文 Cookie/Token/签名
替换为 ${SMSBOOM_Ixx_*} 占位符，原值只保留在该提交之前的历史版本中。
本脚本读取 .env.example 的变量清单与注释，按接口名 + 字段位置从旧配置取值，
生成同目录的 .env（已被 .gitignore 忽略）。默认只回填历史中真实存在的旧值，
不会打印任何凭据内容。

用法:
    python tools/restore_env_from_history.py                 # 使用默认提交
    python tools/restore_env_from_history.py <git_rev>       # 指定旧版本提交
    python tools/restore_env_from_history.py --force         # 覆盖已有 .env
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REV = "29f18dc^"   # 凭据外置提交的父提交


def load_old_config(rev: str):
    result = subprocess.run(
        ["git", "show", f"{rev}:interfaces_complete.json"],
        cwd=ROOT, capture_output=True, check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"无法从 git 读取 {rev}:interfaces_complete.json\n{result.stderr.decode('utf-8', 'ignore')}")
    interfaces = json.loads(result.stdout.decode("utf-8")).get("interfaces", [])
    return {item["name"]: item for item in interfaces}


def extract_value(src: dict, where: str) -> str:
    headers = src.get("headers") or {}
    template = src.get("data_template") or ""

    if where.startswith("请求头 Referer"):
        text = headers.get("Referer") or headers.get("referer") or ""
        mo = re.search(r"(?i)open_?id=([^&\s]+)", text)
        return mo.group(1) if mo else ""
    if where.startswith("请求头 "):
        value = headers.get(where[4:], "")
        return str(value)
    if where.startswith("URL 参数 "):
        mo = re.search(r"(?i)[?&]" + re.escape(where[7:]) + r"=([^&'\"\s]+)", src.get("url", ""))
        return mo.group(1) if mo else ""
    if where.startswith("模板参数 "):
        mo = re.search(r"(?i)[?&]" + re.escape(where[5:]) + r"=([^&'\"\s]+)", template)
        return mo.group(1) if mo else ""
    if where.startswith("模板字段 "):
        field = where[5:]
        mo = re.search(r'"' + re.escape(field) + r'"\s*,\s*"value"\s*:\s*"([^"]+)"', template) or \
            re.search(r'"' + re.escape(field) + r'"\s*:\s*"([^"]+)"', template)
        return mo.group(1) if mo else ""
    return ""


def parse_example():
    """解析 .env.example -> [(variable, interface_name, where)]"""
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    entries = []
    name, where = None, None
    for line in lines:
        if line.startswith("# ") and not line.startswith("#   ") and where is None:
            name = line[2:].strip()
        elif line.startswith("#   ") and name:
            where = line[4:].strip()
        elif line.startswith("SMSBOOM_") and "=" in line:
            var = line.split("=", 1)[0]
            if name and where:
                entries.append((var, name, where))
            where = None
    return entries


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv[1:]
    rev = args[0] if args else DEFAULT_REV

    env_path = ROOT / ".env"
    if env_path.exists() and not force:
        raise SystemExit(f"{env_path} 已存在，如需覆盖请加 --force")

    old_by_name = load_old_config(rev)
    entries = parse_example()
    values = {}
    unresolved = []
    for var, name, where in entries:
        src = old_by_name.get(name)
        value = extract_value(src, where) if src else ""
        if value and "${" not in value:
            values[var] = value
        else:
            unresolved.append(var)

    # 保留 .env.example 的注释结构，只给有值的变量补上值
    out_lines = []
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.startswith("SMSBOOM_") and "=" in line:
            var = line.split("=", 1)[0]
            if var in values:
                line = f"{var}={values[var]}"
        out_lines.append(line)
    env_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")

    print(f"已从 {rev} 回填 {len(values)}/{len(entries)} 个变量到 {env_path}")
    if unresolved:
        print("以下变量历史中也没有值，需要手工填写:", ", ".join(unresolved))


if __name__ == "__main__":
    main()

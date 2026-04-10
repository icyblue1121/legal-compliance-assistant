#!/usr/bin/env python3
"""
上线前一键 preflight：环境变量、数据库探活、可选 HTTP 健康检查、前后端测试/构建。

默认从仓库根目录加载 .env（若已安装 python-dotenv）。也可仅依赖当前 shell 的 export。

退出码：存在任一 FAIL 时为 1；仅 WARN 为 0。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from shutil import which
from typing import Literal

Status = Literal["PASS", "WARN", "FAIL"]

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
FRONTEND_DIR = REPO_ROOT / "frontend"
DEFAULT_HEALTH_URL = os.environ.get("PREFLIGHT_HEALTH_URL", "http://127.0.0.1:8000/api/health")
DEFAULT_HEALTH_TIMEOUT_SEC = float(os.environ.get("PREFLIGHT_HEALTH_TIMEOUT_SEC", "3"))


def _load_dotenv() -> None:
    env_path = REPO_ROOT / ".env"
    if not env_path.is_file():
        return
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(env_path)
    except ImportError:
        pass


@dataclass
class CheckResult:
    name: str
    status: Status
    detail: str = ""


@dataclass
class Summary:
    results: list[CheckResult] = field(default_factory=list)
    has_fail: bool = False

    def add(self, r: CheckResult) -> None:
        self.results.append(r)
        if r.status == "FAIL":
            self.has_fail = True

    def print_report(self) -> None:
        for r in self.results:
            print(f"[{r.status}] {r.name}" + (f" — {r.detail}" if r.detail else ""))
        print()
        counts: dict[str, int] = {}
        for r in self.results:
            counts[r.status] = counts.get(r.status, 0) + 1
        print(
            "汇总: "
            f"PASS={counts.get('PASS', 0)}  WARN={counts.get('WARN', 0)}  FAIL={counts.get('FAIL', 0)}"
        )


def _check_required_env(summary: Summary) -> str | None:
    db_url = os.environ.get("DATABASE_URL", "").strip()
    test_db = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not db_url and not test_db:
        summary.add(
            CheckResult(
                "env:DATABASE_URL|TEST_DATABASE_URL",
                "FAIL",
                "至少需设置其一（生产用 DATABASE_URL，pytest 常用 TEST_DATABASE_URL）",
            )
        )
        return None
    summary.add(
        CheckResult(
            "env:DATABASE_URL|TEST_DATABASE_URL",
            "PASS",
            "使用 " + ("DATABASE_URL" if db_url else "TEST_DATABASE_URL"),
        )
    )
    return db_url or test_db


def _check_secret_key(summary: Summary) -> None:
    sk = os.environ.get("SECRET_KEY", "").strip()
    if not sk:
        summary.add(CheckResult("env:SECRET_KEY", "FAIL", "未设置"))
        return
    if not re.fullmatch(r"[0-9a-fA-F]{64}", sk):
        summary.add(
            CheckResult(
                "env:SECRET_KEY",
                "WARN",
                "应为 64 位 hex（32 字节）；当前格式异常",
            )
        )
        return
    summary.add(CheckResult("env:SECRET_KEY", "PASS", "已设置（64 hex）"))


def _check_openai_and_llm_env(summary: Summary) -> None:
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    openai_base = os.environ.get("OPENAI_BASE_URL", "").strip()
    llm_key = os.environ.get("LLM_API_KEY", "").strip()
    emb_key = os.environ.get("EMBEDDING_API_KEY", "").strip()
    llm_base = os.environ.get("LLM_API_BASE_URL", "").strip()
    emb_base = os.environ.get("EMBEDDING_API_BASE_URL", "").strip()

    if openai_key:
        summary.add(CheckResult("env:OPENAI_API_KEY", "PASS", "已设置"))
    else:
        summary.add(
            CheckResult(
                "env:OPENAI_API_KEY",
                "WARN",
                "未设置；可用 LLM_API_KEY / EMBEDDING_API_KEY 或在后台配置",
            )
        )

    if openai_base:
        summary.add(CheckResult("env:OPENAI_BASE_URL", "PASS", "已设置"))
    else:
        summary.add(
            CheckResult(
                "env:OPENAI_BASE_URL",
                "WARN",
                "未设置；可设 LLM_API_BASE_URL / EMBEDDING_API_BASE_URL 或后台配置",
            )
        )

    if not (llm_key or emb_key):
        summary.add(
            CheckResult(
                "env:LLM/Embedding 凭证",
                "WARN",
                "环境变量中无 LLM_API_KEY / EMBEDDING_API_KEY；生产需在后台或环境提供",
            )
        )
    else:
        summary.add(CheckResult("env:LLM/Embedding 凭证", "PASS", "检测到 LLM 或 Embedding 相关 KEY"))

    if llm_base or emb_base or openai_base:
        summary.add(CheckResult("env:LLM/Embedding BASE_URL", "PASS", "已设置 LLM/Embedding 或 OPENAI_BASE_URL"))
    else:
        summary.add(
            CheckResult(
                "env:LLM/Embedding BASE_URL",
                "WARN",
                "未设置自定义 Base URL（默认走公网 OpenAI/Anthropic，视部署而定）",
            )
        )


def _check_public_admin_and_smtp(summary: Summary) -> None:
    pub = os.environ.get("PUBLIC_ADMIN_BASE_URL", "").strip()
    if pub:
        summary.add(CheckResult("env:PUBLIC_ADMIN_BASE_URL", "PASS", "已设置"))
    else:
        summary.add(
            CheckResult(
                "env:PUBLIC_ADMIN_BASE_URL",
                "WARN",
                "未设置时告警邮件「查看详情」可能指向 localhost；生产建议配置",
            )
        )

    smtp_keys = ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM_EMAIL")
    present = [k for k in smtp_keys if os.environ.get(k, "").strip()]
    if not present:
        summary.add(CheckResult("env:SMTP", "PASS", "未通过环境变量配置 SMTP（可在后台配置）"))
        return

    missing = [k for k in smtp_keys if not os.environ.get(k, "").strip()]
    if missing:
        summary.add(
            CheckResult(
                "env:SMTP",
                "WARN",
                f"部分 SMTP 环境变量已设但缺少: {', '.join(missing)}",
            )
        )
    else:
        summary.add(CheckResult("env:SMTP", "PASS", "主要 SMTP 环境变量已设"))


def _check_database(url: str, summary: Summary) -> None:
    try:
        import psycopg2
    except ImportError:
        summary.add(
            CheckResult(
                "database:SELECT 1",
                "FAIL",
                "需要 psycopg2（pip install -r backend/requirements.txt）",
            )
        )
        return

    try:
        conn = psycopg2.connect(url, connect_timeout=5)
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
        finally:
            conn.close()
        summary.add(CheckResult("database:SELECT 1", "PASS", "连接成功"))
    except Exception as e:
        summary.add(
            CheckResult(
                "database:SELECT 1",
                "FAIL",
                str(e).split("\n")[0][:200],
            )
        )


def _check_health(url: str, timeout: float, summary: Summary) -> None:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status_code = resp.status
            body = resp.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            st = data.get("status", "?")
            summary.add(
                CheckResult(
                    "http:/api/health",
                    "PASS" if st == "ok" else "WARN",
                    f"HTTP {status_code} status={st}",
                )
            )
        else:
            summary.add(
                CheckResult(
                    "http:/api/health",
                    "WARN",
                    f"HTTP {status_code} 非 JSON",
                )
            )
    except urllib.error.HTTPError as e:
        summary.add(
            CheckResult(
                "http:/api/health",
                "WARN",
                f"HTTP {e.code}（服务在跑但路径或网关异常？）",
            )
        )
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        reason = str(e).split("\n")[0][:200]
        summary.add(
            CheckResult(
                "http:/api/health",
                "WARN",
                f"无法连接 {url} — {reason}（若本地未启动后端，可忽略或先 uvicorn）",
            )
        )


def _run_cmd(
    summary: Summary,
    name: str,
    cwd: Path,
    argv: list[str],
    *,
    fail_label: str,
) -> None:
    try:
        p = subprocess.run(
            argv,
            cwd=str(cwd),
            env=os.environ.copy(),
            text=True,
        )
        if p.returncode == 0:
            summary.add(CheckResult(name, "PASS", fail_label))
        else:
            summary.add(
                CheckResult(
                    name,
                    "FAIL",
                    f"{fail_label} exit={p.returncode}",
                )
            )
    except FileNotFoundError:
        summary.add(CheckResult(name, "FAIL", f"命令不存在: {argv[0]}"))


def main() -> int:
    parser = argparse.ArgumentParser(description="法务合规助手 — 上线前 preflight")
    parser.add_argument(
        "--fast",
        action="store_true",
        help="跳过前端 test/build 与后端 pytest（仍做 env/DB/健康检查）",
    )
    parser.add_argument("--skip-health", action="store_true", help="跳过 HTTP /api/health")
    parser.add_argument("--skip-frontend-test", action="store_true")
    parser.add_argument("--skip-frontend-build", action="store_true")
    parser.add_argument("--skip-backend-test", action="store_true")
    parser.add_argument(
        "--health-url",
        default=DEFAULT_HEALTH_URL,
        help=f"健康检查 URL（默认 {DEFAULT_HEALTH_URL}）",
    )
    args = parser.parse_args()

    os.chdir(REPO_ROOT)
    _load_dotenv()

    summary = Summary()

    db_url = _check_required_env(summary)
    _check_secret_key(summary)
    _check_openai_and_llm_env(summary)
    _check_public_admin_and_smtp(summary)

    if db_url:
        _check_database(db_url, summary)

    if args.skip_health:
        summary.add(CheckResult("http:/api/health", "PASS", "已 --skip-health"))
    else:
        _check_health(args.health_url, DEFAULT_HEALTH_TIMEOUT_SEC, summary)

    skip_fe_test = args.skip_frontend_test or args.fast
    skip_fe_build = args.skip_frontend_build or args.fast
    skip_be = args.skip_backend_test or args.fast

    if skip_fe_test:
        summary.add(CheckResult("frontend:npm test", "PASS", "已跳过（--fast 或 --skip-frontend-test）"))
    else:
        npm = which("npm")
        if not npm:
            summary.add(CheckResult("frontend:npm test", "FAIL", "未找到 npm"))
        else:
            _run_cmd(
                summary,
                "frontend:npm test",
                FRONTEND_DIR,
                [npm, "run", "test"],
                fail_label="Vitest",
            )

    if skip_fe_build:
        summary.add(CheckResult("frontend:npm build", "PASS", "已跳过（--fast 或 --skip-frontend-build）"))
    else:
        npm = which("npm")
        if not npm:
            summary.add(CheckResult("frontend:npm build", "FAIL", "未找到 npm"))
        else:
            _run_cmd(
                summary,
                "frontend:npm build",
                FRONTEND_DIR,
                [npm, "run", "build"],
                fail_label="Vite build",
            )

    if skip_be:
        summary.add(CheckResult("backend:pytest", "PASS", "已跳过（--fast 或 --skip-backend-test）"))
    else:
        py = which("python3") or which("python")
        if not py:
            summary.add(CheckResult("backend:pytest", "FAIL", "未找到 python3"))
        else:
            test_db = os.environ.get("TEST_DATABASE_URL", "").strip()
            if not test_db:
                summary.add(
                    CheckResult(
                        "backend:pytest",
                        "FAIL",
                        "运行 pytest 需要 TEST_DATABASE_URL（与 Makefile 默认一致）",
                    )
                )
            elif not os.environ.get("SECRET_KEY", "").strip():
                summary.add(CheckResult("backend:pytest", "FAIL", "运行 pytest 需要 SECRET_KEY"))
            else:
                _run_cmd(
                    summary,
                    "backend:pytest",
                    BACKEND_DIR,
                    [py, "-m", "pytest", "-q", "--tb=line"],
                    fail_label="pytest",
                )

    summary.print_report()
    return 1 if summary.has_fail else 0


if __name__ == "__main__":
    sys.exit(main())

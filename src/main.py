"""main.py — ETLツール CLIエントリーポイント

使い方:
  python src/main.py
  python src/main.py --config config/config.yaml
  python src/main.py --dry-run
  python src/main.py --config config/config.yaml --dry-run
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from src.logger import ETLLogger
from src.pipeline_runner import run

_DEFAULT_CONFIG = Path("config/config.yaml")
_DEFAULT_RULES = Path("config/transform_rules.yaml")


def main() -> int:
    """CLIエントリーポイント。成功時0、エラー時1を返す。"""
    parser = argparse.ArgumentParser(
        description="簡易ETLツール — MDM・生産管理CSVをSaaS用CSVに変換する"
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=_DEFAULT_CONFIG,
        help=f"設定ファイルのパス（デフォルト: {_DEFAULT_CONFIG}）",
    )
    parser.add_argument(
        "--rules",
        type=Path,
        default=_DEFAULT_RULES,
        help=f"変換ルールファイルのパス（デフォルト: {_DEFAULT_RULES}）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="ドライランモード（ファイルへの書き込みを行わない）",
    )
    args = parser.parse_args()

    # config.yamlからログ設定を読み込んでETLLoggerを初期化
    try:
        with open(args.config, encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except FileNotFoundError:
        print(f"[ERROR] 設定ファイルが見つかりません: {args.config}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"[ERROR] 設定ファイルの読み込みに失敗しました: {e}", file=sys.stderr)
        return 1

    execution = config.get("execution", {})
    log_dir = Path(execution.get("log_dir", "logs"))
    log_level: str = execution.get("log_level", "INFO")
    dry_run: bool = args.dry_run or execution.get("dry_run", False)

    logger = ETLLogger(log_dir=log_dir, log_level=log_level)

    try:
        result = run(args.config, args.rules, logger, dry_run=dry_run)
        if result["status"] == "error":
            logger.error(f"エラーが {len(result['errors'])}件 発生しました")
            return 1
        return 0
    except Exception as e:
        logger.error(f"予期しないエラーが発生しました: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

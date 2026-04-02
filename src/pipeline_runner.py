"""pipeline_runner.py — ETLパイプライン実行制御モジュール"""
from __future__ import annotations

import time
from pathlib import Path

import polars as pl
import yaml

from src.extractor import extract
from src.loader import load
from src.transformer import transform


def run(
    config_path: Path,
    rules_path: Path,
    logger,
    dry_run: bool = False,
) -> dict:
    """設定ファイルに従いETLパイプラインを全て実行する。

    Args:
        config_path: config.yamlのパス
        rules_path: transform_rules.yamlのパス
        logger: ログ出力用インスタンス
        dry_run: Trueの場合は中間・最終ファイルへの書き込みを行わない

    Returns:
        {
            "status": "success" or "error",
            "pipelines_run": int,
            "total_output_rows": int,
            "errors": list[str]
        }
    """
    start_time = time.time()
    errors: list[str] = []
    pipelines_run: int = 0
    total_output_rows: int = 0

    # 1. config.yamlを読み込む
    with open(config_path, encoding="utf-8") as f:
        global_config = yaml.safe_load(f)

    pipelines: list[dict] = global_config["pipelines"]
    execution: dict = global_config.get("execution", {})

    # 2. work/フォルダをクリア
    if execution.get("clear_work_on_start", False):
        work_dir = Path("work")
        if work_dir.exists():
            for item in work_dir.iterdir():
                if item.is_file() and item.name != ".gitkeep":
                    item.unlink()
        logger.info("work/フォルダをクリアしました")

    # 3. 各パイプラインを順番に処理
    for i, pipeline_config in enumerate(pipelines):
        is_last = i == len(pipelines) - 1
        name: str = pipeline_config["name"]

        try:
            logger.info(f"パイプライン開始: {name}")

            # Extract
            work_path = extract(pipeline_config, global_config, logger, dry_run=dry_run)

            # 最後のパイプラインのみ Transform → Load を実行
            if is_last and not dry_run:
                # infer_schema_length=0: 中間CSVを全カラムStringとして読む
                # （item_code_normalized "000001" が整数1に推論されるのを防ぐ）
                df = pl.read_csv(work_path, infer_schema_length=0)
                df = transform(df, rules_path, logger)
                output_path = load(df, global_config["output"], logger, dry_run=False)
                if output_path is not None:
                    total_output_rows = len(df)

            elif is_last and dry_run:
                logger.info(f"[DRY-RUN] transform/load をスキップしました: {name}")

            logger.info(f"パイプライン完了: {name}")
            pipelines_run += 1

        except Exception as e:
            logger.error(f"パイプライン '{name}' でエラーが発生しました: {e}")
            errors.append(str(e))

    # 4. 実行サマリーをログ出力
    elapsed = time.time() - start_time
    logger.info("===== 実行完了 =====")
    logger.info(f"実行パイプライン数: {pipelines_run}")
    logger.info(f"出力件数: {total_output_rows}件")
    logger.info(f"処理時間: {elapsed:.2f}秒")
    logger.info("==================")

    return {
        "status": "success" if not errors else "error",
        "pipelines_run": pipelines_run,
        "total_output_rows": total_output_rows,
        "errors": errors,
    }

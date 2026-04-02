"""test_pipeline_runner.py — TDD: pipeline_runner.pyのテスト（実装より先に記述）"""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
import yaml

from src.logger import Logger
from src.pipeline_runner import run

RULES_PATH = Path(__file__).parent.parent / "config" / "transform_rules.yaml"

# -----------------------------------------------------------------------
# テスト用ヘルパー
# -----------------------------------------------------------------------

MDM_ROWS = [
    ("FG-000001", "Widget A", "FG"),
    ("W000002", "Widget B", "WIP"),
]
PROD_ROWS = [
    ("FG-000001", "100", "2024-01-01"),
    ("W000002", "200", "2024-01-02"),
]


def _write_csv(path: Path, columns: list[str], rows: list[tuple]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({col: [r[i] for r in rows] for i, col in enumerate(columns)}).write_csv(path)


def _make_config(
    tmp_path: Path,
    *,
    mdm_path: Path,
    prod_path: Path,
    work_output: Path,
    final_output: Path,
    clear_work: bool = False,
    extra_pipelines: list[dict] | None = None,
) -> dict:
    pipelines = [
        {
            "name": "main_pipeline",
            "inputs": [
                {"key": "mdm", "path": str(mdm_path)},
                {"key": "production", "path": str(prod_path)},
            ],
            "join": {"key": "item_code", "type": "left"},
            "output": str(work_output),
        }
    ]
    if extra_pipelines:
        pipelines.extend(extra_pipelines)
    return {
        "file_defaults": {"encoding": "utf-8", "delimiter": ","},
        "pipelines": pipelines,
        "key_normalization": {
            "item_code": {
                "strip_prefix": ["FG-", "W"],
                "pad_left": {"digits": 6, "char": "0"},
                "case_normalize": "upper",
                "on_unknown_prefix": {"action": "warn_and_default"},
            }
        },
        "output": {
            "path": str(final_output),
            "encoding": "utf-8",
            "delimiter": ",",
        },
        "execution": {
            "dry_run": False,
            "log_level": "INFO",
            "log_dir": str(tmp_path / "logs"),
            "clear_work_on_start": clear_work,
        },
    }


def _write_config(config: dict, path: Path) -> None:
    path.write_text(yaml.dump(config, allow_unicode=True), encoding="utf-8")


# -----------------------------------------------------------------------
# テストケース
# -----------------------------------------------------------------------


def test_run_success(tmp_path: Path) -> None:
    """正常なconfig.yamlで全パイプラインが実行されること"""
    mdm_path = tmp_path / "mdm.csv"
    prod_path = tmp_path / "production.csv"
    work_out = tmp_path / "work" / "joined.csv"
    final_out = tmp_path / "output" / "saas_output.csv"
    config_path = tmp_path / "config.yaml"

    _write_csv(mdm_path, ["item_code", "item_name", "item_type"], MDM_ROWS)
    _write_csv(prod_path, ["item_code", "production_qty", "planned_date"], PROD_ROWS)
    _write_config(_make_config(tmp_path, mdm_path=mdm_path, prod_path=prod_path,
                               work_output=work_out, final_output=final_out), config_path)

    logger = Logger()
    result = run(config_path, RULES_PATH, logger)

    assert result["status"] == "success"
    assert result["pipelines_run"] == 1
    assert result["total_output_rows"] == 2
    assert result["errors"] == []
    assert final_out.exists()

    # 出力CSVの列名を確認
    df = pl.read_csv(final_out)
    assert "ItemCode" in df.columns
    assert "Category" in df.columns


def test_run_clears_work_folder(tmp_path: Path) -> None:
    """実行開始時にwork/フォルダがクリアされること"""
    sentinel = Path("work") / "test_sentinel_clear.csv"
    sentinel.write_text("sentinel", encoding="utf-8")
    assert sentinel.exists()

    mdm_path = tmp_path / "mdm.csv"
    prod_path = tmp_path / "production.csv"
    work_out = tmp_path / "work" / "joined.csv"
    final_out = tmp_path / "output" / "saas_output.csv"
    config_path = tmp_path / "config.yaml"

    _write_csv(mdm_path, ["item_code", "item_name", "item_type"], MDM_ROWS)
    _write_csv(prod_path, ["item_code", "production_qty", "planned_date"], PROD_ROWS)
    _write_config(_make_config(tmp_path, mdm_path=mdm_path, prod_path=prod_path,
                               work_output=work_out, final_output=final_out,
                               clear_work=True), config_path)

    run(config_path, RULES_PATH, Logger())

    assert not sentinel.exists()


def test_run_dry_run(tmp_path: Path) -> None:
    """dry_run=Trueの場合は出力ファイルが生成されないこと"""
    mdm_path = tmp_path / "mdm.csv"
    prod_path = tmp_path / "production.csv"
    work_out = tmp_path / "work" / "joined.csv"
    final_out = tmp_path / "output" / "saas_output.csv"
    config_path = tmp_path / "config.yaml"

    _write_csv(mdm_path, ["item_code", "item_name", "item_type"], MDM_ROWS)
    _write_csv(prod_path, ["item_code", "production_qty", "planned_date"], PROD_ROWS)
    _write_config(_make_config(tmp_path, mdm_path=mdm_path, prod_path=prod_path,
                               work_output=work_out, final_output=final_out), config_path)

    result = run(config_path, RULES_PATH, Logger(), dry_run=True)

    assert not final_out.exists()
    assert result["status"] == "success"


def test_run_returns_summary(tmp_path: Path) -> None:
    """実行結果の辞書が正しいフォーマットで返されること"""
    mdm_path = tmp_path / "mdm.csv"
    prod_path = tmp_path / "production.csv"
    work_out = tmp_path / "work" / "joined.csv"
    final_out = tmp_path / "output" / "saas_output.csv"
    config_path = tmp_path / "config.yaml"

    _write_csv(mdm_path, ["item_code", "item_name", "item_type"], MDM_ROWS)
    _write_csv(prod_path, ["item_code", "production_qty", "planned_date"], PROD_ROWS)
    _write_config(_make_config(tmp_path, mdm_path=mdm_path, prod_path=prod_path,
                               work_output=work_out, final_output=final_out), config_path)

    result = run(config_path, RULES_PATH, Logger())

    assert "status" in result
    assert "pipelines_run" in result
    assert "total_output_rows" in result
    assert "errors" in result
    assert isinstance(result["errors"], list)
    assert isinstance(result["pipelines_run"], int)
    assert isinstance(result["total_output_rows"], int)


def test_run_pipeline_error_continues(tmp_path: Path) -> None:
    """1つのパイプラインでエラーが発生しても次のパイプラインを実行すること"""
    # 2番目のパイプライン（最後）用の有効なCSV
    mdm_path = tmp_path / "mdm.csv"
    prod_path = tmp_path / "production.csv"
    work_out1 = tmp_path / "work1" / "bad.csv"
    work_out2 = tmp_path / "work2" / "good.csv"
    final_out = tmp_path / "output" / "saas_output.csv"
    config_path = tmp_path / "config.yaml"

    _write_csv(mdm_path, ["item_code", "item_name", "item_type"], MDM_ROWS)
    _write_csv(prod_path, ["item_code", "production_qty", "planned_date"], PROD_ROWS)

    # 1番目パイプライン: 存在しないファイルを指定 → 失敗
    # 2番目パイプライン: 有効なファイル → 成功（最後のパイプラインなのでtransform+loadも実行）
    config = {
        "file_defaults": {"encoding": "utf-8", "delimiter": ","},
        "pipelines": [
            {
                "name": "bad_pipeline",
                "inputs": [
                    {"key": "mdm", "path": "/nonexistent/mdm.csv"},
                    {"key": "production", "path": "/nonexistent/prod.csv"},
                ],
                "join": {"key": "item_code", "type": "left"},
                "output": str(work_out1),
            },
            {
                "name": "good_pipeline",
                "inputs": [
                    {"key": "mdm", "path": str(mdm_path)},
                    {"key": "production", "path": str(prod_path)},
                ],
                "join": {"key": "item_code", "type": "left"},
                "output": str(work_out2),
            },
        ],
        "key_normalization": {
            "item_code": {
                "strip_prefix": ["FG-", "W"],
                "pad_left": {"digits": 6, "char": "0"},
                "case_normalize": "upper",
                "on_unknown_prefix": {"action": "warn_and_default"},
            }
        },
        "output": {"path": str(final_out), "encoding": "utf-8", "delimiter": ","},
        "execution": {
            "dry_run": False,
            "log_level": "INFO",
            "log_dir": str(tmp_path / "logs"),
            "clear_work_on_start": False,
        },
    }
    _write_config(config, config_path)

    logger = Logger()
    result = run(config_path, RULES_PATH, logger)

    # エラーが記録されていること
    assert result["status"] == "error"
    assert len(result["errors"]) >= 1

    # 2番目のパイプラインが実行されていること
    info_msgs = [msg for level, msg in logger.records if level == "INFO"]
    assert any("パイプライン開始: good_pipeline" in m for m in info_msgs)

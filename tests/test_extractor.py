"""test_extractor.py — TDD: extractor.py + validator.pyのテスト"""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from src.extractor import extract
from src.logger import Logger
from src.validator import validate

# -----------------------------------------------------------------------
# テスト用CSVデータ
# -----------------------------------------------------------------------
MDM_ROWS = [
    ("FG-000001", "Widget A", "FG"),
    ("W000002", "Widget B", "WIP"),
]
MDM_COLS = ["item_code", "item_name", "item_type"]

PRODUCTION_ROWS = [
    ("FG-000001", 100, "2024-01-01"),
    ("W000002", 200, "2024-01-02"),
]
PRODUCTION_COLS = ["item_code", "production_qty", "planned_date"]


def _write_csv(path: Path, columns: list[str], rows: list[tuple]) -> None:
    df = pl.DataFrame({col: [r[i] for r in rows] for i, col in enumerate(columns)})
    path.parent.mkdir(parents=True, exist_ok=True)
    df.write_csv(path)


def _build_pipeline_config(
    mdm_path: Path,
    production_path: Path,
    output_path: Path,
) -> dict:
    return {
        "name": "test_pipeline",
        "inputs": [
            {"key": "mdm", "path": str(mdm_path)},
            {"key": "production", "path": str(production_path)},
        ],
        "join": {"key": "item_code", "type": "left"},
        "output": str(output_path),
    }


def _build_global_config() -> dict:
    return {
        "key_normalization": {
            "item_code": {
                "strip_prefix": ["FG-", "W"],
                "pad_left": {"digits": 6, "char": "0"},
                "case_normalize": "upper",
                "on_unknown_prefix": {"action": "warn_and_default"},
            }
        },
        "file_defaults": {"encoding": "utf-8", "delimiter": ","},
    }


# -----------------------------------------------------------------------
# テストケース
# -----------------------------------------------------------------------


def test_extract_success(tmp_path: Path) -> None:
    """正常なCSVが結合されてwork/に保存されること"""
    mdm_path = tmp_path / "input" / "mdm.csv"
    prod_path = tmp_path / "input" / "production.csv"
    out_path = tmp_path / "work" / "joined.csv"
    _write_csv(mdm_path, MDM_COLS, MDM_ROWS)
    _write_csv(prod_path, PRODUCTION_COLS, PRODUCTION_ROWS)

    pipeline_config = _build_pipeline_config(mdm_path, prod_path, out_path)
    global_config = _build_global_config()
    logger = Logger()

    result_path = extract(pipeline_config, global_config, logger)

    assert result_path == out_path
    assert out_path.exists()
    df = pl.read_csv(out_path)
    assert len(df) == 2
    assert "item_code_normalized" in df.columns


def test_file_not_found(tmp_path: Path) -> None:
    """存在しないファイルを指定した場合にFileNotFoundErrorが発生すること"""
    missing_path = tmp_path / "nonexistent.csv"
    prod_path = tmp_path / "production.csv"
    out_path = tmp_path / "work" / "joined.csv"
    _write_csv(prod_path, PRODUCTION_COLS, PRODUCTION_ROWS)

    pipeline_config = _build_pipeline_config(missing_path, prod_path, out_path)
    global_config = _build_global_config()
    logger = Logger()

    with pytest.raises(FileNotFoundError) as exc_info:
        extract(pipeline_config, global_config, logger)

    assert "入力ファイルが見つかりません" in str(exc_info.value)


def test_missing_required_column(tmp_path: Path) -> None:
    """必須カラムが欠損している場合にValueErrorが発生すること"""
    # item_nameを除いたMDM（item_typeが欠如）
    bad_mdm_path = tmp_path / "bad_mdm.csv"
    pl.DataFrame({"item_code": ["FG-000001"], "item_name": ["Widget A"]}).write_csv(bad_mdm_path)
    prod_path = tmp_path / "production.csv"
    out_path = tmp_path / "work" / "joined.csv"
    _write_csv(prod_path, PRODUCTION_COLS, PRODUCTION_ROWS)

    pipeline_config = _build_pipeline_config(bad_mdm_path, prod_path, out_path)
    global_config = _build_global_config()
    logger = Logger()

    with pytest.raises(ValueError) as exc_info:
        extract(pipeline_config, global_config, logger)

    assert "必須カラムが見つかりません" in str(exc_info.value)


def test_join_statistics_logged(tmp_path: Path) -> None:
    """結合統計がINFOログに出力されること"""
    mdm_path = tmp_path / "mdm.csv"
    prod_path = tmp_path / "production.csv"
    out_path = tmp_path / "work" / "joined.csv"
    _write_csv(mdm_path, MDM_COLS, MDM_ROWS)
    _write_csv(prod_path, PRODUCTION_COLS, PRODUCTION_ROWS)

    pipeline_config = _build_pipeline_config(mdm_path, prod_path, out_path)
    global_config = _build_global_config()
    logger = Logger()

    extract(pipeline_config, global_config, logger)

    info_messages = [msg for level, msg in logger.records if level == "INFO"]
    assert any("読み込み完了" in m for m in info_messages)
    assert any("結合結果" in m for m in info_messages)


def test_unmatch_records_warned(tmp_path: Path) -> None:
    """アンマッチレコードがある場合にWARNログが出力されること"""
    # MDMに2件、productionに1件（1件アンマッチ）
    mdm_path = tmp_path / "mdm.csv"
    prod_path = tmp_path / "production.csv"
    out_path = tmp_path / "work" / "joined.csv"
    _write_csv(mdm_path, MDM_COLS, MDM_ROWS)
    # productionはFG-000001のみ
    _write_csv(prod_path, PRODUCTION_COLS, [("FG-000001", 100, "2024-01-01")])

    pipeline_config = _build_pipeline_config(mdm_path, prod_path, out_path)
    global_config = _build_global_config()
    logger = Logger()

    extract(pipeline_config, global_config, logger)

    warn_messages = [msg for level, msg in logger.records if level == "WARN"]
    assert any("アンマッチ" in m for m in warn_messages)


def test_dry_run_no_file_written(tmp_path: Path) -> None:
    """dry_run=Trueの場合はwork/にファイルが書き込まれないこと"""
    mdm_path = tmp_path / "mdm.csv"
    prod_path = tmp_path / "production.csv"
    out_path = tmp_path / "work" / "joined.csv"
    _write_csv(mdm_path, MDM_COLS, MDM_ROWS)
    _write_csv(prod_path, PRODUCTION_COLS, PRODUCTION_ROWS)

    pipeline_config = _build_pipeline_config(mdm_path, prod_path, out_path)
    global_config = _build_global_config()
    logger = Logger()

    result = extract(pipeline_config, global_config, logger, dry_run=True)

    assert result is None
    assert not out_path.exists()


# -----------------------------------------------------------------------
# validator.py のテスト
# -----------------------------------------------------------------------


def test_validate_success() -> None:
    """正常なDataFrameはエラーリストが空で返ること"""
    df = pl.DataFrame({
        "item_code": ["FG-000001", "W000002"],
        "item_name": ["Widget A", "Widget B"],
        "item_type": ["FG", "WIP"],
    })
    errors = validate(df, "mdm", Logger())
    assert errors == []


def test_validate_missing_required_column() -> None:
    """必須カラムが欠損している場合にエラーメッセージが返ること"""
    df = pl.DataFrame({
        "item_code": ["FG-000001"],
        "item_name": ["Widget A"],
        # item_type が欠如
    })
    errors = validate(df, "mdm", Logger())
    assert len(errors) > 0
    assert any("必須カラムが見つかりません" in e for e in errors)
    assert any("item_type" in e for e in errors)


def test_validate_empty_item_code() -> None:
    """item_codeに空値がある場合にエラーメッセージが返ること"""
    df = pl.DataFrame({
        "item_code": ["FG-000001", "", None],
        "item_name": ["Widget A", "Widget B", "Widget C"],
        "item_type": ["FG", "WIP", "RAW"],
    })
    errors = validate(df, "mdm", Logger())
    assert len(errors) > 0
    assert any("item_code" in e for e in errors)
    assert any("空の値" in e for e in errors)


def test_validate_non_numeric_qty_warns() -> None:
    """production_qtyに数値変換不可の値があってもエラーではなくWARNであること"""
    df = pl.DataFrame({
        "item_code": ["000001"],
        "production_qty": ["abc"],  # 数値変換不可
        "planned_date": ["2024-01-01"],
    })
    logger = Logger()
    errors = validate(df, "production", logger)
    # エラーにならないこと
    assert errors == []
    # WARNログが出力されていること
    warn_records = [msg for level, msg in logger.records if level == "WARN"]
    assert len(warn_records) == 1
    assert "production_qty" in warn_records[0]

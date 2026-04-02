"""test_transformer.py — TDD: transformer.pyのテスト（実装より先に記述）"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import pytest
import yaml

from src.logger import Logger
from src.transformer import (
    _apply_column_mapping,
    _apply_conditional_mapping,
    _apply_type_conversion,
    transform,
)

RULES_PATH = Path(__file__).parent.parent / "config" / "transform_rules.yaml"

# -----------------------------------------------------------------------
# 共通テスト用config（transform_rules.yamlの各stepと同等）
# -----------------------------------------------------------------------

_STEP1_DATE = {
    "step": 1,
    "type": "type_conversion",
    "rules": [
        {"column": "planned_date", "from": "string", "to": "date", "format": "YYYY-MM-DD"}
    ],
}

_STEP1_INT = {
    "step": 1,
    "type": "type_conversion",
    "rules": [
        {"column": "production_qty", "from": "string", "to": "integer"}
    ],
}

_STEP2 = {
    "step": 2,
    "type": "conditional_mapping",
    "column": "item_type",
    "normalize": "uppercase",
    "rules": [
        {
            "condition": "value == 'FG'",
            "mappings": {"output_category": "FinishedGoods", "planning_flag": "1", "lead_time_factor": "1.0"},
        },
        {
            "condition": "value == 'WIP'",
            "mappings": {"output_category": "WorkInProgress", "planning_flag": "1", "lead_time_factor": "0.5"},
        },
        {
            "condition": "value == 'RAW'",
            "mappings": {"output_category": "RawMaterial", "planning_flag": "0", "lead_time_factor": "0.0"},
        },
        {
            "condition": "default",
            "mappings": {"output_category": "Unknown", "planning_flag": "0", "lead_time_factor": "0.0"},
        },
    ],
}

_STEP3 = {
    "step": 3,
    "type": "column_mapping",
    "rules": [
        {"input": "item_code_normalized", "output": "ItemCode"},
        {"input": "item_name", "output": "ItemName"},
    ],
}


# -----------------------------------------------------------------------
# step1：type_conversion のテスト
# -----------------------------------------------------------------------


def test_type_conversion_date() -> None:
    """日付文字列がdate型に変換されること"""
    df = pl.DataFrame({"planned_date": ["2024-04-01"]})
    result = _apply_type_conversion(df, _STEP1_DATE, Logger())
    assert result["planned_date"][0] == date(2024, 4, 1)


def test_type_conversion_date_empty() -> None:
    """空文字の日付はnullに変換されること"""
    df = pl.DataFrame({"planned_date": [""]})
    result = _apply_type_conversion(df, _STEP1_DATE, Logger())
    assert result["planned_date"].is_null()[0]


def test_type_conversion_integer() -> None:
    """数値文字列がinteger型に変換されること"""
    df = pl.DataFrame({"production_qty": ["100"]})
    result = _apply_type_conversion(df, _STEP1_INT, Logger())
    assert result["production_qty"][0] == 100


def test_type_conversion_integer_empty() -> None:
    """空文字の数値は0に変換されること"""
    df = pl.DataFrame({"production_qty": [""]})
    result = _apply_type_conversion(df, _STEP1_INT, Logger())
    assert result["production_qty"][0] == 0


# -----------------------------------------------------------------------
# step2：conditional_mapping のテスト
# -----------------------------------------------------------------------


def test_conditional_mapping_fg() -> None:
    """FGのマッピングが正しく適用されること"""
    df = pl.DataFrame({"item_type": ["FG"]})
    result = _apply_conditional_mapping(df, _STEP2, Logger())
    assert result["output_category"][0] == "FinishedGoods"
    assert result["planning_flag"][0] == "1"
    assert result["lead_time_factor"][0] == "1.0"


def test_conditional_mapping_wip() -> None:
    """WIPのマッピングが正しく適用されること"""
    df = pl.DataFrame({"item_type": ["WIP"]})
    result = _apply_conditional_mapping(df, _STEP2, Logger())
    assert result["output_category"][0] == "WorkInProgress"
    assert result["lead_time_factor"][0] == "0.5"


def test_conditional_mapping_raw() -> None:
    """RAWのマッピングが正しく適用されること"""
    df = pl.DataFrame({"item_type": ["RAW"]})
    result = _apply_conditional_mapping(df, _STEP2, Logger())
    assert result["output_category"][0] == "RawMaterial"


def test_conditional_mapping_lowercase() -> None:
    """小文字のitem_typeがnormalizeで変換されてマッピングされること"""
    df = pl.DataFrame({"item_type": ["fg"]})
    result = _apply_conditional_mapping(df, _STEP2, Logger())
    assert result["output_category"][0] == "FinishedGoods"


def test_conditional_mapping_default() -> None:
    """想定外のitem_typeはdefaultルールが適用されること"""
    df = pl.DataFrame({"item_type": ["UNKNOWN"]})
    result = _apply_conditional_mapping(df, _STEP2, Logger())
    assert result["output_category"][0] == "Unknown"
    assert result["planning_flag"][0] == "0"


# -----------------------------------------------------------------------
# step3：column_mapping のテスト
# -----------------------------------------------------------------------


def test_column_mapping_renames() -> None:
    """カラム名がSaaS用の名前に変換されること"""
    df = pl.DataFrame({"item_code_normalized": ["000001"], "item_name": ["Widget A"]})
    result = _apply_column_mapping(df, _STEP3, Logger())
    assert "ItemCode" in result.columns
    assert result["ItemCode"][0] == "000001"


def test_column_mapping_excludes_unmapped() -> None:
    """マッピングに含まれないカラムが除外されること"""
    df = pl.DataFrame({
        "item_code_normalized": ["000001"],
        "item_name": ["Widget A"],
        "extra_col": ["should_be_removed"],
    })
    result = _apply_column_mapping(df, _STEP3, Logger())
    assert "extra_col" not in result.columns
    assert set(result.columns) == {"ItemCode", "ItemName"}


def test_column_mapping_missing_column_raises() -> None:
    """存在しないカラムを指定した場合にValueErrorが発生すること"""
    df = pl.DataFrame({"item_code_normalized": ["000001"]})  # item_name が欠如
    with pytest.raises(ValueError) as exc_info:
        _apply_column_mapping(df, _STEP3, Logger())
    assert "カラムマッピングエラー" in str(exc_info.value)
    assert "item_name" in str(exc_info.value)


# -----------------------------------------------------------------------
# 全体パイプラインのテスト
# -----------------------------------------------------------------------


def _make_full_df() -> pl.DataFrame:
    return pl.DataFrame({
        "item_code_normalized": ["000001", "000002", "000003"],
        "item_name": ["Widget A", "Widget B", "Widget C"],
        "item_type": ["FG", "WIP", "RAW"],
        "production_qty": ["100", "200", "300"],
        "planned_date": ["2024-01-01", "2024-02-01", "2024-03-01"],
    })


def test_transform_full_pipeline() -> None:
    """step1→step2→step3が順番に実行されて正しい結果になること"""
    df = _make_full_df()
    logger = Logger()
    result = transform(df, RULES_PATH, logger)

    # 最終カラム構成がstep3 column_mappingの定義通りであること
    assert set(result.columns) == {"ItemCode", "ItemName", "Category", "PlanningFlag", "Quantity", "PlannedDate"}

    # 1行目（FG）の値を検証
    assert result["ItemCode"][0] == "000001"
    assert result["Category"][0] == "FinishedGoods"
    assert result["Quantity"][0] == 100
    assert result["PlannedDate"][0] == date(2024, 1, 1)

    # INFOログが3件（step完了ログ）出力されていること
    info_logs = [msg for level, msg in logger.records if level == "INFO"]
    assert len(info_logs) == 3


def test_transform_unknown_step_type_raises(tmp_path: Path) -> None:
    """未知のstep typeはValueErrorが発生すること"""
    bad_rules = {"transform_pipeline": [{"step": 1, "type": "unknown_type", "rules": []}]}
    rules_path = tmp_path / "bad_rules.yaml"
    rules_path.write_text(yaml.dump(bad_rules, allow_unicode=True), encoding="utf-8")

    df = pl.DataFrame({"col": ["value"]})
    with pytest.raises(ValueError, match="未知のstep type"):
        transform(df, rules_path, Logger())


# -----------------------------------------------------------------------
# YAMLテストケースの自動実行
# -----------------------------------------------------------------------


def load_yaml_test_cases() -> list[dict]:
    """transform_rules.yamlからstep2のテストケースを読み込む"""
    with open(RULES_PATH, encoding="utf-8") as f:
        rules = yaml.safe_load(f)

    test_cases = []
    for step in rules["transform_pipeline"]:
        if step["type"] == "conditional_mapping":
            for rule in step["rules"]:
                for tc in rule.get("test_cases", []):
                    test_cases.append({
                        "step_config": step,
                        "input": tc["input"],
                        "expected": tc["expected"],
                    })
    return test_cases


@pytest.mark.parametrize("case", load_yaml_test_cases())
def test_yaml_test_cases(case: dict) -> None:
    """transform_rules.yamlのテストケースを全て自動実行する"""
    df = pl.DataFrame({"item_type": [case["input"]]})
    logger = Logger()
    result = _apply_conditional_mapping(df, case["step_config"], logger)
    for col, expected_val in case["expected"].items():
        actual = result[col][0]
        assert actual == expected_val, (
            f"input={case['input']!r}, column={col}: expected={expected_val!r}, got={actual!r}"
        )

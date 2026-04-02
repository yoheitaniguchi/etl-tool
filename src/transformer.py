"""transformer.py — transform_rules.yaml stepベース変換パイプラインエンジン"""
from __future__ import annotations

import re
from pathlib import Path

import polars as pl
import yaml

# YAML日付フォーマット → Polars strptimeフォーマットのマッピング
_DATE_FORMAT_MAP: dict[str, str] = {
    "YYYY-MM-DD": "%Y-%m-%d",
    "YYYY/MM/DD": "%Y/%m/%d",
    "DD/MM/YYYY": "%d/%m/%Y",
    "MM/DD/YYYY": "%m/%d/%Y",
}


def transform(
    df: pl.DataFrame,
    rules_path: Path,
    logger,
) -> pl.DataFrame:
    """transform_rules.yamlの定義に従い変換パイプラインを実行する。

    Args:
        df: 変換対象のDataFrame（Extractの出力）
        rules_path: transform_rules.yamlのパス
        logger: ログ出力用インスタンス（src.logger.Logger）

    Returns:
        変換済みDataFrame

    Raises:
        ValueError: 未知のstep typeが定義されている場合
        ValueError: カラムマッピングで存在しないカラムを指定した場合
    """
    with open(rules_path, encoding="utf-8") as f:
        rules = yaml.safe_load(f)

    steps = sorted(rules["transform_pipeline"], key=lambda s: s["step"])

    for step in steps:
        step_type: str = step["type"]
        step_num: int = step["step"]

        if step_type == "type_conversion":
            df = _apply_type_conversion(df, step, logger)
        elif step_type == "conditional_mapping":
            df = _apply_conditional_mapping(df, step, logger)
        elif step_type == "column_mapping":
            df = _apply_column_mapping(df, step, logger)
        else:
            raise ValueError(f"未知のstep typeです: {step_type}")

        logger.info(f"Transform step{step_num} ({step_type}): 完了")

    return df


def _apply_type_conversion(
    df: pl.DataFrame,
    step_config: dict,
    logger,
) -> pl.DataFrame:
    """型変換ルールを適用する。

    対応する型変換:
    - string → date   : format指定に従い日付変換。空文字はnullに変換。
    - string → integer: 数値変換。空文字・nullは0に変換。

    Raises:
        ValueError: 未知の変換typeが指定された場合
    """
    for rule in step_config["rules"]:
        col: str = rule["column"]
        from_type: str = rule["from"]
        to_type: str = rule["to"]

        if from_type == "string" and to_type == "date":
            fmt_yaml = rule.get("format", "YYYY-MM-DD")
            fmt = _DATE_FORMAT_MAP.get(fmt_yaml, fmt_yaml)
            # strict=False: パース不能な値（空文字含む）は null に変換
            df = df.with_columns([
                pl.col(col).str.to_date(format=fmt, strict=False).alias(col)
            ])

        elif from_type == "string" and to_type == "integer":
            # strict=False: 空文字・非数値は null に変換してから 0 で埋める
            df = df.with_columns([
                pl.col(col).cast(pl.Int64, strict=False).fill_null(0).alias(col)
            ])

        else:
            raise ValueError(f"未知の型変換です: {from_type} → {to_type}")

    return df


def _apply_conditional_mapping(
    df: pl.DataFrame,
    step_config: dict,
    logger,
) -> pl.DataFrame:
    """条件分岐ルールを適用して複数の出力カラムを追加する。

    処理の流れ:
    1. normalize設定がある場合はカラムを正規化（uppercase等）
    2. 各conditionを評価して最初にマッチしたmappingsを適用
    3. "default"は必ず最後に評価する
    4. 各mappingsのキーを新しいカラムとしてDataFrameに追加する
    5. マッチしたconditionをDEBUGログに出力する
    """
    col: str = step_config["column"]
    normalize: str | None = step_config.get("normalize")
    rules: list[dict] = step_config["rules"]

    # 正規化: 一時カラムに変換後の値を保持
    if normalize == "uppercase":
        norm_col = f"__norm_{col}"
        df = df.with_columns(
            pl.col(col).str.to_uppercase().alias(norm_col)
        )
    else:
        norm_col = col

    # ルールを non-default / default に分類
    non_default = [r for r in rules if r["condition"] != "default"]
    default_rule = next((r for r in rules if r["condition"] == "default"), None)

    # 全出力マッピングキーを収集（全ルールのmappingsキーの和集合）
    all_keys: set[str] = set()
    for rule in rules:
        all_keys.update(rule["mappings"].keys())

    # 各出力カラムについて when/then チェーンを構築
    for mapping_key in all_keys:
        chain = None
        for rule in non_default:
            cond_val = _parse_condition_value(rule["condition"])
            mapped_val = rule["mappings"].get(mapping_key)
            if mapped_val is None:
                continue
            if chain is None:
                chain = pl.when(pl.col(norm_col) == cond_val).then(pl.lit(str(mapped_val)))
            else:
                chain = chain.when(pl.col(norm_col) == cond_val).then(pl.lit(str(mapped_val)))

        default_val = (
            str(default_rule["mappings"][mapping_key])
            if default_rule and mapping_key in default_rule["mappings"]
            else None
        )

        expr = chain.otherwise(pl.lit(default_val)) if chain is not None else pl.lit(default_val)
        df = df.with_columns(expr.alias(mapping_key))
        logger.debug(f"conditional_mapping: {mapping_key} カラムを追加しました")

    # 一時カラムを削除
    if normalize == "uppercase":
        df = df.drop(norm_col)

    return df


def _apply_column_mapping(
    df: pl.DataFrame,
    step_config: dict,
    logger,
) -> pl.DataFrame:
    """カラム名をSaaS用の出力名に変換する。

    処理の流れ:
    1. rulesのinput→outputのマッピングに従いカラム名を変更
    2. rulesに含まれないカラムは出力DataFrameから除外する
    3. 存在しないinputカラムを指定した場合はValueErrorを発生させる

    Raises:
        ValueError: 存在しないカラムを指定した場合
    """
    rules: list[dict] = step_config["rules"]

    for rule in rules:
        if rule["input"] not in df.columns:
            raise ValueError(
                f"カラムマッピングエラー: カラム '{rule['input']}' が見つかりません"
            )

    return df.select([
        pl.col(rule["input"]).alias(rule["output"])
        for rule in rules
    ])


def _parse_condition_value(condition: str) -> str:
    """'value == 'FG'' のような条件文字列から比較値を抽出する。

    Raises:
        ValueError: サポートされていない条件式の場合
    """
    match = re.match(r"value\s*==\s*'(.+)'", condition)
    if match:
        return match.group(1)
    raise ValueError(f"サポートされていない条件式です: {condition}")

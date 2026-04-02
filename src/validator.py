"""validator.py — DataFrameバリデーションモジュール"""
from __future__ import annotations

import polars as pl

# テーブル別の必須カラム定義
REQUIRED_COLUMNS: dict[str, list[str]] = {
    "mdm": ["item_code", "item_name", "item_type"],
    "production": ["item_code", "production_qty", "planned_date"],
}


def validate(
    df: pl.DataFrame,
    table_key: str,
    logger,
) -> list[str]:
    """DataFrameのバリデーションを実行する。

    チェック1: 必須カラムの存在確認
    チェック2: item_codeの空値チェック
    チェック3: production_qtyの数値チェック（productionテーブルのみ、WARNのみ）

    Args:
        df: バリデーション対象のDataFrame
        table_key: テーブルの種別（"mdm" or "production"）
        logger: ログ出力用インスタンス

    Returns:
        エラーメッセージのリスト（空リストの場合はバリデーション通過）
    """
    errors: list[str] = []
    required = REQUIRED_COLUMNS.get(table_key, [])

    # チェック1: 必須カラムの存在確認
    for col in required:
        if col not in df.columns:
            errors.append(
                f"必須カラムが見つかりません: {table_key} テーブルに '{col}' カラムがありません"
            )

    # 必須カラムが欠けている場合は後続チェックをスキップ
    if errors:
        return errors

    # チェック2: item_codeの空値チェック
    if "item_code" in df.columns:
        empty_count = df.filter(
            pl.col("item_code").is_null()
            | (pl.col("item_code").cast(pl.String).str.len_chars() == 0)
        ).height
        if empty_count > 0:
            errors.append(
                f"データ品質エラー: {table_key} テーブルの item_code に"
                f"空の値が {empty_count}件 含まれています"
            )

    # チェック3: production_qtyの数値チェック（WARNのみ、エラーにしない）
    if table_key == "production" and "production_qty" in df.columns:
        non_numeric_count = df.filter(
            pl.col("production_qty").is_not_null()
            & pl.col("production_qty").cast(pl.Int64, strict=False).is_null()
        ).height
        if non_numeric_count > 0:
            logger.warn(
                f"データ品質警告: production_qty に数値変換できない値が"
                f" {non_numeric_count}件 あります（0に変換されます）"
            )

    return errors

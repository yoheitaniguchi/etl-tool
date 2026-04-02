"""extractor.py — CSV読込・結合・中間ファイル保存モジュール"""
from __future__ import annotations

from pathlib import Path

import polars as pl

from src.normalizer import normalize_item_code
from src.validator import REQUIRED_COLUMNS, validate

# ソースキー → ログ表示名のマッピング
_DISPLAY_NAMES: dict[str, str] = {
    "mdm": "MDM",
    "production": "生産管理",
}


def extract(
    pipeline_config: dict,
    global_config: dict,
    logger,
    dry_run: bool = False,
) -> Path | None:
    """パイプライン定義に従いCSVを読み込み・結合して中間ファイルを保存する。

    Args:
        pipeline_config: config.yamlのpipelinesの1エントリ
        global_config: config.yaml全体
        logger: ログ出力用インスタンス（src.logger.Logger）
        dry_run: Trueの場合はwork/への書き込みを行わない

    Returns:
        中間ファイルのPath（dry_run=Trueの場合はNone）

    Raises:
        FileNotFoundError: 入力ファイルが存在しない場合
        ValueError: バリデーションエラーが発生した場合
    """
    pipeline_name: str = pipeline_config["name"]
    norm_config: dict = global_config["key_normalization"]["item_code"]
    file_encoding: str = global_config.get("file_defaults", {}).get("encoding", "utf-8")

    # -----------------------------------------------------------------------
    # ステップ1: CSVの読み込み
    # -----------------------------------------------------------------------
    dataframes: dict[str, pl.DataFrame] = {}
    for input_def in pipeline_config["inputs"]:
        key: str = input_def["key"]
        path = Path(input_def["path"])
        if not path.exists():
            raise FileNotFoundError(f"入力ファイルが見つかりません: {path}")
        # item_codeは常にStringとして読む（"000001"が整数1に推論されるのを防ぐ）
        dataframes[key] = pl.read_csv(
            path,
            encoding=file_encoding,
            schema_overrides={"item_code": pl.String},
        )

    # -----------------------------------------------------------------------
    # ステップ2: バリデーション
    # -----------------------------------------------------------------------
    for key, df in dataframes.items():
        errors = validate(df, key, logger)
        if errors:
            raise ValueError("\n".join(errors))

    # -----------------------------------------------------------------------
    # ステップ3: item_code正規化
    # -----------------------------------------------------------------------
    for key in dataframes:
        dataframes[key] = normalize_item_code(dataframes[key], norm_config, logger)

    # -----------------------------------------------------------------------
    # ステップ4: テーブル結合（left join on item_code_normalized）
    # -----------------------------------------------------------------------
    join_col = "item_code_normalized"
    join_type: str = pipeline_config.get("join", {}).get("type", "left")

    input_keys = list(dataframes.keys())
    left_key = input_keys[0]
    right_key = input_keys[1]
    left_df = dataframes[left_key]
    right_df = dataframes[right_key]

    # アンマッチ件数: 結合前にitem_code_normalizedの差集合で計算
    # （inner/left等のjoin種別に関係なくWARNを出せるよう結合前に算出）
    left_codes: set[str] = set(left_df[join_col].to_list())
    right_codes: set[str] = set(right_df[join_col].to_list())
    unmatched_count: int = len(left_codes - right_codes)

    result = left_df.join(right_df, on=join_col, how=join_type)

    # -----------------------------------------------------------------------
    # ステップ5: 結合統計のログ出力
    # -----------------------------------------------------------------------
    left_display = _DISPLAY_NAMES.get(left_key, left_key)
    right_display = _DISPLAY_NAMES.get(right_key, right_key)
    logger.info(
        f"{pipeline_name}: {left_display} {len(left_df)}件"
        f" / {right_display} {len(right_df)}件 読み込み完了"
    )
    logger.info(
        f"{pipeline_name}: 結合結果 {len(result)}件 / アンマッチ {unmatched_count}件"
    )

    if unmatched_count > 0:
        logger.warn(
            f"{pipeline_name}: アンマッチレコード {unmatched_count}件"
            f" - {join_col}が一致しないレコードがあります"
        )

    # -----------------------------------------------------------------------
    # ステップ6: 中間ファイル保存
    # -----------------------------------------------------------------------
    if dry_run:
        logger.info(f"[DRY-RUN] 中間ファイル出力をスキップしました: {pipeline_config['output']}")
        return None

    output_path = Path(pipeline_config["output"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_csv(output_path)
    return output_path

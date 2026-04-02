"""normalizer.py — item_code正規化モジュール"""
from __future__ import annotations

import polars as pl

_REQUIRED_CONFIG_KEYS = {"strip_prefix", "pad_left", "on_unknown_prefix"}


def normalize_item_code(
    df: pl.DataFrame,
    config: dict,
    logger,
) -> pl.DataFrame:
    """item_codeを正規化してitem_code_normalizedカラムを追加して返す。

    Args:
        df: 正規化対象のDataFrame
        config: config.yamlのkey_normalization.item_codeセクション
        logger: ログ出力用インスタンス（src.logger.Logger）

    Returns:
        item_code_normalizedカラムが追加されたDataFrame
        （元のitem_codeカラムは残す）

    Raises:
        ValueError: configに必須キーが不足している場合
        ValueError: on_unknown_prefix.action="error" かつ想定外プレフィックスを検出した場合
    """
    missing_keys = _REQUIRED_CONFIG_KEYS - config.keys()
    if missing_keys:
        raise ValueError(f"configに必須キーが不足しています: {missing_keys}")

    strip_prefixes: list[str] = config["strip_prefix"]
    pad_digits: int = config["pad_left"]["digits"]
    pad_char: str = config["pad_left"]["char"]
    case_normalize: str | None = config.get("case_normalize")
    on_unknown_action: str = config["on_unknown_prefix"]["action"]

    normalized: list[str] = []

    for original_code in df["item_code"].to_list():
        code: str = original_code

        # ステップ1: 大文字変換
        if case_normalize == "upper":
            code = code.upper()

        # ステップ2: プレフィックス除去
        matched = False
        for prefix in strip_prefixes:
            if code.startswith(prefix):
                code = code[len(prefix):]
                matched = True
                break

        # ステップ3: 想定外プレフィックス処理
        # 先頭文字が非数字のコードを「想定外プレフィックスあり」とみなす
        if not matched and code and not code[0].isdigit():
            if on_unknown_action == "warn_and_default":
                logger.warn(f"想定外のitem_codeプレフィックスを検出しました: {original_code}")
            elif on_unknown_action == "error":
                raise ValueError(
                    f"想定外のitem_codeプレフィックスです: {original_code}"
                )

        # ステップ4: ゼロ埋め
        normalized.append(code.rjust(pad_digits, pad_char))

    return df.with_columns(pl.Series("item_code_normalized", normalized))

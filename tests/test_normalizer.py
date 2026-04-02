"""test_normalizer.py — TDD: normalizer.pyのテスト（実装より先に記述）"""
from __future__ import annotations

import polars as pl
import pytest

from src.logger import Logger
from src.normalizer import normalize_item_code

# テスト共通のconfig（config.yamlのkey_normalization.item_codeセクションに相当）
BASE_CONFIG = {
    "strip_prefix": ["FG-", "W"],
    "pad_left": {"digits": 6, "char": "0"},
    "case_normalize": "upper",
    "on_unknown_prefix": {"action": "warn_and_default"},
}


def _make_df(codes: list[str]) -> pl.DataFrame:
    return pl.DataFrame({"item_code": codes})


def test_fg_prefix_removal() -> None:
    """FG-プレフィックスが除去されて6桁にゼロ埋めされること"""
    df = _make_df(["FG-001234"])
    logger = Logger()
    result = normalize_item_code(df, BASE_CONFIG, logger)
    assert result["item_code_normalized"][0] == "001234"


def test_w_prefix_removal() -> None:
    """Wプレフィックスが除去されて6桁にゼロ埋めされること"""
    df = _make_df(["W001234"])
    logger = Logger()
    result = normalize_item_code(df, BASE_CONFIG, logger)
    assert result["item_code_normalized"][0] == "001234"


def test_no_prefix() -> None:
    """プレフィックスなしの場合はゼロ埋めのみ（警告なし）"""
    df = _make_df(["001234"])
    logger = Logger()
    result = normalize_item_code(df, BASE_CONFIG, logger)
    assert result["item_code_normalized"][0] == "001234"
    warn_records = [r for r in logger.records if r[0] == "WARN"]
    assert len(warn_records) == 0


def test_short_code_padding() -> None:
    """桁数が足りない場合はゼロ埋めされること"""
    df = _make_df(["123"])
    logger = Logger()
    result = normalize_item_code(df, BASE_CONFIG, logger)
    assert result["item_code_normalized"][0] == "000123"


def test_lowercase_normalized() -> None:
    """小文字のプレフィックスもcase_normalize=upperで正規化されること"""
    df = _make_df(["fg-001234"])
    logger = Logger()
    result = normalize_item_code(df, BASE_CONFIG, logger)
    assert result["item_code_normalized"][0] == "001234"


def test_unknown_prefix_warn_and_default() -> None:
    """想定外プレフィックスはWARNログを出してそのまま使うこと"""
    # "X99999" はどのプレフィックスにも一致しない（先頭が非数字）
    df = _make_df(["X99999"])
    logger = Logger()
    result = normalize_item_code(df, BASE_CONFIG, logger)
    # プレフィックス除去なし・ゼロ埋め（既に6桁なので変化なし）
    assert result["item_code_normalized"][0] == "X99999"
    # WARNログが出力されていること
    warn_records = [r for r in logger.records if r[0] == "WARN"]
    assert len(warn_records) == 1


def test_unknown_prefix_error_action() -> None:
    """on_unknown_prefix.action=errorの場合はValueErrorが発生すること"""
    config = {**BASE_CONFIG, "on_unknown_prefix": {"action": "error"}}
    df = _make_df(["X99999"])
    logger = Logger()
    with pytest.raises(ValueError):
        normalize_item_code(df, config, logger)


def test_original_item_code_preserved() -> None:
    """元のitem_codeカラムが残っていること"""
    df = _make_df(["FG-001234"])
    logger = Logger()
    result = normalize_item_code(df, BASE_CONFIG, logger)
    assert "item_code" in result.columns
    assert "item_code_normalized" in result.columns
    assert result["item_code"][0] == "FG-001234"


def test_missing_config_key_raises() -> None:
    """configに必須キーが不足している場合はValueErrorが発生すること"""
    incomplete_config = {"strip_prefix": ["FG-"]}  # pad_left, on_unknown_prefix が欠如
    df = _make_df(["FG-001234"])
    logger = Logger()
    with pytest.raises(ValueError, match="必須キー"):
        normalize_item_code(df, incomplete_config, logger)


def test_multiple_rows() -> None:
    """複数行のDataFrameが正しく処理されること"""
    df = _make_df(["FG-000001", "W000002", "000003"])
    logger = Logger()
    result = normalize_item_code(df, BASE_CONFIG, logger)
    normalized = result["item_code_normalized"].to_list()
    assert normalized == ["000001", "000002", "000003"]

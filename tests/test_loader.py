"""test_loader.py — TDD: loader.pyのテスト（実装より先に記述）"""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from src.loader import load
from src.logger import Logger


def _make_df() -> pl.DataFrame:
    return pl.DataFrame({
        "ItemCode": ["000001", "000002"],
        "ItemName": ["製品A", "製品B"],
        "Quantity": [100, 200],
    })


def test_load_writes_csv(tmp_path: Path) -> None:
    """DataFrameがCSVとして出力されること"""
    out = tmp_path / "output.csv"
    config = {"path": str(out), "encoding": "utf-8", "delimiter": ","}
    result = load(_make_df(), config, Logger())

    assert result == out
    assert out.exists()
    # infer_schema_length=0 で全カラムをStringとして読み込み（000001の数値推論を防ぐ）
    df = pl.read_csv(out, infer_schema_length=0)
    assert df["ItemCode"][0] == "000001"
    assert len(df) == 2


def test_load_dry_run_no_file(tmp_path: Path) -> None:
    """dry_run=TrueのときファイルがOutputされないこと"""
    out = tmp_path / "output.csv"
    config = {"path": str(out), "encoding": "utf-8", "delimiter": ","}
    logger = Logger()
    result = load(_make_df(), config, logger, dry_run=True)

    assert result is None
    assert not out.exists()
    info_msgs = [msg for level, msg in logger.records if level == "INFO"]
    assert any("DRY-RUN" in m for m in info_msgs)
    assert any("スキップ" in m for m in info_msgs)


def test_load_creates_output_dir(tmp_path: Path) -> None:
    """出力先フォルダが存在しない場合に作成されること"""
    out = tmp_path / "new_subdir" / "nested" / "output.csv"
    config = {"path": str(out), "encoding": "utf-8", "delimiter": ","}
    result = load(_make_df(), config, Logger())

    assert out.parent.exists()
    assert result == out


def test_load_encoding_utf8_sig(tmp_path: Path) -> None:
    """utf-8-sigエンコーディングで出力されること（BOM付き）"""
    out = tmp_path / "output.csv"
    config = {"path": str(out), "encoding": "utf-8-sig", "delimiter": ","}
    load(_make_df(), config, Logger())

    raw = out.read_bytes()
    assert raw[:3] == b"\xef\xbb\xbf", "BOMが付いていません"


def test_load_info_log_on_success(tmp_path: Path) -> None:
    """出力完了のINFOログが出力されること"""
    out = tmp_path / "output.csv"
    config = {"path": str(out), "encoding": "utf-8", "delimiter": ","}
    logger = Logger()
    load(_make_df(), config, logger)

    info_msgs = [msg for level, msg in logger.records if level == "INFO"]
    assert any("出力完了" in m for m in info_msgs)

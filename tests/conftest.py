"""conftest.py — pytest共通フィクスチャ定義"""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from src.logger import Logger
from src.normalizer import normalize_item_code

_NORM_CONFIG = {
    "strip_prefix": ["FG-", "W"],
    "pad_left": {"digits": 6, "char": "0"},
    "case_normalize": "upper",
    "on_unknown_prefix": {"action": "warn_and_default"},
}


@pytest.fixture
def sample_mdm_df() -> pl.DataFrame:
    """テスト用MDMのサンプルDataFrame（FG/WIP/RAW各2件）"""
    return pl.DataFrame({
        "item_code": ["FG-000001", "FG-000002", "W000003", "W000004", "000005", "000006"],
        "item_name": ["製品A", "製品B", "仕掛品C", "仕掛品D", "原材料E", "原材料F"],
        "item_type": ["FG", "FG", "WIP", "WIP", "RAW", "RAW"],
    })


@pytest.fixture
def sample_production_df() -> pl.DataFrame:
    """テスト用生産管理のサンプルDataFrame"""
    return pl.DataFrame({
        "item_code": ["000001", "000002", "000003", "000004", "000005", "000006"],
        "production_qty": ["100", "200", "150", "300", "500", "600"],
        "planned_date": [
            "2024-04-01", "2024-04-02", "2024-04-03",
            "2024-04-04", "2024-04-05", "2024-04-06",
        ],
    })


@pytest.fixture
def sample_joined_df(
    sample_mdm_df: pl.DataFrame,
    sample_production_df: pl.DataFrame,
) -> pl.DataFrame:
    """正規化・結合済みのサンプルDataFrame（normalizer → extractor の処理を再現）"""
    logger = Logger()
    mdm_norm = normalize_item_code(sample_mdm_df, _NORM_CONFIG, logger)
    prod_norm = normalize_item_code(sample_production_df, _NORM_CONFIG, logger)
    return mdm_norm.join(prod_norm, on="item_code_normalized", how="left")


@pytest.fixture(autouse=True)
def cleanup_work_folder() -> None:  # type: ignore[return]
    """テスト後にwork/フォルダのテスト用ファイルをクリーンアップ"""
    yield
    work_dir = Path("work")
    if work_dir.exists():
        for f in work_dir.glob("test_*.csv"):
            f.unlink()


@pytest.fixture
def config() -> dict:
    """テスト用のconfig辞書"""
    return {
        "file_defaults": {"encoding": "utf-8", "delimiter": ","},
        "key_normalization": {
            "item_code": _NORM_CONFIG,
        },
        "output": {
            "path": "output/test_output.csv",
            "encoding": "utf-8-sig",
            "delimiter": ",",
        },
        "execution": {
            "dry_run": False,
            "log_level": "INFO",
            "log_dir": "logs",
            "clear_work_on_start": True,
        },
    }

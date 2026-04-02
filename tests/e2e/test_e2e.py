"""test_e2e.py — ETLパイプライン全体のE2Eテスト"""
from __future__ import annotations

import time
from pathlib import Path

import polars as pl
import pytest
import yaml

from src.logger import Logger
from src.pipeline_runner import run

# -----------------------------------------------------------------------
# 定数
# -----------------------------------------------------------------------

_E2E_DIR = Path(__file__).parent
_INPUT_DIR = _E2E_DIR / "input"
_EXPECTED_DIR = _E2E_DIR / "expected"
_RULES_PATH = Path(__file__).parent.parent.parent / "config" / "transform_rules.yaml"

_NORM_CONFIG = {
    "strip_prefix": ["FG-", "W"],
    "pad_left": {"digits": 6, "char": "0"},
    "case_normalize": "upper",
    "on_unknown_prefix": {"action": "warn_and_default"},
}


# -----------------------------------------------------------------------
# 差分検証ユーティリティ
# -----------------------------------------------------------------------


def assert_csv_equal(actual_path: Path, expected_path: Path) -> None:
    """2つのCSVファイルの内容が一致することを確認する。

    差分がある場合は差分件数・カラム・内容（最大5件）を含むAssertionErrorを発生させる。

    Args:
        actual_path: 実際に出力されたCSVのパス
        expected_path: 期待値CSVのパス
    """
    # infer_schema_length=0 で全カラムをStringとして読み込み（型推論差異を排除）
    actual = pl.read_csv(actual_path, infer_schema_length=0)
    expected = pl.read_csv(expected_path, infer_schema_length=0)

    # カラム構成チェック
    assert set(actual.columns) == set(expected.columns), (
        f"カラム構成が異なります\n実際: {actual.columns}\n期待: {expected.columns}"
    )

    # 件数チェック
    assert len(actual) == len(expected), (
        f"件数が異なります: 実際={len(actual)}件, 期待={len(expected)}件"
    )

    # データ内容チェック（ItemCodeでソートして比較）
    actual_sorted = actual.sort("ItemCode")
    expected_sorted = expected.sort("ItemCode")

    diff = actual_sorted.filter(
        pl.any_horizontal(
            pl.col(c) != expected_sorted[c]
            for c in expected.columns
        )
    )

    assert len(diff) == 0, (
        f"データの差分が{len(diff)}件あります:\n{diff.head(5)}"
    )


# -----------------------------------------------------------------------
# テスト用パイプラインconfig生成ヘルパー
# -----------------------------------------------------------------------


def _make_smoke_config(
    tmp_path: Path,
    *,
    mdm_path: Path | None = None,
    prod_path: Path | None = None,
    join_type: str = "inner",
    dry_run: bool = False,
) -> tuple[Path, Path]:
    """スモークテスト用のconfig.yamlを tmp_path に作成して (config_path, output_path) を返す。"""
    mdm = mdm_path or _INPUT_DIR / "mdm_smoke.csv"
    prod = prod_path or _INPUT_DIR / "production_smoke.csv"
    work_out = tmp_path / "work" / "joined.csv"
    final_out = tmp_path / "output" / "saas_output.csv"

    config = {
        "file_defaults": {"encoding": "utf-8", "delimiter": ","},
        "pipelines": [{
            "name": "smoke_pipeline",
            "inputs": [
                {"key": "mdm", "path": str(mdm)},
                {"key": "production", "path": str(prod)},
            ],
            "join": {"key": "item_code", "type": join_type},
            "output": str(work_out),
        }],
        "key_normalization": {"item_code": _NORM_CONFIG},
        "output": {
            "path": str(final_out),
            "encoding": "utf-8",
            "delimiter": ",",
        },
        "execution": {
            "dry_run": dry_run,
            "log_level": "INFO",
            "log_dir": str(tmp_path / "logs"),
            "clear_work_on_start": False,
        },
    }
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        yaml.dump(config, allow_unicode=True), encoding="utf-8"
    )
    return config_path, final_out


# -----------------------------------------------------------------------
# テスト1：スモークE2Eテスト
# -----------------------------------------------------------------------


def test_smoke_e2e(tmp_path: Path, monkeypatch) -> None:
    """スモーク用データで全パイプラインが正常実行され期待値CSVと差分ゼロになること。

    検証内容：
    1. パイプラインが正常終了すること（status="success"）
    2. 出力CSVが生成されること
    3. 出力CSVのカラム構成が期待値と一致すること
    4. 出力CSVのデータ内容が期待値と一致すること（差分ゼロ）
    5. WARNログにアンマッチレコードが記録されること（X999999）
    """
    config_path, final_out = _make_smoke_config(tmp_path)
    expected_path = _EXPECTED_DIR / "saas_expected_smoke.csv"

    logger = Logger()
    result = run(config_path, _RULES_PATH, logger)

    # 1. 正常終了
    assert result["status"] == "success", f"errors: {result['errors']}"
    # 2. 出力CSVが生成
    assert final_out.exists()
    # 3. & 4. カラム構成とデータ内容が期待値と一致
    assert_csv_equal(final_out, expected_path)
    # 5. X999999のアンマッチWARNが記録
    warn_msgs = [msg for level, msg in logger.records if level == "WARN"]
    assert any("アンマッチ" in m for m in warn_msgs), (
        f"アンマッチWARNが見つかりません。WARNログ: {warn_msgs}"
    )


# -----------------------------------------------------------------------
# テスト2：差分検出テスト
# -----------------------------------------------------------------------


def test_e2e_detects_diff(tmp_path: Path) -> None:
    """期待値と異なるデータが出力された場合に差分を検出できることを確認する。"""
    # item_typeを意図的に変更したMDMを作成
    bad_mdm_path = tmp_path / "bad_mdm.csv"
    pl.DataFrame({
        "item_code": ["FG-000001", "FG-000002", "W000003", "W000004", "000005", "000006"],
        "item_name": ["製品A", "製品B", "仕掛品C", "仕掛品D", "原材料E", "原材料F"],
        "item_type": ["WIP", "FG", "WIP", "WIP", "RAW", "RAW"],  # 1行目を意図的にWIPに変更
    }).write_csv(bad_mdm_path)

    config_path, final_out = _make_smoke_config(tmp_path, mdm_path=bad_mdm_path)
    run(config_path, _RULES_PATH, Logger())

    expected_path = _EXPECTED_DIR / "saas_expected_smoke.csv"

    # 差分が検出されること（AssertionErrorが発生すること）
    with pytest.raises(AssertionError) as exc_info:
        assert_csv_equal(final_out, expected_path)
    assert "差分" in str(exc_info.value)


# -----------------------------------------------------------------------
# テスト3：異常系E2Eテスト
# -----------------------------------------------------------------------


def test_e2e_missing_input_file(tmp_path: Path) -> None:
    """入力ファイルが存在しない場合に適切なエラーで終了すること"""
    config_path, _ = _make_smoke_config(
        tmp_path,
        mdm_path=tmp_path / "nonexistent_mdm.csv",
    )

    result = run(config_path, _RULES_PATH, Logger())

    assert result["status"] == "error"
    assert len(result["errors"]) > 0
    # 日本語エラーメッセージが含まれること
    assert any("入力ファイルが見つかりません" in e for e in result["errors"])


def test_e2e_dry_run(tmp_path: Path) -> None:
    """dry_run=Trueの場合に出力ファイルが生成されないことを確認する。

    検証内容：
    1. パイプラインが正常終了すること
    2. output/フォルダにファイルが生成されていないこと
    3. work/フォルダにファイルが生成されていないこと
    4. ログにDRY-RUNの表記があること
    """
    config_path, final_out = _make_smoke_config(tmp_path)
    work_out = tmp_path / "work" / "joined.csv"

    logger = Logger()
    result = run(config_path, _RULES_PATH, logger, dry_run=True)

    # 1. 正常終了
    assert result["status"] == "success"
    # 2. 出力CSVが生成されていないこと
    assert not final_out.exists()
    # 3. 中間ファイルが生成されていないこと
    assert not work_out.exists()
    # 4. DRY-RUNログが出力されていること
    all_msgs = [msg for _, msg in logger.records]
    assert any("DRY-RUN" in m for m in all_msgs)


def test_e2e_invalid_format(tmp_path: Path) -> None:
    """必須カラムが欠損したCSVを入力した場合に適切なエラーで終了すること"""
    # item_typeカラムを除いたMDMを作成
    bad_mdm_path = tmp_path / "bad_format_mdm.csv"
    pl.DataFrame({
        "item_code": ["FG-000001"],
        "item_name": ["製品A"],
        # item_type が欠如
    }).write_csv(bad_mdm_path)

    config_path, _ = _make_smoke_config(tmp_path, mdm_path=bad_mdm_path)
    result = run(config_path, _RULES_PATH, Logger())

    assert result["status"] == "error"
    assert any("必須カラム" in e for e in result["errors"])


# -----------------------------------------------------------------------
# テスト4：パフォーマンステスト
# -----------------------------------------------------------------------


def test_e2e_performance(tmp_path: Path) -> None:
    """フルスケールデータ（5,000件+10,000件）で3秒以内に処理が完了すること。

    フルスケールCSVが存在しない場合はスキップする。
    """
    mdm_full = _INPUT_DIR / "mdm_full.csv"
    prod_full = _INPUT_DIR / "production_full.csv"

    if not mdm_full.exists() or not prod_full.exists():
        pytest.skip("フルスケールテストデータが存在しません")

    config_path, _ = _make_smoke_config(
        tmp_path, mdm_path=mdm_full, prod_path=prod_full
    )

    start = time.time()
    result = run(config_path, _RULES_PATH, Logger())
    elapsed = time.time() - start

    assert result["status"] == "success", f"errors: {result['errors']}"
    assert elapsed < 3.0, f"処理時間が3秒を超えました: {elapsed:.2f}秒"

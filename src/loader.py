"""loader.py — 最終CSV出力モジュール"""
from __future__ import annotations

import io
from pathlib import Path

import polars as pl

_BOM = b"\xef\xbb\xbf"


def load(
    df: pl.DataFrame,
    output_config: dict,
    logger,
    dry_run: bool = False,
) -> Path | None:
    """変換済みDataFrameをCSVとして出力する。

    Args:
        df: 出力対象のDataFrame（Transformの出力）
        output_config: config.yamlのoutputセクション
        logger: ログ出力用インスタンス
        dry_run: Trueの場合はファイルを書き込まずログのみ

    Returns:
        出力ファイルのPath（dry_run=Trueの場合はNone）

    Raises:
        IOError: ファイル書き込みに失敗した場合
    """
    output_path = Path(output_config["path"])
    encoding: str = output_config.get("encoding", "utf-8")
    delimiter: str = output_config.get("delimiter", ",")
    n = len(df)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    if dry_run:
        logger.info(f"[DRY-RUN] 出力をスキップしました: {output_path} ({n}件)")
        return None

    try:
        buf = io.BytesIO()
        df.write_csv(buf, separator=delimiter)
        content = buf.getvalue()
        if encoding == "utf-8-sig":
            content = _BOM + content
        output_path.write_bytes(content)
    except Exception as e:
        msg = f"出力ファイルの書き込みに失敗しました: {output_path} - {e}"
        logger.error(msg)
        raise IOError(msg) from e

    logger.info(f"出力完了: {output_path} ({n}件)")
    return output_path

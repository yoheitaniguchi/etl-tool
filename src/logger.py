"""logger.py — 統一ログ出力モジュール"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Literal

LogLevel = Literal["DEBUG", "INFO", "WARN", "ERROR"]

_LEVEL_ORDER: dict[str, int] = {"DEBUG": 0, "INFO": 1, "WARN": 2, "ERROR": 3}

# Python logging の WARNING を WARN と表示するために名前を上書き
logging.addLevelName(logging.WARNING, "WARN")

_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class ETLLogger:
    """本番用ロガー。Python標準のloggingモジュールを使用。

    コンソール（StreamHandler）とログファイル（FileHandler）に同時出力する。
    ログファイルは日付ごとに logs/etl_YYYYMMDD.log として作成する。
    """

    def __init__(
        self,
        log_dir: Path,
        log_level: str = "INFO",
    ) -> None:
        log_dir = Path(log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)

        log_file = log_dir / f"etl_{datetime.now().strftime('%Y%m%d')}.log"

        # ロガー名をファイルパスから一意に決定（多重設定を防ぐ）
        logger_name = f"etl.{log_file.stem}"
        self._logger = logging.getLogger(logger_name)
        self._logger.setLevel(logging.DEBUG)

        # ハンドラの重複追加を防ぐ
        if not self._logger.handlers:
            formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

            stream_handler = logging.StreamHandler()
            stream_handler.setFormatter(formatter)

            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setFormatter(formatter)

            self._logger.addHandler(stream_handler)
            self._logger.addHandler(file_handler)

        # ログレベルの文字列 → logging の定数に変換（WARN は WARNING として扱う）
        level_name = "WARNING" if log_level.upper() == "WARN" else log_level.upper()
        numeric_level = getattr(logging, level_name, logging.INFO)
        for handler in self._logger.handlers:
            handler.setLevel(numeric_level)

    def debug(self, message: str) -> None:
        """DEBUGレベルのログを出力する。"""
        self._logger.debug(message)

    def info(self, message: str) -> None:
        """INFOレベルのログを出力する。"""
        self._logger.info(message)

    def warn(self, message: str) -> None:
        """WARNレベルのログを出力する。"""
        self._logger.warning(message)

    def error(self, message: str) -> None:
        """ERRORレベルのログを出力する。"""
        self._logger.error(message)

    def start_timer(self) -> float:
        """処理時間計測を開始する。開始時刻（UNIX時間）を返す。"""
        return time.time()

    def end_timer(self, start_time: float, label: str) -> None:
        """処理時間を計測してINFOログに出力する。"""
        elapsed = time.time() - start_time
        self.info(f"{label}: {elapsed:.2f}秒")


class Logger:
    """テスト用インメモリロガー。

    records属性に全ログエントリを (level, message) タプルで蓄積するため、
    テストからログ出力を検証できる。本番では ETLLogger を使うこと。
    """

    def __init__(
        self,
        level: LogLevel = "INFO",
        log_file: Path | None = None,
    ) -> None:
        self._min_level: int = _LEVEL_ORDER.get(level, 1)
        self._log_file: Path | None = log_file
        self.records: list[tuple[str, str]] = []

    def _emit(self, level: str, message: str) -> None:
        if _LEVEL_ORDER.get(level, 0) < self._min_level:
            return
        self.records.append((level, message))
        ts = datetime.now().strftime(_DATE_FORMAT)
        line = f"{ts} [{level}] {message}"
        print(line)
        if self._log_file is not None:
            with self._log_file.open("a", encoding="utf-8") as fh:
                fh.write(f"{line}\n")

    def debug(self, message: str) -> None:
        """DEBUGレベルのログを出力する。"""
        self._emit("DEBUG", message)

    def info(self, message: str) -> None:
        """INFOレベルのログを出力する。"""
        self._emit("INFO", message)

    def warn(self, message: str) -> None:
        """WARNレベルのログを出力する。"""
        self._emit("WARN", message)

    def error(self, message: str) -> None:
        """ERRORレベルのログを出力する。"""
        self._emit("ERROR", message)

    def start_timer(self) -> float:
        """処理時間計測を開始する。開始時刻（UNIX時間）を返す。"""
        return time.time()

    def end_timer(self, start_time: float, label: str) -> None:
        """処理時間を計測してINFOログに出力する。"""
        elapsed = time.time() - start_time
        self.info(f"{label}: {elapsed:.2f}秒")

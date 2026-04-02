FROM python:3.12-slim

WORKDIR /app

# 依存ライブラリのインストール
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ソースコードのコピー
COPY src/ ./src/
COPY config/ ./config/

# 入出力・作業フォルダの作成
RUN mkdir -p input output work logs

ENTRYPOINT ["python", "src/main.py"]

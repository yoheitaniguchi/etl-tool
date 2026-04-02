# ETLツール 操作マニュアル

## IT担当者の操作範囲

| 操作する場所 | 目的 |
|---|---|
| `config/transform_rules.yaml` | 変換ルールの追加・修正 |
| `config/config.yaml` | ファイルパスの設定変更 |
| `input/` | 入力CSVの配置 |
| `output/` | 出力CSVの取得・確認 |

**以下は触らないでください（内製チームが管理）**

- `src/`（コード）
- `tests/`（テストコード）
- `Dockerfile`
- `docker-compose.yml`

---

## 起動前の準備

1. `input/` フォルダに以下のCSVを配置する
   - `mdm.csv`（MDMのエクスポートデータ）
   - `production.csv`（生産管理システムのエクスポートデータ）

2. `config/config.yaml` のファイルパスが正しいことを確認する

---

## ツールの実行方法

### 通常実行

```bash
docker compose run etl-tool
```

実行後、`output/saas_output.csv` に結果が出力されます。

### ドライランモード（確認用・ファイルへの書き込みなし）

```bash
docker compose run etl-tool --dry-run
```

データの変換内容を確認したい場合に使います。
`output/` には何も書き込まれません。

---

## ログの確認

実行後のログは `logs/` フォルダに保存されます。

```bash
# 最新のログファイルを確認
ls logs/
cat logs/etl_YYYYMMDD.log
```

---

## よくあるエラーと対処法

| エラーメッセージ | 原因 | 対処法 |
|---|---|---|
| 入力ファイルが見つかりません: input/mdm.csv | input/にmdm.csvが配置されていない | mdm.csvをinput/フォルダに配置してください |
| 入力ファイルが見つかりません: input/production.csv | input/にproduction.csvが配置されていない | production.csvをinput/フォルダに配置してください |
| 必須カラムが見つかりません: mdm テーブルに 'item_code' カラムがありません | CSVのカラム名が想定と異なる | CSVのヘッダー行を確認してください |
| カラムマッピングエラー: カラム 'XXX' が見つかりません | transform_rules.yamlのcolumn_mappingに存在しないカラムが指定されている | transform_rules.yamlのcolumn_mappingを確認してください |

---

## 変換ルールの追加方法

`config/transform_rules.yaml` のstep2（conditional_mapping）に
新しい品目タイプのルールを追加できます。

**追加例（新しい品目タイプ "SFG" を追加する場合）**

```yaml
- condition: "value == 'SFG'"
  mappings:
    output_category:  "SemiFinished"
    planning_flag:    "1"
    lead_time_factor: "0.8"
  test_cases:
    - input: "SFG"
      expected:
        output_category: "SemiFinished"
```

ルールを追加したら、ドライランで動作を確認してください。

---

## お問い合わせ

ツールの動作に関するご質問は内製チームまでご連絡ください。

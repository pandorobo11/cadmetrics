# cadmetrics

`cadmetrics` は、空力や抵抗の検討に向けて CAD モデルを計測するためのツールです。STL ファイルまたは STEP ファイルを読み込むと、モデルの体積、表面積、ベース面積（後端の平らな面の面積）、および任意の方向からの投影面積を計算します。角度の範囲を指定したスイープにも対応しています。

デスクトップ GUI、コマンドラインツール（CLI）、Python ライブラリの 3 通りの使い方ができ、どれを使っても同じ結果が得られます。

![衛星 STEP モデルのスイープを表示する cadmetrics GUI](docs/assets/gui-main.png)

## 主な機能

- STL（ASCII・バイナリ）および STEP（`.step`、`.stp`）ファイルの読み込み
- 体積、表面積、ベース面積、モデルの範囲（バウンディングボックス）の計算
- 任意の方向から見た投影面積（シルエットの面積）と、シルエットの中心の計算。重なった部分は 1 回だけ数えます
- 迎角（alpha） / 横滑り角（beta）、またはロール / ピッチの範囲指定によるスイープ
- エリアルール（面積法則）の検討に向けた断面積分布の計算（マッハ面に対応、理想的な Sears-Haack 体と比較した造波抵抗の推定を含む）
- 複数ファイルを 1 つのモデルとして扱う機能と、STEP コンポーネントの選択・除外・差し引き
- インタラクティブな 3D ビューとグラフによるモデル・結果の表示
- 使用した設定や cadmetrics のバージョンを含めた CSV 形式での結果保存

## インストール

cadmetrics には Python 3.12〜3.14 が必要です。macOS で GUI を使うには、macOS 14.4 以降も必要です。

cadmetrics は PyPI ではなく GitHub で配布しています。[Releases](../../releases) から最新版の `.whl` ファイルをダウンロードし、保存したフォルダで次のコマンドを実行してください。`X.Y.Z` はファイル名のバージョンに置き換えます。

```bash
pip install "./cadmetrics-X.Y.Z-py3-none-any.whl[step,gui]"
```

これで STEP 対応と GUI の両方がインストールされます。必要な機能だけを入れる場合は、角括弧の部分を変えます。

| ファイル名の後ろ | インストールされる内容 |
|---|---|
| なし | CLI と Python API（STL ファイルのみ対応） |
| `[step]` | STEP ファイル対応を追加 |
| `[gui]` | GUI を追加 |
| `[all]` | すべて（`[step,gui]` と同じ） |

更新するときは、新しい `.whl` ファイルをダウンロードして同じコマンドを実行します。

## クイックスタート

付属のサンプルモデルを使った手順は[はじめに](docs/getting-started.rst)を参照してください。すぐに試す場合は次の方法を使えます。

- **GUI**: `cadmetrics-gui` を起動してモデルを開き（サンプルを試すには `File` > `Open Sample…`）、角度を設定して `Run Sweep`（計算の実行）をクリックします。
- **CLI**:

  ```bash
  cadmetrics measure model.step
  cadmetrics sweep model.step --alpha 0:90:5 --beta -10:10:5 --out sweep.csv
  cadmetrics sections model.step --mach 1.6 --out sections.csv
  ```

- **Python**:

  ```python
  from cadmetrics import measure, project, sweep

  metrics = measure("model.step")
  row = project("model.step", attitude="alpha-beta", alpha_deg=10)
  rows = sweep("model.step", attitude="alpha-beta", alpha_deg="0:90:5", beta_deg="-10:10:5")
  ```

## 始める前に

- cadmetrics の座標軸は **X が後方、Y が右、Z が上** です。モデルの軸が異なる場合は、軸の対応付け（axis map）を設定してください。
- STL ファイルには単位情報がないため、既定では **メートル** として読み込まれます。ミリメートルで書き出した STL の場合は、入力単位を `mm` に設定してください。
- 投影面積は三角形メッシュから計算されます。既定設定は速度優先のため、最終的な数値を得る際は高精度設定（`Precise` / `auto-precise`）を使ってください。

これらの詳細は[基本的な考え方](docs/concepts.rst)で数分で確認できます。

## ドキュメント

入門:

- [はじめに](docs/getting-started.rst): インストールと最初の計測
- [基本的な考え方](docs/concepts.rst): cadmetrics が計測する値、軸、単位、コンポーネント

ガイド:

- [GUI の使い方](docs/gui.rst)
- [CLI の使い方](docs/cli.rst)
- [Python での使い方](docs/api.rst)
- [よくある作業](docs/common-tasks.rst): 日常的な用途ごとの短い手順集
- [断面とエリアルール](docs/sections.rst)

リファレンス:

- [姿勢角](docs/attitude.rst)
- [結果の列](docs/results.rst)
- [精度とメッシュ設定](docs/accuracy.rst)
- [エリアルールの背景](docs/area-rule-background.rst)
- [トラブルシューティング](docs/troubleshooting.rst)
- [サンプルモデル](docs/samples.rst)
- [用語集](docs/glossary.rst)

ドキュメントは英語と日本語の両方で利用できます。上のリンク先は英語版です。日本語版は、GUI の `Help` > `Documentation` からオフラインで開けます。言語は、各ページの上部にあるリンクで切り替えられます（画面の幅が狭いときはメニューの中にあります）。

## 開発

macOS 開発用アプリ、リリース手順、内部設計メモなどの開発者向けドキュメントは、ソースリポジトリの `devdocs/` フォルダにあります。

## ライセンス

MIT ライセンスです。詳細は [LICENSE](LICENSE)を参照してください。

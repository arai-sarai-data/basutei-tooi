# バス停も駅も遠い

免許を返したら、どうやって病院へ行くのか。近くにバス停も駅もない場所に住む高齢者の数を、全国の市区町村ごとに推計しました。

公開ページ：https://arai-sarai-data.github.io/basutei-tooi/

## 仕組み

- `fetch.py` が公式の公開データを取得・検証・集計し、`docs/data/` に JSON を書き出します。
- GitHub Actions（`.github/workflows/update.yml`）が毎月2日に自動で実行し、GitHub Pages に公開します。
- 元データの形式が想定と違うときは **数字を推測で埋めずに停止** します（前回の正しいデータが表示され続けます）。停止した理由は Actions のログに `データ検証で停止しました` として出ます。

## 最初の設定（1回だけ）

1. このフォルダの中身を `arai-sarai-data/basutei-tooi` リポジトリ（Public）に置く。
2. Settings → Pages → Build and deployment の Source を **GitHub Actions** にする。
3. Settings → Actions → General → Workflow permissions を **Read and write permissions** にする。
4. Actions タブ → `update` → **Run workflow** で初回のデータ取得を実行する。

## 出典

- 国土数値情報のバス停・駅の位置と、500mメッシュごとの推計人口を重ね、近くに公共交通がない場所に住む高齢者を数えます

各データの利用条件に従い、出典を明記して加工・公開しています（`docs/about.html`）。

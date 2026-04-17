# さくらインターネット 大学サブドメイン 取得可能ドメイン調査方法

昔、大学が使っていた `*.sakura.ne.jp` のサブドメインで、現在取得可能なものを洗い出す手順をまとめる。

---

## 概要

さくらインターネットのサブドメイン（`*.sakura.ne.jp`）は、ユーザーが解約すると即座に解放され、他のユーザーが再取得できる。過去に大学が使っていたサブドメインが失効している場合、取得できる可能性がある。

---

## 調査フロー

```
[過去のサブドメイン収集]
        │
        ├─ Wayback Machine (CDX API)
        ├─ Certificate Transparency Logs (crt.sh)
        └─ Common Crawl

        ↓

[大学関連フィルタリング]
  サブドメイン名・コンテンツで大学関連を絞り込む

        ↓

[現在の死活確認 (DNS解決)]
  NXDOMAIN or 未応答 → 失効済みの候補

        ↓

[さくらインターネットで取得可能か確認]
  登録ページで空き確認
```

---

## ステップ1: 過去のサブドメイン収集

### 1-1. Wayback Machine CDX API

Internet Archiveが保持するクロール履歴から `*.sakura.ne.jp` を全件取得する。

```bash
curl "https://web.archive.org/cdx/search/cdx\
?url=*.sakura.ne.jp\
&output=json\
&fl=original\
&collapse=urlkey\
&limit=100000" \
| python3 -c "
import json, sys
data = json.load(sys.stdin)
subdomains = set()
for row in data[1:]:  # 先頭行はヘッダー
    url = row[0]
    host = url.split('/')[2].split(':')[0]
    if host.endswith('.sakura.ne.jp'):
        subdomains.add(host)
for s in sorted(subdomains):
    print(s)
" > all_sakura_subdomains.txt
```

件数が多い場合は `&from=20000101&to=20201231` で期間を絞る。

### 1-2. Certificate Transparency Logs (crt.sh)

TLS証明書の発行履歴からサブドメインを収集する。無効化済みの証明書も含む。

```bash
curl -s "https://crt.sh/?q=%.sakura.ne.jp&output=json" \
| python3 -c "
import json, sys
data = json.load(sys.stdin)
subdomains = set()
for entry in data:
    for name in entry.get('name_value', '').split('\n'):
        name = name.strip().lstrip('*.')
        if name.endswith('.sakura.ne.jp'):
            subdomains.add(name)
for s in sorted(subdomains):
    print(s)
" > crt_sakura_subdomains.txt
```

### 1-3. マージと重複除去

```bash
sort -u all_sakura_subdomains.txt crt_sakura_subdomains.txt > merged_subdomains.txt
wc -l merged_subdomains.txt
```

---

## ステップ2: 大学関連サブドメインのフィルタリング

### 2-1. サブドメイン名によるフィルタリング

サブドメイン名（`.sakura.ne.jp` の前の部分）に大学関連のキーワードが含まれるものを抽出する。

```bash
python3 - <<'EOF'
import re

UNIVERSITY_KEYWORDS = [
    # 日本語ローマ字表記
    r'univ', r'university', r'college', r'daigaku', r'gakuen',
    r'gakubu', r'joshi', r'jogakuin', r'gakko', r'kyoiku',
    # 大学名の略称パターン
    r'\bu\b', r'-u-', r'u\d', r'\du',
    # 学術系
    r'academic', r'campus', r'lab', r'research', r'institute',
    # 著名大学の略称
    r'todai', r'kyodai', r'waseda', r'keio', r'meiji',
    r'hosei', r'sophia', r'chuo', r'rikkyo', r'aoyama',
    r'nagoya', r'osaka', r'tohoku', r'kyushu', r'hokkaido',
]

pattern = re.compile('|'.join(UNIVERSITY_KEYWORDS), re.IGNORECASE)

with open('merged_subdomains.txt') as f:
    for line in f:
        host = line.strip()
        subdomain = host.replace('.sakura.ne.jp', '')
        if pattern.search(subdomain):
            print(host)
EOF
> university_candidates.txt

wc -l university_candidates.txt
```

### 2-2. Wayback Machineのコンテンツで確認（補助的）

サブドメイン名だけでは判断が難しい場合、過去のページ内容で大学関連か確認する。

```python
import requests

def check_archive_content(host):
    url = f"https://web.archive.org/web/20150101000000*/{host}/"
    r = requests.get(url, timeout=10)
    # ページに大学関連キーワードが含まれるか目視確認
    return r.text
```

---

## ステップ3: 現在のDNS解決で失効確認

フィルタリング済みリストに対してDNS引きを行い、**応答なし（NXDOMAIN）** のものを抽出する。

```bash
# massdns を使う場合（高速）
# インストール: https://github.com/blechschmidt/massdns
massdns -r resolvers.txt -t A university_candidates.txt \
  | grep "NXDOMAIN\|NOERROR" \
  | awk '$3=="NXDOMAIN" {print $1}' \
  > nxdomain_subdomains.txt

# dig を使う場合（少量向け）
while read host; do
  result=$(dig +short "$host" 2>/dev/null)
  if [ -z "$result" ]; then
    echo "$host"
  fi
done < university_candidates.txt > nxdomain_subdomains.txt
```

### 注意: NXDOMAIN でも取得できないケース

- さくらインターネット側でリザーブ済み
- 別の DNS プロバイダへ移行済み（`CNAME` が別ドメインに向いている）

---

## ステップ4: さくらインターネットでの空き確認

失効候補リストのサブドメインをさくらインターネットのコントロールパネルで検索する。

### 確認方法

1. さくらインターネット会員登録（無料）
2. 「さくらのレンタルサーバ」か「さくらのVPS」申し込み画面へ
3. サブドメイン入力欄に候補を入力して空き確認
4. または `https://secure.sakura.ad.jp/signup3/` の申し込みフォームで確認

### APIを使った一括確認（非公式・要注意）

公式APIは存在しないが、登録フォームへの POST リクエストを観察して確認することも可能。レートリミットに注意。

---

## 自動化スクリプト

以下の Python スクリプトで上記ステップを一括実行できる。

```bash
python3 find_sakura_univ_subdomains.py
```

詳細は `find_sakura_univ_subdomains.py` を参照。

---

## 注意事項

- **倫理・法的リスク**: 大学が使用していたサブドメインを取得してなりすましサイトを立ち上げる行為は、不正競争防止法・偽計業務妨害等に該当する可能性がある。調査は自身が管理する対象のセキュリティ確認や学術研究目的に限定すること。
- **レートリミット**: Wayback Machine や crt.sh への大量リクエストはレートリミットに引っかかる。間隔を設けてアクセスすること。
- **誤検知**: サブドメイン名のパターンマッチだけでは非大学サイトも含まれる。コンテンツ確認を併用すること。

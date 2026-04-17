#!/usr/bin/env python3
"""
さくらインターネットの失効済み大学サブドメインを調査するスクリプト。

処理フロー:
  1. Wayback Machine CDX API でサブドメイン収集
  2. crt.sh (Certificate Transparency) でサブドメイン収集
  3. 大学関連キーワードでフィルタリング
  4. DNS 解決で失効確認
  5. 結果を CSV 出力
"""

import csv
import json
import re
import socket
import time
from pathlib import Path
from urllib.request import urlopen
from urllib.error import URLError
from urllib.parse import urlencode

# --- 設定 ---
OUTPUT_FILE = Path("sakura_univ_expired.csv")
REQUEST_INTERVAL = 1.0  # API リクエスト間隔（秒）
DNS_TIMEOUT = 3         # DNS タイムアウト（秒）

UNIVERSITY_KEYWORDS = [
    # ローマ字・英語
    r"univ", r"university", r"college", r"daigaku", r"gakuen",
    r"gakubu", r"joshi", r"jogakuin", r"gakko", r"kyoiku",
    r"academic", r"campus", r"research", r"institute",
    # 著名大学略称
    r"todai", r"kyodai", r"waseda", r"keio", r"meiji",
    r"hosei", r"sophia", r"chuo", r"rikkyo", r"aoyama",
    r"nagoya", r"osaka", r"tohoku", r"kyushu", r"hokkaido",
    r"tsukuba", r"kobe", r"hiroshima", r"okayama", r"kumamoto",
    r"kanazawa", r"niigata", r"shinshu", r"ryukyu",
]

UNIV_PATTERN = re.compile("|".join(UNIVERSITY_KEYWORDS), re.IGNORECASE)


def fetch_wayback_subdomains() -> set[str]:
    """Wayback Machine CDX API から *.sakura.ne.jp のサブドメインを収集する。"""
    print("[*] Wayback Machine CDX API からサブドメインを収集中...")
    params = urlencode({
        "url": "*.sakura.ne.jp",
        "output": "json",
        "fl": "original",
        "collapse": "urlkey",
        "limit": 50000,
    })
    url = f"https://web.archive.org/cdx/search/cdx?{params}"
    subdomains: set[str] = set()
    try:
        time.sleep(REQUEST_INTERVAL)
        with urlopen(url, timeout=60) as resp:
            data = json.loads(resp.read())
        for row in data[1:]:  # 先頭行はヘッダー
            host = row[0].split("/")[2].split(":")[0]
            if host.endswith(".sakura.ne.jp") and host != "sakura.ne.jp":
                subdomains.add(host)
        print(f"    → {len(subdomains)} 件取得")
    except (URLError, json.JSONDecodeError, IndexError) as e:
        print(f"    [!] Wayback Machine エラー: {e}")
    return subdomains


def fetch_crt_subdomains() -> set[str]:
    """crt.sh (Certificate Transparency) から *.sakura.ne.jp のサブドメインを収集する。"""
    print("[*] crt.sh からサブドメインを収集中...")
    url = "https://crt.sh/?q=%25.sakura.ne.jp&output=json"
    subdomains: set[str] = set()
    try:
        time.sleep(REQUEST_INTERVAL)
        with urlopen(url, timeout=60) as resp:
            data = json.loads(resp.read())
        for entry in data:
            for name in entry.get("name_value", "").split("\n"):
                name = name.strip().lstrip("*.")
                if name.endswith(".sakura.ne.jp") and name != "sakura.ne.jp":
                    subdomains.add(name)
        print(f"    → {len(subdomains)} 件取得")
    except (URLError, json.JSONDecodeError) as e:
        print(f"    [!] crt.sh エラー: {e}")
    return subdomains


def filter_university(subdomains: set[str]) -> list[str]:
    """大学関連キーワードを含むサブドメインのみ返す。"""
    result = []
    for host in sorted(subdomains):
        label = host.replace(".sakura.ne.jp", "")
        if UNIV_PATTERN.search(label):
            result.append(host)
    print(f"[*] 大学関連フィルタ後: {len(result)} 件")
    return result


def check_dns(host: str) -> tuple[bool, str]:
    """
    DNS 解決を試みる。

    Returns:
        (resolves, ip_or_status)
        resolves=False かつ status="NXDOMAIN" なら失効済みの可能性あり。
    """
    socket.setdefaulttimeout(DNS_TIMEOUT)
    try:
        ip = socket.gethostbyname(host)
        return True, ip
    except socket.gaierror as e:
        msg = str(e)
        if "Name or service not known" in msg or "NXDOMAIN" in msg:
            return False, "NXDOMAIN"
        return False, f"ERROR:{msg}"


def main():
    # --- サブドメイン収集 ---
    wayback = fetch_wayback_subdomains()
    crt = fetch_crt_subdomains()
    all_subdomains = wayback | crt
    print(f"[*] 合計（重複除去後）: {len(all_subdomains)} 件\n")

    # --- 大学フィルタ ---
    candidates = filter_university(all_subdomains)

    if not candidates:
        print("[!] 候補が見つかりませんでした。キーワードを見直してください。")
        return

    # --- DNS 確認 ---
    print(f"\n[*] DNS 解決確認中 ({len(candidates)} 件)...")
    expired = []
    for i, host in enumerate(candidates, 1):
        resolves, status = check_dns(host)
        icon = "✓" if resolves else "✗"
        print(f"  [{i:4d}/{len(candidates)}] {icon} {host} ({status})")
        if not resolves and status == "NXDOMAIN":
            expired.append({"host": host, "dns_status": status})
        time.sleep(0.05)  # DNS 負荷軽減

    # --- 結果出力 ---
    print(f"\n[*] 失効候補: {len(expired)} 件")
    if expired:
        with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["host", "dns_status"])
            writer.writeheader()
            writer.writerows(expired)
        print(f"[*] 結果を {OUTPUT_FILE} に保存しました。")
        print("\n--- 失効済み大学サブドメイン候補 ---")
        for row in expired:
            print(f"  {row['host']}")
    else:
        print("[*] 現在取得可能な失効サブドメインは見つかりませんでした。")


if __name__ == "__main__":
    main()

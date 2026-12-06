# casictool / AT6668 QZSS L1S 静的調査

調査日: 2026-12-07  
対象: `jclark/casictool` commit `1377c6492b8d1a24a483ae52ae965713df09a834`  
対象受信機: ATGM336H-AT6668-6N-74 / URANUS6 V6.3.8.0

## 結論

1. `casictool` は、CASICフレーミング、チェックサム、混在NMEA/CASICストリーム解析の参考実装として有用である。
2. 現行コミットにはF8系の `CFG-NAVBAND (06/0F)`、`CFG-NMEA (06/12)`、`RXM2-SFRBX (13/06)` のID定義がある。全IDを動的登録するため、汎用 `--casic-out` からRXM2-SFRBXのrate設定payloadを送る経路も存在する。しかし、これらのpayloadデコーダ、QZSS L1Sデコーダ、Signal ID 22の定義は実装されていない。
3. `casictool` が実機検証したのはAT6558/AT6558D搭載機であり、AT6668互換性を保証していない。設定CLIは旧 `CFG-NAVX (06/07)` を使い、QZSSを明示的に対象外としているため、AT6668へそのまま使用してはならない。
4. 最新コミットは `CFG-MSG` の空payload照会が全受信機で動作しないとして、照会依存を廃止した。AT6668 V6.3.8.0で空照会がACK-NACKになった実測と整合する。
5. `RXM2-SFRBX` で `gnssid=4`、`sigid=22` のフレームが得られれば、`QZQSM`を経由せずL1S生航法語を取得できる可能性がある。ただし、V6.3.2文書のQZSS raw-message節はL1C/A、L2C、L5しか説明せずL1Sのword配置を規定していないため、現時点では**可能性であって実証ではない**。
6. 実機の `CFG-NAVBAND.sigidMask=0x00080CA9` はbit 22がOFFである。仕様上このフィールドは「対応受信信号リスト」なので、現在の最大の障害は出力設定ではなく、このV6.3.8.0ビルド/個体がL1S対応を公開していない点である。

## 安全境界

- この調査ではCardputer ZeroへSSH接続せず、UARTも開いていない。
- GNSSへのコマンド送信、設定変更、保存、初期化、ファームウェア更新は行っていない。
- SX1262へアクセスしていない。
- 12月8日用の `tools/qzss_l1s_capture.py` と `scripts/qzss-l1s-capture.sh` は変更していない。
- 追加した `tools/casic_raw_extract.py` は通常ファイルのみを入力とし、serial/TTYを扱うコードを持たない。

## 調査対象とライセンス

上流リポジトリ:

- <https://github.com/jclark/casictool>
- 固定commit: <https://github.com/jclark/casictool/tree/1377c6492b8d1a24a483ae52ae965713df09a834>
- License: MIT, Copyright (c) 2026 James Clark

ストリームフレーミングとチェックサム実装を参考にした箇所には出典とcommitを記載し、完全なMIT本文を `LICENSES/casictool-MIT.txt` に収録した。上流リポジトリ本体や仕様書は `vendor/` 配下の調査用コピーであり、Git管理対象外である。

## 確認済み事項

### 1. CASIC仕様の世代差

`casictool` には二つの仕様系統が混在する。

| 項目 | 旧仕様 / AT6558での利用 | F8 / V6.3.2系 | 判断 |
|---|---|---|---|
| 文書 | CASIC V4.2.0.3、2020-01-06 | `spec/zkw3.md`、版番号・冒頭章なし | `zkw3.md`はV6.3.2と同じメッセージ群だが、V6.3.8仕様ではない |
| フレーム | `BA CE`、len、class、id、payload、32-bit加算checksum | 同じ | 基本フレームは互換 |
| legacy class | NAV=01、TIM=02、RXM=03 | 残存する可能性はあるがF8表はNAV2/TIM2/RXM2中心 | payload互換は個別確認が必要 |
| F8 class | なし | NAV2=11、TIM2=12、RXM2=13、INS2=14、RTCM=15 | AT6668向け追加 |
| 信号設定 | `CFG-NAVX 06/07` 内のconstellation mask | `CFG-NAVBAND 06/0F` のSignal ID bit mask | 同一コマンドではない |
| NMEA設定 | `CFG-MSG 06/01` で各文のrate | `CFG-NMEA 06/12` はNMEA版・精度等、各文rateはCFG-MSG | 役割を混同しない |
| raw nav | legacy仕様にSFRBXなし | `RXM2-SFRBX 13/06` | F8追加 |
| QZSS | AT6558用CLIは非対応 | QZSSおよびL1S bit 22を文書化 | CLIの非対応はAT6668の非対応を意味しない |

チェックサムは、`id << 24`、`class << 16`、`length` とlittle-endian 32-bit payload wordsの加算で一致する。`casictool` の古い仕様ノートにも、旧文書のclass/id説明に誤記があり実機はこの順序だったと記録されている。

### 2. CFG-NAVBAND

V6.3.2構造:

```text
class/id  06/0F
query     payload 0 bytes
set       payload 12 bytes

offset 0  U1  sigBandAuto
offset 4  U4  sigidMaskFix
offset 8  U4  sigidMask
```

`casictool` はIDと期待長の定数だけを追加しており、payloadのparse/build機能はない。既存プロジェクトの `at6668_diag.py` は0-byte照会と12-byte応答の解析を既に実装しているため、こちらを維持する。

### 3. CFG-NMEA

V6.3.2構造:

```text
class/id  06/12
query     payload 0 bytes
set       payload 8 bytes
```

payloadはNMEA版、緯度経度/高度の小数桁、GSA数、無効PVT出力条件などを設定する。個別センテンスの出力rateを設定する `CFG-MSG` とは別物である。`casictool` はID定義だけで、CFG-NMEAの解析はない。

### 4. CFG-MSG

文書上のset payloadは共通である。

```text
offset 0  U1  target class
offset 1  U1  target id
offset 2  U2  rate

rate 0       出力停止
rate 1       毎測位出力
rate N       N測位ごとに出力
rate FFFF    直ちに1回出力（照会）
```

上流は4-byte setを `struct.pack("<BBH", cls, id, rate)` で実装する。一方、上流のAT6558実測では空payload照会が複数のrateを返したが、2-byte個別照会はNACKだった。現行commitはこの挙動を普遍的と見なさず、空照会によるrate取得を廃止した。

AT6668 V6.3.8.0の既存実測:

- 空payload `CFG-MSG 06/01`: ACK-NACK
- `CFG-MSG` + `MON-VER 0A/04, rate=FFFF`: MON-VERを1回取得可能

したがって、AT6558で観察された「空照会で全rate列挙」をAT6668へ適用しない。

なお、`casictool` のNMEA IDは `ZDA=0x08` だが、手元V6.3.2文書は `ZDA=0x06` とする。この不一致は世代差または文書誤記の可能性があり、V6.3.8.0でのIDを未確認のまま設定送信してはならない。

### 5. RXM2-SFRBX

V6.3.2の詳細表は次を規定する。

```text
class/id  13/06
length    8 + 4*numWords

0 U1 gnssid
1 U1 svid
2 U1 sigid
3 U1 freqid
4 U1 numWords
5 U1 chn
6 U1 reserved
7 U1 sfid
8 U4 words[numWords]
```

同じ文書の一覧表は長さを `16+4*N` と書いており、詳細表の `8+4*N` と矛盾する。`casictool` の定数コメントは詳細表に従い `8+4*N` としているが、payloadを解析するコードやテストはない。

`casictool` は全 `MsgID` 定数から名前表を自動生成するため、`RXM2-SFRBX` は汎用 `--casic-out` の有効な名前になる。実行すれば `CFG-MSG` の4-byte setを送るが、上流はAT6668での対応を確認しておらず、受信payloadも解釈しない。この調査では実行していない。

追加したオフライン抽出器も詳細表に従い、宣言された `numWords` と実payload長が完全一致するフレームだけをSFRBXとして採用する。航法wordは32-bit値のまま保存し、ビット順を推測しない。

### 6. QZSS L1S / Signal ID 22

手元V6.3.2仕様とGnssToolKit3静的解析から次は確認済みである。

```text
Signal ID / mask bit 19  QZSS L1C/A
Signal ID / mask bit 20  QZSS L2C
Signal ID / mask bit 21  QZSS L5
Signal ID / mask bit 22  QZSS L1S（GUI表記 Q1S）
```

ただし `casictool/spec/zkw3.md` は参照先の「1.4 Signal ID表」を収録しておらず、`casic.py`にもSignal ID定数はない。したがって「22=L1S」の根拠は `casictool` ではなく手元V6.3.2仕様とGnssToolKit3である。

### 7. QZQSMを経由しないデコード

みちびき公式仕様では、L1Sは1秒周期の250-bitメッセージであり、共通先頭は8-bit preambleと6-bit Message Typeである。MT43がDC Report、MT44がDCX、MT63がNullである。受信機の推奨 `$QZQSM` 表現は、250 bit末尾へ`00`を足した252 bitを63桁の16進文字にする。2026年10月の公式アプリケーションノート（現行IS-QZSS-DCR-017準拠）にも `$QZQSM` と250-bitデータの実例が掲載されている。

このため、RXM2-SFRBXがL1Sの復号済み250 bitを8 wordsで出すなら、理論上は次の処理が可能である。

1. `gnssid=4` かつ `sigid=22` を抽出する。
2. 8 wordsから有効250 bitを、受信機仕様で定義された順序で連結する。
3. preamble、MT、CRCを検証する。
4. MT43をIS-QZSS-DCR、MT44をIS-QZSS-DCXに従って解釈する。

しかし、V6.3.2のraw-message説明はQZSS L1C/A、L2C、L5のみでL1Sを列挙しない。SBAS L1については250 bitを8 wordsへ格納する配置が記載され、L1Sは公式上SBASと同じビットレート/符号化方式を持つが、**AT6668がL1Sにも同じword配置を使うという記述はない**。誤ったbit反転やCRC判定を避けるため、現在のツールはここを実装していない。

さらに、実測 `sigidMask` のbit 22がOFFなので、RXM2-SFRBX出力設定だけでL1Sが現れるとは期待できない。

## オフライン抽出ツール

### 用途

`tools/casic_raw_extract.py` は既存の `uart.raw` を読み、次を行う。

- NMEA等が混在するストリームから `BA CE` CASICフレームを探索
- payload長と32-bit checksumを検証
- class/id別に集計
- `RXM2-SFRBX 13/06` envelopeを解析
- `gnssid=4 && sigid=22` をQZSS L1S候補として数える
- `$QZQSM` markerを数える
- 有効CASICフレームの連結バイナリ、全フレームJSONL、SFRBX JSONLを任意出力

入力と同じ出力パスは禁止し、既存の出力ファイルは上書きしない。

### 実行例

Cardputer Zero上でロガーを動かしている最中には実行しない。受信終了後に `uart.raw` のコピーへ実行する。

```powershell
cd 'C:\Users\tomin\OneDrive\ドキュメント\ChatGPT\Cap LoRa-1262 V6.3.8.0'

wsl.exe -e python3 ./tools/casic_raw_extract.py `
  './captures/2026-12-08/uart.raw' `
  --frames-bin './captures/2026-12-08/casic-frames.bin' `
  --frames-jsonl './captures/2026-12-08/casic-frames.jsonl' `
  --sfrbx-jsonl './captures/2026-12-08/rxm2-sfrbx.jsonl' `
  --summary-json './captures/2026-12-08/casic-summary.json'
```

現リポジトリ内には実測 `uart.raw` がないため、実データへの抽出は未実施である。既存の受動ロガーが通常NMEAしか受け取っていなければ、CASICフレーム数が0になるのは正常であり、「パーサーの失敗」でも「L1S非受信の最終証明」でもない。

## AT6558とAT6668の互換性

### 互換と確認できる範囲

- `BA CE`同期、little-endian長、class/id配置、32-bit加算checksum
- `CFG-MSG` 4-byte set形式
- legacy class/idの一部
- NMEAテキスト出力

### 互換と仮定できない範囲

- `CFG-NAVX` と `CFG-NAVBAND` の相互置換
- 空payload `CFG-MSG` 照会の応答
- NMEA各センテンスのID（特にZDA）
- legacy `RXM` とF8 `RXM2` のpayload
- AT6558でACKされたメッセージが実際に出力されなかったという観察をAT6668へ一般化すること
- QZSS L1S / Signal ID 22 / QZQSM

上流READMEが列挙する実機はAT6558/AT6558Dであり、AT6668はない。よって `casictool` の設定CLIをAT6668診断ツールとして直接採用せず、フレームパーサーだけをMIT条件で限定的に取り込んだ。

## テスト

既存テストを含む標準ライブラリ `unittest` の結果:

```text
Ran 19 tests in 1.539s
OK
```

追加テスト:

1. NMEA/noise/CASIC混在、任意chunk分割から2フレームを復元
2. checksum不正フレーム後の正常フレームへ再同期
3. 合成 `RXM2-SFRBX` の `gnssid=4, sigid=22` をL1S候補として検出
4. `numWords` とpayload長の不一致を拒否
5. 7-byte chunkで読み込んだ合成 `uart.raw` からCASIC、SFRBX、QZQSMを集計

上流 `casictool` は一時venvへ `pytest` と `pyserial` を入れて、固定commitの全テストを実行した。

```text
130 passed in 0.54s
```

これは上流のAT6558向けロジックが自己テストに合格したことを示すだけで、AT6668互換性やRXM2-SFRBX/L1Sを検証するものではない。上流コードは調査用の `vendor/` にのみ置き、プロジェクトの実行依存にはしていない。

## 実機検証案（今回は未実施）

1. **12月8日受信実験:** 既存の受動ロガーだけを使用する。終了後、コピーした `uart.raw` をオフライン抽出する。
2. **既存出力の確認:** CASIC `13/06` が偶発的に出ていれば、class/id、checksum、gnssid/sigid、word数を確認する。設定変更は不要。
3. **メーカー確認:** `sigidMask bit22=OFF` の意味、V6.3.8.0/6N-74でbit22を有効にできる条件、RXM2-SFRBXでL1Sを出力する仕様、word bit順を問い合わせる。
4. **将来のRAM-only検証:** メーカー回答と人間の承認後に限り、`CFG-MSG` で `RXM2-SFRBX 13/06` の一時出力を検討する。文書上の候補payloadは `13 06 01 00` だが、今回は生成も送信もしていない。`CFG-CFG`による保存は行わない。
5. **復旧:** 将来一時出力を試す場合も、停止payload、電源再投入後の既定値、受動ロガーへの帯域影響を事前に確認する。115200 bpsでraw navが増えるとNMEA欠落の可能性があるため、12月8日の本番中には試さない。

## 確認済み / 推測 / 未解決

### 確認済み

- `casictool` commit、MITライセンス、AT6558系の実機対象
- F8メッセージID定数とV6.3.2相当の構造記載
- `CFG-MSG` 空照会依存を最新commitが廃止
- RXM2-SFRBX envelope `8+4*N`
- Signal ID 22 = QZSS L1S（手元V6.3.2/GnssToolKit3）
- 実機mask bit22 OFF
- オフラインparserの合成データ検証

### 推測

- `gnssid=4, sigid=22` のRXM2-SFRBXがAT6668から出ればL1S生航法データである。
- L1SはSBAS L1と同様に8 wordsへ格納される可能性が高い。
- raw wordsから250 bitを正しく復元できればQZQSMなしでMT43/44を解釈できる。

### 未解決

- V6.3.8.0が6N-74でbit22を公開しない理由
- RXM2-SFRBX `13/06` がAT6668 V6.3.8.0で実装され、出力可能か
- L1Sのword数、MSB/LSB順、padding位置、CRCを含む範囲
- `svid` のAT6668でのQZSS表現
- QZQSM固有の出力enable方法
- V6.3.8.0固有仕様書の有無とV6.3.2との差分
- NMEA ZDA IDの `0x06` / `0x08` 不一致

## 根拠資料

- [casictool README](https://github.com/jclark/casictool/blob/1377c6492b8d1a24a483ae52ae965713df09a834/README.md)
- [casictool CASIC実装](https://github.com/jclark/casictool/blob/1377c6492b8d1a24a483ae52ae965713df09a834/casic.py)
- [casictool 実機差分ノート](https://github.com/jclark/casictool/blob/1377c6492b8d1a24a483ae52ae965713df09a834/spec/notes.md)
- [CFG-MSG方針変更](https://github.com/jclark/casictool/blob/1377c6492b8d1a24a483ae52ae965713df09a834/plan/message-config-changes.md)
- [casictool MIT License](https://github.com/jclark/casictool/blob/1377c6492b8d1a24a483ae52ae965713df09a834/LICENSE)
- [みちびき公式 現行仕様一覧（IS-QZSS-L1S-009 / IS-QZSS-DCR-017）](https://qzss.go.jp/technical/download/ps-is-qzss.html)
- [災害・危機管理通報サービス アプリケーションノート 第3.0版（2026年10月）](https://qzss.go.jp/en/technical/download/dc-report/users-manual_ver3.pdf)
- `vendor/CASIC_Multi-mode_Satellite_Navigation_Receiver_Protocol_Specification.pdf`（メーカー配布V6.3.2、Git管理外）

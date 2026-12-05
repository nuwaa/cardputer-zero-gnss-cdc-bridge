# AT6668 V6.3.8.0 / QZSS L1S 技術調査

更新日: 2026-12-05  
対象: Cardputer Zero + Cap LoRa-1262 + ATGM336H-AT6668-6N-74  
安全境界: **読み出し専用。設定、保存、初期化、ファームウェア更新、SX1262操作を行わない。**

## 結論

1. `GnssToolKit3.exe` のGUI表記 **`QZSS Q1S` はQZSS L1Sを指す**と判断できる。実行ファイルの信号配列ではQZSSの4番目に`Q1S`があり、V6.3.2仕様の同じSignalId/bit 22は`QZSS L1S`である。仕様書の`qzs_q1s_tgd`も`QZSS L1S`の遅延値と説明している。
2. 手元のPDFは依頼時に想定したV6.1.7.0ではなく、表紙が **V6.3.2、2025-06-24** である。V6.3.8.0との完全互換性は確認できないため、V6.3.2で定義された読み出し照会だけを診断ツールへ実装し、送信には明示オプションを要求した。
3. ユーザーが実機で得た`SM=00080CA9`は、V6.3.2の定義でbit `[0,3,5,7,10,11,19]`だけがONであり、**QZSS L1Sのbit 22はOFF**である。文書上の意味は「受信可能な信号」で、現在設定だけを示す値ではない。この結果はM5Stackサポート回答と矛盾するため、最重要の未解決事項である。
4. V6.3.8.0実機の`CFG-NAVBAND`読み出しは成功した。`sigBandAuto=1`、`sigidMaskFix=0`、`sigidMask=00080CA9`であり、**受信対応maskにもL1S bit 22がない**。現在設定で無効なだけではなく、この個体/ビルドがL1Sを受信対応信号として公開していない結果である。
5. `QZQSM`は手元のV6.3.2仕様書にも`GnssToolKit3.0.159`にも存在しない。`PCAS07,QSM,...`や未知の`CFG-MSG` IDを推測で送ってはならない。メーカーからV6.3.8.0用の追加仕様または正確なメッセージIDを入手する必要がある。
6. Linux診断ツールと受信実験ロガーを追加した。ロガーはUARTを`O_RDONLY`で開き、送信APIを持たず、UART生データ、全NMEA、`$QZQSM`をUTC受信時刻付きで別々に保存する。

## 2026-12-05 実機読み出し結果

実機`CZ-JN1EEP`へSSH接続し、`/dev/ttyS0`、115200/8N1、GNSS給電`255`、UART占有なしで実施した。設定payload、保存、初期化、更新、SX1262操作は行っていない。

```text
MON-VER
  software              SW=URANUS6,V6.3.8.0
  hardware              ATGM336H-AT6668-6N-74
  checksum              OK

TXT-SM / PCAS06,4
  sentence              $GPTXT,01,01,02,SM=00080CA9,GPS,BD2,GLN,GAL,QZS*66
  set bits              0,3,5,7,10,11,19
  QZSS L1S bit22        OFF

CFG-NAVBAND 06/0F, 0-byte query
  signalBandAuto        1
  sigidMaskFix          0x00000000
  sigidMask             0x00080CA9
  QZSS L1S bit22        OFF
  response/ACK checksum OK / OK

CFG-NMEA 06/12, 0-byte query
  NMEA version          4.11
  lat/lon resolution    5
  height resolution     2
  GSA+                  1
  valid output flags    0x01
  response/ACK checksum OK / OK

CFG-MSG 06/01, 0-byte all-rate query
  result                ACK-NACK for 06/01
  interpretation        V6.3.2記載の全rate照会はV6.3.8.0実機で利用不可

CFG-SATMASK 06/21, 0-byte query
  GPS                   0x00000000FFFFFFFF
  BDS                   0x00003FFFFFFFFFFF
  GLONASS               0x0000000000003FF9
  Galileo               0x0000000FFFFFFFFF
  QZSS                  0x000000000000004F (bits 0,1,2,3,6)
  SBAS                  0x000000000187FFCE
  IRNSS                 0x000000000000007F
  response/ACK checksum OK / OK
```

各照会のJSONとSHA-256は実機`/tmp`に保存した。

```text
702e947809ea372ba3acadd8de5cc60579722c55c6fef9434b8c584b70c031a4  /tmp/at6668-known-reads.json
158a63b6a155c6695e8eaa05c442737cb75641340d3d8397cb1f07a6d830c6a0  /tmp/at6668-nav-band.json
fe9496d0a863f3a924894ea25effa7ab35b8e89a2c560670aee6b69adc73892b  /tmp/at6668-nmea-config.json
13817d2ec8041446668d795d8e867ed22f09bf36019f8fb6b58900ca75c051ff  /tmp/at6668-message-rates.json
31f912b775f077ce230973417942fccfff53e638adcf06a980f979adb7c89073  /tmp/at6668-sat-mask.json
```

10秒の実機受信専用ロガー試験も成功した。

```text
started UTC           2026-12-05T12:06:54.787Z
elapsed               10.246 s
UART raw              9,413 bytes
NMEA                  190
checksum OK           190
QZQSM                 0
output                /tmp/qzss-l1s-smoke-20261205
```

## 証拠資料

### ローカル資料

`vendor/`は配布物を再配布しないためGit管理対象外である。

```text
61E2567DCF04B0D8E4D5EC6C9C841F8AC0CAA846F5B54645A64B7704D800FE04
  CASIC_Multi-mode_Satellite_Navigation_Receiver_Protocol_Specification.pdf
  表紙: BDS/GNSS接收机接口协议规范 V6.3.2 / 2025-06-24 / 150 PDF pages

46A6BF6EDB3B20514C444617EA82DE2B4C4153030580BA577F983607B462DD73
  GnssToolKit3.0.159.zip

8F132C971C5363B05D148E7A8F3863AAA18C4068C06B4D332C2A5CF541E0B24F
  GnssToolKit3.exe
  PE32+ x86-64 / Qt 6 / linker timestamp 2024-03-26 14:41:13

9220D0EF77EBBF5D1A7E16D9FB8CFFE8C071D14326EB031F94DA78A1993C1E42
  AT6668-ATGM336H_6N74_V6380_20260525-2800.ubf
```

### 公開一次資料

- [M5Stack AT6668公式ファームウェア更新ガイド](https://docs.m5stack.com/en/guide/common/at6668_internal_fw_upgrade): V6.3.8.0 UBF、115200/8N1、更新後の再電源投入。
- [M5Stack Cap LoRa-1262公式仕様](https://docs.m5stack.com/en/cap/Cap_LoRa-1262): AT6668、UART 115200/8N1、GPS/QZSS/SBAS L1。
- [杭州中科微 AT6668製品ページ](https://www.hzzkw.com/daohang/danpin/2511.html): AT6668単周波マルチGNSS、GPS/QZSS L1。
- [みちびき公式 災害・危機管理通報サービス](https://qzss.go.jp/technical/system/dcr.html): 災危通報はQZSS L1Sで提供される。
- [みちびき公式 災害・危機管理通報サービス アプリケーションノート第3.0版](https://qzss.go.jp/en/technical/download/dc-report/users-manual_ver3.pdf): L1Sは1575.42 MHz、250 bps。配信は4秒に1通で、情報がない場合はMT63、DCRはMT43。

## 確認済み事項

### 実機・ユーザー提供情報

- ファームウェア更新後のMON-VER: `SW=URANUS6,V6.3.8.0`。
- Hardware: `ATGM336H-AT6668-6N-74`。
- `/dev/ttyS0`、115200 baudで通常NMEAを正常受信。
- 30分、1,517,305 bytes中`$QZQSM`は0件。
- `$PCAS06,4*1F`へのTXT-SM応答は`SM=00080CA9`。
- メーカー提供の`$QZQSM` MT43サンプルはAzarashiで正常にデコード。
- M5Stack技術サポートはV6.3.8.0がQZSS L1S/DC Reportに対応すると回答。回答原文はこのリポジトリには未収録。

### GnssToolKit3.exeの静的解析

実行ファイルを起動して設定送信することなく、`strings`、PEセクション確認、`objdump`逆アセンブルで調べた。

1. 信号名配列に次の連続した文字列がある。

   ```text
   QZSS L1 C/A
   QZSS L2C
   QZSS L5
   QZSS Q1S
   IRNSS N5I
   ```

   これはV6.3.2仕様のSignalId 19、20、21、22、23の順序と一致する。SignalId 22の正式な説明は`QZSS L1S`である。

2. GUIオブジェクト名`checkBoxQzs_Q1S`、構造体シグナル`broadcastCfgNavBand(struct cfg_navband)`、スロット`onCfgNavBand(struct cfg_navband)`を確認した。
3. 仕様書のCFG-TGDUには内部フィールド名`qzs_q1s_tgd`があり、説明は`QZSS L1S信号`である。したがって`Q1S`はツール/実装内部のL1S表記である。
4. `On Signal Mask: %08X`を処理するコードはbit 19、20、21の後にbit 23を処理し、bit 22を飛ばしている。一方、CFG-NAVBAND画面にはQ1Sチェックボックスがある。**一般Signal Mask表示画面ではL1Sが表示されないツール側の欠落**が疑われるが、受信機設定そのものを意味しない。
5. `QZQSM`、`QSM`を示すメッセージ名、QZQSM用チェックボックスは実行ファイルから見つからなかった。NMEAメッセージ表もGGA/GLL/GSA/GSV/RMC等だけである。

## CASICコマンド構造

CASBINフレームは次の順で、数値はlittle-endianである。

```text
BA CE | payload_length:U2 | class:U1 | id:U1 | payload | checksum:U4
```

checksumは`payload_length + (class << 16) + (id << 24)`へpayloadを4 bytesずつU4加算した値である。payload長は4の倍数である。

### 読み出し照会

| 目的 | Class/ID | query payload | 送信フレーム | V6.3.2根拠 |
|---|---:|---:|---|---|
| Firmware/Hardware | `MON-VER 0A/04` | `CFG-MSG 06/01`へ`0A 04 FF FF` | `BA CE 04 00 06 01 0A 04 FF FF 0E 04 05 01` | 3.6、3.13.2、3.15.4 |
| 対応信号TXT-SM | CASTXT | `$PCAS06,4*1F\r\n` | ASCII | 2.6.6、2.7.7 |
| 現在/対応信号 | `CFG-NAVBAND 06/0F` | 0 bytes | `BA CE 00 00 06 0F 00 00 06 0F` | 3.13.12 |
| NMEA基本設定 | `CFG-NMEA 06/12` | 0 bytes | `BA CE 00 00 06 12 00 00 06 12` | 3.13.15 |
| 全メッセージrate | `CFG-MSG 06/01` | 0 bytes | `BA CE 00 00 06 01 00 00 06 01` | 3.13.2 |
| 衛星マスク | `CFG-SATMASK 06/21` | 0 bytes | `BA CE 00 00 06 21 00 00 06 21` | 3.13.17 |

`CFG-MSG rate=0xFFFF`は「即時に1回だけ出力、照会相当」と明記される。`CFG-NAVBAND`、`CFG-NMEA`、`CFG-SATMASK`は0-byte payloadが照会、非ゼロpayloadが設定である。診断ツールは**0-byte照会しか実装しない**。

### CFG-NAVBAND応答（12 bytes）

```text
offset  size  field
0       U1    sigBandAuto     1=自動、0=固定
1       U1    reserved
2       U2    reserved
4       U4    sigidMaskFix    sigBandAuto=0時に定位へ使う信号
8       U4    sigidMask       受信対応信号
```

bit番号はSignalIdと共通で、bit 22がQZSS L1Sである。

### CFG-MSG

- 0-byte query: 全メッセージの送信rateを照会。
- 4-byte payload: `clsID:U1, msgID:U1, rate:U2`。
- `rate=0`は停止、`1`は毎回、`N`はN回に1回、`0xFFFF`は即時1回。
- NMEAクラスは`0x4E`。既知の標準NMEA IDは診断ツールで名前表示し、未知IDは推測せず16進数で残す。

### CFG-SATとCFG-SATMASK

GnssToolKit3のGUIは`CFG-SAT`、内部構造体は`cfg_sat`、操作は`Signal`と`Use`の2列である。一方、V6.3.2文書の正式名称は`CFG-SATMASK 06/21`で56-byte応答を7個の`R8`マスクとして記載し、2列の意味を説明していない。

したがって、**GUIのCFG-SATと06/21 CFG-SATMASKが同一である可能性は高いが未確定**である。診断ツールは06/21の56 bytesを7個の64-bit生値として保存し、Signal/Useへの分割を行わない。

## Signal Mask `00080CA9`の解析

```text
mask      0x00080CA9
ON bits   0, 3, 5, 7, 10, 11, 19

bit 0     GPS L1C/A
bit 3     SBAS L1
bit 5     GLONASS L1
bit 7     Galileo E1
bit 10    BDS-2 B1I GEO
bit 11    BDS-2 B1I MEO/IGSO
bit 19    QZSS L1C/A
bit 22    QZSS L1S = OFF
```

### 解釈

- **確認済み:** V6.3.2のTXT-SM定義では、このmaskはL1S非対応を表す。
- **未確認:** V6.3.8.0がTXT-SMのbit定義を変更した可能性。ただし旧定義とGUI配列が一致するため、変更の証拠はない。
- **未確認:** M5Stackの回答が「AT6668一般/別RF構成」ではなく、この`ATGM336H-AT6668-6N-74`ビルド固有の対応を保証するか。
- **実機判定:** `CFG-NAVBAND.sigidMask`も`0x00080CA9`でbit 22はOFFだった。設定コマンドは送らず、メーカーへ個体のTXT-SM、MON-VER、CFG-NAVBAND応答を提示する段階である。

## QZQSM出力設定

### 確認済み

- V6.3.2文書に`QZQSM`はない。
- `PCAS07`はNMEA文タイプ名`XXX`のrate設定だが、列挙例は`GGA,GLL,...,RLM等`で、`QSM`や`QZQSM`は定義されない。
- GnssToolKit3.0.159に`QZQSM`文字列と専用GUI項目はない。
- V6.3.8.0 UBF内の平文文字列からも`QZQSM`は見つからない。これは非対応の証明にはならない。
- V6.3.8.0実機は`CFG-MSG` 0-byte全rate照会へ`ACK-NACK`を返したため、この方法では現在のQZQSM rateを取得できない。

### 推測（送信禁止）

- `PCAS07,QSM,1`のような拡張が存在する可能性。
- NMEA class `0x4E`にV6.3.8.0固有のmessage IDが追加された可能性。

どちらも根拠となるV6.3.8.0仕様がないため実機へ送らない。`CFG-MSG`全rate照会に未知のNMEA IDが現れても、それだけではQZQSMと同定しない。

## Linux診断ツール

### 受動確認（UARTへ0 bytes送信）

Cardputer Zero上で、GPSアプリやブリッジを停止してから実行する。

```sh
sudo python3 /tmp/gnss-l1s/tools/at6668_diag.py \
  /dev/ttyS0 \
  --baud 115200 \
  --passive-seconds 10
```

### 文書化済み読み出し照会

V6.3.8.0との完全互換性が未確認なので、一度に全部送らず段階的に行う。下記は設定、保存、初期化を行わない。

```sh
# 既にV6.3.8.0実機で成功済みの2照会
sudo python3 /tmp/gnss-l1s/tools/at6668_diag.py \
  /dev/ttyS0 --passive-seconds 3 \
  --query mon-ver \
  --query supported-signals \
  --send-documented-read-queries \
  --json /tmp/at6668-known-reads.json

# 次段階。V6.3.2文書の0-byte queryのみ
sudo python3 /tmp/gnss-l1s/tools/at6668_diag.py \
  /dev/ttyS0 --passive-seconds 3 \
  --query nav-band \
  --query nmea-config \
  --query message-rates \
  --send-documented-read-queries \
  --json /tmp/at6668-config-reads.json
```

出力済みJSONを上書きしないよう、ファイルは排他的に新規作成する。

## 2026-12-08 災危通報受信実験

### 事前確認

```sh
date -u
timedatectl status
cat /sys/class/leds/ext_5v_out/brightness
sudo fuser -v /dev/ttyS0 || true
```

- Cardputer Zeroの時刻が同期済みであること。
- GNSS給電がONであること。ロガー自身は給電を変更しない。
- `/dev/ttyS0`をGPSアプリ、CDCブリッジ、別ロガーが使用していないこと。
- SX1262を使用するアプリを起動しないこと。
- 空が開けた屋外で、CapのGNSSアンテナ面を上にすること。

### 連続記録

スクリプトへ実行権を付け、例として3時間（10800秒）記録する。

```sh
cd /tmp/gnss-l1s
chmod +x scripts/qzss-l1s-capture.sh
sudo env OUTPUT_DIR=/home/pi/qzss-20261208T000000Z \
  ./scripts/qzss-l1s-capture.sh 10800
```

時間無制限でCtrl+Cまで記録する場合は引数を`0`にする。

```text
uart.raw       UART受信bytesを無変換で全保存
nmea.jsonl     全NMEAをUTC受信時刻、経過秒、checksum判定付きで保存
qzqsm.jsonl    $QZQSMだけを同じ時刻情報付きで抽出
metadata.json  開始条件
summary.json   終了時刻、bytes数、NMEA数、checksum正常数、QZQSM数
```

記録時刻は**Cardputer Zeroが行末を受信したUTC時刻**であり、衛星送信時刻そのものではない。5秒ごとに`fsync`し、電源断時の損失を抑える。Ctrl+C/SIGTERMでもsummaryを書いてUART termiosを元へ戻す。

## 判定フロー

1. `MON-VER`がV6.3.8.0であることを再確認する。
2. TXT-SMと`CFG-NAVBAND.sigidMask`のbit 22を比較する。実測では両方OFFだった。
3. `sigidMask bit22=OFF`: 現在ここに該当する。設定変更を行わず、メーカーへ個体情報とmaskを提示する。
4. `sigidMask bit22=ON`かつ`sigBandAuto=0`かつ`sigidMaskFix bit22=OFF`: L1Sが現在無効の可能性。ただし有効化コマンドはメーカー確認まで送らない。
5. `sigidMask bit22=ON`かつ自動または固定maskもON: QZSS衛星の可視状況、受信CN0、QZQSM出力rateの順に切り分ける。
6. `CFG-MSG`全rate照会は実機でACK-NACKだった。別形式を推測せず、メーカーへQZQSMの正規照会/設定方法を確認する。
7. 12月8日は設定を変えず受動記録し、`uart.raw`も残して後から再抽出できるようにする。

## 未解決事項とメーカーへの確認項目

1. V6.3.8.0用CASIC/CASTXT差分仕様書の提供可否。
2. `ATGM336H-AT6668-6N-74`のV6.3.8.0で、TXT-SM bit 22がONになる条件。
3. `SM=00080CA9`の個体がL1Sを受信可能か。可能ならTXT-SMの意味がV6.3.2から変わったか。
4. QZQSMの正式な出力有効化方法。`PCAS07`の文タイプ名、またはNMEA class `0x4E`のmessage IDとrate照会方法。
5. QZQSMがMT63を含む全L1Sフレームを出すか、MT43/44だけを出すか。
6. GnssToolKit3のCFG-SAT GUIと`CFG-SATMASK 06/21`の正確な対応、およびSignal/Use各32-bitの意味。

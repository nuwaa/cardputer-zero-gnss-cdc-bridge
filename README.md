# Cardputer Zero GNSS CDC ACM ブリッジ

Cardputer Zeroに装着したCap LoRa-1262のGNSS受信機
`ATGM336H-6N-74 / AT6668`を、WindowsからUSB CDC ACMのCOMポートとして扱うための調査・一時ブリッジ一式です。

2026-11-26に、人間の明示承認後、公式`GnssToolKit3`と公式UBFを使用してGNSSファームウェアを
**V6.3.2.0からV6.3.8.0へ更新し、再電源投入後のNMEAとMON-VERまで確認済み**です。
SX1262のSPI/GPIO/I2Cにはアクセスせず、LoRa送信も行っていません。

## 結論

1. Cardputer Zeroの公式GPSアプリはGNSSを **`/dev/ttyS0`、115200 baud、8N1** で使用します。
2. Cardputer Zeroは右側USB-C2をSlaveモードにするとLinux USB GadgetとしてPCへ接続できます。公式ADBも同じ経路を使います。
3. 推奨方式は、既存configfs/ADB gadgetを置換せず、同じconfigurationへ `acm.gnss0` を一時追加する方式です。
4. データブリッジは改行変換・文字コード変換をしない双方向バイナリ透過です。安全に実証済みの動作は **115200 baud固定** です。Linux `f_acm` はWindowsのCDC `SET_LINE_CODING`を`ttyGS0`のtermiosへ公開しないため、自動baud追従はできません。
5. 停止スクリプトは、追加したACM機能、UART termios、Cap 5V電源状態、gadgetのUDC bindingを開始前へ戻します。systemd、boot設定、ADB設定などの永続設定は変更しません。
6. 2026-11-26にSSHで実機 `CZ-JN1EEP`（`192.168.103.210`）を確認しました。OSはDebian 13.7、kernelは `6.18.39+rpt-rpi-v8`、Python 3.13.5あり、socatなし、GNSS UARTは `/dev/ttyS0`（`/dev/serial0`）です。
7. 人間の承認後、boot設定をPeripheralモードへ変更済みです。元設定は `/var/lib/gnss-cdc-bridge/config.txt.before-peripheral` に保存され、`usb-host-restore.sh`でハッシュ一致時だけ復元できます。現在は既存ADB gadgetへACMを一時追加でき、WindowsではADBとCOM16が同時列挙されました。
8. 実機検証ではNMEA 765文/765文および80文/80文のチェックサムが正常でした。公式の1回照会で `SW=URANUS6,V6.3.2.0`、`ATGM336H-AT6668-6N-74`を確認し、停止後はADBのみ・Cap電源0へ復帰しました。
9. `GnssToolKit3.exe` の更新処理を逆アセンブルで確認しました。更新用baudは460800固定ではなく、ツールで現在開いているCOMポートのbaudを取得して選びます。**COMを115200で開けば、更新中も115200が選ばれる**ため、115200固定CDCブリッジで対応できます。
10. 実更新では`UBF XOR okay`と`升级成功!`を確認しました。GNSSを約5秒電源断して再起動後、NMEA 128文/128文のチェックサムが正常で、MON-VERは `SW=URANUS6,V6.3.8.0`、`ATGM336H-AT6668-6N-74`を返しました。終了後はADBのみ・Cap電源0へ原状復帰しています。

## 収録ファイル

| ファイル | 用途 |
|---|---|
| `scripts/probe-cardputerzero.sh` | OS、カーネル、configfs、UDC、ADB、g_serial、Python、socat、UART占有、Cap電源を読み取り専用で調査 |
| `scripts/gnss-cdc-start.sh` | 一時CDC ACM gadgetを追加し、115200固定を既定としてブリッジを起動 |
| `scripts/gnss-cdc-enable.sh` | COMを開いた後、GNSS→Windows転送の手動ゲートを有効化 |
| `scripts/gnss_bridge.py` | `/dev/ttyGS0` と `/dev/ttyS0` のバイナリ透過ブリッジ |
| `scripts/gnss-cdc-stop.sh` | ブリッジ停止と原状復帰 |
| `scripts/gnss-nmea-soak.sh` | GNSS設定へ送信せずNMEAを既定600秒検証し、Cap電源を開始前へ復帰 |
| `scripts/usb-peripheral-prepare.sh` | boot設定をPeripheral向けに準備（明示承認後のみ実行、再起動はしない） |
| `scripts/usb-host-restore.sh` | 保存したboot設定を厳密に原状復帰（再起動はしない） |
| `tools/gnss_verify.py` | NMEAチェックサム受信と、読み取り専用CASIC `MON-VER` 照会 |
| `tools/at6668_diag.py` | AT6668の受動診断と、文書化済み読み出し照会（MON-VER、Signal Mask、CFG-NAVBAND、CFG-NMEA、CFG-MSG） |
| `tools/qzss_l1s_capture.py` | UARTを受信専用で連続記録し、`$QZQSM`をUTC受信時刻付きで抽出 |
| `tools/casic_raw_extract.py` | 既存`uart.raw`からCASIC/RXM2-SFRBXをオフライン抽出（デバイス通信なし） |
| `scripts/qzss-l1s-capture.sh` | 2026-12-08受信実験用の受動ロガー起動ラッパー |
| `docs/at6668-qzss-l1s-investigation.md` | Q1S/L1S、CASICコマンド、Signal Mask、QZQSM出力設定の技術調査 |
| `docs/casictool-qzss-l1s-analysis.md` | `jclark/casictool`、RXM2-SFRBX、QZQSM非依存経路の静的調査 |
| `LICENSES/casictool-MIT.txt` | 取り込んだCASIC parser参考実装のMITライセンス |
| `windows/start-ssh-virtual-com.ps1` | SSH＋com0com/com2tcp代替案の診断用補助。更新用途は未承認 |
| `tests/test_gnss_verify.py` | CASBINフレーム・チェックサムのローカルテスト |

## QZSS L1S / 災危通報の追加調査

V6.3.8.0のQZSS L1Sと`$QZQSM`について、静的解析、読み出し専用診断ツール、12月8日実験用ロガーを追加しました。調査の結論、確認済み事項、推測、未解決事項は[技術調査ノート](docs/at6668-qzss-l1s-investigation.md)に分離しています。

重要な中間結論は次のとおりです。

1. GnssToolKit3の`QZSS Q1S`は仕様上の`QZSS L1S`に対応します。
2. 実測`SM=00080CA9`では、V6.3.2定義上のL1S bit 22がOFFです。
3. `QZQSM`の有効化方法は手元の仕様書とツールに存在せず、推測コマンドは実装・送信していません。
4. 受信実験ロガーはUARTを受信専用で開き、GNSS設定、給電、SX1262を変更しません。

`jclark/casictool` の固定commitを追加調査し、既存ログ専用のCASIC抽出器を追加しました。上流はAT6558系を主対象とし、F8/AT6668向けにはメッセージID定義と汎用rate設定経路がありますが、QZSS L1SやRXM2-SFRBX payloadのデコーダはありません。AT6558向け設定CLIは取り込まず、MIT表記付きのストリーム解析部分だけを独立ツールへ反映しています。詳細は[追加調査ノート](docs/casictool-qzss-l1s-analysis.md)を参照してください。

2026-12-05のV6.3.8.0実機読み出しでは、`CFG-NAVBAND`が`signalBandAuto=1`、`sigidMask=0x00080CA9`を返し、TXT-SMと同じくL1S bit 22はOFFでした。`CFG-NMEA`はNMEA 4.11、`CFG-SATMASK`は正常応答しましたが、V6.3.2で定義された`CFG-MSG`全rate照会はACK-NACKでした。10秒の受信専用ロガー試験は9,413 bytes、NMEA 190/190文チェックサム正常、QZQSM 0文でした。詳細と実機JSONのSHA-256は技術調査ノートに記録しています。

## 調査結果

### 1. 既存コードと接続設定

- この作業フォルダは開始時点で空のGitリポジトリで、既存GNSS検証コードはありませんでした。
- Windowsの `C:\Users\tomin\.ssh\config` にCardputer Zero用Host定義はありませんでした。
- WindowsのADBには接続端末がなく、COMポートも列挙されませんでした。
- M5Stack/CardputerZero公式GPSアプリの実装を確認し、次を確定しました。
  - UART: `/dev/ttyS0`
  - 形式: 115200 8N1
  - Cap電源: `/sys/class/leds/ext_5v_out/brightness`
  - UARTを `flock` と `TIOCEXCL` で排他使用
  - SX1262/SPIは未使用

参考: [公式Cap-LoRa-1262-GPS](https://github.com/CardputerZero/Cap-LoRa-1262-GPS)、[Cardputer Zero公式ガイド](https://docs.m5stack.com/en/compute/cardputerzero/usage)

### 2. OS・USB Gadget・ADB

公式仕様上、Cardputer ZeroはRaspberry Pi CM0搭載のaarch64 Linux機です。右側USB-C2と物理USB SwitchのSlave位置でUSB deviceになります。ADBもこのSlave経路を使うため、独立した `g_serial` よりconfigfs composite gadgetへのACM追加が安全です。ただし実機では物理スイッチだけでなく、DWC2をPeripheralモードでbootする必要があります。

実機の付属 `/usr/share/APPLaunch/adb/cardputer-adb` も、Host設定をコメント化して `dtoverlay=dwc2,dr_mode=peripheral` を追加し、再起動する設計です。今回はUDCディレクトリがHost時にも存在するため付属スクリプトが切替不要と誤判定していました。

実機での確定項目は次のprobeで取得します。

```sh
sudo sh ./scripts/probe-cardputerzero.sh | tee /tmp/cardputerzero-gnss-probe.txt
```

probeは読み取り専用で、設定変更・モジュールロード・電源操作を行いません。

### 3. UARTとCap配線

Cap公式仕様はGNSS UARTを115200 8N1とし、Cap-Busのpin 1を `GPS_TX`、pin 2を `GPS_RX` としています。Cardputer Zero公式GPSアプリがLinux側で `/dev/ttyS0` を使うため、このデバイスをブリッジ対象とします。

CapコネクタにGNSS用RTS/CTS/DTR/DSR/RESET線はありません。公式更新配線も5V、GND、TX、RXの4本だけです。したがって更新ツールはハードウェアフロー制御やDTRリセットを必須にできません。ブリッジはCDC側DTR/RTSをbest-effortでUARTへ反映しますが、実配線上GNSSには届きません。

参考: [Cap LoRa-1262公式仕様・PinMap](https://docs.m5stack.com/en/cap/Cap_LoRa-1262)

### 4. 更新ツールとプロトコル

メーカー公式手順は次を指定しています。

```text
対象     : ATGM336H-6N / AT6668
PC接続   : 5V給電、UARTロジック3.3V、TX/RX交差、共通GND
UART     : 115200 baud / 8 data bits / no parity / 1 stop bit
更新対象 : AT6668-ATGM336H_6N74_V6380_20260525-2800.ubf
更新後   : 電源を切って再投入
失敗時   : 配線と電源安定性を確認し、再電源投入して再試行
```

参考: [M5Stack AT6668公式更新ガイド](https://docs.m5stack.com/en/guide/common/at6668_internal_fw_upgrade)

公式zipを静的確認した結果です。

```text
GnssToolKit3.0.159.zip
SHA-256  46A6BF6EDB3B20514C444617EA82DE2B4C4153030580BA577F983607B462DD73

GnssToolKit3.exe
SHA-256  8F132C971C5363B05D148E7A8F3863AAA18C4068C06B4D332C2A5CF541E0B24F
署名      Authenticode署名なし

AT6668-ATGM336H_6N74_V6380_20260525-2800.zip
SHA-256  AC35D9405286E5F2BA0B4293DD0C4D7A50887B5EBEA93CB25C09EC7FC951E6DD

AT6668-ATGM336H_6N74_V6380_20260525-2800.ubf
SHA-256  9220D0EF77EBBF5D1A7E16D9FB8CFFE8C071D14326EB031F94DA78A1993C1E42
内部表記  ATGM336H / V6.3.8.0 / 2026-05-25 15:41:35
```

`GnssToolKit3.exe` はQt 6/MinGW製の64-bitネイティブ実行ファイルです。更新処理を実行せず逆アセンブルした結果、baudの扱いを次のとおり確認しました。

1. 更新画面を開くと `QSerialPort::baudRate(AllDirections)` で、現在開いているCOMポートのbaudを取得します。
2. 取得値を `4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 576000, 921600` の表から検索します。
3. 受信機へ送る「更新baud」指定は、その表の1-byte indexです。115200はindex 5、460800はindex 7です。
4. baud指定のACK後、ツール自身の `QSerialPort::setBaudRate()` に渡す値も、手順1で取得した同じbaudです。
5. 更新終了後の再設定にも、元のCOM baudを使います。

したがって、実行ファイル内の `460800` は対応baud一覧の一要素であり、更新時に強制使用される定数ではありません。**GnssToolKit3でCOM16を115200/8N1として開いた状態から更新を開始すれば、更新中の選択値も115200です。** ただし、ツール上で別baudを選んだ場合はそのbaudが使われるため、実更新前に表示が115200であることを人間が目視確認します。

更新開始コマンドとして `$PCAS20*03` と `$PCAS20,UOR*67`、エラー表示として `Update baudrate ack error` も確認しています。CASIC仕様では `PCAS20` はオンライン更新開始コマンドです。実更新では手動送信せず、公式ツールの「升级导航代码」から送信しました。

Linux `f_acm` の `SET_LINE_CODING` はgadget内部の値として保持されるだけで、`/dev/ttyGS0`のtermiosへ伝播しません。実機でも`ttyGS0`からDTR/RTSを`TIOCMGET`できませんでした。CapのGNSS配線はTX/RX/GND/5Vだけなので、DTR/RTSは受信機へ届きません。したがって次を安全境界とします。

1. 公式ガイドどおり、GnssToolKit3で115200を選ぶフロー: CDCブリッジで利用可能。
2. GnssToolKit3で115200以外を選ぶフロー: 現ブリッジでは未対応。実書き込み禁止。
3. 115200以外が必要になった場合の候補: USB制御要求をuserspaceで取得するFunctionFS実装、またはbaud変更を確実に扱える3.3V USB-UARTアダプタ。

カーネル実装: [Linux `f_acm.c`](https://github.com/torvalds/linux/blob/master/drivers/usb/gadget/function/f_acm.c)

### 5. CASIC MON-VER

CASBINは `BA CE`、little-endian payload長、class、id、payload、32-bit加算チェックサムの順です。MON-VERはCFG以外のメッセージなので、CASIC R6仕様に従い `CFG-MSG` の `rate=0xFFFF`（即時に1回だけ出力）で照会します。周期設定の変更や保存は行いません。

```text
BA CE 04 00 06 01 0A 04 FF FF 0E 04 05 01
```

応答はclass `0A`、id `04`、64-byte payloadで、前半32 bytesがsoftware version、後半32 bytesがhardware versionです。[CASIC公式プロトコル仕様](https://m5stack-doc.oss-cn-shenzhen.aliyuncs.com/1173/CASIC_Multi-mode_Satellite_Navigation_Receiver_Protocol_Specification.pdf)の3.6、3.13.2、3.15.4に従っています。payloadなしのMON-VER直接送信では、この実機V6.3.2.0は応答しませんでした。

## 実機での事前検証手順

### 0. 物理条件

1. Cardputer Zeroを電源OFFにしてCap LoRa-1262を装着します。Capのホットプラグは禁止です。
2. SX1262は一切操作しませんが、Cap通電前に付属LoRaアンテナを装着してください。
3. USB SwitchをSlave位置（公式ガイドでは左／上）にし、PCは右側USB-C2へ接続します。
4. GPSアプリ、LoRaアプリ、UARTモニタを終了します。

### 1. スクリプト転送とprobe

`<user>` と `<cardputer-ip>` はCardputer Zeroの設定画面/IP Panelで確認した値に置き換えます。

```powershell
cd 'C:\Users\tomin\OneDrive\ドキュメント\ChatGPT\Cap LoRa-1262 V6.3.8.0'
scp -r .\scripts <user>@<cardputer-ip>:/tmp/gnss-cdc
scp .\tools\gnss_verify.py <user>@<cardputer-ip>:/tmp/gnss_verify.py
ssh <user>@<cardputer-ip>
```

Cardputer Zero側:

```sh
cd /tmp/gnss-cdc
sudo sh ./probe-cardputerzero.sh | tee /tmp/cardputerzero-gnss-probe.txt
```

次を満たすまでstartしません。

```text
/dev/ttyS0                 存在し、serial consoleではない
/sys/class/udc/*           1個以上存在
CONFIGFS/USB_CONFIGFS_ACM  built-inまたはmoduleで利用可能
python3                    利用可能
ext_5v_out/brightness      読み書き可能
/dev/ttyS0 holders         なし
```

### 2. 一時CDC ACMブリッジ開始

これはUSB再列挙とCap電源操作を伴うため、probe結果を確認した人間が実行します。

初回だけ、**明示的な承認後**にPeripheral起動設定を準備して再起動します。スクリプトはboot設定をバックアップしますが、自動再起動はしません。

```sh
sudo sh ./usb-peripheral-prepare.sh
sudo reboot
```

Hostへ完全復旧するときは、ブリッジ停止後に次を実行して再起動します。準備後にboot設定が別途編集されていた場合は、安全のため復元を拒否します。

```sh
sudo sh ./usb-host-restore.sh
sudo reboot
```

```sh
sudo sh ./gnss-cdc-start.sh --fixed-baud --gated
```

- 既存configfs gadgetがあれば `acm.gnss0` だけを追加し、ADB functionを残します。
- 既存gadgetがなければ `gnss_bridge` という一時gadgetを作成します。
- UARTが使用中、UDCがない、configfs ACMが作れない場合は変更を巻き戻して停止します。
- ログは `/run/gnss-cdc-bridge/bridge.log` です。
- `--gated`では、WindowsがCOMを開くまでGNSS→Windows転送を開始しません。接続前に開いた`ttyGS0`が`EIO`になるLinux `f_acm`の挙動を避けます。

Windowsのデバイスマネージャーで新しいCOM番号を確認します。COMが現れない場合、USB Switch、USB-C2、ケーブル、WindowsのUSBデバイス一覧を確認してください。

### 3. NMEAと双方向MON-VER確認

Windowsにpyserialがある場合、まずPowerShellで検証ツールを起動します。

```powershell
py .\tools\gnss_verify.py COM7 --wait-after-open
```

`COM7` は実際の番号に変更します。`ポートを開きました`と表示されたらCOMは開いたまま待機しています。別のSSH接続でゲートを有効化します。

```sh
sudo sh ./gnss-cdc-enable.sh
```

Windows側へ戻ってEnterを押すと、NMEAとMON-VERを検証します。

pyserialがない場合は、GnssToolKit3でCOMを115200 8N1として開いた後、別のSSH接続で`gnss-cdc-enable.sh`を実行し、NMEA表示を確認します。COMを閉じた後は古いNMEAを流さないためブリッジも停止し、次回はstartからやり直します。MON-VER検証はCardputer側でブリッジを停止してから `/dev/ttyS0` に対しても実行できます。

```sh
sudo sh ./gnss-cdc-stop.sh
sudo python3 /tmp/gnss_verify.py /dev/ttyS0
```

期待結果:

```text
NMEA: チェックサム正常が1文以上
MON-VER: checksum=OK
software: V6.3.2.0 相当（更新前）
hardware: ATGM336H系の識別
```

MON-VERは `CFG-MSG rate=0xFFFF` による1回出力の照会だけで、設定保存・再起動・更新モード移行をしません。

2026-11-26の実測結果:

```text
Windows CDC NMEA: 765文、チェックサム正常765文
再接続後NMEA:     80文、チェックサム正常80文
10分連続NMEA:     9600文、チェックサム正常9600文
MON-VER:          checksum=OK
software:         SW=URANUS6,V6.3.2.0
hardware:         ATGM336H-AT6668-6N-74
Windows COM:      COM16
GnssToolKit3:      COM16 / 115200 / 8N1、NMEA受信 7490 bps
Battery:          100%、4.201 V
```

10分連続NMEA試験はCardputer側で次を実行します。`gnss_verify.py`の `--nmea-only` を使うため、GNSSへコマンドは1 byteも送信しません。終了・エラー・中断時にはCap電源を開始前の値へ戻します。

```sh
sudo sh /tmp/gnss-cdc/gnss-nmea-soak.sh 600
```

### 4. 実更新結果（2026-11-26）

人間の明示承認後、Windowsの`GnssToolKit3`から次の条件で更新しました。

```text
Windows COM:      COM16
UART:             115200 baud / 8N1
ファイル:         AT6668-ATGM336H_6N74_V6380_20260525-2800.ubf
SHA-256:          9220D0EF77EBBF5D1A7E16D9FB8CFFE8C071D14326EB031F94DA78A1993C1E42
ツール内検査:     UBF XOR okay
更新結果:         升级成功!（成功）
```

成功表示後にツールを閉じ、公式手順どおりCap 5Vを0へ戻して約5秒待ち、再投入して確認しました。

```text
NMEA:             128文、チェックサム正常128文
MON-VER:          checksum=OK
software:         SW=URANUS6,V6.3.8.0
hardware:         ATGM336H-AT6668-6N-74
終了後Cap電源:    0（開始前の値）
USB gadget:       ffs.adbのみ、UDC=3f980000.usb
Windows ADB:      CardputerZero-3e357ee5 device
```

更新中もSX1262は操作せず、LoRa送信は行っていません。GNSS設定の保存・測位設定変更も行っていません。

### 5. 原状復帰

Wi-Fi SSHを残した状態で実行します。

```sh
sudo sh ./gnss-cdc-stop.sh
```

確認:

```sh
test ! -e /run/gnss-cdc-bridge && echo 'runtime state removed'
cat /sys/class/leds/ext_5v_out/brightness
```

開始前にADB gadgetがあった場合は元のUDCへ再bindします。USBは再列挙されるため、Windows側ADBセッションは一度切れてから戻ります。

実測では停止後に次を確認しました。

```text
/run/gnss-cdc-bridge  なし
Cap 5V brightness     0（開始前の値）
gadget functions      ffs.adbのみ
UDC                    3f980000.usbへ再bind
```

## ADB競合とg_serial

- **configfs composite + FunctionFS ADB**: 推奨。既存configへACMを追加できます。
- **`g_serial`**: 単機能gadgetとしてUDCを占有しやすく、ADBとの共存に不向きです。probeでは利用可否を確認しますが、自動ロードしません。
- **configfsでない既存gadget**: スクリプトは置換せず失敗させます。既存ADBを勝手に停止しません。
- **UART占有**: GPSアプリが `/dev/ttyS0` を排他使用するため、アプリを閉じない限りstartは拒否します。

## SSHトンネル＋仮想COMの代替案

USB Gadgetが利用できない場合、Cardputer側のUARTをTCPへ出し、SSH local forwardとWindowsのcom0com/com2tcpでCOM化できます。ただし、第三者製カーネルドライバの管理者インストールが必要で、単純raw TCPではCOMのbaud変更をCardputer側へ伝えられません。

このため代替案は次の位置づけです。

1. **NMEA/MON-VER診断**: 利用可能。
2. **ファームウェア更新**: RFC 2217によるbaud変更伝達まで実証できない限り使用禁止。
3. `windows/start-ssh-virtual-com.ps1` は診断補助のみ。実行前にCardputer側でlocalhost限定のTCP serial bridgeを用意する必要があります。

pySerialのRFC 2217 serverはbaudとRTS/DTR変更を伝達できますが、ネットワーク遅延と仮想COMドライバを追加するため、USB CDC ACMより故障点が増えます。参考: [pySerial RFC 2217公式例](https://github.com/pyserial/pyserial/blob/master/documentation/examples.rst)、[com0com README](https://github.com/datamancer/com0com/blob/master/com0com/ReadMe.txt)

## 失敗時の復旧

実書き込みを開始する前と開始後で扱いを分けます。

1. **事前検証中にCOMがアクセス拒否**: GnssToolKit3、Python、シリアルモニタをすべて閉じ、USB-C2を5秒抜いて差し直します。それでも復帰しなければWindowsを再起動します。実機ではUSB gadget再列挙後の`usbser`停止をWindows再起動で復旧できました。
2. **ブリッジまたはSSHが停止**: Cardputer Zero本体を再起動します。`/run/gnss-cdc-bridge`は消え、次回start時に既存ADB gadgetへACMを追加し直します。
3. **更新開始前のGnssToolKitエラー**: `$PCAS20`を手動で繰り返し送らず、ツールを閉じてブリッジを停止し、Capを再電源投入してNMEA/MON-VERから再検証します。
4. **更新開始後の失敗**: ツールが処理中の間は抜線しません。成功/失敗表示後に公式手順どおりGNSSを再電源投入し、同じ115200設定、安定した5V、正しいUBFで再試行します。MON-VERが返らなくてもbootloader待機の可能性があるため、設定変更や別ファームウェアを試さず公式更新手順へ戻ります。
5. **115200以外へのbaud変更を示すログが出た場合**: 静的解析結果と異なるため、現CDCブリッジでは続行禁止です。実書き込みを中止し、FunctionFS方式または3.3V USB-UART方式を先に検証します。

復旧中もSX1262にはアクセスせず、LoRa送信は行いません。

## 実更新へ進むための判定基準

次のすべてに合格した後、GnssToolKit3の「升级导航代码」を人間が操作します。

```text
[x] probeでOS/kernel/configfs/UDC/ADB構成を確認した
[x] /dev/ttyS0の占有プロセスがない
[x] NMEAを10分連続受信し、9600/9600文のチェックサム正常を確認した
[x] NMEA 765/765文および80/80文でチェックサム正常を確認した
[x] MON-VERで更新前V6.3.2.0を確認した
[x] Windows COMを閉じて再接続してもNMEAが復帰した
[x] GnssToolKit3が現在のCOM baudを更新baudに使うことを、書き込みを伴わない逆アセンブルで確認した
[x] GnssToolKit3の画面でCOM16・115200・8N1を確認し、NMEA受信7490 bpsを確認した
[x] USB接続を10分維持し、Cardputer Zeroのバッテリー100%（4.201 V）を確認した
[x] 正しい .ubf のSHA-256を確認した
[x] 停止スクリプトでADB/USB/Cap電源が元へ戻ることを確認した
[x] 失敗時は電源再投入して公式手順を再試行する方針を確認した
```

全項目の合格と人間の明示承認後に実更新を行い、V6.3.8.0への更新、再起動後のNMEA、MON-VER、原状復帰まで完了しました。

# Emulasi firmware ESP-NOW dengan Espressif

Tiga profil ESP32-S3 yang diuji adalah TX, RX-A, dan RX-B. Panduan ini memakai ESP-IDF v5.4.3 dan `esp-emu` v1.3.0 di Linux atau WSL. [Rilis esp-emu v1.3.0](https://github.com/espressif/esp-emulator/releases/tag/v1.3.0)

## Cara kerja

1. ESP-IDF membangun bootloader, tabel partisi, dan aplikasi untuk setiap peran. Skrip build menggabungkannya menjadi image flash 4 MB bernama `qemu-flash.bin`. Nama itu berasal dari alur QEMU dan image yang sama dapat dibaca oleh `esp-emu`.
2. `esp-emu` menjalankan ROM, bootloader, dan aplikasi pada model ESP32-S3. Skrip menjalankan tiga proses sejajar, masing-masing dengan soft AP dan backend jaringan terpisah. Setiap proses memiliki log UART dan log emulator. `BOOT` adalah event aplikasi setelah inisialisasi ESP-NOW, sedangkan `ESP-ROM:esp32s3` hanya menunjukkan eksekusi ROM.
3. Pada Wi-Fi yang teremulasi, `esp-emu` dapat menyertakan CSI sintetis datar pada frame yang memang diterima firmware. Opsi `--csi-replay` dapat mengganti data tersebut dengan sampel yang direkam sebelumnya. CLI v1.3.0 tidak mendokumentasikan penghubung frame Wi-Fi antarinstans. Penghubung `--thread-sim` berlaku untuk IEEE 802.15.4/Thread. Pada topologi penelitian, kedua RX memerlukan frame dari MAC TX yang sama sebelum firmware bisa menghasilkan `MARKER` dan `CSI` yang relevan. [Panduan jaringan dan CSI](https://github.com/espressif/esp-emulator/blob/v1.3.0/docs/guides/NETWORKING.md) · [Referensi CLI](https://github.com/espressif/esp-emulator/blob/v1.3.0/docs/guides/CLI.md)

[QEMU Espressif](docker-espnow.md#uji-boot-firmware-di-qemu) dapat dijalankan dengan image yang sama untuk memeriksa boot dan UART. Emulasi Wi-Fi ESP32-S3 tersedia di `esp-emu`, sementara matriks QEMU Espressif mencantumkannya sebagai periferal yang belum didukung. [Matriks periferal QEMU](https://github.com/espressif/esp-toolchain-docs/blob/main/qemu/README.md#supported-features)

## Jalankan tiga peran

Siapkan `esp-emu` dari rilis v1.3.0 dan tambahkan binarinya ke `PATH`. Untuk build langsung pada Linux atau WSL, aktifkan ESP-IDF v5.4.3. Jalankan perintah berikut dari root repo.

```bash
repo_dir="$PWD"
(cd firmware/espnow-s3 && CSI_FIRMWARE_OUTPUT_DIR="$repo_dir/runs/espemu-firmware" bash "$repo_dir/docker/build-firmware.sh")
python3 scripts/run_espemu.py --firmware-dir runs/espemu-firmware --output "runs/espemu-$(date -u +%Y%m%dT%H%M%SZ)"
```

Jika image sudah dibuat lewat `docker compose run --rm firmware`, gunakan direktori bawaan `runs/docker/firmware` dengan menghilangkan `--firmware-dir`. Gunakan `--emulator /path/to/esp-emu` jika biner berada di luar `PATH`. Batas default 25 detik berlaku untuk waktu host per proses.

Buka `summary.json` dan `tx.uart.log`, `rx-a.uart.log`, serta `rx-b.uart.log`. Ringkasan menyimpan versi emulator, SHA-256 image, jumlah event per peran, serta pesan dan ekspresi firmware pertama yang gagal jika terekam. Skrip mengembalikan status gagal jika salah satu peran belum mencapai satu `BOOT` aplikasi yang stabil selama pengamatan. `tx_api_accepted` menghitung pengembalian sukses dari API kirim. Bukti penerimaan membutuhkan event RX dengan identitas paket yang sesuai.

## Hasil pada 30 November 2026

| Uji | Hasil |
| --- | --- |
| Firmware pilot pada `f3dd949` | Ketiga image dibangun dan mencapai aplikasi. Ketiganya reboot sebelum event `BOOT` dengan `ESP_ERR_INVALID_ARG` pada `esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_11N)`. |
| Kontrol B/G/N pada salinan sementara | Masing-masing peran mencetak satu event `BOOT`. Dalam 15 detik waktu host, TX mencatat 1.489 permintaan dan seluruhnya diterima API. Kedua RX mencatat nol `MARKER` dan nol `CSI`. |
| Kontrol satu RX resmi Espressif | Contoh `csi_recv_router` tersambung ke AP virtual dan callback menghasilkan `CSI_DATA`. CSI bawaan berisi pasangan IQ `(0, 32)`. Uji `--csi-replay` memakai data sintetis dan menghasilkan tiga frame dengan RSSI −45 dBm dan 64 pasangan `(0, 16)` per frame. |
| QC sintetis host | Rekaman 12 detik menghasilkan 1.200 paket bersama. Saat kedua link diberi celah satu detik, hasilnya 1.100 paket bersama dan jeda maksimum 1.010 ms. |

Kontrol B/G/N mengubah argumen protokol pada salinan build menjadi `WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G | WIFI_PROTOCOL_11N`, yaitu kombinasi B/G/N yang didokumentasikan Espressif. Kanal, lebar kanal, dan konfigurasi laju peer TX tetap mengikuti sumber pilot. Keputusan adopsi untuk firmware pilot dan pengukuran sifat radionya perlu dibahas bersama Andi dan Owen. [Mode Wi-Fi ESP32-S3](https://docs.espressif.com/projects/esp-idf/en/v5.4/esp32s3/api-guides/wifi.html)

Untuk mengulang kontrol satu RX, build salinan [contoh router Espressif](https://github.com/espressif/esp-csi/tree/8633d67152db2808f141cc1595970aa9cf406045/examples/get-started/csi_recv_router) dengan target `esp32s3` dan set `CONFIG_EXAMPLE_WIFI_SSID` serta `CONFIG_EXAMPLE_WIFI_PASSWORD` sesuai AP virtual `esp-emu`. Contoh menghubungkan STA dan mengirim ping ke gateway virtual agar ada frame masuk. Untuk uji replay, jalankan image tersebut dengan `--csi-replay custom.csi --csi-replay-loop`. Fixture uji berisi satu baris `-45 -93` diikuti spasi dan `0010` yang diulang 64 kali tanpa pemisah. Periksa baris `CSI_DATA` pada UART. Log lokal tiap uji berada di `runs/`.

## Uji pencocokan dua RX di host

Gunakan simulator Python pada [panduan pilot](../espnow/README.md#verifikasi-tanpa-perangkat). Simulator membuat log TX, `MARKER`, dan `CSI` berlabel sintetis dengan urutan callback yang bergantian dan offset clock RX yang berbeda. QC mencocokkan `MARKER` dan `CSI` berdasarkan timestamp pada RX yang sama, lalu mencari identitas TX yang sama di kedua RX. Validasi radio dan kesamaan timestamp callback dilakukan saat pilot perangkat fisik.
## Simulasi tiga peran terhubung lewat UART virtual

Jalur ini menjalankan firmware TX, RX-A, dan RX-B pada tiga instans Espressif. TX membuat payload probe yang sama dengan firmware pilot. Relay host meneruskan byte payload dari UART1 TX ke UART1 kedua RX. Setiap RX menyiapkan buffer IQ sintetis dan memakai callback, antrean, serta logger firmware yang sama untuk menghasilkan format serial v1. ACK UART per probe membatasi antrean masukan emulator. ACK ini hanya bagian dari transport uji. UART0 menyimpan log aplikasi. [UART1-TCP Espressif](https://github.com/espressif/esp-emulator/blob/v1.3.0/docs/guides/CLI.md)

Build ini memakai overlay khusus dengan CONFIG_CSI_EMULATED_LINK=y. Gunakan direktori keluaran yang berbeda dari build radio. Setiap BOOT untuk emulasi menyatakan synthetic dan emulated_uart. Runner mewajibkan penanda itu pada ketiga peran sebelum mengirim probe.

Jalankan dari root repo pada Linux atau WSL dengan ESP-IDF v5.4.3 aktif dan esp-emu v1.3.0 di PATH. Instal paket host seperti pada panduan pilot atau gunakan PYTHONPATH lokal.

~~~bash
repo_dir="$PWD"
(cd firmware/espnow-s3 && \
  CSI_FIRMWARE_CONFIG_OVERLAY=profiles/emulated-link.defaults \
  CSI_FIRMWARE_OUTPUT_DIR="$repo_dir/runs/espemu-topology-firmware" \
  bash "$repo_dir/docker/build-firmware.sh")
suite="runs/topology-$(date -u +%Y%m%dT%H%M%SZ)"
(set -e
for scenario in baseline loss-a outage-b silent-b bad-marker-a duplicate-a; do
  PYTHONPATH=espnow/src python scripts/run_espemu_topology.py \
    --scenario "$scenario" --timeout 100 --output "$suite/$scenario"
done)
PYTHONPATH=espnow/src python scripts/run_espemu_topology.py \
  --scenario reboot-b --count 40 --timeout 18 --output "$suite/reboot-b"
~~~

Setiap skenario menyimpan log UART0, log emulator, dan report.json. Uji dengan aliran yang selesai juga menyimpan rekaman sintetis dan SHA-256 image firmware. Enam skenario utama berikut diverifikasi pada 30 November 2026 dengan 1.200 probe per skenario. Uji reset memakai 40 probe.

| Skenario | Perilaku yang harus terdeteksi |
| --- | --- |
| baseline | 1.200 probe bersama pada kedua link, tanpa drop antrean. |
| loss-a | RX-A kehilangan setiap probe ke-10. Sebanyak 1.080 probe bersama. |
| outage-b | RX-B kehilangan 400 probe di tengah sesi. Sebanyak 800 probe bersama, dengan celah sekitar empat detik. |
| silent-b | RX-B boot tanpa paket. QC melaporkan nol paket bersama. |
| bad-marker-a | Payload pada RX-A memiliki field reserved yang rusak. CSI tersisa tanpa marker dan pasangan bersama turun menjadi 1.199. |
| duplicate-a | Satu identitas aplikasi diduplikasi pada RX-A. QC menolak rekaman. |
| reboot-b | RX-B di-reset lewat kanal kontrol emulator ketika probe 20 diterima pada uji 40 probe. Dua BOOT berbeda terdeteksi dan rekaman sintetis tidak dibentuk. |

Baseline tambahan 3.000 probe mencocokkan semua pasangan di kedua RX tanpa drop antrean. Perbedaan konfigurasi kanal image dan host juga ditolak sebelum rekaman dibuat. Pada percobaan tanpa ACK, virtual UART kehilangan data ketika relay mengirim lebih cepat daripada RX mengonsumsinya. ACK per probe memisahkan kehilangan yang disuntikkan oleh skenario dari tekanan transport virtual.

Jalur ini menguji aplikasi dan ingest host. Frame 802.11, gain dan multipath ruang, rate RF, driver Wi-Fi, serta kecocokan timestamp hardware tetap menjadi pengukuran pilot. Data IQ uji hanya memeriksa representasi dan alignment.

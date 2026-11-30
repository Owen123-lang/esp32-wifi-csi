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

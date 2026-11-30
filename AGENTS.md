# Panduan kerja untuk agen

Repositori ini adalah basis pengembangan alat akuisisi Wi-Fi CSI bersama Andi dan Owen. Baca [Handover.md](Handover.md), [panduan akuisisi](docs/akuisisi.md), dan kode yang akan disentuh sebelum bekerja.

## Koordinasi perubahan

- Periksa branch, perubahan lokal, dan commit upstream sebelum mulai. Jaga perubahan yang sedang dikerjakan oleh Andi atau Owen.
- Jika ada perubahan upstream atau perbedaan antarsistem yang berdampak pada topologi, format serial, kualitas data, atau eksperimen, laporkan commit atau file terkait, dampak, dan usulan penyesuaiannya kepada Andi dan Owen. Tunggu kesepakatan sebelum mengubah bagian yang terdampak.
- Anggap router + 1 RX sebagai konfigurasi pilot yang terdokumentasi. Rancangan Andi memakai 1 TX + 2 RX ESP32-S3. Status keduanya sebagai konfigurasi yang akan didukung bersama masih perlu disepakati.
- Gunakan branch perubahan terpisah dan siapkan PR untuk ditinjau bersama ketika diminta. Jangan push atau membuka PR tanpa instruksi.

## Penamaan branch dan commit

Gunakan format `<tipe>/<topik>`. Tulis topik singkat dalam bahasa Inggris, dengan huruf kecil dan tanda hubung, tanpa nama orang. Contoh yang mengikuti format ini adalah `feat/espnow-three-board-pilot`.

| Tipe | Penggunaan |
| --- | --- |
| `feat/` | Fitur atau kemampuan baru |
| `fix/` | Perbaikan bug atau regresi |
| `chore/` | Pemeliharaan repo, alat, atau dependensi |
| `docs/` | Perubahan dokumentasi |
| `refactor/` | Perapian struktur kode dengan perilaku yang sama |
| `test/` | Penambahan atau perbaikan pengujian |
| `build/` | Perubahan proses build atau pengemasan |
| `ci/` | Perubahan alur CI |

Tulis setiap judul commit dalam bahasa Inggris dengan format `<tipe>: <ringkasan>`. Gunakan tipe dari tabel, misalnya `feat: Add Espressif firmware emulation`, `fix: Reject an incomplete serial recording`, atau `chore: Refresh build dependencies`.

## Perintah simulasi ESP32-S3

Jalankan dari root repo pada Linux atau WSL setelah mengaktifkan ESP-IDF v5.4.3 dan menyiapkan `esp-emu` v1.3.0. Untuk build melalui Docker dan penjelasan artefak, baca [panduan emulasi Espressif](docs/espemu-espnow.md).

```bash
repo_dir="$PWD"
(cd firmware/espnow-s3 && CSI_FIRMWARE_OUTPUT_DIR="$repo_dir/runs/espemu-firmware" bash "$repo_dir/docker/build-firmware.sh")
python3 scripts/run_espemu.py --firmware-dir runs/espemu-firmware --output "runs/espemu-$(date -u +%Y%m%dT%H%M%SZ)"
```

Periksa `summary.json` dan log UART per peran. Jalur ini menjalankan TX, RX-A, dan RX-B sebagai instans terpisah. Gunakan [simulator Python dan QC](espnow/README.md#verifikasi-tanpa-perangkat) untuk memeriksa pencocokan dua RX dari log sintetis, dan gunakan perangkat fisik untuk memvalidasi radio serta CSI.

Untuk uji integrasi lintas tiga instans, jalankan [suite UART virtual](docs/espemu-espnow.md#simulasi-tiga-peran-terhubung-lewat-uart-virtual) dengan overlay profiles/emulated-link.defaults. Gunakan image radio untuk perangkat fisik dan pastikan marker synthetic hanya muncul pada hasil emulasi.

## Firmware dan akuisisi

- Catat model board, commit firmware, versi ESP-IDF, konfigurasi radio, baud konsol, dan identitas build yang benar-benar dipasang. Simpan SSID, kata sandi, pemetaan COM lokal, data partisipan, rekaman serial mentah, dan build sementara di luar commit.
- Pertahankan alur `CSI_DATA`, `DIAM1`, dan `sampel.jsonl` selama kompatibilitasnya masih dibutuhkan oleh perekam. Bila format perlu berubah, sepakati cara membedakan versi dan perbarui parser serta pengujiannya bersama perubahan firmware.
- Pertahankan IQ sebelum kompensasi, panjang payload, indeks asli, timestamp perangkat, dan penanda bagian awal buffer yang tidak valid. Jangan mempertahankan pointer buffer milik driver setelah callback. Untuk pengembangan jalur akuisisi baru, salin data yang diperlukan di callback dan serialisasi di task terpisah.
- Untuk dua RX, gunakan identitas paket TX yang dapat ditelusuri di kedua link. Uji kecocokan CSI dengan marker di perangkat sebelum memakai hasil penyelarasan. Urutan callback maupun waktu kedatangan serial tidak dapat menggantikan identitas paket.
- Bedakan pemeriksaan source, tes parser, build, flash, dan uji radio fisik. Rekaman pilot tidak menetapkan laju efektif, parameter final, atau performa model untuk konfigurasi lain.

## Handover

Setelah perubahan substantif, perbarui [Handover.md](Handover.md) dengan tanggal, penanggung jawab, branch/commit, perubahan, verifikasi yang dilakukan, dan keputusan atau pekerjaan yang menunggu pihak lain.

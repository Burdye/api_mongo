# API Laundry MongoDB

Versi Flask + PyMongo dengan jalur dan format JSON yang mengikuti API MySQL. Tersedia CRUD untuk users, pelanggan, layanan, transaksi, detail transaksi, pembayaran, aturan denda, dan denda transaksi, serta `GET /check`.

## Menjalankan di Mac

Pastikan server MongoDB berjalan. Dari Terminal

```sh
cd ~/UAS-MBD/api_mongo
cp -n .env.example .env
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Jika belum ada `.venv`, buat dahulu dengan `python3 -m venv .venv`.

Sesuaikan `.env` dengan koneksi MongoDB yang digunakan

```env
MONGODB_CONNECTION=mongodb://localhost:27017/
DATABASE_NAME=db_laundry
API_PORT=5001
```

API berjalan di `http://127.0.0.1:5001`. Jika port tersebut sedang dipakai, jalankan `flask --app app run --port 5002` dan sesuaikan `base_url` di Bruno/Postman menjadi `http://127.0.0.1:5002`.

Impor `api_mongo.postman_collection.json` ke Postman atau Bruno. Alternatifnya, isi `base_url` dengan `http://127.0.0.1:5001`.

## Endpoint

| Method | Jalur | Fungsi |
| --- | --- | --- |
| GET | /check | Cek koneksi MongoDB |
| POST | /create | Tambah pelanggan |
| GET | /read | Baca pelanggan |
| PUT | /update/1 | Ubah pelanggan ID 1 |
| DELETE | /delete/1 | Hapus pelanggan ID 1 |

Untuk koleksi lain gunakan `/<nama_koleksi>/create`, `/<nama_koleksi>/read`, `/<nama_koleksi>/update/1`, dan `/<nama_koleksi>/delete/1`.

Nama koleksi yang tersedia adalah `users`, `pelanggan`, `layanan`, `transaksi`, `detail_transaksi`, `pembayaran`, `aturan_denda`, dan `denda_transaksi`. ID angka dibuat otomatis dan ditampilkan sebagai `id_pelanggan`, `id_layanan`, dan seterusnya.

Contoh POST `/create` dengan body JSON

```json
{
  "nama_pelanggan": "Andi",
  "no_hp": "081234567890",
  "alamat": "Makassar"
}
```

Contoh POST `/layanan/create`

```json
{
  "nama_layanan": "Cuci Setrika",
  "satuan": "kg",
  "harga": 8000,
  "estimasi_jam": 24
}
```

Untuk transaksi, `id_pelanggan` dan `id_user` harus merujuk dokumen yang sudah ada. Buat karyawan melalui `POST /users/create` dengan body JSON

```json
{
  "nama_karyawan": "Andi",
  "username": "andi",
  "role": "kasir"
}
```

Endpoint karyawan lain adalah `GET /users/read`, `PUT /users/update/1`, dan `DELETE /users/delete/1`. API ini mengelola data karyawan. Fitur login dan password belum tersedia.

Gunakan ID aktual ketika membuat detail, pembayaran, atau denda. API memeriksa referensi dan menolak penghapusan dokumen yang masih dirujuk. Pemeriksaan ini dilakukan oleh aplikasi dan tidak menjamin konsistensi jika beberapa operasi berjalan bersamaan atau data diubah langsung di MongoDB. Total dan denda dikirim oleh klien. Nilai desimal dikembalikan sebagai string.

Koleksi dan indeks unik dibuat saat diperlukan. Untuk database yang sudah berisi dokumen dengan ID angka, sesuaikan nilai `seq` di `_counters` ke ID terbesar tiap koleksi sebelum menambah data melalui API.

## Pengujian

```sh
python -m pip install -r requirements-dev.txt
python -m unittest -v
```

Tes memakai MongoDB tiruan di memori. Gunakan `GET /check` dan koleksi Postman untuk menguji dengan server MongoDB.

"""Tes alur API dengan MongoDB tiruan di memori."""
import unittest
from unittest.mock import patch

import mongomock

import app as api


def tearDownModule():
    api.client.close()


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient().db_laundry
        self.db.users.insert_one({"_id": 1, "nama_karyawan": "Admin"})
        self.patch = patch.object(api, "db", self.db)
        self.patch.start()
        self.client = api.app.test_client()

    def tearDown(self):
        self.patch.stop()

    def test_crud_and_relations(self):
        samples = [
            ("pelanggan", {"nama_pelanggan": "Andi", "no_hp": "081234"}),
            ("layanan", {"nama_layanan": "Cuci", "satuan": "kg", "harga": 8000}),
            ("transaksi", {"kode_nota": "NT-001", "id_pelanggan": 1, "id_user": 1,
                           "tgl_estimasi_selesai": "2026-12-22 10:00:00"}),
            ("detail_transaksi", {"id_transaksi": 1, "id_layanan": 1, "kuantitas": 2, "subtotal": 16000}),
            ("pembayaran", {"id_transaksi": 1, "metode": "tunai", "nominal_bayar": 16000}),
            ("aturan_denda", {"denda_per_hari": 2000}),
            ("denda_transaksi", {"id_transaksi": 1, "jumlah_hari_terlambat": 2, "nominal_denda": 4000}),
        ]
        for table, data in samples:
            with self.subTest(table=table):
                response = self.client.post(f"/{table}/create", json=data)
                self.assertEqual(response.status_code, 201, response.json)
                self.assertEqual(response.json["id"], 1)
                rows = self.client.get(f"/{table}/read").json
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0][api.RESOURCES[table]["id"]], 1)
                field = next(iter(data))
                response = self.client.put(f"/{table}/update/1", json={field: data[field]})
                self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.client.delete("/delete/1").status_code, 409)
        for table, _ in reversed(samples):
            self.assertEqual(self.client.delete(f"/{table}/delete/1").status_code, 200)
            self.assertEqual(self.client.delete(f"/{table}/delete/1").status_code, 404)

    def test_validation_and_unique(self):
        self.assertEqual(self.client.post("/create", json={}).status_code, 400)
        payload = {"nama_pelanggan": "Andi", "no_hp": "081234"}
        self.assertEqual(self.client.post("/create", json=payload).status_code, 201)
        self.assertEqual(self.client.post("/create", json=payload).status_code, 409)
        self.assertEqual(self.client.post("/transaksi/create", json={
            "kode_nota": "NT-002", "id_pelanggan": 99, "id_user": 1,
            "tgl_estimasi_selesai": "2026-12-22 10:00:00"
        }).status_code, 409)
        self.assertEqual(self.client.put("/update/1", json={"no_hp": None}).status_code, 400)
        self.assertEqual(self.client.get("/unknown/read").status_code, 404)

    def test_decimal_and_defaults(self):
        response = self.client.post("/aturan_denda/create", json={"denda_per_hari": "2000.50"})
        self.assertEqual(response.status_code, 201)
        row = self.client.get("/aturan_denda/read").json[0]
        self.assertEqual(row["denda_per_hari"], "2000.50")
        self.assertEqual(row["masa_tenggang_hari"], 0)
        self.assertTrue(row["aktif"])

    def test_users_with_existing_document(self):
        self.db.users.update_one({"_id": 1}, {"$set": {"username": "admin", "role": "admin", "password": "existing"}})
        payload = {"nama_karyawan": "Andi", "username": "andi", "role": "kasir"}
        response = self.client.post("/users/create", json=payload)
        self.assertEqual(response.status_code, 201, response.json)
        self.assertEqual(response.json["id"], 2)
        self.assertEqual(self.client.post("/users/create", json=payload).status_code, 409)
        rows = self.client.get("/users/read").json
        self.assertTrue(all("password" not in row for row in rows))
        self.assertEqual(self.client.put("/users/update/2", json={"role": "admin"}).status_code, 200)
        self.assertEqual(self.client.delete("/users/delete/2").status_code, 200)


if __name__ == "__main__":
    unittest.main()

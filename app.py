"""Flask CRUD API laundry dengan MongoDB."""
import os
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from bson.decimal128 import Decimal128
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError, ServerSelectionTimeoutError

load_dotenv()
app = Flask(__name__)
app.url_map.redirect_defaults = False

client = MongoClient(os.getenv("MONGODB_CONNECTION") or "mongodb://localhost:27017/",
                     serverSelectionTimeoutMS=3000)
db = client[os.getenv("DATABASE_NAME") or "db_laundry"]

# ID dokumen berupa bilangan agar jalur /update/1 sama dengan versi MySQL.
RESOURCES = {
    "users": {
    "id": "id_user",
    "fields": {
        "nama_karyawan": "str:100",
        "username": "str:50",
        "password": "str:255",
        "role": "str:255"
    },
    "required": ("nama_karyawan", "username", "password", "role"),
    "unique": ("username",),
},
    "pelanggan": {
        "id": "id_pelanggan",
        "fields": {"nama_pelanggan": "str:100", "no_hp": "str:15", "alamat": "str"},
        "required": ("nama_pelanggan", "no_hp"),
        "unique": ("no_hp",),
    },
    "layanan": {
        "id": "id_layanan",
        "fields": {"nama_layanan": "str:100", "satuan": "str:255",
                   "harga": "decimal:10", "estimasi_jam": "int"},
        "required": ("nama_layanan", "satuan", "harga"),
    },
    "transaksi": {
        "id": "id_transaksi",
        "fields": {"kode_nota": "str:20", "id_pelanggan": "ref:pelanggan",
                   "id_user": "ref:users", "tgl_masuk": "datetime",
                   "tgl_estimasi_selesai": "datetime", "total_biaya": "decimal:12",
                   "status_cucian": "str:20", "status_pembayaran": "str:20"},
        "required": ("kode_nota", "id_pelanggan", "id_user", "tgl_estimasi_selesai"),
        "unique": ("kode_nota",),
    },
    "detail_transaksi": {
        "id": "id_detail",
        "fields": {"id_transaksi": "ref:transaksi", "id_layanan": "ref:layanan",
                   "kuantitas": "decimal:5", "subtotal": "decimal:12", "catatan": "str:255"},
        "required": ("id_transaksi", "id_layanan", "kuantitas", "subtotal"),
    },
    "pembayaran": {
        "id": "id_pembayaran",
        "fields": {"id_transaksi": "ref:transaksi", "tgl_bayar": "datetime",
                   "metode": "str:255", "nominal_bayar": "decimal:12"},
        "required": ("id_transaksi", "metode", "nominal_bayar"),
    },
    "aturan_denda": {
        "id": "id_aturan_denda",
        "fields": {"denda_per_hari": "decimal:10", "masa_tenggang_hari": "int", "aktif": "bool"},
        "required": ("denda_per_hari",),
        "nonnull": ("masa_tenggang_hari", "aktif"),
    },
    "denda_transaksi": {
        "id": "id_denda",
        "fields": {"id_transaksi": "ref:transaksi", "jumlah_hari_terlambat": "int",
                   "nominal_denda": "decimal:12", "tgl_dikenakan": "datetime",
                   "status_denda": "str:20"},
        "required": ("id_transaksi", "jumlah_hari_terlambat", "nominal_denda"),
        "nonnull": ("tgl_dikenakan", "status_denda"),
    },
}


class BadPayload(ValueError):
    pass


class RelationError(Exception):
    pass


def convert_value(field, value, kind):
    if value is None:
        return None
    base, _, size = kind.partition(":")
    if base == "str":
        if not isinstance(value, str) or (size and len(value) > int(size)):
            raise BadPayload(f"{field} harus berupa teks" + (f" maksimal {size} karakter." if size else "."))
        return value
    if base in ("int", "ref"):
        if type(value) is not int or (base == "ref" and value < 1):
            raise BadPayload(f"{field} harus berupa bilangan bulat yang valid.")
        return value
    if base == "bool":
        if type(value) is not bool:
            raise BadPayload(f"{field} harus berupa boolean.")
        return value
    if base == "datetime":
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is not None:
                raise ValueError
            return parsed
        except (TypeError, ValueError):
            raise BadPayload(f"{field} harus berformat YYYY-MM-DD HH:MM:SS.") from None
    if base == "decimal":
        try:
            amount = Decimal(str(value))
            precision = int(size)
            if not amount.is_finite() or abs(amount) >= Decimal(10) ** (precision - 2):
                raise InvalidOperation
            if amount != amount.quantize(Decimal("0.01")):
                raise InvalidOperation
            return Decimal128(amount.quantize(Decimal("0.01")))
        except (InvalidOperation, ValueError):
            raise BadPayload(f"{field} harus berupa desimal dengan maksimal dua angka di belakang koma.") from None
    raise ValueError("Unknown field type")


def parse_payload(config, creating=False):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        raise BadPayload("Body harus berupa objek JSON.")
    unknown = set(data) - set(config["fields"])
    if unknown:
        raise BadPayload("Field tidak dikenal: " + ", ".join(sorted(unknown)))
    required = set(config["required"]) | set(config.get("nonnull", ()))
    missing = [field for field in required if (creating and field in config["required"] and field not in data)
               or (field in data and data[field] is None)]
    if missing:
        raise BadPayload("Field wajib tidak boleh kosong: " + ", ".join(sorted(missing)))
    return {field: convert_value(field, value, config["fields"][field]) for field, value in data.items()}


def check_references(config, data):
    for field, value in data.items():
        kind = config["fields"][field]
        if kind.startswith("ref:") and value is not None:
            target = kind.split(":", 1)[1]
            if db[target].find_one({"_id": value}, {"_id": 1}) is None:
                raise RelationError(f"{field} tidak ditemukan di {target}.")


def ensure_unique_indexes(resource, config):
    for field in config.get("unique", ()):
        options = {"partialFilterExpression": {field: {"$type": "string"}}} if resource == "users" else {}
        db[resource].create_index([(field, ASCENDING)], unique=True, **options)


def next_id(resource):
    if db["_counters"].find_one({"_id": resource}) is None:
        last = db[resource].find_one(sort=[("_id", DESCENDING)], projection={"_id": 1})
        if last and isinstance(last["_id"], int):
            db["_counters"].update_one({"_id": resource}, {"$max": {"seq": last["_id"]}}, upsert=True)
    counter = db["_counters"].find_one_and_update(
        {"_id": resource}, {"$inc": {"seq": 1}}, upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return counter["seq"]


def serialize(resource, doc):
    if resource == "users":
        result = {
            key: doc[key]
            for key in ("_id", *RESOURCES[resource]["fields"])
            if key in doc and key != "password"
        }
    else:
        result = dict(doc)

    result[RESOURCES[resource]["id"]] = result.pop("_id")

    for field, value in result.items():
        if isinstance(value, Decimal128):
            result[field] = str(value.to_decimal())
        elif isinstance(value, datetime):
            result[field] = value.isoformat()

    return result


@app.route("/check")
def check():
    try:
        client.admin.command("ping")
        return jsonify(message="MongoDB connection is healthy.")
    except PyMongoError:
        return jsonify(message="Koneksi MongoDB gagal."), 503


@app.route("/create", defaults={"resource": "pelanggan"}, methods=["POST"])
@app.route("/<resource>/create", methods=["POST"])
def create(resource):
    config = RESOURCES.get(resource)
    if config is None:
        return jsonify(message="Koleksi tidak ditemukan."), 404
    data = parse_payload(config, creating=True)
    check_references(config, data)
    ensure_unique_indexes(resource, config)
    if resource == "aturan_denda":
        data.setdefault("masa_tenggang_hari", 0)
        data.setdefault("aktif", True)
    if resource == "denda_transaksi":
        data.setdefault("tgl_dikenakan", datetime.now(timezone.utc).replace(tzinfo=None))
        data.setdefault("status_denda", "belum_dibayar")
    data["_id"] = next_id(resource)
    db[resource].insert_one(data)
    return jsonify(message="Data berhasil dibuat.", id=data["_id"]), 201


@app.route("/read", defaults={"resource": "pelanggan"})
@app.route("/<resource>/read")
def read(resource):
    if resource not in RESOURCES:
        return jsonify(message="Koleksi tidak ditemukan."), 404
    return jsonify([serialize(resource, doc) for doc in db[resource].find().sort("_id", DESCENDING)])


@app.route("/update/<int:id>", defaults={"resource": "pelanggan"}, methods=["PUT"])
@app.route("/<resource>/update/<int:id>", methods=["PUT"])
def update(resource, id):
    config = RESOURCES.get(resource)
    if config is None:
        return jsonify(message="Koleksi tidak ditemukan."), 404
    data = parse_payload(config)
    if db[resource].find_one({"_id": id}, {"_id": 1}) is None:
        return jsonify(message="Data tidak ditemukan."), 404
    check_references(config, data)
    ensure_unique_indexes(resource, config)
    result = db[resource].update_one({"_id": id}, {"$set": data})
    if not result.matched_count:
        return jsonify(message="Data tidak ditemukan."), 404
    return jsonify(message="Data berhasil diperbarui.")


@app.route("/delete/<int:id>", defaults={"resource": "pelanggan"}, methods=["DELETE"])
@app.route("/<resource>/delete/<int:id>", methods=["DELETE"])
def delete(resource, id):
    if resource not in RESOURCES:
        return jsonify(message="Koleksi tidak ditemukan."), 404
    # Periksa referensi seperti ON DELETE RESTRICT pada versi MySQL.
    for collection, config in RESOURCES.items():
        for field, kind in config["fields"].items():
            if kind == "ref:" + resource and db[collection].find_one({field: id}, {"_id": 1}):
                raise RelationError(f"Data masih digunakan di {collection}.")
    result = db[resource].delete_one({"_id": id})
    if not result.deleted_count:
        return jsonify(message="Data tidak ditemukan."), 404
    return jsonify(message="Data berhasil dihapus.")


@app.errorhandler(BadPayload)
def bad_payload(error):
    return jsonify(message=str(error)), 400


@app.errorhandler(RelationError)
def relation_error(error):
    return jsonify(message=str(error)), 409


@app.errorhandler(DuplicateKeyError)
def duplicate_error(_error):
    return jsonify(message="Data dengan nilai unik tersebut sudah ada."), 409


@app.errorhandler(ServerSelectionTimeoutError)
def connection_error(_error):
    return jsonify(message="Koneksi MongoDB gagal."), 503


@app.errorhandler(PyMongoError)
def database_error(_error):
    return jsonify(message="Operasi MongoDB gagal."), 500


if __name__ == "__main__":
    app.run(port=int(os.getenv("API_PORT", "5001")))

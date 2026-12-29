from pathlib import Path
import re


def test_inventory_upgrade_preserves_client_rows_and_adds_inventory_schema():
    migration = Path("migrations/001_inventory_upgrade.sql").read_text(encoding="utf-8").lower()

    assert "alter table clientes add column rut varchar(12) null unique" in migration
    for table in (
        "productos",
        "etiquetas",
        "producto_etiquetas",
        "ventas",
        "venta_items",
        "movimientos_stock",
    ):
        assert f"create table {table}" in migration
    assert not any(statement in migration for statement in ("drop table", "truncate ", "delete from"))


def test_compose_database_volume_keeps_legacy_physical_name():
    compose = Path("docker-compose.yml").read_text(encoding="utf-8")

    assert re.search(r"(?m)^  db_data:\s*\n    name: minimalcrud_db_data\s*$", compose)

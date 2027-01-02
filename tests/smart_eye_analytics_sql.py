"""Execute the exact query plans generated from production PHP manifests against synthetic SQLite fixtures.
MariaDB compatibility, real request/DB integration and deployment remain separate acceptance checks.
"""
import json
import os
import sqlite3
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parent.parent
plans = json.loads(subprocess.check_output([os.environ.get("PHP", "php"), str(root / "tests/smart_eye_analytics.php"), "--plans"], cwd=root))
db = sqlite3.connect(":memory:")
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE warehouses(id INTEGER PRIMARY KEY, manager_user_id INTEGER, deleted_at TEXT);
CREATE TABLE vendors(id INTEGER PRIMARY KEY, name TEXT, created_by INTEGER, deleted_at TEXT);
CREATE TABLE materials(id INTEGER PRIMARY KEY, code TEXT, created_by INTEGER, deleted_at TEXT);
CREATE TABLE processing_orders(id INTEGER PRIMARY KEY, warehouse_id INTEGER, vendor_id INTEGER, deleted_at TEXT, status TEXT);
CREATE TABLE processing_order_lines(id INTEGER PRIMARY KEY, order_id INTEGER, material_id INTEGER, target_material_id INTEGER, unit TEXT, deleted_at TEXT);
CREATE TABLE processing_receipts(id INTEGER PRIMARY KEY, line_id INTEGER, date TEXT, qty NUMERIC, scrap_qty NUMERIC, deleted_at TEXT, status TEXT);
CREATE TABLE projects(id INTEGER PRIMARY KEY, deleted_at TEXT);
CREATE TABLE purchase_orders(id INTEGER PRIMARY KEY, project_id INTEGER, vendor_id INTEGER, created_by INTEGER, deleted_at TEXT, expected_delivery_at TEXT);
CREATE TABLE purchase_order_items(id INTEGER PRIMARY KEY, po_id INTEGER, material_id INTEGER, unit TEXT);
CREATE TABLE goods_receipts(id INTEGER PRIMARY KEY, po_id INTEGER, warehouse_id INTEGER, received_at TEXT, deleted_at TEXT, status TEXT);
CREATE TABLE goods_receipt_items(id INTEGER PRIMARY KEY, grn_id INTEGER, po_item_id INTEGER, material_id INTEGER, unit TEXT, qty_received NUMERIC, qty_rejected NUMERIC);
INSERT INTO warehouses VALUES(1,71,NULL),(2,99,NULL),(3,71,'deleted');
INSERT INTO vendors VALUES(1,'visible',71,NULL),(2,'hidden',99,NULL),(3,'deleted',71,'deleted');
INSERT INTO materials VALUES(1,'A',71,NULL),(2,'B',71,NULL),(3,'C',71,NULL),(4,'hidden',99,NULL),(5,'deleted',71,'deleted'),(6,'unknown-owner',NULL,NULL);
INSERT INTO processing_orders VALUES(1,1,1,NULL,'sent'),(2,1,1,NULL,'completed'),(3,2,1,NULL,'sent'),(4,1,2,NULL,'sent'),(5,1,1,'deleted','completed'),(6,1,1,NULL,'draft'),(7,1,1,NULL,'sent'),(8,1,1,NULL,'sent');
INSERT INTO processing_order_lines VALUES(1,1,1,2,'kg',NULL),(2,2,1,3,'piece',NULL),(3,3,1,2,'kg',NULL),(4,4,1,2,'kg',NULL),(5,5,1,2,'kg',NULL),(6,6,1,2,'kg',NULL),(7,1,1,2,'kg','deleted'),(8,7,1,4,'kg',NULL),(9,8,6,2,'kg',NULL);
INSERT INTO projects VALUES(1,NULL),(2,'deleted');
""")
start, today = plans['scrap']['all']['from'], plans['scrap']['all']['to']
db.executemany("INSERT INTO processing_receipts VALUES(?,?,?,?,?,?,?)", [
    (1,1,start,10,2,None,'posted'), (2,1,today,5,1,None,'posted'),
    (3,2,today,4,1,None,'posted'),
    (4,1,'2000-01-01',100,100,None,'posted'), (5,1,today,100,100,None,'draft'),
    (6,1,today,100,100,'deleted','posted'), (7,3,today,1,4,None,'posted'),
    (8,4,today,1,8,None,'posted'), (9,5,today,100,100,None,'posted'),
    (10,6,today,100,100,None,'posted'), (11,7,today,100,100,None,'posted'),
    (12,8,today,1,6,None,'posted'), (13,9,today,1,7,None,'posted'),
])
db.executemany("INSERT INTO purchase_orders VALUES(?,?,?,?,?,?)", [
    (1,1,1,71,None,start), (2,1,2,71,None,start), (3,1,1,99,None,start),
    (4,1,1,71,'deleted',start), (5,2,1,71,None,start), (6,1,3,71,None,start)
])
db.executemany("INSERT INTO purchase_order_items VALUES(?,?,?,?)",[
    (1,1,1,'kg'),(2,1,2,'piece'),(3,2,1,'kg'),(4,3,1,'kg'),(5,4,1,'kg'),(6,5,1,'kg'),
    (7,1,4,'kg'),(8,6,1,'kg')
])
db.executemany("INSERT INTO goods_receipts VALUES(?,?,?,?,?,?)", [
    (1,1,1,start,None,'posted'), (2,1,1,today,None,'posted'),
    (3,1,1,today,None,'draft'), (4,2,1,today,None,'posted'),
    (5,3,1,today,None,'posted'), (6,1,2,today,None,'posted'),
    (7,1,1,today,'deleted','posted'), (8,4,1,today,None,'posted'),
    (9,5,1,today,None,'posted'), (10,1,1,'2000-01-01',None,'posted'), (11,6,1,today,None,'posted')
])
db.executemany("INSERT INTO goods_receipt_items VALUES(?,?,?,?,?,?,?)", [
    (1,1,1,1,'kg',4,0),(2,2,1,1,'kg',2,3),(3,2,2,2,'piece',0,1),
    (4,2,2,2,'piece',0,0), # empty excluded
    (5,3,1,1,'kg',1,9),(6,4,3,1,'kg',1,0),(7,5,4,1,'kg',1,0),
    (8,6,1,1,'kg',1,0),(9,7,1,1,'kg',1,0),(10,8,5,1,'kg',1,0),
    (11,9,6,1,'kg',1,0),(12,10,1,1,'kg',1,0),(13,2,3,1,'kg',1,0), # forged mismatch
    (14,2,7,4,'kg',1,0),(15,11,8,1,'kg',1,0)
])
def rows(topic, scope):
    p=plans[topic][scope]
    return [dict(r) for r in db.execute(p["sql"],p["params"])]
scrap=rows("scrap","own")
assert [(r["unit"],r["n"],r["accepted"],r["scrap"]) for r in scrap]==[("kg",2,15,3),("piece",1,4,1)],scrap
all_scrap=rows("scrap","all")
assert len(all_scrap)==4 and all_scrap[0]["scrap"]==15,all_scrap
sup=rows("suppliers","own")
assert len(sup)==1 and (sup[0]["n"],sup[0]["rejected_lines"],sup[0]["late_lines"])==(3,2,2),sup
all_sup=rows("suppliers","all")
assert len(all_sup)==2 and all_sup[0]["n"]==6 and all_sup[1]["n"]==1,all_sup
print("PASS exact PHP query-plan execution: mixed units isolated, pending/deleted/out-of-window rows excluded, restricted own scopes, mismatched receipt and empty lines excluded")

"""POS / inventory: products, stock per branch, sales, void, reports. Opt-in per gym."""
import pytest
from conftest import Api, signup


@pytest.fixture
def gym(client, admin):
    owner = signup(client, plan="premium")
    for k in ("pos", "cash_summary", "expenses"):
        admin.put(f"/platform/tenants/{owner.org_id}/features/{k}", {"enabled": True})
    return owner


def test_off_by_default(client):
    owner = signup(client, plan="premium")
    assert owner.get("/pos/products").status_code == 402


def test_sell_void_and_reports(client, gym: Api):
    whey = gym.post("/pos/products", {"name": "Whey 1kg", "category": "supplements", "price": 3000, "cost": 2200,
                                      "opening_stock": 3, "low_stock_at": 1}).json()
    water = gym.post("/pos/products", {"name": "Water", "category": "drinks", "price": 20, "cost": 8,
                                       "opening_stock": 50}).json()
    shake = gym.post("/pos/products", {"name": "Protein shake", "category": "services", "price": 120,
                                       "track_stock": False}).json()
    assert whey["stock"] == 3 and shake["stock"] is None

    r = gym.post("/pos/sales", {"items": [{"product_id": whey["id"], "qty": 4}]})
    assert r.status_code == 400 and "Only 3" in r.json()["detail"]
    m = gym.post("/members", {"full_name": "Anil Reddy", "phone": "9777700001"}).json()
    r = gym.post("/pos/sales", {"items": [{"product_id": whey["id"], "qty": 2}, {"product_id": water["id"], "qty": 5},
                                          {"product_id": shake["id"], "qty": 1}],
                                "member_id": m["id"], "method": "upi", "discount": 20})
    assert r.status_code == 201, r.text
    sale = r.json()
    assert sale["total"] == 6200 and sale["customer_name"] == "Anil Reddy"
    gym.post("/pos/sales", {"items": [{"product_id": water["id"], "qty": 2}]})

    stock = {p["name"]: p for p in gym.get("/pos/products").json()["items"]}
    assert stock["Whey 1kg"]["stock"] == 1 and stock["Whey 1kg"]["low_stock"] and stock["Water"]["stock"] == 43
    receipt = gym.get(f"/pos/sales/{sale['id']}/receipt").text
    assert "Whey 1kg × 2" in receipt and "₹6200" in receipt

    summ = gym.get("/pos/summary").json()
    assert summ["sales_total"] == 6240 and summ["bills"] == 2
    assert summ["top_products"][0]["name"] == "Whey 1kg" and summ["cost_of_goods"] == 4400 + 56
    assert [p["name"] for p in summ["low_stock"]] == ["Whey 1kg"]

    cash = gym.get("/reports/cash-summary").json()
    assert cash["by_method"]["upi"] == 6200 and cash["cash_in_hand"] == 40
    pnl = gym.get("/reports/pnl").json()
    assert pnl["shop_sales"] == 6240 and pnl["revenue"] == 6240

    assert gym.post(f"/pos/sales/{sale['id']}/void", {"reason": "Returned"}).json()["status"] == "void"
    assert gym.post(f"/pos/sales/{sale['id']}/void", {"reason": "again"}).status_code == 400
    stock = {p["name"]: p for p in gym.get("/pos/products").json()["items"]}
    assert stock["Whey 1kg"]["stock"] == 3 and stock["Water"]["stock"] == 48
    assert gym.get("/pos/summary").json()["sales_total"] == 40
    assert gym.get("/pos/sales").json()["total"] == 40


def test_stock_adjustments_and_permissions(client, gym: Api):
    p = gym.post("/pos/products", {"name": "Towel", "price": 250, "cost": 120}).json()
    assert gym.post(f"/pos/products/{p['id']}/stock", {"qty": -1, "reason": "adjust"}).status_code == 400
    assert gym.post(f"/pos/products/{p['id']}/stock", {"qty": 10, "unit_cost": 110}).json()["stock"] == 10
    assert gym.post(f"/pos/products/{p['id']}/stock", {"qty": -2, "reason": "adjust",
                                                       "notes": "damaged"}).json()["stock"] == 8
    assert len(gym.get(f"/pos/products/{p['id']}/stock-history").json()) == 2
    b = gym.get("/branches").json()[0]
    gym.post("/staff", {"full_name": "Desk D", "phone": "9666600012", "password": "DeskPass123",
                        "role": "front_desk", "branch_id": b["id"]})
    desk = Api(client).login("9666600012", "DeskPass123")
    desk.org_id = gym.org_id
    assert desk.post("/pos/sales", {"items": [{"product_id": p["id"], "qty": 1}]}).status_code == 201
    assert desk.post("/pos/products", {"name": "X Y", "price": 1}).status_code == 403
    assert desk.post(f"/pos/products/{p['id']}/stock", {"qty": 5}).status_code == 403

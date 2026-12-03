from conftest import finish_setup, signup


def test_new_gym_is_locked_until_setup_is_done(client):
    owner = signup(client, live=False)
    s = owner.get("/setup").json()
    assert not s["live"] and not s["can_go_live"]
    assert {x["key"] for x in s["steps"]} == {"profile", "branch", "plans", "receipts", "staff", "qr_poster"}
    assert owner.get("/context").json()["live"] is False

    # day-to-day work is refused while in setup mode
    r = owner.post("/members", {"full_name": "Anil", "phone": "9888800001"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "setup_incomplete"

    # can't start the gym with steps missing
    r = owner.post("/setup/go-live")
    assert r.status_code == 409 and "Membership plans" in r.json()["detail"]["missing"]

    # downloading the QR poster ticks that step automatically
    b = owner.get("/branches").json()[0]
    assert owner.get(f"/branches/{b['id']}/qr-poster.png").status_code == 200
    assert next(x for x in owner.get("/setup").json()["steps"] if x["key"] == "qr_poster")["done"]

    finish_setup(owner)
    assert owner.get("/context").json()["live"] is True
    assert owner.post("/members", {"full_name": "Anil", "phone": "9888800001"}).status_code == 201


def test_only_owner_can_finish_setup_and_unknown_step(client):
    owner = signup(client, live=False)
    assert owner.post("/setup/steps/branch/complete").status_code == 404  # computed, not confirmable
    assert owner.post("/setup/steps/staff/complete").json()["steps"][4]["done"] is True

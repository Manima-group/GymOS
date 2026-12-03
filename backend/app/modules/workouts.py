"""Workout & diet plans and body measurements (feature `workouts`, OFF by default).

Trainers keep a library of templates (a starter library can be added with one tap), assign a copy to a
member and tweak it; members see their plans and progress in the member app.
"""
import copy
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import TenantContext, get_current_user, require
from app.core.entitlements import enabled_features, org_is_operational
from app.core.errors import bad_request
from app.models import Measurement, Member, MemberPlan, Organization, User, WorkoutTemplate

router = APIRouter(tags=["workouts & diet"])
KIND = "^(workout|diet)$"


def _ex(name, sets, reps, rest="60s", notes=""):
    return {"name": name, "sets": sets, "reps": reps, "rest": rest, "notes": notes}


STARTER = [
    {"kind": "workout", "name": "Beginner full body (3 days)", "level": "beginner", "goal": "general fitness",
     "description": "Mon / Wed / Fri. Learn the basic lifts with light weights.",
     "content": {"days": [
         {"title": "Day A", "items": [_ex("Treadmill walk (warm-up)", 1, "10 min"), _ex("Goblet squat", 3, "12"),
                                      _ex("Push-ups (knees if needed)", 3, "10"), _ex("Lat pulldown", 3, "12"),
                                      _ex("Plank", 3, "30s")]},
         {"title": "Day B", "items": [_ex("Cycling (warm-up)", 1, "10 min"), _ex("Leg press", 3, "12"),
                                      _ex("Dumbbell bench press", 3, "10"), _ex("Seated cable row", 3, "12"),
                                      _ex("Crunches", 3, "15")]},
         {"title": "Day C", "items": [_ex("Cross trainer (warm-up)", 1, "10 min"), _ex("Dumbbell lunges", 3, "10 each"),
                                      _ex("Shoulder press machine", 3, "12"), _ex("Dumbbell row", 3, "10 each"),
                                      _ex("Leg raises", 3, "12")]}]}},
    {"kind": "workout", "name": "Push / Pull / Legs (6 days)", "level": "intermediate", "goal": "muscle gain",
     "description": "Push, Pull, Legs, repeat. Rest on Sunday.",
     "content": {"days": [
         {"title": "Push", "items": [_ex("Barbell bench press", 4, "8", "90s"), _ex("Incline dumbbell press", 3, "10"),
                                     _ex("Overhead press", 3, "8", "90s"), _ex("Lateral raises", 3, "15"),
                                     _ex("Triceps pushdown", 3, "12")]},
         {"title": "Pull", "items": [_ex("Deadlift", 3, "5", "2 min"), _ex("Pull-ups / assisted", 3, "8"),
                                     _ex("Barbell row", 3, "10"), _ex("Face pulls", 3, "15"),
                                     _ex("Dumbbell curls", 3, "12")]},
         {"title": "Legs", "items": [_ex("Back squat", 4, "8", "2 min"), _ex("Romanian deadlift", 3, "10"),
                                     _ex("Leg press", 3, "12"), _ex("Leg curl", 3, "12"), _ex("Calf raises", 4, "15")]}]}},
    {"kind": "diet", "name": "Fat loss - vegetarian (~1600 kcal)", "level": "beginner", "goal": "fat loss",
     "description": "Simple Indian vegetarian meals. Drink 3-4 litres of water a day.",
     "content": {"meals": [
         {"title": "Early morning", "time": "6:30 AM", "items": ["Warm water with lemon", "5 soaked almonds"]},
         {"title": "Breakfast", "time": "8:30 AM", "items": ["Vegetable oats upma or 2 moong dal chillas",
                                                            "1 glass buttermilk"]},
         {"title": "Lunch", "time": "1:00 PM", "items": ["2 phulkas", "1 bowl dal", "1 bowl sabzi", "Salad",
                                                        "Curd"]},
         {"title": "Evening", "time": "5:00 PM", "items": ["Roasted chana or sprouts", "Green tea"]},
         {"title": "Dinner", "time": "8:00 PM", "items": ["Paneer bhurji (100 g) or tofu", "Sauteed vegetables"]}]}},
    {"kind": "diet", "name": "Muscle gain - non-veg (~2600 kcal)", "level": "intermediate", "goal": "muscle gain",
     "description": "High protein. About 1.6 g protein per kg body weight.",
     "content": {"meals": [
         {"title": "Breakfast", "time": "8:00 AM", "items": ["4 egg whites + 2 whole eggs", "2 slices brown bread",
                                                            "1 banana"]},
         {"title": "Mid-morning", "time": "11:00 AM", "items": ["Peanut butter sandwich", "1 glass milk"]},
         {"title": "Lunch", "time": "1:30 PM", "items": ["1 cup rice + 2 rotis", "150 g chicken curry", "Dal",
                                                        "Salad"]},
         {"title": "Pre-workout", "time": "5:00 PM", "items": ["Black coffee", "1 banana", "Handful of dates"]},
         {"title": "Post-workout", "time": "7:30 PM", "items": ["Whey protein or 200 g curd"]},
         {"title": "Dinner", "time": "9:00 PM", "items": ["150 g fish/chicken", "2 rotis", "Vegetables"]}]}},
]


def _validate_content(kind: str, content: dict) -> dict:
    key = "days" if kind == "workout" else "meals"
    blocks = content.get(key)
    if not isinstance(blocks, list) or not blocks:
        raise bad_request(f"A {kind} plan needs at least one entry in '{key}'")
    if len(blocks) > 14:
        raise bad_request("At most 14 days/meals")
    for b in blocks:
        if not isinstance(b, dict) or not str(b.get("title", "")).strip() or not isinstance(b.get("items"), list):
            raise bad_request(f"Each entry in '{key}' needs a title and a list of items")
        if len(b["items"]) > 40:
            raise bad_request("At most 40 items per day/meal")
    return {key: blocks}


# ======================= Templates =======================
class TemplateIn(BaseModel):
    kind: str = Field(pattern=KIND)
    name: str = Field(min_length=2, max_length=120)
    level: str = Field("beginner", pattern="^(beginner|intermediate|advanced)$")
    goal: str = Field("", max_length=40)
    description: str = Field("", max_length=1000)
    content: dict


class TemplatePatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    level: str | None = Field(None, pattern="^(beginner|intermediate|advanced)$")
    goal: str | None = Field(None, max_length=40)
    description: str | None = Field(None, max_length=1000)
    content: dict | None = None
    is_active: bool | None = None


def template_out(t: WorkoutTemplate) -> dict:
    return {"id": t.id, "kind": t.kind, "name": t.name, "level": t.level, "goal": t.goal,
            "description": t.description, "content": t.content, "is_active": t.is_active}


@router.get("/workout-templates")
def list_templates(kind: str | None = Query(None, pattern=KIND),
                   ctx: TenantContext = Depends(require("members.read", "workouts"))):
    stmt = select(WorkoutTemplate).where(WorkoutTemplate.org_id == ctx.org_id, WorkoutTemplate.is_active.is_(True))
    if kind:
        stmt = stmt.where(WorkoutTemplate.kind == kind)
    return [template_out(t) for t in ctx.db.scalars(stmt.order_by(WorkoutTemplate.kind, WorkoutTemplate.name))]


@router.post("/workout-templates", status_code=201)
def create_template(body: TemplateIn, ctx: TenantContext = Depends(require("workouts.write", "workouts"))):
    t = WorkoutTemplate(org_id=ctx.org_id, kind=body.kind, name=body.name, level=body.level, goal=body.goal,
                        description=body.description, content=_validate_content(body.kind, body.content),
                        created_by=ctx.user.id)
    ctx.db.add(t)
    ctx.db.commit()
    return template_out(t)


@router.post("/workout-templates/starter", status_code=201)
def add_starter_library(ctx: TenantContext = Depends(require("workouts.write", "workouts"))):
    """Adds ready-made plans (2 workouts, 2 Indian diets) the gym can use or edit. Safe to press twice."""
    have = set(ctx.db.scalars(select(WorkoutTemplate.name).where(WorkoutTemplate.org_id == ctx.org_id)))
    added = []
    for spec in STARTER:
        if spec["name"] in have:
            continue
        t = WorkoutTemplate(org_id=ctx.org_id, created_by=ctx.user.id, **copy.deepcopy(spec))
        ctx.db.add(t)
        added.append(t)
    ctx.db.commit()
    return {"added": len(added), "templates": [template_out(t) for t in added]}


@router.patch("/workout-templates/{template_id}")
def update_template(template_id: int, body: TemplatePatch,
                    ctx: TenantContext = Depends(require("workouts.write", "workouts"))):
    t = ctx.owned(WorkoutTemplate, template_id)
    data = body.model_dump(exclude_unset=True)
    if data.get("content") is not None:
        data["content"] = _validate_content(t.kind, data["content"])
    for k, v in data.items():
        if v is not None:
            setattr(t, k, v)
    ctx.db.commit()
    return template_out(t)


# ======================= Member plans =======================
class AssignIn(BaseModel):
    template_id: int | None = None
    kind: str | None = Field(None, pattern=KIND)
    title: str | None = Field(None, max_length=120)
    content: dict | None = None
    notes: str = Field("", max_length=1000)
    start_date: date | None = None
    replace_current: bool = Field(True, description="deactivate the member's current plan of the same kind")


class PlanPatch(BaseModel):
    title: str | None = Field(None, max_length=120)
    content: dict | None = None
    notes: str | None = Field(None, max_length=1000)
    is_active: bool | None = None


def plan_out(p: MemberPlan, names: dict | None = None) -> dict:
    return {"id": p.id, "member_id": p.member_id, "template_id": p.template_id, "kind": p.kind, "title": p.title,
            "notes": p.notes, "content": p.content, "start_date": p.start_date, "is_active": p.is_active,
            "assigned_by": p.assigned_by, "assigned_by_name": (names or {}).get(p.assigned_by),
            "updated_at": p.updated_at}


def _names(db: Session, ids) -> dict:
    ids = {i for i in ids if i}
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


@router.post("/members/{member_id}/plans", status_code=201)
def assign_plan(member_id: int, body: AssignIn, ctx: TenantContext = Depends(require("workouts.write", "workouts"))):
    m = ctx.owned(Member, member_id)
    if body.template_id:
        t = ctx.owned(WorkoutTemplate, body.template_id)
        kind, title, content = t.kind, body.title or t.name, copy.deepcopy(t.content)
        if body.content:
            content = _validate_content(kind, body.content)
    else:
        if not (body.kind and body.title and body.content):
            raise bad_request("Pick a template, or give kind, title and content")
        kind, title, content = body.kind, body.title, _validate_content(body.kind, body.content)
    if body.replace_current:
        for old in ctx.db.scalars(select(MemberPlan).where(MemberPlan.member_id == m.id, MemberPlan.kind == kind,
                                                           MemberPlan.is_active.is_(True))):
            old.is_active = False
    p = MemberPlan(org_id=ctx.org_id, member_id=m.id, template_id=body.template_id, kind=kind, title=title,
                   content=content, notes=body.notes, start_date=body.start_date or date.today(),
                   assigned_by=ctx.user.id)
    ctx.db.add(p)
    ctx.db.commit()
    return plan_out(p, _names(ctx.db, [ctx.user.id]))


@router.get("/members/{member_id}/plans")
def member_plans(member_id: int, include_old: bool = False,
                 ctx: TenantContext = Depends(require("members.read", "workouts"))):
    m = ctx.owned(Member, member_id)
    stmt = select(MemberPlan).where(MemberPlan.member_id == m.id)
    if not include_old:
        stmt = stmt.where(MemberPlan.is_active.is_(True))
    rows = list(ctx.db.scalars(stmt.order_by(MemberPlan.id.desc())))
    names = _names(ctx.db, [r.assigned_by for r in rows])
    return [plan_out(r, names) for r in rows]


@router.patch("/member-plans/{plan_id}")
def edit_member_plan(plan_id: int, body: PlanPatch, ctx: TenantContext = Depends(require("workouts.write", "workouts"))):
    p = ctx.db.get(MemberPlan, plan_id)
    if not p or p.org_id != ctx.org_id:
        raise bad_request("Plan not found")
    ctx.owned(Member, p.member_id)  # branch scope
    data = body.model_dump(exclude_unset=True)
    if data.get("content") is not None:
        data["content"] = _validate_content(p.kind, data["content"])
    for k, v in data.items():
        if v is not None:
            setattr(p, k, v)
    ctx.db.commit()
    return plan_out(p)


# ======================= Measurements =======================
def _dec(lo, hi):
    return Field(None, ge=lo, le=hi)


class MeasurementIn(BaseModel):
    measured_on: date | None = None
    weight_kg: Decimal | None = _dec(20, 300)
    height_cm: Decimal | None = _dec(90, 250)
    body_fat_percent: Decimal | None = _dec(2, 70)
    chest_cm: Decimal | None = _dec(40, 200)
    waist_cm: Decimal | None = _dec(40, 200)
    hips_cm: Decimal | None = _dec(40, 200)
    arms_cm: Decimal | None = _dec(10, 80)
    notes: str = Field("", max_length=500)

    @field_validator("measured_on")
    @classmethod
    def not_future(cls, v):
        if v and v > date.today():
            raise ValueError("date can't be in the future")
        return v


FIELDS = ["weight_kg", "height_cm", "body_fat_percent", "chest_cm", "waist_cm", "hips_cm", "arms_cm"]


def m_out(x: Measurement) -> dict:
    d = {"id": x.id, "measured_on": x.measured_on, "notes": x.notes, **{f: getattr(x, f) for f in FIELDS}}
    if x.weight_kg and x.height_cm:
        d["bmi"] = round(float(x.weight_kg) / (float(x.height_cm) / 100) ** 2, 1)
    return d


def progress(rows: list[Measurement]) -> dict:
    """First vs latest value for each measurement (rows oldest first)."""
    out = {}
    for f in FIELDS:
        vals = [getattr(r, f) for r in rows if getattr(r, f) is not None]
        if len(vals) >= 2:
            out[f] = {"start": vals[0], "latest": vals[-1], "change": vals[-1] - vals[0]}
    return out


@router.post("/members/{member_id}/measurements", status_code=201)
def add_measurement(member_id: int, body: MeasurementIn,
                    ctx: TenantContext = Depends(require("workouts.write", "workouts"))):
    m = ctx.owned(Member, member_id)
    data = body.model_dump()
    if not any(data[f] is not None for f in FIELDS):
        raise bad_request("Enter at least one measurement")
    x = Measurement(org_id=ctx.org_id, member_id=m.id, recorded_by=ctx.user.id,
                    **{**data, "measured_on": body.measured_on or date.today()})
    ctx.db.add(x)
    ctx.db.commit()
    return m_out(x)


@router.get("/members/{member_id}/measurements")
def list_measurements(member_id: int, ctx: TenantContext = Depends(require("members.read", "workouts"))):
    m = ctx.owned(Member, member_id)
    rows = list(ctx.db.scalars(select(Measurement).where(Measurement.member_id == m.id)
                               .order_by(Measurement.measured_on, Measurement.id)))
    return {"items": [m_out(r) for r in reversed(rows)], "progress": progress(rows)}


@router.delete("/measurements/{measurement_id}")
def delete_measurement(measurement_id: int, ctx: TenantContext = Depends(require("workouts.write", "workouts"))):
    x = ctx.db.get(Measurement, measurement_id)
    if not x or x.org_id != ctx.org_id:
        raise bad_request("Measurement not found")
    ctx.owned(Member, x.member_id)
    ctx.db.delete(x)
    ctx.db.commit()
    return {"ok": True}


# ======================= Member app =======================
@router.get("/me/plans")
def my_plans(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Member app: current workout & diet plans and body progress at each gym that offers them."""
    out = []
    for m in db.scalars(select(Member).where(Member.user_id == user.id)):
        org = db.get(Organization, m.org_id)
        feats = enabled_features(db, org)
        if not org_is_operational(org) or "workouts" not in feats or "member_app" not in feats:
            continue
        plans = list(db.scalars(select(MemberPlan).where(MemberPlan.member_id == m.id, MemberPlan.is_active.is_(True))
                                .order_by(MemberPlan.kind)))
        rows = list(db.scalars(select(Measurement).where(Measurement.member_id == m.id)
                               .order_by(Measurement.measured_on, Measurement.id)))
        names = _names(db, [p.assigned_by for p in plans])
        out.append({"gym": org.name, "org_id": org.id, "member_id": m.id,
                    "workout": next((plan_out(p, names) for p in plans if p.kind == "workout"), None),
                    "diet": next((plan_out(p, names) for p in plans if p.kind == "diet"), None),
                    "measurements": [m_out(r) for r in reversed(rows[-12:])], "progress": progress(rows)})
    return out

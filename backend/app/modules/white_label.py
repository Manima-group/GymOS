"""White-label: the gym's own app (feature `white_label`). Owner screens, public brand pages and images.

Owner (Settings → Your app): name, welcome line, colours, logo, cover, photos, opening hours, contact and banners.
Public: the brand behind a gym code (login pages, install prompt), the images themselves, and the custom-domain
lookups used by the web app and by Caddy before it fetches an HTTPS certificate. See core/brand.py.
"""
from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import brand
from app.core.audit import audit
from app.core.db import get_db
from app.core.deps import TenantContext, require
from app.core.entitlements import org_is_operational
from app.core.errors import bad_request, forbidden, not_found
from app.core.ratelimit import limit_ip
from app.models import BrandAsset, GymBanner, OrgStatus, StaffRole

router = APIRouter(tags=["white-label"])
F = brand.FEATURE


def _owner(ctx: TenantContext) -> None:
    if ctx.role != StaffRole.owner:
        raise forbidden("Only the gym owner can change the gym's app")


@router.get("/branding")
def get_branding(ctx: TenantContext = Depends(require("branches.read"))):
    return brand.owner_view(ctx.db, ctx.org, ctx.features)


@router.put("/branding")
def save_branding(body: brand.BrandIn, ctx: TenantContext = Depends(require("settings.write", F))):
    _owner(ctx)
    brand.save_text(ctx.org, body)
    audit(ctx.db, "org.brand", user_id=ctx.user.id, org_id=ctx.org_id, entity="organization", entity_id=ctx.org_id,
          app_name=body.app_name, accent=body.accent)
    ctx.db.commit()
    return brand.owner_view(ctx.db, ctx.org, ctx.features)


def _cleanup_banner_images(ctx: TenantContext) -> None:
    """Banner images uploaded but never used in a banner (e.g. the owner closed the form)."""
    used = select(GymBanner.asset_id).where(GymBanner.org_id == ctx.org_id, GymBanner.asset_id.is_not(None))
    for a in ctx.db.scalars(select(BrandAsset).where(
            BrandAsset.org_id == ctx.org_id, BrandAsset.kind == "banner", BrandAsset.id.not_in(used),
            BrandAsset.created_at < func.now() - func.make_interval(0, 0, 0, 1))):
        ctx.db.delete(a)


@router.post("/branding/upload", status_code=201)
async def upload_image(kind: str = Query(pattern="^(logo|cover|photo|banner)$"), file: UploadFile = File(...),
                       ctx: TenantContext = Depends(require("settings.write", F))):
    _owner(ctx)
    raw = await file.read(brand.MAX_UPLOAD + 1)
    out = brand.upload(ctx.db, ctx.org, kind, raw)
    if kind == "banner":
        _cleanup_banner_images(ctx)
    audit(ctx.db, "org.brand_image", user_id=ctx.user.id, org_id=ctx.org_id, entity="brand_asset",
          entity_id=out["asset_id"], kind=kind)
    ctx.db.commit()
    return out


@router.delete("/branding/{kind}")
def remove_image(kind: str, asset_id: int | None = Query(None),
                 ctx: TenantContext = Depends(require("settings.write", F))):
    _owner(ctx)
    if kind not in ("logo", "cover", "photo"):
        raise not_found("Image")
    brand.remove(ctx.db, ctx.org, kind, asset_id)
    audit(ctx.db, "org.brand_image_removed", user_id=ctx.user.id, org_id=ctx.org_id, entity="organization",
          entity_id=ctx.org_id, kind=kind)
    ctx.db.commit()
    return brand.owner_view(ctx.db, ctx.org, ctx.features)


def _check_banner(ctx: TenantContext, body: brand.BannerIn) -> None:
    if body.starts_on and body.ends_on and body.ends_on < body.starts_on:
        raise bad_request("The end date is before the start date")
    if body.asset_id is not None:
        a = ctx.db.get(BrandAsset, body.asset_id)
        if not a or a.org_id != ctx.org_id or a.kind != "banner":
            raise bad_request("Upload the banner image again")


@router.get("/branding/banners")
def list_banners(ctx: TenantContext = Depends(require("branches.read", F))):
    rows = ctx.db.scalars(select(GymBanner).where(GymBanner.org_id == ctx.org_id)
                          .order_by(GymBanner.sort_order, GymBanner.id))
    return [brand.banner_out(ctx.db, x) for x in rows]


@router.post("/branding/banners", status_code=201)
def add_banner(body: brand.BannerIn, ctx: TenantContext = Depends(require("settings.write", F))):
    _owner(ctx)
    _check_banner(ctx, body)
    count = ctx.db.scalar(select(func.count()).select_from(GymBanner).where(GymBanner.org_id == ctx.org_id)) or 0
    if count >= brand.MAX_BANNERS:
        raise bad_request(f"You can have up to {brand.MAX_BANNERS} banners. Delete an old one first.")
    x = GymBanner(org_id=ctx.org_id, **body.model_dump())
    ctx.db.add(x)
    ctx.db.flush()
    audit(ctx.db, "org.banner_add", user_id=ctx.user.id, org_id=ctx.org_id, entity="gym_banner", entity_id=x.id,
          title=body.title)
    ctx.db.commit()
    return brand.banner_out(ctx.db, x)


@router.put("/branding/banners/{banner_id}")
def update_banner(banner_id: int, body: brand.BannerIn, ctx: TenantContext = Depends(require("settings.write", F))):
    _owner(ctx)
    x = ctx.owned(GymBanner, banner_id, "Banner")
    _check_banner(ctx, body)
    old_asset = x.asset_id
    for k, v in body.model_dump().items():
        setattr(x, k, v)
    if old_asset and old_asset != x.asset_id:
        ctx.db.flush()
        a = ctx.db.get(BrandAsset, old_asset)
        if a and a.org_id == ctx.org_id:
            ctx.db.delete(a)
    audit(ctx.db, "org.banner_update", user_id=ctx.user.id, org_id=ctx.org_id, entity="gym_banner", entity_id=x.id)
    ctx.db.commit()
    return brand.banner_out(ctx.db, x)


@router.delete("/branding/banners/{banner_id}", status_code=204)
def delete_banner(banner_id: int, ctx: TenantContext = Depends(require("settings.write", F))):
    _owner(ctx)
    x = ctx.owned(GymBanner, banner_id, "Banner")
    asset = ctx.db.get(BrandAsset, x.asset_id) if x.asset_id else None
    ctx.db.delete(x)
    ctx.db.flush()
    if asset and asset.org_id == ctx.org_id:
        ctx.db.delete(asset)
    audit(ctx.db, "org.banner_delete", user_id=ctx.user.id, org_id=ctx.org_id, entity="gym_banner", entity_id=banner_id)
    ctx.db.commit()
    return Response(status_code=204)


# ---------------- public ----------------
public = APIRouter(prefix="/public", tags=["public"])


@public.get("/brand/{name}")
def brand_image(name: str, db: Session = Depends(get_db)):
    """An uploaded logo, cover, photo, banner or app icon. The link carries a hash of the image, so it can be cached
    forever and can't be guessed from the number alone."""
    stem, _, ext = name.partition(".")
    asset_id, _, sha = stem.partition("-")
    if not asset_id.isdigit() or len(sha) != 16 or ext not in ("png", "jpg"):
        raise not_found("Image")
    a = db.get(BrandAsset, int(asset_id))
    if not a or a.sha != sha:
        raise not_found("Image")
    return Response(a.data, media_type=a.content_type, headers={
        "Cache-Control": "public, max-age=31536000, immutable",
        "Cross-Origin-Resource-Policy": "cross-origin",
    })


@public.get("/domain/{host}", dependencies=[limit_ip("domain_lookup", 120, 600)])
def gym_for_domain(host: str, db: Session = Depends(get_db)):
    """The web app asks which gym owns the address it was opened on (custom domain, white-label)."""
    org = brand.org_for_domain(db, host[:253])
    if not org or not org_is_operational(org):
        raise not_found("Gym")
    return {"gym_code": org.gym_code, "domain": org.custom_domain}


@public.get("/domain-check")
def domain_check(domain: str = Query(max_length=253), db: Session = Depends(get_db)):
    """Caddy calls this (on_demand_tls ask) before getting an HTTPS certificate for a gym's own domain.
    200 only for a domain Manima registered for an active white-label gym; anything else is refused."""
    org = brand.org_for_domain(db, domain)
    if not org or org.status == OrgStatus.cancelled:
        raise not_found("Domain")
    return {"ok": True}


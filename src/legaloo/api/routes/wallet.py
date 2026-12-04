"""Coins, the border shop and the profile bio. Any signed-in account (no jenjang
needed): the wallet isn't tied to course content."""

from fastapi import APIRouter

from ...schemas.wallet import BioImport, ProfileUpdate, StoreBorder, Wallet
from ...services import wallet_service
from ..deps import CurrentUser

router = APIRouter(tags=["wallet"])


@router.get("/me/wallet")
async def get_wallet(user: CurrentUser) -> Wallet:
    """Coins, owned and equipped border, bio, and this week's coin multiplier.
    The first call creates the wallet and pays the stars earned before coins
    existed (10 coins per star, no multiplier)."""
    return await wallet_service.get_wallet(user)


@router.post("/me/wallet/import")
async def import_bio(req: BioImport, user: CurrentUser) -> Wallet:
    """Move the bio kept on the phone, once: ignored if the server already has one.
    Coins and borders kept on the phone are never imported."""
    return await wallet_service.import_bio(user, req.bio)


@router.patch("/me/profile")
async def update_profile(req: ProfileUpdate, user: CurrentUser) -> Wallet:
    """Bio (max 120 characters, may be empty) and the equipped border (must be
    owned; `clearBorder: true` takes it off). Returns the wallet."""
    return await wallet_service.update_profile(user, req)


@router.get("/store/borders")
async def list_borders(user: CurrentUser) -> list[StoreBorder]:
    """Active borders in shop order, with `owned` for the caller."""
    return await wallet_service.list_borders(user)


@router.post("/store/borders/{border_id}/buy")
async def buy_border(border_id: str, user: CurrentUser) -> Wallet:
    """404 field border (unknown or inactive), 409 field owned (already bought),
    409 field coins ("Koinmu kurang N."). Returns the wallet."""
    return await wallet_service.buy_border(user, border_id)

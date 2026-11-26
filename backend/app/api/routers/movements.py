from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import AnyUser, DbSession, ManagerUser, VisibleSites
from app.api.schemas import MovementCreate, MovementOut, MovementPage
from app.application import movements
from app.domain.enums import MovementType

router = APIRouter(prefix="/movements", tags=["Lagerbewegungen"])


@router.get("", response_model=MovementPage, summary="Historie der Lagerbewegungen")
def list_movements(
    db: DbSession,
    _: AnyUser,
    sites: VisibleSites,
    article_id: int | None = None,
    type: MovementType | None = None,
    site_id: int | None = None,
    username: Annotated[str | None, Query(description="nur Buchungen dieses Benutzers")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> MovementPage:
    items, total = movements.list_movements(
        db,
        article_id=article_id,
        movement_type=type,
        site_id=site_id,
        username=username,
        page=page,
        page_size=page_size,
        sites=sites,
    )
    return MovementPage(items=[MovementOut.from_model(m) for m in items], total=total)


@router.post(
    "",
    response_model=MovementOut,
    status_code=status.HTTP_201_CREATED,
    summary="Wareneingang, Warenausgang oder Umlagerung buchen",
)
def book_movement(body: MovementCreate, db: DbSession, user: ManagerUser) -> MovementOut:
    movement = movements.book_movement(
        db,
        user,
        movement_type=body.type,
        article_id=body.article_id,
        quantity=body.quantity,
        source_location_id=body.source_location_id,
        target_location_id=body.target_location_id,
        reference=body.reference,
        note=body.note,
    )
    return MovementOut.from_model(movement)

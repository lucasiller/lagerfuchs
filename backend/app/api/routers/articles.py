from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import AdminUser, AnyUser, DbSession, ManagerUser, VisibleSites
from app.api.schemas import ArticleCreate, ArticleDetail, ArticleOut, ArticlePage, ArticleUpdate
from app.application import articles

router = APIRouter(prefix="/articles", tags=["Artikel"])


@router.get("", response_model=ArticlePage, summary="Artikel suchen und filtern")
def list_articles(
    db: DbSession,
    _: AnyUser,
    sites: VisibleSites,
    q: Annotated[str | None, Query(description="Volltextsuche", max_length=200)] = None,
    category_id: int | None = None,
    manufacturer_id: int | None = None,
    site_id: Annotated[int | None, Query(description="nur Artikel mit Bestand an diesem Standort")] = None,
    include_inactive: bool = False,
    below_min: Annotated[bool, Query(description="nur Artikel unter Mindestbestand")] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=500)] = 50,
) -> ArticlePage:
    rows, total = articles.list_articles(
        db,
        q=q,
        category_id=category_id,
        manufacturer_id=manufacturer_id,
        site_id=site_id,
        include_inactive=include_inactive,
        below_min=below_min,
        page=page,
        page_size=page_size,
        sites=sites,
    )
    return ArticlePage(items=[ArticleOut.from_model(a, t) for a, t in rows], total=total)


@router.get("/{article_id}", response_model=ArticleDetail, summary="Artikel mit Beständen je Lagerort")
def get_article(article_id: int, db: DbSession, _: AnyUser, sites: VisibleSites) -> ArticleDetail:
    return ArticleDetail.from_detail(articles.get_article(db, article_id), sites)


@router.post("", response_model=ArticleDetail, status_code=status.HTTP_201_CREATED, summary="Artikel anlegen")
def create_article(body: ArticleCreate, db: DbSession, user: ManagerUser, sites: VisibleSites) -> ArticleDetail:
    data = body.model_dump(exclude={"initial_stock", "storage_location_id"})
    article = articles.create_article(
        db, user, data, initial_stock=body.initial_stock, storage_location_id=body.storage_location_id
    )
    return ArticleDetail.from_detail(article, sites)


@router.patch("/{article_id}", response_model=ArticleDetail, summary="Artikel bearbeiten / (de)aktivieren")
def update_article(
    article_id: int, body: ArticleUpdate, db: DbSession, user: ManagerUser, sites: VisibleSites
) -> ArticleDetail:
    article, _changed = articles.update_article(db, user, article_id, body.model_dump(exclude_unset=True))
    return ArticleDetail.from_detail(article, sites)


@router.delete("/{article_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Artikel löschen (nur Administratoren)")
def delete_article(article_id: int, db: DbSession, user: AdminUser) -> None:
    articles.delete_article(db, user, article_id)

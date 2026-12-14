from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.deps import get_current_user
from app.core.errors import AppError
from app.db.session import get_db
from app.models.auth import User
from app.models.recipe import Recipe, RecipeTag
from app.models.user_features import (
    RecipeNote,
    RecipeRating,
    ShoppingList,
    ShoppingListItem,
    UserFavorite,
)
from app.schemas.user_features import (
    FavoriteToggleRequest,
    RecipeNoteUpsertRequest,
    RecipeRatingUpsertRequest,
    ShoppingListAddFromRecipeRequest,
    ShoppingListCreateRequest,
    ShoppingListItemOut,
    ShoppingListOut,
)

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/favorites")
async def list_favorites(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    rows = (
        await db.execute(
            select(UserFavorite, Recipe)
            .join(Recipe, Recipe.id == UserFavorite.recipe_id)
            .where(UserFavorite.user_id == user.id, Recipe.status == "published")
            .options(selectinload(Recipe.tag_links).selectinload(RecipeTag.tag))
            .order_by(UserFavorite.created_at.desc())
        )
    ).all()
    items = [
        {
            "favorite_id": str(fav.id),
            "recipe_id": str(rec.id),
            "slug": rec.slug,
            "name": rec.name,
            "cuisine": rec.cuisine,
            "difficulty": rec.difficulty,
            "time_minutes": rec.time_minutes,
            "icon": rec.icon,
            "created_at": fav.created_at.isoformat(),
        }
        for fav, rec in rows
    ]
    return {"items": items, "total": len(items)}


@router.post("/favorites/toggle")
async def toggle_favorite(
    payload: FavoriteToggleRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    existing = (
        await db.execute(
            select(UserFavorite).where(
                UserFavorite.user_id == user.id, UserFavorite.recipe_id == payload.recipe_id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        await db.delete(existing)
        await db.commit()
        return {"favorited": False}

    recipe = (
        await db.execute(select(Recipe.id).where(Recipe.id == payload.recipe_id))
    ).scalar_one_or_none()
    if recipe is None:
        raise AppError("RECIPE_NOT_FOUND", "菜谱不存在", status_code=404)

    db.add(
        UserFavorite(
            user_id=user.id,
            recipe_id=payload.recipe_id,
            collection_id=payload.collection_id,
        )
    )
    await db.commit()
    return {"favorited": True}


@router.get("/shopping-lists", response_model=list[ShoppingListOut])
async def list_shopping_lists(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ShoppingListOut]:
    rows = (
        await db.execute(
            select(ShoppingList)
            .where(ShoppingList.user_id == user.id, ShoppingList.is_archived.is_(False))
            .options(selectinload(ShoppingList.items))
            .order_by(ShoppingList.updated_at.desc())
        )
    ).scalars().all()
    return [_to_shopping_list_out(row) for row in rows]


@router.post("/shopping-lists", response_model=ShoppingListOut, status_code=201)
async def create_shopping_list(
    payload: ShoppingListCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShoppingListOut:
    sl = ShoppingList(user_id=user.id, title=payload.title.strip())
    db.add(sl)
    await db.commit()
    await db.refresh(sl, attribute_names=["items"])
    return _to_shopping_list_out(sl)


@router.post("/shopping-lists/{list_id}/from-recipe", response_model=ShoppingListOut)
async def add_recipe_to_shopping_list(
    list_id: uuid.UUID,
    payload: ShoppingListAddFromRecipeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShoppingListOut:
    sl = (
        await db.execute(
            select(ShoppingList)
            .where(ShoppingList.id == list_id, ShoppingList.user_id == user.id)
            .options(selectinload(ShoppingList.items))
        )
    ).scalar_one_or_none()
    if sl is None:
        raise AppError("LIST_NOT_FOUND", "购物清单不存在", status_code=404)

    recipe = (
        await db.execute(
            select(Recipe)
            .where(Recipe.id == payload.recipe_id)
            .options(selectinload(Recipe.ingredients))
        )
    ).scalar_one_or_none()
    if recipe is None:
        raise AppError("RECIPE_NOT_FOUND", "菜谱不存在", status_code=404)

    for ing in recipe.ingredients:
        scaled_qty = (
            (ing.quantity * Decimal(str(payload.servings_scale))).quantize(Decimal("0.01"))
            if ing.quantity is not None
            else None
        )
        db.add(
            ShoppingListItem(
                shopping_list_id=sl.id,
                recipe_id=recipe.id,
                ingredient_name=ing.raw_name,
                category="调味" if ing.section == "seasoning" else "主料",
                amount_text=ing.amount_text,
                quantity=scaled_qty,
                unit=ing.unit,
                checked=False,
            )
        )
    await db.commit()
    db.expire(sl, ["items"])
    refreshed = (
        await db.execute(
            select(ShoppingList)
            .where(ShoppingList.id == sl.id)
            .options(selectinload(ShoppingList.items))
        )
    ).scalar_one()
    return _to_shopping_list_out(refreshed)


@router.put("/recipes/{recipe_id}/note")
async def upsert_recipe_note(
    recipe_id: uuid.UUID,
    payload: RecipeNoteUpsertRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    note = (
        await db.execute(
            select(RecipeNote).where(
                RecipeNote.user_id == user.id, RecipeNote.recipe_id == recipe_id
            )
        )
    ).scalar_one_or_none()
    if note is None:
        note = RecipeNote(user_id=user.id, recipe_id=recipe_id, content=payload.content.strip())
        db.add(note)
    else:
        note.content = payload.content.strip()
    await db.commit()
    return {"recipe_id": str(recipe_id), "content": note.content}


@router.put("/recipes/{recipe_id}/rating")
async def upsert_recipe_rating(
    recipe_id: uuid.UUID,
    payload: RecipeRatingUpsertRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    rating = (
        await db.execute(
            select(RecipeRating).where(
                RecipeRating.user_id == user.id, RecipeRating.recipe_id == recipe_id
            )
        )
    ).scalar_one_or_none()
    if rating is None:
        rating = RecipeRating(
            user_id=user.id,
            recipe_id=recipe_id,
            score=payload.score,
            comment=payload.comment.strip(),
        )
        db.add(rating)
    else:
        rating.score = payload.score
        rating.comment = payload.comment.strip()
    await db.commit()
    return {"recipe_id": str(recipe_id), "score": rating.score, "comment": rating.comment}


def _to_shopping_list_out(sl: ShoppingList) -> ShoppingListOut:
    return ShoppingListOut(
        id=sl.id,
        title=sl.title,
        is_archived=sl.is_archived,
        updated_at=sl.updated_at,
        items=[
            ShoppingListItemOut(
                id=i.id,
                recipe_id=i.recipe_id,
                ingredient_name=i.ingredient_name,
                category=i.category,
                amount_text=i.amount_text,
                quantity=float(i.quantity) if i.quantity is not None else None,
                unit=i.unit,
                checked=i.checked,
            )
            for i in sl.items
        ],
    )

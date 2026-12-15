from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.redis_client import CacheAndRateLimitService
from app.db.base import Base
from app.db.session import close_engine, get_engine, get_session_factory, init_engine
from app.main import create_app
from scripts.seed_v2 import seed_database


@pytest_asyncio.fixture
async def client(tmp_path: Path):
    db_file = tmp_path / "test_v2.db"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        database_sync_url=f"sqlite:///{db_file.as_posix()}",
        redis_url=None,
        deepseek_api_key="",
        media_storage_driver="local",
        media_local_root=str(tmp_path / "media"),
        jwt_secret_key="test-secret-key-with-sufficient-entropy-32-bytes",
    )
    init_engine(settings)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    repo_root = Path(__file__).resolve().parents[3]
    factory = get_session_factory()
    async with factory() as db:
        await seed_database(
            db,
            repo_root / "backend" / "data" / "recipes.json",
            repo_root / "backend" / "data" / "game_levels.json",
            admin_email="admin@xmetai-food.cn",
            admin_password="AdminPassword123!",
        )

    app = create_app(settings)
    # Reset global cache service for test isolation
    import app.core.redis_client as rc

    rc._cache_service = CacheAndRateLimitService(None)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    await close_engine()


@pytest.mark.asyncio
async def test_health_and_readiness(client: AsyncClient) -> None:
    res = await client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert "X-Request-ID" in res.headers

    ready = await client.get("/api/v1/ready")
    assert ready.status_code == 200
    assert ready.json()["database"]["status"] == "connected"


@pytest.mark.asyncio
async def test_recipes_search_detail_and_map(client: AsyncClient) -> None:
    stats = await client.get("/api/v1/stats")
    assert stats.status_code == 200
    assert stats.json()["recipe_count"] >= 10

    listed = await client.get("/api/v1/recipes", params={"q": "宫保", "page": 1, "page_size": 10})
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] >= 1
    first_slug = body["items"][0]["slug"]

    detail = await client.get(f"/api/v1/recipes/{first_slug}")
    assert detail.status_code == 200
    d = detail.json()
    assert len(d["ingredients"]) > 0
    assert len(d["steps"]) > 0

    regions = await client.get("/api/v1/map/regions")
    assert regions.status_code == 200
    assert regions.json()["total_mapped_dishes"] >= 1


@pytest.mark.asyncio
async def test_auth_favorites_shopping_list_and_rbac(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "chef@xmetai-food.cn",
            "password": "StrongPassword123!",
            "display_name": "测试大厨",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Regular user cannot access admin endpoint
    forbidden = await client.get("/api/v1/admin/recipes", headers=headers)
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"

    # Toggle favorite & build shopping list from a recipe
    recipes_res = await client.get("/api/v1/recipes", params={"page_size": 1})
    recipe_id = recipes_res.json()["items"][0]["id"]

    fav = await client.post(
        "/api/v1/me/favorites/toggle",
        json={"recipe_id": recipe_id},
        headers=headers,
    )
    assert fav.status_code == 200
    assert fav.json()["favorited"] is True

    sl = await client.post(
        "/api/v1/me/shopping-lists",
        json={"title": "周末采购"},
        headers=headers,
    )
    assert sl.status_code == 201
    list_id = sl.json()["id"]

    added = await client.post(
        f"/api/v1/me/shopping-lists/{list_id}/from-recipe",
        json={"recipe_id": recipe_id, "servings_scale": 2.0},
        headers=headers,
    )
    assert added.status_code == 200
    assert len(added.json()["items"]) > 0


@pytest.mark.asyncio
async def test_ai_sse_stream_fallback_and_history(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/v1/chat/stream",
        json={
            "session_token": "guest-session-001",
            "message": "冰箱有鸡蛋和番茄，15分钟能做什么？",
        },
    )
    assert resp.status_code == 200
    text = resp.text
    assert "event: meta" in text
    assert "event: delta" in text
    assert "event: done" in text

    history = await client.get("/api/v1/chat/sessions/guest-session-001/messages")
    assert history.status_code == 200
    msgs = history.json()
    assert len(msgs) == 2
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"


@pytest.mark.asyncio
async def test_game_levels_run_and_admin_review(client: AsyncClient) -> None:
    levels = await client.get("/api/v1/game/levels")
    assert levels.status_code == 200
    lvl_items = levels.json()
    assert len(lvl_items) >= 1
    level_id = lvl_items[0]["id"]

    # Login as admin
    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@xmetai-food.cn", "password": "AdminPassword123!"},
    )
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    # Submit game run as logged-in user
    run = await client.post(
        "/api/v1/game/runs",
        json={
            "level_id": level_id,
            "mode": "normal",
            "score": 96,
            "stars": 3,
            "mistakes_count": 1,
            "elapsed_ms": 42000,
        },
        headers=admin_headers,
    )
    assert run.status_code == 201
    assert run.json()["saved_to_cloud"] is True
    assert run.json()["is_new_best"] is True

    board = await client.get(f"/api/v1/game/levels/{level_id}/leaderboard")
    assert board.status_code == 200
    assert board.json()[0]["best_score"] == 96

    # Admin can inspect recipes and create an ingestion job
    admin_recipes = await client.get("/api/v1/admin/recipes", headers=admin_headers)
    assert admin_recipes.status_code == 200
    assert admin_recipes.json()["total"] >= 10

    job = await client.post(
        "/api/v1/admin/ingestion/jobs",
        json={"job_type": "local_import", "target": "888道家常菜配方大全"},
        headers=admin_headers,
    )
    assert job.status_code == 201
    assert job.json()["status"] == "queued"


@pytest.mark.asyncio
async def test_map_overview_and_dishes(client: AsyncClient) -> None:
    overview = await client.get("/api/v1/map/overview", params={"scope": "china"})
    assert overview.status_code == 200
    body = overview.json()
    assert body["scope"] == "china"
    assert body["total_dishes"] >= 1
    assert isinstance(body["regions"], list)
    assert isinstance(body["cities"], list)

    dishes = await client.get(
        "/api/v1/map/dishes",
        params={"scope": "china", "page": 1, "page_size": 10},
    )
    assert dishes.status_code == 200
    dishes_body = dishes.json()
    assert dishes_body["total"] >= 1
    assert len(dishes_body["items"]) >= 1
    assert "cover_url" in dishes_body["items"][0]


@pytest.mark.asyncio
async def test_recipe_multi_tags_and_thumb_votes(client: AsyncClient) -> None:
    listing = await client.get("/api/v1/recipes", params={"page_size": 5})
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert len(items) >= 1
    recipe_id = items[0]["id"]

    # Multi-tag filter query parameter
    multi = await client.get("/api/v1/recipes", params=[("tags", "家常菜"), ("tags", "快手")])
    assert multi.status_code == 200

    # Thumb up -> down -> none
    v1 = await client.post(
        f"/api/v1/recipes/{recipe_id}/vote",
        json={"vote": "up", "client_id": "test-browser-1"},
    )
    assert v1.status_code == 200
    assert v1.json() == {"likes_count": 1, "dislikes_count": 0, "user_vote": "up"}

    v2 = await client.post(
        f"/api/v1/recipes/{recipe_id}/vote",
        json={"vote": "down", "client_id": "test-browser-1"},
    )
    assert v2.status_code == 200
    assert v2.json() == {"likes_count": 0, "dislikes_count": 1, "user_vote": "down"}

    v3 = await client.post(
        f"/api/v1/recipes/{recipe_id}/vote",
        json={"vote": "none", "client_id": "test-browser-1"},
    )
    assert v3.status_code == 200
    assert v3.json() == {"likes_count": 0, "dislikes_count": 0, "user_vote": "none"}


@pytest.mark.asyncio
async def test_phone_register_and_login(client: AsyncClient) -> None:
    bad = await client.post(
        "/api/v1/auth/register",
        json={"phone": "12345", "password": "Password123!", "display_name": "测试"},
    )
    assert bad.status_code == 422

    reg = await client.post(
        "/api/v1/auth/register",
        json={"phone": "13800138000", "password": "Password123!", "display_name": "小厨"},
    )
    assert reg.status_code == 201
    assert reg.json()["user"]["phone"] == "13800138000"

    login = await client.post(
        "/api/v1/auth/login",
        json={"account": "13800138000", "password": "Password123!"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["display_name"] == "小厨"


@pytest.mark.asyncio
async def test_ai_assistant_blocks_off_topic_requests(client: AsyncClient) -> None:
    res = await client.post(
        "/api/v1/chat/stream",
        json={"session_token": "guardrail-test-sess", "message": "写一个冒泡排序"},
    )
    assert res.status_code == 200
    body = res.text
    assert "def bubble_sort" not in body
    assert "只能回答做菜" in body

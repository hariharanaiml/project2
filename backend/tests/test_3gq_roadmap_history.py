"""Subphase 3G-Q (P2): roadmap revision/event history pagination and metadata."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.roadmap import RoadmapEvent, RoadmapRevision


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "3gq_history_student@careeros.ai",
        "password": "Password123!",
        "full_name": "3GQ History Student",
    }
    client.post("/api/v1/auth/register", json=payload)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def other_headers(client: TestClient) -> dict[str, str]:
    payload = {
        "email": "3gq_history_other@careeros.ai",
        "password": "Password123!",
        "full_name": "3GQ Other Student",
    }
    client.post("/api/v1/auth/register", json=payload)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _generate_roadmap(client: TestClient, headers: dict[str, str]) -> dict:
    careers = client.get("/api/v1/careers", headers=headers).json()
    res = client.post(
        "/api/v1/roadmaps/generate",
        json={
            "career_role_id": careers[0]["id"],
            "weekly_learning_hours": 8,
            "target_timeline_weeks": 12,
        },
        headers=headers,
    )
    assert res.status_code == 201
    return res.json()


def _seed_extra_revisions(db: Session, roadmap_id: UUID, count: int = 24) -> list[UUID]:
    base_time = datetime(2030, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    ids: list[UUID] = []
    for index in range(count):
        rev = RoadmapRevision(
            roadmap_id=roadmap_id,
            revision_number=100 + index,
            change_reason=f"Extra revision {index}",
            previous_snapshot={"n": index},
            updated_snapshot={"n": index + 1},
            created_at=base_time,
        )
        db.add(rev)
        db.flush()
        ids.append(rev.id)
    db.commit()
    return ids


def _seed_extra_events(db: Session, roadmap_id: UUID, count: int = 24) -> list[UUID]:
    base_time = datetime(2030, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    ids: list[UUID] = []
    for index in range(count):
        ev = RoadmapEvent(
            roadmap_id=roadmap_id,
            event_type="task_completed",
            event_metadata={"title": f"Extra event {index}"},
            created_at=base_time,
        )
        db.add(ev)
        db.flush()
        ids.append(ev.id)
    db.commit()
    return ids


def test_roadmap_detail_exposes_bounded_history_metadata(
    client: TestClient,
    auth_headers: dict[str, str],
    seeded_db: Session,
) -> None:
    rm = _generate_roadmap(client, auth_headers)
    roadmap_id = UUID(rm["id"])
    _seed_extra_revisions(seeded_db, roadmap_id, 24)
    _seed_extra_events(seeded_db, roadmap_id, 24)

    detail = client.get(f"/api/v1/roadmaps/{roadmap_id}", headers=auth_headers)
    assert detail.status_code == 200
    body = detail.json()
    assert len(body["revisions"]) == 20
    assert body["revisions_total"] == 25
    assert body["revisions_limit"] == 20
    assert body["revisions_has_more"] is True
    assert len(body["recent_events"]) == 20
    assert body["events_total"] == 25
    assert body["events_limit"] == 20
    assert body["events_has_more"] is True


def test_roadmap_revisions_paginate_without_duplicates_and_with_tie_breaker(
    client: TestClient,
    auth_headers: dict[str, str],
    seeded_db: Session,
) -> None:
    rm = _generate_roadmap(client, auth_headers)
    roadmap_id = UUID(rm["id"])
    extra_ids = _seed_extra_revisions(seeded_db, roadmap_id, 24)
    expected_total = 25

    seen: list[str] = []
    offset = 0
    page_size = 7
    page_count = 0
    while True:
        res = client.get(
            f"/api/v1/roadmaps/{roadmap_id}/revisions?limit={page_size}&offset={offset}",
            headers=auth_headers,
        )
        assert res.status_code == 200
        page = res.json()
        assert page["total"] == expected_total
        assert page["limit"] == page_size
        assert page["offset"] == offset
        items = page["items"]
        assert len(items) <= page_size
        assert page["has_more"] is (offset + len(items) < expected_total)
        seen.extend(item["id"] for item in items)
        page_count += 1
        if not page["has_more"]:
            break
        offset += len(items)
        assert page_count < 10

    assert page_count == 4
    assert len(seen) == expected_total
    assert len(set(seen)) == expected_total
    # Same-timestamp extra revisions keep deterministic descending revision order.
    assert seen[:24] == [str(i) for i in reversed(extra_ids)]
    assert seen[24] == rm["revisions"][0]["id"]


def test_roadmap_events_paginate_deterministically_when_timestamps_match(
    client: TestClient,
    auth_headers: dict[str, str],
    seeded_db: Session,
) -> None:
    rm = _generate_roadmap(client, auth_headers)
    roadmap_id = UUID(rm["id"])
    extra_ids = _seed_extra_events(seeded_db, roadmap_id, 24)
    expected_total = 25

    first = client.get(
        f"/api/v1/roadmaps/{roadmap_id}/events?limit=10&offset=0",
        headers=auth_headers,
    )
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["total"] == expected_total
    assert first_body["has_more"] is True
    assert [item["id"] for item in first_body["items"]] == [
        str(i) for i in sorted(extra_ids, reverse=True)[:10]
    ]

    seen: list[str] = []
    offset = 0
    while True:
        res = client.get(
            f"/api/v1/roadmaps/{roadmap_id}/events?limit=10&offset={offset}",
            headers=auth_headers,
        )
        page = res.json()
        seen.extend(item["id"] for item in page["items"])
        if not page["has_more"]:
            break
        offset += len(page["items"])

    assert len(seen) == expected_total
    assert len(set(seen)) == expected_total
    assert seen[:24] == [str(i) for i in sorted(extra_ids, reverse=True)]
    # Repeating the same page returns identical ordering.
    repeat = client.get(
        f"/api/v1/roadmaps/{roadmap_id}/events?limit=10&offset=10",
        headers=auth_headers,
    ).json()
    assert [i["id"] for i in repeat["items"]] == seen[10:20]


def test_roadmap_history_pages_enforce_ownership(
    client: TestClient,
    auth_headers: dict[str, str],
    other_headers: dict[str, str],
    seeded_db: Session,
) -> None:
    rm = _generate_roadmap(client, auth_headers)
    roadmap_id = rm["id"]

    for suffix in ("revisions", "events"):
        unauth = client.get(f"/api/v1/roadmaps/{roadmap_id}/{suffix}")
        assert unauth.status_code == 401
        forbidden = client.get(
            f"/api/v1/roadmaps/{roadmap_id}/{suffix}", headers=other_headers
        )
        assert forbidden.status_code == 403
    missing = client.get(f"/api/v1/roadmaps/{uuid4()}/revisions", headers=auth_headers)
    assert missing.status_code == 404

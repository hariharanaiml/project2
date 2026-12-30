"""Regression and security tests for the Evidence-Based Skill Passport."""

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.career import Skill
from app.models.project import SkillEvidenceRecord
from app.models.student_skill import StudentSkill
from app.services.skill_passport import record_github_candidate_evidence


def _register_and_login(
    client: TestClient,
    email: str,
    full_name: str = "Passport Student",
) -> tuple[dict[str, str], UUID]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    return headers, UUID(me["id"])


def test_self_reported_sync_unknown_skills_and_no_verified_downgrade(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify self-reported sync idempotency, unknown skill representation, and verified non-downgrade."""
    headers, user_id = _register_and_login(client, "passport_sync@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    backend_role = next(c for c in careers if c["slug"] == "backend-developer")
    k8s_skill = db_session.scalar(select(Skill).where(Skill.slug == "kubernetes"))
    assert k8s_skill is not None

    # 1. Unknown skill stays unknown (not zero proficiency) before any evidence
    unknown_hist = client.get(
        f"/api/v1/students/me/skill-passport/skills/{k8s_skill.id}",
        headers=headers,
    )
    assert unknown_hist.status_code == 200
    uh = unknown_hist.json()
    assert uh["current_proficiency"] is None
    assert uh["proficiency_label"] == "Unknown"
    assert uh["is_verified"] is False
    assert uh["evidence_source"] == "unknown"
    assert uh["records"] == []

    # 2. Complete onboarding with self-reported skills -> synced into Skill Passport without StudentSkill verification
    onb = client.post(
        "/api/v1/students/me/complete-onboarding",
        json={
            "full_name": "Passport Student",
            "education_level": "Undergraduate",
            "degree": "B.S. CS",
            "specialization": "Backend",
            "institution": "Tech University",
            "graduation_year": 2026,
            "current_year_of_study": 3,
            "interests": ["APIs", "Databases"],
            "self_reported_skills": ["Python", "SQL"],
            "preferred_career": "Backend Developer",
            "weekly_learning_hours": 10,
            "target_timeline": "3 months",
        },
        headers=headers,
    )
    assert onb.status_code == 200

    passport_1 = client.get("/api/v1/students/me/skill-passport", headers=headers).json()
    assert passport_1["verified_skills_count"] == 0
    assert passport_1["self_reported_count"] >= 2
    initial_sr_count = passport_1["self_reported_count"]
    assert all(
        r["verification_status"] == "self_reported" and r["proficiency_level"] == 1.5
        for r in passport_1["records"]
        if r["evidence_source"] == "self_reported"
    )

    # 3. Re-submitting overlapping self-reported skills via PUT /me must NOT duplicate existing self_reported records
    put_res = client.put(
        "/api/v1/students/me",
        json={"self_reported_skills": ["Python", "SQL", "Docker"]},
        headers=headers,
    )
    assert put_res.status_code == 200
    passport_2 = client.get("/api/v1/students/me/skill-passport", headers=headers).json()
    assert passport_2["self_reported_count"] == initial_sr_count + 1

    # 4. Pass Backend assessment -> Python becomes assessment-verified (5.0)
    assmt = client.get(f"/api/v1/careers/{backend_role['id']}/assessment", headers=headers).json()
    attempt = client.post(f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers).json()
    sub = client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        json={
            "answers": [
                {"question_id": q["id"], "selected_option_index": 0}
                for q in assmt["questions"]
            ]
        },
        headers=headers,
    )
    assert sub.status_code == 200

    # 5. Later profile update mentioning Python must NEVER downgrade verified 5.0 proficiency
    client.put(
        "/api/v1/students/me",
        json={"self_reported_skills": ["Python", "SQL", "Docker", "Kubernetes"]},
        headers=headers,
    )
    my_skills = client.get("/api/v1/students/me/skills", headers=headers).json()
    py_snap = next(s for s in my_skills if s["skill_slug"] == "python")
    assert py_snap["is_verified"] is True
    assert py_snap["proficiency_level"] == 5.0

    k8s_snap = next(s for s in my_skills if s["skill_slug"] == "kubernetes")
    assert k8s_snap["is_verified"] is False
    assert k8s_snap["evidence_source"] == "self_reported"
    assert k8s_snap["proficiency_level"] == 1.5

    # Only 1 StudentSkill row for Python exists in DB
    py_rows = list(
        db_session.scalars(
            select(StudentSkill).where(
                StudentSkill.user_id == user_id,
                StudentSkill.skill_id == UUID(py_snap["skill_id"]),
            )
        ).all()
    )
    assert len(py_rows) == 1


def test_candidate_evidence_rejection_preserves_history_and_blocks_verified_reject(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify rejecting candidate or self-reported evidence preserves history without promoting."""
    headers, user_id = _register_and_login(client, "passport_reject@careeros.ai")
    python_skill = db_session.scalar(select(Skill).where(Skill.slug == "python"))
    assert python_skill is not None

    # Create GitHub candidate evidence + duplicate call for same repo/skill (deduplicated)
    recs_1 = record_github_candidate_evidence(
        db_session,
        user_id=user_id,
        skill_ids=[python_skill.id],
        repo_full_name="student-dev/sample-cli",
        confidence=0.35,
    )
    recs_2 = record_github_candidate_evidence(
        db_session,
        user_id=user_id,
        skill_ids=[python_skill.id],
        repo_full_name="student-dev/sample-cli",
        confidence=0.40,
    )
    db_session.commit()
    assert len(recs_1) == 1 and len(recs_2) == 1
    assert recs_1[0].id == recs_2[0].id

    rec_id = str(recs_1[0].id)
    before_passport = client.get("/api/v1/students/me/skill-passport", headers=headers).json()
    assert before_passport["total_records"] == 1
    assert before_passport["candidate_evidence_count"] == 1
    assert before_passport["verified_skills_count"] == 0

    # Reject candidate record via API
    rej = client.post(
        f"/api/v1/students/me/skill-passport/records/{rec_id}/reject",
        json={"reason": "Starter template code; not authored independently."},
        headers=headers,
    )
    assert rej.status_code == 200
    rej_data = rej.json()
    assert rej_data["verification_status"] == "unverified"
    assert rej_data["confidence"] == 0.0
    assert rej_data["proficiency_level"] is None
    assert rej_data["proficiency_label"] == "Unknown"
    assert "[Dismissed: Starter template code; not authored independently.]" in rej_data["notes"]

    # Repeated reject is idempotent and does not duplicate [Dismissed: ...] notes
    rej_again = client.post(
        f"/api/v1/students/me/skill-passport/records/{rec_id}/reject",
        json={"reason": "Duplicate click"},
        headers=headers,
    )
    assert rej_again.status_code == 200
    assert rej_again.json()["notes"].count("[Dismissed:") == 1

    # Audit history retains the record (never deleted), candidate count drops to 0, StudentSkill stays None
    after_passport = client.get("/api/v1/students/me/skill-passport", headers=headers).json()
    assert after_passport["total_records"] == 1
    assert after_passport["candidate_evidence_count"] == 0
    assert after_passport["verified_skills_count"] == 0

    hist = client.get(f"/api/v1/students/me/skill-passport/skills/{python_skill.id}", headers=headers).json()
    assert hist["current_proficiency"] is None
    assert hist["is_verified"] is False
    assert hist["evidence_source"] == "unknown"
    assert len(hist["records"]) == 1

    # Also test self-reported rejection clears unverified baseline cleanly while preserving history
    client.put("/api/v1/students/me", json={"self_reported_skills": ["Docker"]}, headers=headers)
    docker_skill = db_session.scalar(select(Skill).where(Skill.slug == "docker-containers"))
    assert docker_skill is not None
    sr_passport = client.get("/api/v1/students/me/skill-passport", headers=headers).json()
    sr_rec = next(r for r in sr_passport["records"] if r["skill_id"] == str(docker_skill.id))
    assert (
        client.post(
            f"/api/v1/students/me/skill-passport/records/{sr_rec['id']}/reject",
            json={"reason": "Declared by mistake."},
            headers=headers,
        ).status_code
        == 200
    )
    docker_hist = client.get(
        f"/api/v1/students/me/skill-passport/skills/{docker_skill.id}",
        headers=headers,
    ).json()
    assert docker_hist["current_proficiency"] is None
    assert docker_hist["evidence_source"] == "unknown"
    assert len(docker_hist["records"]) == 1

    # Cannot reject an already verified record -> 409 Conflict
    careers = client.get("/api/v1/careers", headers=headers).json()
    be_role = next(c for c in careers if c["slug"] == "backend-developer")
    assmt = client.get(f"/api/v1/careers/{be_role['id']}/assessment", headers=headers).json()
    attempt = client.post(f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers).json()
    client.post(
        f"/api/v1/assessments/attempts/{attempt['attempt_id']}/submit",
        json={
            "answers": [
                {"question_id": q["id"], "selected_option_index": 0}
                for q in assmt["questions"]
            ]
        },
        headers=headers,
    )
    verified_rec = next(
        r
        for r in client.get("/api/v1/students/me/skill-passport", headers=headers).json()["records"]
        if r["verification_status"] == "verified"
    )
    block_rej = client.post(
        f"/api/v1/students/me/skill-passport/records/{verified_rec['id']}/reject",
        json={"reason": "Cannot dismiss verified proof"},
        headers=headers,
    )
    assert block_rej.status_code == 409


def test_assessment_corroborated_promotion_and_rejection_of_insufficient_or_unrelated_attempts(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify assessment-corroborated verification succeeds only for passing matching attempts."""
    headers, user_id = _register_and_login(client, "passport_assmt_corrob@careeros.ai")
    careers = client.get("/api/v1/careers", headers=headers).json()
    be_role = next(c for c in careers if c["slug"] == "backend-developer")
    py_skill = db_session.scalar(select(Skill).where(Skill.slug == "python"))
    k8s_skill = db_session.scalar(select(Skill).where(Skill.slug == "kubernetes"))
    assert py_skill is not None and k8s_skill is not None

    cand_py = record_github_candidate_evidence(
        db_session,
        user_id=user_id,
        skill_ids=[py_skill.id],
        repo_full_name="student-dev/py-service",
    )[0]
    cand_k8s = record_github_candidate_evidence(
        db_session,
        user_id=user_id,
        skill_ids=[k8s_skill.id],
        repo_full_name="student-dev/k8s-manifests",
    )[0]
    db_session.commit()

    # 1. Missing corroboration ID -> 422
    no_ref = client.post(
        f"/api/v1/students/me/skill-passport/records/{cand_py.id}/verify",
        json={"verification_notes": "Attempt without project or assessment ID."},
        headers=headers,
    )
    assert no_ref.status_code == 422

    # 2. Unsubmitted (in_progress) assessment attempt -> 422
    assmt = client.get(f"/api/v1/careers/{be_role['id']}/assessment", headers=headers).json()
    unsubmitted = client.post(f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers).json()
    unsub_res = client.post(
        f"/api/v1/students/me/skill-passport/records/{cand_py.id}/verify",
        json={
            "related_assessment_attempt_id": unsubmitted["attempt_id"],
            "verification_notes": "Trying with unsubmitted attempt.",
        },
        headers=headers,
    )
    assert unsub_res.status_code == 422

    # 3. Failing (0% accuracy) assessment attempt -> 422 insufficient accuracy
    fail_attempt = client.post(f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers).json()
    assert (
        client.post(
            f"/api/v1/assessments/attempts/{fail_attempt['attempt_id']}/submit",
            json={
                "answers": [
                    {"question_id": q["id"], "selected_option_index": 1}
                    for q in assmt["questions"]
                ]
            },
            headers=headers,
        ).status_code
        == 200
    )
    insuff_res = client.post(
        f"/api/v1/students/me/skill-passport/records/{cand_py.id}/verify",
        json={
            "related_assessment_attempt_id": fail_attempt["attempt_id"],
            "verification_notes": "Trying with 0% accuracy attempt.",
        },
        headers=headers,
    )
    assert insuff_res.status_code == 422
    db_session.expire_all()
    assert db_session.get(SkillEvidenceRecord, cand_py.id).verification_status == "candidate"  # type: ignore[union-attr]

    # 4. Passing assessment attempt -> promotes Python candidate cleanly
    pass_attempt = client.post(f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers).json()
    assert (
        client.post(
            f"/api/v1/assessments/attempts/{pass_attempt['attempt_id']}/submit",
            json={
                "answers": [
                    {"question_id": q["id"], "selected_option_index": 0}
                    for q in assmt["questions"]
                ]
            },
            headers=headers,
        ).status_code
        == 200
    )

    # 4a. Unrelated skill (kubernetes not evaluated in backend assessment) -> 422
    unrelated_res = client.post(
        f"/api/v1/students/me/skill-passport/records/{cand_k8s.id}/verify",
        json={
            "related_assessment_attempt_id": pass_attempt["attempt_id"],
            "verification_notes": "Trying to verify Kubernetes via Backend assessment.",
        },
        headers=headers,
    )
    assert unrelated_res.status_code == 422

    # 4b. Matching Python candidate verified via passing assessment
    ok_res = client.post(
        f"/api/v1/students/me/skill-passport/records/{cand_py.id}/verify",
        json={
            "related_assessment_attempt_id": pass_attempt["attempt_id"],
            "verification_notes": "Corroborated by 100% Backend assessment performance.",
        },
        headers=headers,
    )
    assert ok_res.status_code == 200
    ok_body = ok_res.json()
    assert ok_body["verification_status"] == "verified"
    assert ok_body["evidence_source"] == "assessment_verified"
    assert ok_body["related_assessment_attempt_id"] == pass_attempt["attempt_id"]
    assert ok_body["proficiency_level"] == 5.0
    assert ok_body["confidence"] == 0.88

    # Calling verify again on already-verified candidate record is idempotent (no duplicate promotion record)
    db_session.expire_all()
    count_before = len(
        db_session.scalars(
            select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)
        ).all()
    )
    replay_verify = client.post(
        f"/api/v1/students/me/skill-passport/records/{cand_py.id}/verify",
        json={
            "related_assessment_attempt_id": pass_attempt["attempt_id"],
            "verification_notes": "Second verify attempt.",
        },
        headers=headers,
    )
    assert replay_verify.status_code == 200
    assert replay_verify.json()["verification_status"] == "verified"
    count_after = len(
        db_session.scalars(
            select(SkillEvidenceRecord).where(SkillEvidenceRecord.user_id == user_id)
        ).all()
    )
    assert count_after == count_before


def test_passport_cross_user_isolation_and_missing_identifiers(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify strict ownership boundaries (403) and clean 404 handling for missing records/skills."""
    headers_a, user_a = _register_and_login(client, "passport_owner_a@careeros.ai", "Owner A")
    headers_b, user_b = _register_and_login(client, "passport_other_b@careeros.ai", "Other B")

    py_skill = db_session.scalar(select(Skill).where(Skill.slug == "python"))
    assert py_skill is not None

    rec_a = record_github_candidate_evidence(
        db_session,
        user_id=user_a,
        skill_ids=[py_skill.id],
        repo_full_name="owner-a/private-service",
    )[0]
    rec_b = record_github_candidate_evidence(
        db_session,
        user_id=user_b,
        skill_ids=[py_skill.id],
        repo_full_name="other-b/demo-service",
    )[0]
    db_session.commit()

    # User B completes a project + assessment of their own
    careers = client.get("/api/v1/careers", headers=headers_b).json()
    be_role = next(c for c in careers if c["slug"] == "backend-developer")
    recs = client.get(
        f"/api/v1/projects/recommendations?career_role_id={be_role['id']}",
        headers=headers_b,
    ).json()
    proj_b = client.post(
        "/api/v1/projects",
        json={"project_template_id": recs["recommendations"][0]["template_id"]},
        headers=headers_b,
    ).json()
    for ms in proj_b["milestones"]:
        client.patch(
            f"/api/v1/project-milestones/{ms['id']}",
            json={"status": "completed"},
            headers=headers_b,
        )
    client.post(
        f"/api/v1/projects/{proj_b['id']}/evidence",
        json={
            "submission_type": "completion",
            "repository_url": "https://github.com/other-b/demo-service",
            "summary": "Completed project B with passing test suite and CI.",
        },
        headers=headers_b,
    )

    assmt = client.get(f"/api/v1/careers/{be_role['id']}/assessment", headers=headers_b).json()
    att_b = client.post(f"/api/v1/assessments/{assmt['id']}/attempts", headers=headers_b).json()
    client.post(
        f"/api/v1/assessments/attempts/{att_b['attempt_id']}/submit",
        json={
            "answers": [
                {"question_id": q["id"], "selected_option_index": 0}
                for q in assmt["questions"]
            ]
        },
        headers=headers_b,
    )

    # 1. User B cannot verify or reject User A's candidate record -> 403
    assert (
        client.post(
            f"/api/v1/students/me/skill-passport/records/{rec_a.id}/verify",
            json={"related_project_id": proj_b["id"], "verification_notes": "Cross-user verify probe"},
            headers=headers_b,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/students/me/skill-passport/records/{rec_a.id}/reject",
            json={"reason": "Cross-user reject probe"},
            headers=headers_b,
        ).status_code
        == 403
    )

    # 2. User A cannot use User B's project or assessment attempt to verify User A's own record -> 403
    assert (
        client.post(
            f"/api/v1/students/me/skill-passport/records/{rec_a.id}/verify",
            json={"related_project_id": proj_b["id"], "verification_notes": "Using other user project"},
            headers=headers_a,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/students/me/skill-passport/records/{rec_a.id}/verify",
            json={"related_assessment_attempt_id": att_b["attempt_id"], "verification_notes": "Using other user attempt"},
            headers=headers_a,
        ).status_code
        == 403
    )

    # 3. Missing record / project / attempt / skill IDs return 404
    missing_id = str(uuid4())
    assert (
        client.post(
            f"/api/v1/students/me/skill-passport/records/{missing_id}/verify",
            json={"related_project_id": proj_b["id"], "verification_notes": "Missing record probe"},
            headers=headers_b,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/students/me/skill-passport/records/{missing_id}/reject",
            json={"reason": "Missing record reject"},
            headers=headers_b,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/students/me/skill-passport/records/{rec_b.id}/verify",
            json={"related_project_id": missing_id, "verification_notes": "Missing project probe"},
            headers=headers_b,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/students/me/skill-passport/records/{rec_b.id}/verify",
            json={"related_assessment_attempt_id": missing_id, "verification_notes": "Missing attempt probe"},
            headers=headers_b,
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/students/me/skill-passport/skills/{missing_id}",
            headers=headers_b,
        ).status_code
        == 404
    )

    # 4. User A's passport never leaks User B's records or verified skills
    passport_a = client.get("/api/v1/students/me/skill-passport", headers=headers_a).json()
    assert passport_a["verified_skills_count"] == 0
    assert all(r["user_id"] == str(user_a) for r in passport_a["records"])
    assert not any(r["id"] == str(rec_b.id) for r in passport_a["records"])

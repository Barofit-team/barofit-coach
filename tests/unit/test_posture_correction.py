from copy import deepcopy

import pytest

from app.services.backend_coaching.posture_correction.registry import (
    POSTURE_GUIDES,
    GUIDES,
    PUSHUP_VERSION,
    PLANK_VERSION,
    SQUAT_VERSION,
    POSE_SOURCE_COMMIT,
    build_registry,
    find_posture_guide,
)

from app.services.backend_coaching.posture_correction.resolver import (
    resolve_correction_guides,
    render_correction_guidance,
)

from app.services.backend_coaching.posture import (
    analyze_posture,
)

from tests.unit.test_backend_coaching import (
    TODAY,
    facade,
    make_report,
    make_report_data,
)


def make_warning(**overrides):

    result = {
        "exerciseId": "pushup",
        "itemId": "hip",
        "engineVersion": PUSHUP_VERSION,
        "aggregationBasis": "repetition",
        "unit": "repetitions",
        "affectedSessions": 2,
        "observations": [
            {
                "workoutDate": TODAY.isoformat(),
                "warning": 2,
                "evaluated": 10,
                "compliancePct": 80.0,
            },
            {
                "workoutDate": TODAY.isoformat(),
                "warning": 2,
                "evaluated": 10,
                "compliancePct": 80.0,
            },
        ],
    }

    result.update(overrides)

    return result


@pytest.mark.parametrize(
    "exercise,item,version,basis,unit",
    [
        ("pushup", "hip", PUSHUP_VERSION,
         "repetition", "repetitions"),
        ("pushup", "elbow", PUSHUP_VERSION,
         "repetition", "repetitions"),
        ("pushup", "chest", PUSHUP_VERSION,
         "repetition", "repetitions"),
        ("pushup", "hand", PUSHUP_VERSION,
         "repetition", "repetitions"),
        ("pushup", "return", PUSHUP_VERSION,
         "repetition", "repetitions"),
        ("plank", "hip", PLANK_VERSION,
         "time", "seconds"),
        ("plank", "shoulder", PLANK_VERSION,
         "time", "seconds"),
        ("plank", "knee", PLANK_VERSION,
         "time", "seconds"),
        ("squat", "depth", SQUAT_VERSION,
         "repetition", "repetitions"),
        ("squat", "trunk", SQUAT_VERSION,
         "time", "seconds"),
    ],
)
def test_registered_guide(
    exercise,
    item,
    version,
    basis,
    unit,
):

    guide = find_posture_guide(
        exercise,
        item,
        version,
        basis,
        unit,
    )

    assert guide is not None
    assert guide.correction
    assert guide.source_commit == POSE_SOURCE_COMMIT
    assert guide.source_file.startswith("runtime/")


@pytest.mark.parametrize(
    "overrides",
    [
        {"exerciseId": "unknown"},
        {"exerciseId": "PUSHUP"},
        {"exerciseId": " pushup"},
        {"itemId": "hip_alignment"},
        {"itemId": "HIP_DROP"},
        {"engineVersion": "pose-2.0"},
        {"engineVersion": "pushup-apk-1.4"},
        {"aggregationBasis": "time"},
        {"unit": "seconds"},
        {"affectedSessions": 0},
        {"affectedSessions": 1},
        {"affectedSessions": 4},
        {"affectedSessions": True},
        {"affectedSessions": "2"},
        {"observations": []},
        {"observations": None},
        {"itemId": []},
        {"engineVersion": None},
    ],
)
def test_invalid_mapping_excluded(overrides):

    item = make_warning(**overrides)

    assert resolve_correction_guides(
        [item]
    ) == ()

    assert render_correction_guidance(
        [item]
    ) == ""


@pytest.mark.parametrize(
    "warning,evaluated",
    [
        (0, 10),
        (-1, 10),
        (11, 10),
        (2, 0),
        (True, 10),
        ("2", 10),
        (float("nan"), 10),
        (float("inf"), 10),
        (2, float("inf")),
        (0.5, 10),
        (2, 9.5),
    ],
)
def test_invalid_warning_statistics(
    warning,
    evaluated,
):

    item = make_warning()

    item["observations"][0].update({
        "warning": warning,
        "evaluated": evaluated,
    })

    assert resolve_correction_guides(
        [item]
    ) == ()


@pytest.mark.parametrize(
    "exercise",
    [
        "jump_squat",
        "reverse_crunch",
        "flutter_kicks",
        "burpee",
        "situp",
    ],
)
def test_experimental_exercise_excluded(exercise):

    item = make_warning(
        exerciseId=exercise
    )

    assert resolve_correction_guides(
        [item]
    ) == ()


def test_registry_immutable():

    assert len(POSTURE_GUIDES) == 60

    with pytest.raises(TypeError):

        POSTURE_GUIDES[
            GUIDES[0].key
        ] = GUIDES[0]


def test_duplicate_registry_key_rejected():

    with pytest.raises(ValueError):

        build_registry([
            GUIDES[0],
            GUIDES[0],
        ])


def test_duplicate_warning_not_rendered_twice():

    item = make_warning()

    result = resolve_correction_guides([
        item,
        deepcopy(item),
    ])

    assert len(result) == 1


def test_original_payload_unchanged():

    items = [make_warning()]

    original = deepcopy(items)

    render_correction_guidance(items)

    assert items == original


def test_ambiguous_hip_warning_not_directional():

    answer = render_correction_guidance([
        make_warning()
    ])

    assert "푸시업" in answer
    assert "골반 정렬" in answer

    # 집계 데이터로 경고 방향을 단정하지 않음
    assert "골반이 처졌어요" not in answer
    assert "골반이 올라갔어요" not in answer


def test_time_based_fractional_values_allowed():

    item = make_warning(
        exerciseId="plank",
        itemId="hip",
        engineVersion=PLANK_VERSION,
        aggregationBasis="time",
        unit="seconds",
    )

    item["observations"][0].update({
        "warning": 1.5,
        "evaluated": 10.5,
    })

    result = resolve_correction_guides([item])

    assert len(result) == 1
    assert result[0].exercise_id == "plank"


def test_correction_limit_and_priority():

    hip = make_warning()

    elbow = make_warning(itemId="elbow")

    chest = make_warning(
        itemId="chest",
        affectedSessions=3,
    )

    chest["observations"].append(
        deepcopy(chest["observations"][0])
    )

    result = resolve_correction_guides([
        hip,
        elbow,
        chest,
    ])

    assert len(result) == 2
    assert result[0].item_id == "chest"
    assert result[1].item_id == "elbow"


def make_verified_report(score=65.0):

    report = make_report(score)

    item = report["report"][
        "postureSummary"
    ]["postureItems"][0]

    item.update({
        "itemId": "hip",
        "engineVersion": PUSHUP_VERSION,
    })

    return report


@pytest.mark.asyncio
async def test_posture_service_verified_correction(facade):

    facade.get_recent_posture_reports.return_value = (
        make_report_data([
            make_verified_report(65.0),
            make_verified_report(72.0),
        ])
    )

    result = await analyze_posture(
        facade,
        TODAY,
    )

    answer = result["answer"]

    assert "65점" in answer
    assert "다음 운동에서 점검할 자세" in answer
    assert "푸시업" in answer
    assert "골반 정렬" in answer

    assert PUSHUP_VERSION not in answer

    assert result["dataSource"] == "backend_contract"

    assert len(
        result["repeatedWarningItems"]
    ) == 1


@pytest.mark.asyncio
async def test_posture_service_unknown_version(facade):

    # 기존 합성 Pose 버전은 교정 대상으로 사용하지 않음
    facade.get_recent_posture_reports.return_value = (
        make_report_data([
            make_report(65.0),
            make_report(72.0),
        ])
    )

    result = await analyze_posture(
        facade,
        TODAY,
    )

    assert "65점" in result["answer"]

    assert (
        "다음 운동에서 점검할 자세"
        not in result["answer"]
    )


@pytest.mark.asyncio
async def test_posture_service_single_warning(facade):

    facade.get_recent_posture_reports.return_value = (
        make_report_data([
            make_verified_report()
        ])
    )

    result = await analyze_posture(
        facade,
        TODAY,
    )

    assert result["repeatedWarningItems"] == []

    assert (
        "다음 운동에서 점검할 자세"
        not in result["answer"]
    )


@pytest.mark.asyncio
async def test_posture_service_no_warning(facade):

    reports = [
        make_verified_report(90.0),
        make_verified_report(95.0),
    ]

    for entry in reports:

        item = entry["report"][
            "postureSummary"
        ]["postureItems"][0]

        item["warning"] = 0
        item["compliancePct"] = 100.0

    facade.get_recent_posture_reports.return_value = (
        make_report_data(reports)
    )

    result = await analyze_posture(
        facade,
        TODAY,
    )

    assert result["repeatedWarningItems"] == []

    assert (
        "다음 운동에서 점검할 자세"
        not in result["answer"]
    )

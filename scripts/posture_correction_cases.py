from unittest.mock import AsyncMock

from app.services.backend_coaching.posture import (
    analyze_posture,
)

from app.services.backend_coaching.posture_correction.registry import (
    find_posture_guide,
)

from tests.unit.test_backend_coaching import (
    TODAY,
    make_report,
    make_report_data,
)


TOOL = "get_posture_coaching"


# 실제 Registry에 등록된 평가 항목
PUSHUP = (
    "pushup", "hip",
    "pushup-apk-1.3",
    "repetition", "repetitions",
)

PLANK = (
    "plank", "hip",
    "plank-multi-0.2-js-1.2-valid-hold",
    "time", "seconds",
)

SQUAT = (
    "squat", "depth",
    "squat-experimental-0.1-js-1.0",
    "repetition", "repetitions",
)

BIRD_DOG = (
    "bird_dog", "same_side_pair",
    "bird-dog-prototype-1.0",
    "time", "seconds",
)

GLUTE_BRIDGE = (
    "glute_bridge", "lowering_control",
    "glute-bridge-0.4.0",
    "repetition", "repetitions",
)

UNKNOWN_VERSION = (
    "pushup", "hip",
    "unregistered-pose-version",
    "repetition", "repetitions",
)

UNSUPPORTED_ITEM = (
    "glute_bridge", "lumbar_neutral",
    "glute-bridge-0.4.0",
    "repetition", "repetitions",
)


EXERCISE_NAMES = {
    "pushup": "푸시업",
    "plank": "플랭크",
    "squat": "스쿼트",
    "bird_dog": "버드독",
    "glute_bridge": "글루트 브릿지",
}


def make_case_report(key, score=65.0, warning=2):

    exercise, item_id, version, basis, unit = key

    entry = make_report(
        score=score,
        warning=warning,
    )

    report = entry["report"]

    # 운동 평가와 자세 항목의 식별자를 함께 변경
    evaluation = report["exercises"][0]

    evaluation.update({
        "exerciseId": exercise,
        "name": EXERCISE_NAMES[exercise],
    })

    item = report["postureSummary"]["postureItems"][0]

    item.update({
        "exercise": exercise,
        "itemId": item_id,
        "engineVersion": version,
        "aggregationBasis": basis,
        "unit": unit,
    })

    return entry


CASES = {
    "C01": {
        "title": "푸시업 골반 정렬 반복 경고",
        "keys": [PUSHUP, PUSHUP],
        "expected": [PUSHUP],
    },
    "C02": {
        "title": "플랭크 시간 기반 골반 경고",
        "keys": [PLANK, PLANK],
        "expected": [PLANK],
    },
    "C03": {
        "title": "스쿼트 동작 깊이 반복 경고",
        "keys": [SQUAT, SQUAT],
        "expected": [SQUAT],
    },
    "C04": {
        "title": "버드독 팔과 다리 협응",
        "keys": [BIRD_DOG, BIRD_DOG],
        "expected": [BIRD_DOG],
    },
    "C05": {
        "title": "글루트 브릿지 하강 제어",
        "keys": [GLUTE_BRIDGE, GLUTE_BRIDGE],
        "expected": [GLUTE_BRIDGE],
    },
    "C06": {
        "title": "서로 다른 운동의 경고 혼용 방지",
        "keys": [PUSHUP, PLANK],
        "expected": [],
    },
    "C07": {
        "title": "미등록 엔진 버전",
        "keys": [UNKNOWN_VERSION, UNKNOWN_VERSION],
        "expected": [],
    },
    "C08": {
        "title": "미지원 자세 평가 항목",
        "keys": [UNSUPPORTED_ITEM, UNSUPPORTED_ITEM],
        "expected": [],
    },
    "C09": {
        "title": "단일 세션 경고",
        "keys": [PUSHUP],
        "expected": [],
    },
}


async def build_payload(case_id):

    case = CASES[case_id]

    reports = [
        make_case_report(
            key,
            score=65.0 + index * 7,
        )
        for index, key in enumerate(case["keys"])
    ]

    facade = AsyncMock()

    facade.get_recent_posture_reports.return_value = (
        make_report_data(reports)
    )

    # 실제 코칭 서비스 함수 실행
    payload = await analyze_posture(
        facade,
        TODAY,
    )

    facade.get_recent_posture_reports.assert_awaited_once()

    return payload


def verify_correction(case_id, answer):

    expected = CASES[case_id]["expected"]

    if not expected:

        assert (
            "다음 운동에서 점검할 자세"
            not in answer
        )

        return

    assert "다음 운동에서 점검할 자세" in answer

    for key in expected:

        guide = find_posture_guide(*key)

        assert guide is not None
        assert guide.exercise_name in answer
        assert guide.item_name in answer
        assert guide.correction in answer
        assert guide.engine_version not in answer

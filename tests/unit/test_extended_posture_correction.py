from collections import Counter
from copy import deepcopy

import pytest

from app.services.backend_coaching.posture_correction.registry import (
    GUIDES,
    EXTENDED_GUIDES,
    ALL_GUIDES,
    POSTURE_GUIDES,
    POSE_SOURCE_COMMIT,
    find_posture_guide,
)

from app.services.backend_coaching.posture_correction.resolver import (
    resolve_correction_guides,
    render_correction_guidance,
)

from tests.unit.test_posture_correction import (
    make_warning,
)


# 실제 Pose Runtime 기준 독립적인 기대 목록
EXPECTED = {
    "lunge": (
        "lunge-experimental-0.1",
        "repetition",
        ["range", "trunk"],
    ),
    "split_squat": (
        "split_squat-experimental-0.1",
        "repetition",
        ["range", "trunk"],
    ),
    "bulgarian_split_squat": (
        "bulgarian_split_squat-experimental-0.1",
        "repetition",
        ["range", "trunk"],
    ),
    "incline_pushup": (
        "incline_pushup-experimental-0.1",
        "repetition",
        ["range", "body_line"],
    ),
    "side_lying_leg_raise": (
        "side_lying_leg_raise-experimental-0.1",
        "repetition",
        ["range", "knee_extension"],
    ),
    "standing_calf_raise": (
        "standing_calf_raise-experimental-0.1",
        "repetition",
        ["range", "knee_extension"],
    ),
    "dead_bug": (
        "dead_bug-experimental-0.1",
        "repetition",
        ["range", "opposite_arm"],
    ),
    "jumping_jack": (
        "jumping-jack-0.1",
        "repetition",
        [
            "arm_raise", "leg_open",
            "coordination", "return", "torso",
        ],
    ),
    "glute_bridge": (
        "glute-bridge-0.4.0",
        "repetition",
        [
            "hip_extension",
            "foot_position",
            "lowering_control",
        ],
    ),
    "leg_raise": (
        "leg-raise-0.1.1",
        "repetition",
        [
            "knee_extension",
            "lowering_control",
        ],
    ),
    "mountain_climber": (
        "mountain-climber-0.5",
        "repetition",
        ["hip_height"],
    ),
    "pike_pushup": (
        "pike-pushup-0.2.0",
        "repetition",
        [
            "pike_shape",
            "head_path",
            "press_return",
        ],
    ),
    "side_plank": (
        "side-plank-0.2-valid-hold",
        "time",
        ["hip", "shoulder", "knee"],
    ),
    "superman": (
        "superman-0.3.0",
        "repetition",
        [
            "knee_extension",
            "arm_extension",
            "movement_control",
        ],
    ),
    "bird_dog": (
        "bird-dog-prototype-1.0",
        "time",
        [
            "left_leg_high",
            "left_knee_bent",
            "left_arm_high",
            "left_arm_low",
            "left_elbow_bent",
            "left_hand_alignment",
            "left_support_knee_alignment",
            "right_leg_high",
            "right_knee_bent",
            "right_arm_high",
            "right_arm_low",
            "right_elbow_bent",
            "right_hand_alignment",
            "right_support_knee_alignment",
            "same_side_pair",
            "body_movement",
        ],
    ),
}


def expected_keys():

    return [
        (
            exercise,
            item,
            version,
            basis,
            (
                "seconds"
                if basis == "time"
                else "repetitions"
            ),
        )
        for exercise, (version, basis, items)
        in EXPECTED.items()
        for item in items
    ]


def warning_for_key(key):

    exercise, item, version, basis, unit = key

    return make_warning(
        exerciseId=exercise,
        itemId=item,
        engineVersion=version,
        aggregationBasis=basis,
        unit=unit,
    )


@pytest.mark.parametrize(
    "key",
    expected_keys(),
)
def test_each_extended_guide(key):

    guide = find_posture_guide(*key)

    assert guide is not None
    assert guide.key == key
    assert guide.source_commit == POSE_SOURCE_COMMIT

    assert guide.exercise_name
    assert guide.item_name
    assert guide.correction

    assert guide.source_file.startswith("runtime/")

    warning = warning_for_key(key)

    resolved = resolve_correction_guides(
        [warning]
    )

    assert resolved == (guide,)

    answer = render_correction_guidance(
        [warning]
    )

    assert guide.exercise_name in answer
    assert guide.item_name in answer
    assert guide.correction in answer

    # 내부 식별자는 사용자 답변에 노출하지 않음
    assert guide.engine_version not in answer


@pytest.mark.parametrize(
    "exercise",
    list(EXPECTED),
)
def test_exact_exercise_item_coverage(exercise):

    version, basis, items = EXPECTED[exercise]

    actual = {
        guide.item_id
        for guide in EXTENDED_GUIDES
        if guide.exercise_id == exercise
    }

    assert actual == set(items)

    # 다른 엔진 버전으로 조회되는 것을 방지
    for item in items:

        assert find_posture_guide(
            exercise,
            item,
            version + "-unknown",
            basis,
            (
                "seconds"
                if basis == "time"
                else "repetitions"
            ),
        ) is None


@pytest.mark.parametrize(
    "exercise,item,version",
    [
        (
            "glute_bridge",
            "lumbar_neutral",
            "glute-bridge-0.4.0",
        ),
        (
            "glute_bridge",
            "knee_tracking",
            "glute-bridge-0.4.0",
        ),
        (
            "leg_raise",
            "lumbar_contact",
            "leg-raise-0.1.1",
        ),
    ],
)
def test_not_supported_items_excluded(
    exercise,
    item,
    version,
):

    warning = make_warning(
        exerciseId=exercise,
        itemId=item,
        engineVersion=version,
    )

    assert resolve_correction_guides(
        [warning]
    ) == ()

    assert render_correction_guidance(
        [warning]
    ) == ""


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
def test_pilot_exercises_not_registered(exercise):

    assert not any(
        guide.exercise_id == exercise
        for guide in ALL_GUIDES
    )


def test_registry_exact_coverage():

    assert len(GUIDES) == 10
    assert len(EXTENDED_GUIDES) == 50
    assert len(ALL_GUIDES) == 60
    assert len(POSTURE_GUIDES) == 60

    assert {
        guide.key for guide in EXTENDED_GUIDES
    } == set(expected_keys())

    assert len({
        guide.key for guide in ALL_GUIDES
    }) == 60

    counts = Counter(
        guide.exercise_id
        for guide in ALL_GUIDES
    )

    assert len(counts) == 18


def test_original_guides_preserved():

    for guide in GUIDES:

        assert POSTURE_GUIDES[guide.key] is guide


def test_bird_dog_sides_not_interchangeable():

    left = find_posture_guide(
        "bird_dog",
        "left_arm_high",
        "bird-dog-prototype-1.0",
        "time",
        "seconds",
    )

    right = find_posture_guide(
        "bird_dog",
        "right_arm_high",
        "bird-dog-prototype-1.0",
        "time",
        "seconds",
    )

    assert left is not None
    assert right is not None
    assert left.key != right.key

    assert "왼쪽" in left.item_name
    assert "오른쪽" in right.item_name


def test_shared_item_id_isolated_by_exercise():

    pushup = find_posture_guide(
        "pushup",
        "hip",
        "pushup-apk-1.3",
        "repetition",
        "repetitions",
    )

    side_plank = find_posture_guide(
        "side_plank",
        "hip",
        "side-plank-0.2-valid-hold",
        "time",
        "seconds",
    )

    assert pushup is not None
    assert side_plank is not None
    assert pushup.key != side_plank.key


def test_mixed_unit_ranking():

    repetition = make_warning(
        exerciseId="jumping_jack",
        itemId="coordination",
        engineVersion="jumping-jack-0.1",
        affectedSessions=3,
    )

    repetition["observations"].append(
        deepcopy(repetition["observations"][0])
    )

    timed = make_warning(
        exerciseId="bird_dog",
        itemId="body_movement",
        engineVersion="bird-dog-prototype-1.0",
        aggregationBasis="time",
        unit="seconds",
        affectedSessions=2,
    )

    # 서로 다른 단위의 수치를 직접 비교하지 않음
    for observation in timed["observations"]:

        observation.update({
            "warning": 50.0,
            "evaluated": 100.0,
            "compliancePct": 50.0,
        })

    guides = resolve_correction_guides([
        timed,
        repetition,
    ])

    assert len(guides) == 2
    assert guides[0].exercise_id == "jumping_jack"
    assert guides[1].exercise_id == "bird_dog"


def test_extended_warning_payload_unchanged():

    warning = warning_for_key(
        expected_keys()[0]
    )

    original = deepcopy(warning)

    render_correction_guidance([warning])

    assert warning == original

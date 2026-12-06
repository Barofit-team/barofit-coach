from dataclasses import dataclass
from types import MappingProxyType


POSE_SOURCE_COMMIT = (
    "8a82d9225f39e2f02da79ea3178e135a9fc3e93f"
)

PUSHUP_VERSION = "pushup-apk-1.3"

PLANK_VERSION = (
    "plank-multi-0.2-js-1.2-valid-hold"
)

SQUAT_VERSION = (
    "squat-experimental-0.1-js-1.0"
)


@dataclass(frozen=True, slots=True)
class PostureGuide:

    exercise_id: str
    item_id: str
    engine_version: str
    aggregation_basis: str
    unit: str

    exercise_name: str
    item_name: str
    correction: str
    source_file: str

    source_commit: str = POSE_SOURCE_COMMIT

    @property
    def key(self):

        return (
            self.exercise_id,
            self.item_id,
            self.engine_version,
            self.aggregation_basis,
            self.unit,
        )


def make_guide(
    exercise,
    item,
    version,
    basis,
    exercise_name,
    item_name,
    correction,
    source_file,
):

    return PostureGuide(
        exercise_id=exercise,
        item_id=item,
        engine_version=version,
        aggregation_basis=basis,
        unit=(
            "repetitions"
            if basis == "repetition"
            else "seconds"
        ),
        exercise_name=exercise_name,
        item_name=item_name,
        correction=correction,
        source_file=source_file,
    )


# 실제 Pose Runtime의 평가 의미를 기준으로 등록
GUIDES = (

    make_guide(
        "pushup",
        "hip",
        PUSHUP_VERSION,
        "repetition",
        "푸시업",
        "골반 정렬",
        "복부에 힘을 주고 골반이 지나치게 "
        "올라가거나 처지지 않도록 몸통을 "
        "안정적으로 유지해 보세요.",
        "runtime/pushup/engine.js",
    ),

    make_guide(
        "pushup",
        "elbow",
        PUSHUP_VERSION,
        "repetition",
        "푸시업",
        "팔꿈치 굽힘",
        "통증이 없는 범위에서 팔꿈치를 "
        "조금 더 굽히며 상체를 천천히 "
        "내려 보세요.",
        "runtime/pushup/engine.js",
    ),

    make_guide(
        "pushup",
        "chest",
        PUSHUP_VERSION,
        "repetition",
        "푸시업",
        "상체 이동 범위",
        "몸통 정렬을 유지하면서 편안한 범위에서 "
        "상체의 위아래 이동 범위를 점진적으로 "
        "늘려 보세요.",
        "runtime/pushup/engine.js",
    ),

    make_guide(
        "pushup",
        "hand",
        PUSHUP_VERSION,
        "repetition",
        "푸시업",
        "손 위치",
        "손이 머리 쪽이나 골반 쪽으로 "
        "지나치게 치우치지 않았는지 "
        "확인해 보세요.",
        "runtime/pushup/engine.js",
    ),

    make_guide(
        "pushup",
        "return",
        PUSHUP_VERSION,
        "repetition",
        "푸시업",
        "시작 자세 복귀",
        "상체를 밀어 올린 뒤 팔을 편안하게 펴고 "
        "시작 자세로 안정적으로 돌아오세요. "
        "팔꿈치를 억지로 과하게 펴지는 마세요.",
        "runtime/pushup/engine.js",
    ),

    make_guide(
        "plank",
        "hip",
        PLANK_VERSION,
        "time",
        "플랭크",
        "골반 높이 정렬",
        "복부에 힘을 주고 어깨와 골반, "
        "발목의 정렬을 유지해 보세요. "
        "골반이 지나치게 높거나 낮아지지 "
        "않도록 확인하세요.",
        "runtime/plank/engine.js",
    ),

    make_guide(
        "plank",
        "shoulder",
        PLANK_VERSION,
        "time",
        "플랭크",
        "어깨와 팔꿈치 정렬",
        "팔꿈치가 어깨 아래에 위치하는지 "
        "확인하고 상체를 안정적으로 "
        "지지해 보세요.",
        "runtime/plank/engine.js",
    ),

    make_guide(
        "plank",
        "knee",
        PLANK_VERSION,
        "time",
        "플랭크",
        "무릎 펴기",
        "기본 플랭크 동작에서는 다리를 "
        "안정적으로 펴고 무릎이 의도치 않게 "
        "굽혀지지 않는지 확인해 보세요.",
        "runtime/plank/engine.js",
    ),

    make_guide(
        "squat",
        "depth",
        SQUAT_VERSION,
        "repetition",
        "스쿼트",
        "동작 깊이",
        "균형을 유지하고 통증이 없는 범위에서 "
        "무릎과 고관절을 굽혀 동작 깊이를 "
        "점진적으로 조절해 보세요.",
        "runtime/squat/engine.js",
    ),

    make_guide(
        "squat",
        "trunk",
        SQUAT_VERSION,
        "time",
        "스쿼트",
        "몸통 기울기",
        "스쿼트 중 몸통이 지나치게 앞으로 "
        "기울어지지 않는지 확인하고 "
        "균형을 유지하며 천천히 움직여 보세요.",
        "runtime/squat/engine.js",
    ),

)


def build_registry(guides):

    registry = {}

    for guide in guides:

        if guide.key in registry:
            raise ValueError(
                "Duplicate posture guide"
            )

        registry[guide.key] = guide

    return MappingProxyType(registry)


from app.services.backend_coaching.posture_correction.extended_guides import (
    build_extended_guides,
)


EXTENDED_GUIDES = build_extended_guides(
    make_guide
)

ALL_GUIDES = GUIDES + EXTENDED_GUIDES

POSTURE_GUIDES = build_registry(ALL_GUIDES)


def find_posture_guide(
    exercise_id,
    item_id,
    engine_version,
    aggregation_basis,
    unit,
):

    key = (
        exercise_id,
        item_id,
        engine_version,
        aggregation_basis,
        unit,
    )

    # 대소문자 변환이나 유사 문자열 검색 금지
    if any(
        type(value) is not str
        for value in key
    ):
        return None

    return POSTURE_GUIDES.get(key)

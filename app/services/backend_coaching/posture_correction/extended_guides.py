"""Pose Runtime 기반 추가 자세 교정 가이드."""


def build_extended_guides(make_guide):

    guides = []

    def register(
        exercise,
        version,
        basis,
        exercise_name,
        source_file,
        items,
    ):

        for item_id, item_name, correction in items:

            guides.append(
                make_guide(
                    exercise,
                    item_id,
                    version,
                    basis,
                    exercise_name,
                    item_name,
                    correction,
                    source_file,
                )
            )

    # 1. 공통 Cycle Analyzer 기반 운동 7종
    cycle_source = "runtime/cycles/measurements.js"

    trunk_advice = (
        "균형을 유지하며 몸통이 지나치게 "
        "앞으로 기울어지지 않도록 확인해 보세요."
    )

    for exercise, name in [
        ("lunge", "런지"),
        ("split_squat", "스플릿 스쿼트"),
        (
            "bulgarian_split_squat",
            "불가리안 스플릿 스쿼트",
        ),
    ]:

        register(
            exercise,
            f"{exercise}-experimental-0.1",
            "repetition",
            name,
            cycle_source,
            [
                (
                    "range",
                    "동작 범위",
                    "균형을 유지하고 통증이 없는 범위에서 "
                    "앞쪽 다리의 무릎과 고관절을 굽혀 "
                    "동작 범위를 점진적으로 조절해 보세요.",
                ),
                (
                    "trunk",
                    "몸통 기울기",
                    trunk_advice,
                ),
            ],
        )

    register(
        "incline_pushup",
        "incline_pushup-experimental-0.1",
        "repetition",
        "인클라인 푸시업",
        cycle_source,
        [
            (
                "range",
                "동작 범위",
                "안정적인 지지대를 사용하고 편안한 "
                "범위에서 팔꿈치를 굽혀 상체를 "
                "천천히 내려 보세요.",
            ),
            (
                "body_line",
                "몸통 정렬",
                "어깨와 골반, 발목의 정렬을 확인하고 "
                "몸통을 안정적으로 유지해 보세요.",
            ),
        ],
    )

    register(
        "side_lying_leg_raise",
        "side_lying_leg_raise-experimental-0.1",
        "repetition",
        "사이드 라잉 레그레이즈",
        cycle_source,
        [
            (
                "range",
                "다리 이동 범위",
                "몸통과 골반을 안정적으로 유지하며 "
                "편안한 범위에서 다리를 들어 올려 보세요.",
            ),
            (
                "knee_extension",
                "무릎 펴기",
                "들어 올리는 다리의 무릎이 의도치 않게 "
                "굽혀지지 않는지 확인해 보세요.",
            ),
        ],
    )

    register(
        "standing_calf_raise",
        "standing_calf_raise-experimental-0.1",
        "repetition",
        "스탠딩 카프레이즈",
        cycle_source,
        [
            (
                "range",
                "뒤꿈치 이동 범위",
                "안정적인 균형을 유지하며 뒤꿈치를 "
                "천천히 들어 올렸다 내려 보세요.",
            ),
            (
                "knee_extension",
                "무릎 펴기",
                "무릎을 과도하게 잠그지 않으면서 "
                "기본 동작 중 무릎이 불필요하게 "
                "굽혀지지 않도록 확인하세요.",
            ),
        ],
    )

    register(
        "dead_bug",
        "dead_bug-experimental-0.1",
        "repetition",
        "데드버그",
        cycle_source,
        [
            (
                "range",
                "다리 이동 범위",
                "몸통을 안정적으로 유지할 수 있는 "
                "범위에서 다리를 천천히 뻗어 보세요.",
            ),
            (
                "opposite_arm",
                "반대쪽 팔 움직임",
                "다리를 움직일 때 반대쪽 팔의 "
                "움직임도 함께 확인하며 천천히 "
                "동작을 연습해 보세요.",
            ),
        ],
    )

    # 2. 점핑잭
    register(
        "jumping_jack",
        "jumping-jack-0.1",
        "repetition",
        "점핑잭",
        "runtime/jumping_jack/analyzer.js",
        [
            (
                "arm_raise",
                "팔 벌림 높이",
                "어깨에 무리가 없는 범위에서 양팔을 "
                "충분히 들어 올려 보세요.",
            ),
            (
                "leg_open",
                "다리 벌림",
                "균형을 유지할 수 있는 범위에서 "
                "양발을 적절히 벌려 보세요.",
            ),
            (
                "coordination",
                "팔과 다리 협응",
                "팔을 벌리는 동작과 다리를 벌리는 "
                "동작의 타이밍을 맞춰 보세요.",
            ),
            (
                "return",
                "시작 자세 복귀",
                "팔과 다리를 안정적으로 시작 자세에 "
                "되돌린 뒤 다음 동작을 수행해 보세요.",
            ),
            (
                "torso",
                "몸통 기울기",
                "동작 중 몸통이 지나치게 기울어지지 "
                "않도록 균형을 유지해 보세요.",
            ),
        ],
    )

    # 3. 글루트 브릿지
    # 미지원 lumbar_neutral, knee_tracking 제외
    register(
        "glute_bridge",
        "glute-bridge-0.4.0",
        "repetition",
        "글루트 브릿지",
        "runtime/glute_bridge/analyzer.js",
        [
            (
                "hip_extension",
                "골반 올리기",
                "엉덩이에 힘을 주며 편안한 범위에서 "
                "골반을 들어 올려 보세요. 허리를 "
                "억지로 과하게 젖히지는 마세요.",
            ),
            (
                "foot_position",
                "발 위치",
                "발이 몸에 지나치게 가깝거나 멀지 "
                "않은지 확인하고 안정적으로 "
                "바닥을 지지해 보세요.",
            ),
            (
                "lowering_control",
                "내려오는 속도",
                "골반을 갑자기 떨어뜨리지 말고 "
                "천천히 제어하며 내려오세요.",
            ),
        ],
    )

    # 4. 레그레이즈
    # 미지원 lumbar_contact 제외
    register(
        "leg_raise",
        "leg-raise-0.1.1",
        "repetition",
        "레그레이즈",
        "runtime/leg_raise/analyzer.js",
        [
            (
                "knee_extension",
                "무릎 펴기",
                "기본 동작에서 무릎이 불필요하게 "
                "굽혀지지 않도록 확인하고 편안한 "
                "범위에서 다리를 움직여 보세요.",
            ),
            (
                "lowering_control",
                "내려오는 속도",
                "다리를 빠르게 떨어뜨리지 말고 "
                "제어할 수 있는 속도로 내려 보세요.",
            ),
        ],
    )

    # 5. 마운틴 클라이머
    register(
        "mountain_climber",
        "mountain-climber-0.5",
        "repetition",
        "마운틴 클라이머",
        "runtime/mountain_climber/analyzer.js",
        [
            (
                "hip_height",
                "골반 높이",
                "다리를 움직이는 동안 골반이 "
                "지나치게 높아지지 않도록 "
                "몸통을 안정적으로 유지해 보세요.",
            ),
        ],
    )

    # 6. 파이크 푸시업
    register(
        "pike_pushup",
        "pike-pushup-0.2.0",
        "repetition",
        "파이크 푸시업",
        "runtime/pike_pushup/assessment.js",
        [
            (
                "pike_shape",
                "파이크 자세",
                "상체를 밀어 올릴 때 골반도 함께 "
                "회복하며 시작 파이크 자세로 "
                "안정적으로 돌아와 보세요.",
            ),
            (
                "head_path",
                "머리 이동 경로",
                "상체를 내릴 때 머리의 이동 경로와 "
                "팔의 지지 상태를 확인하며 "
                "천천히 수행해 보세요.",
            ),
            (
                "press_return",
                "밀어 올린 후 복귀",
                "상체만 먼저 밀어 올리지 않도록 "
                "주의하고 골반 움직임과 함께 "
                "시작 자세로 돌아와 보세요.",
            ),
        ],
    )

    # 7. 사이드 플랭크
    register(
        "side_plank",
        "side-plank-0.2-valid-hold",
        "time",
        "사이드 플랭크",
        "runtime/side_plank/analyzer.js",
        [
            (
                "hip",
                "골반 정렬",
                "골반이 지나치게 높아지거나 처지지 "
                "않도록 몸통의 정렬을 유지해 보세요.",
            ),
            (
                "shoulder",
                "어깨와 팔꿈치 정렬",
                "지지하는 팔꿈치와 어깨의 위치를 "
                "확인하고 상체를 안정적으로 "
                "지지해 보세요.",
            ),
            (
                "knee",
                "무릎 펴기",
                "기본 다리 펴기 동작에서는 "
                "무릎이 의도치 않게 굽혀지지 "
                "않도록 확인하세요.",
            ),
        ],
    )

    # 8. 슈퍼맨
    register(
        "superman",
        "superman-0.3.0",
        "repetition",
        "슈퍼맨",
        "runtime/superman/analyzer.js",
        [
            (
                "knee_extension",
                "무릎 펴기",
                "다리를 들어 올릴 때 무릎이 "
                "불필요하게 굽혀지지 않는지 "
                "확인해 보세요.",
            ),
            (
                "arm_extension",
                "팔 펴기",
                "어깨에 무리가 없는 범위에서 "
                "팔을 편안하게 뻗어 보세요.",
            ),
            (
                "movement_control",
                "동작 속도",
                "반동을 사용하기보다 편안한 "
                "범위에서 천천히 들어 올리고 "
                "내려 보세요.",
            ),
        ],
    )

    # 9. 버드독 좌우 평가 항목
    bird_dog_items = []

    for side, side_name in [
        ("left", "왼쪽"),
        ("right", "오른쪽"),
    ]:

        side_items = [
            (
                "leg_high",
                "다리 높이",
                "들어 올린 다리가 지나치게 높아지지 "
                "않도록 몸통과 다리의 정렬을 확인하세요.",
            ),
            (
                "knee_bent",
                "무릎 펴기",
                "들어 올린 다리의 무릎을 편안하게 "
                "펴고 안정적으로 유지해 보세요.",
            ),
            (
                "arm_high",
                "팔 높이",
                "뻗은 팔이 지나치게 높아지지 "
                "않도록 몸통과의 정렬을 확인하세요.",
            ),
            (
                "arm_low",
                "팔 처짐",
                "뻗은 팔이 지나치게 내려가지 "
                "않도록 편안한 높이를 유지해 보세요.",
            ),
            (
                "elbow_bent",
                "팔꿈치 펴기",
                "뻗은 팔의 팔꿈치가 불필요하게 "
                "굽혀지지 않도록 확인하세요.",
            ),
            (
                "hand_alignment",
                "지지 손 정렬",
                "지지하는 손과 어깨의 위치를 "
                "확인하고 안정적으로 지지해 보세요.",
            ),
            (
                "support_knee_alignment",
                "지지 무릎 정렬",
                "지지하는 무릎과 골반의 위치를 "
                "확인하며 균형을 유지해 보세요.",
            ),
        ]

        for item, label, correction in side_items:

            bird_dog_items.append((
                f"{side}_{item}",
                f"{side_name} {label}",
                correction,
            ))

    bird_dog_items.extend([
        (
            "same_side_pair",
            "반대쪽 팔과 다리 협응",
            "같은 쪽 팔과 다리가 아니라 "
            "반대쪽 팔과 다리를 함께 뻗는 "
            "동작을 연습해 보세요.",
        ),
        (
            "body_movement",
            "몸통 안정성",
            "팔과 다리를 움직이는 동안 몸통이 "
            "지나치게 움직이거나 기울어지지 "
            "않도록 균형을 유지해 보세요.",
        ),
    ])

    register(
        "bird_dog",
        "bird-dog-prototype-1.0",
        "time",
        "버드독",
        "runtime/bird_dog/analyzer.js",
        bird_dog_items,
    )

    return tuple(guides)

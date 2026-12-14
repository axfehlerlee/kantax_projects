const cases = [
  {
    "name": "김가상",
    "years": 3.0,
    "salary": 6500,
    "cap": 6000,
    "facts": [
      [
        "좌석 예약 API를 구현했다",
        2
      ]
    ],
    "votes": [
      [
        "tech_review",
        "codex",
        "approve",
        "conditional"
      ],
      [
        "tech_review",
        "claude_code",
        "approve",
        "conditional"
      ],
      [
        "tech_review",
        "gemini",
        "approve",
        "conditional"
      ],
      [
        "hr_review",
        "codex",
        "conditional",
        "conditional"
      ],
      [
        "hr_review",
        "gemini",
        "conditional",
        "conditional"
      ]
    ],
    "rounds": 1,
    "shared": true,
    "questions": [
      "이력서의 '좌석 예약 API를 구현했다'(resume.pdf 2쪽)에 대해 본인이 맡은 역할과 설계 결정을 구체적으로 설명해 주세요.",
      "평가 과정에서 다음 확인 사항이 나왔습니다. 이에 대한 입장을 말씀해 주세요: 면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인",
      "앞서 나온 확인 사항 가운데 아직 충분히 설명하지 못한 부분이 있다면 말씀해 주세요."
    ]
  },
  {
    "name": "이합의",
    "years": 3.0,
    "salary": 5500,
    "cap": 6000,
    "facts": [
      [
        "물류 배차 및 재고 동기화 API를 설계하고 운영했다",
        1
      ],
      [
        "동일 팀에서 3년간 백엔드 서비스를 안정적으로 유지보수했다",
        1
      ]
    ],
    "votes": [
      [
        "tech_review",
        "codex",
        "approve",
        "approve"
      ],
      [
        "tech_review",
        "claude_code",
        "approve",
        "approve"
      ],
      [
        "tech_review",
        "gemini",
        "approve",
        "approve"
      ],
      [
        "hr_review",
        "codex",
        "approve",
        "approve"
      ],
      [
        "hr_review",
        "gemini",
        "approve",
        "approve"
      ]
    ],
    "rounds": 0,
    "shared": true,
    "questions": [
      "이력서의 '물류 배차 및 재고 동기화 API를 설계하고 운영했다'(resume_pass.pdf 1쪽)에 대해 본인이 맡은 역할과 설계 결정을 구체적으로 설명해 주세요.",
      "협업 중 의견이 갈렸던 경험과 해결 방법을 말씀해 주세요.",
      "이력서의 '동일 팀에서 3년간 백엔드 서비스를 안정적으로 유지보수했다'(resume_pass.pdf 1쪽)을 진행하며 가장 어려웠던 기술적 판단과 그 결과를 설명해 주세요."
    ]
  },
  {
    "name": "박필터",
    "years": 6.0,
    "salary": 7000,
    "cap": 8500,
    "facts": [
      [
        "대규모 분산 결제 시스템을 단독 설계했다고 기재했으나 원문 근거 미확인",
        null
      ],
      [
        "최근 3년간 4개 회사를 단기 이직했다",
        1
      ]
    ],
    "votes": [
      [
        "tech_review",
        "codex",
        "reject",
        "reject"
      ],
      [
        "tech_review",
        "claude_code",
        "reject",
        "reject"
      ],
      [
        "tech_review",
        "gemini",
        "conditional",
        "conditional"
      ],
      [
        "hr_review",
        "codex",
        "conditional",
        "conditional"
      ],
      [
        "hr_review",
        "gemini",
        "conditional",
        "conditional"
      ]
    ],
    "rounds": 2,
    "shared": false,
    "questions": []
  }
];

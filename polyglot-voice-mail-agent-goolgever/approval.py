# 2-4 연계 · 수동 수정 시 초안 버전 증가
def revise_draft(version):
    return version + 1
def approve_draft(version):
    return version


draft_version = 1
approved_verion = None
print(draft_version == approved_verion)

approved_verion = approve_draft(draft_version)
print(draft_version == approved_verion)

draft_version = revise_draft(draft_version)
draft_version = revise_draft(draft_version)
print(draft_version == approved_verion)

approved_verion = approve_draft(draft_version)
print(draft_version, approved_verion)

if draft_version == approved_verion:
    print("작성 창 열기")
else:
    print("승인 대기")

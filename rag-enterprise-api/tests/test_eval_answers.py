# © axfehlerlee
# 상업적 이용 금지. 이용하려면 권리자의 사전 허락을 받아야 합니다. 허락 요청: axfehlerlee@gmail.com
import unittest

from langchain_core.documents import Document

from src.evaluation.dataset_builder import _exact_spec_answer


class EvaluationAnswerTests(unittest.TestCase):
    question = "모델코드 AX-100 상품의 사양과 가격은 무엇인가요?"
    exact = Document(page_content="상세스펙: 16GB RAM\n구매자리뷰: 내구성이 좋음",
                     metadata={"model_code": "AX-100", "price": 330000})
    similar = Document(page_content="상세스펙: 32GB RAM",
                       metadata={"model_code": "AX-100S", "price": 440000})

    def test_exact_lookup_uses_only_requested_model_and_fields(self):
        answer = _exact_spec_answer(self.question, [self.similar, self.exact])
        self.assertEqual(answer, "모델코드 AX-100의 가격은 330,000원입니다. 주요 스펙: 16GB RAM.")

    def test_missing_exact_code_abstains(self):
        self.assertIn("확인할 수 없습니다", _exact_spec_answer(self.question, [self.similar]))

    def test_comparison_and_recommendations_do_not_take_exact_path(self):
        self.assertIsNone(_exact_spec_answer("AX-100과 AX-100S의 사양과 가격을 비교해줘", [self.exact]))
        self.assertIsNone(_exact_spec_answer("가벼운 노트북 추천해줘", [self.exact]))

# 추천·평가 흐름의 외부 호출 없는 회귀 검증
import json
import os
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from langchain_core.documents import Document
from openai import BadRequestError
from shared.core import vector_store
from src.recommend.hybrid_rrf import hybrid_rrf_search, search_vector_catalog
from src.recommend.catalog_loader import sync_korean_products
from src.evaluation.failure_analyzer import diagnose_sample_failure


class AssignmentTests(unittest.TestCase):
    # 양쪽 검색의 동일 상품 점수 합산 및 중복 제거 검증
    def test_rrf_merge(self):
        a=Document(page_content='a',metadata={'product_id':'a'})
        b=Document(page_content='b',metadata={'product_id':'b'})
        with patch('src.recommend.hybrid_rrf.search_bm25_catalog',return_value=[(a,10),(b,5)]), patch('src.recommend.hybrid_rrf.search_vector_catalog',return_value=[(b,.9)]):
            result=hybrid_rrf_search('k','s',top_k=2)
        self.assertEqual([x['document'].metadata['product_id'] for x in result],['b','a'])
        self.assertEqual(result[0]['rrf_score'], round(.5/62+.5/61,6))

    # 예산 생략 시 검색 실행 및 조건별 필터 구성 검증
    def test_filters(self):
        with patch('src.recommend.hybrid_rrf.get_vector_store') as factory:
            store=factory.return_value
            for category,budget,expected in [(None,None,None),('노트북',None,{'category':{'$eq':'노트북'}}),(None,0,{'price':{'$lte':0}}),('노트북',10,{'$and':[{'category':{'$eq':'노트북'}},{'price':{'$lte':10}}]})]:
                search_vector_catalog('q',category=category,max_budget=budget)
                self.assertEqual(store.similarity_search_with_relevance_scores.call_args.kwargs['filter'],expected)

    # 배치 경계 및 기존 상품 재적재 방지 검증
    def test_batch_resume(self):
        items=[dict(product_id=str(i),model_code=str(i),title='t',brand='b',category='c',price=1,specs='s',description='d',reviews='r') for i in range(5)]
        with patch('src.recommend.catalog_loader.load_catalog',return_value=items), patch('src.recommend.catalog_loader._fetch_existing_product_ids',return_value={'0'}), patch('src.recommend.catalog_loader.get_vector_store') as factory:
            result=sync_korean_products(batch_size=3)
            calls=factory.return_value.add_documents.call_args_list
        self.assertEqual([len(c.args[0]) for c in calls],[3,1])
        self.assertEqual(result['skipped_existing_count'],1)

    # 낮은 검색 재현율의 검색 실패 분류 검증
    def test_diagnosis(self):
        sample=dict(question_id='q',query_type='single_hop',question='q',answer='a',context_precision=.9,context_recall=.2,faithfulness=.9,answer_relevancy=.9)
        self.assertEqual(diagnose_sample_failure(sample).failure_type,'RETRIEVAL_FAILURE')


class ModelConfigTests(unittest.TestCase):
    def read_settings(self, env):
        config_path = Path(__file__).resolve().parents[1] / "shared/core/config.py"
        with patch.dict(os.environ, env, clear=True), patch("dotenv.load_dotenv"):
            return runpy.run_path(str(config_path))["settings"]

    def test_openai_factories_use_luna_and_keep_embedding_model(self):
        settings = self.read_settings({"OPENAI_API_KEY": "test-key"})
        with (
            patch.object(vector_store, "settings", settings),
            patch.object(vector_store, "init_chat_model") as chat_factory,
            patch.object(vector_store, "OpenAIEmbeddings") as embedding_factory,
        ):
            vector_store.get_llm()
            vector_store.get_embeddings()

        chat_factory.assert_called_once_with(
            model="gpt-6-luna",
            model_provider="openai",
            api_key="test-key",
            reasoning_effort="low",
        )
        embedding_factory.assert_called_once_with(
            model="text-embedding-3-small", api_key="test-key"
        )

    def test_luna_model_is_serialized_in_openai_request(self):
        settings = self.read_settings({"OPENAI_API_KEY": "test-key"})
        seen = []

        def capture(request):
            seen.append((request.url.host, json.loads(request.content)))
            return httpx.Response(
                400, json={"error": {"message": "Simulated response", "type": "test"}}
            )

        actual_factory = vector_store.init_chat_model
        with httpx.Client(transport=httpx.MockTransport(capture)) as client:
            def make_model(**kwargs):
                return actual_factory(
                    **kwargs, http_client=client, base_url="https://api.openai.com/v1",
                    max_retries=0,
                )

            with (
                patch.object(vector_store, "settings", settings),
                patch.object(vector_store, "init_chat_model", side_effect=make_model),
                self.assertRaises(BadRequestError),
            ):
                vector_store.get_llm().invoke("synthetic check")

        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][0], "api.openai.com")
        self.assertEqual(seen[0][1]["model"], "gpt-6-luna")

    def test_explicit_model_override_is_preserved(self):
        settings = self.read_settings({"LLM_MODEL": "explicit-test-model"})
        self.assertEqual(settings.LLM_MODEL, "explicit-test-model")


if __name__=='__main__':
    unittest.main()

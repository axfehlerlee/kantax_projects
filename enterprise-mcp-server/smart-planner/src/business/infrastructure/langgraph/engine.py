from business.domain.enums import ProjectStatus
from business.domain.service.workflow_service import HierarchicalExecutionResult, HierarchicalWorkflowEngine
from business.infrastructure.langgraph.workflow import build_hierarchical_popup_graph
from shared.infra.database import DatabaseManager
from shared.infra.observability import ObservabilityManager


class LangGraphHierarchicalBusinessEngine(HierarchicalWorkflowEngine):
    def __init__(self, db_manager: DatabaseManager):
        self._db_manager = db_manager
        self._base_graph = build_hierarchical_popup_graph()

    async def run_popup_project(
        self,
        project_id: str,
        project_vision: str,
    ) -> HierarchicalExecutionResult:
        handler = ObservabilityManager.get_langfuse_handler()

        async with self._db_manager.pool.connection() as conn:
            checkpointer = self._db_manager.get_checkpointer(conn)
            app = self._base_graph.compile(checkpointer=checkpointer)

            config = {
                "configurable": {"thread_id": f"business:{project_id}"},
                "callbacks": [handler],
                "metadata": {
                    "langfuse_session_id": project_id,
                    "langfuse_tags": ["seongsu_popup", "hierarchical_team", "subgraph"],
                },
            }
            initial_state = {
                "project_vision": project_vision,
                "assigned_division": "",
                "final_launch_spec": "",
            }

            output = await app.ainvoke(initial_state, config=config)

            return HierarchicalExecutionResult(
                project_id=project_id,
                status=ProjectStatus.LAUNCH_READY,
                final_output=output["final_launch_spec"],
            )

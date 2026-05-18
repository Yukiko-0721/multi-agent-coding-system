"""V-Pilot 多智能体工作流调度器。"""
import os
import sys
from typing import Optional

from agents.architect import ArchitectAgent
from agents.coder import CoderAgent
from agents.protocol_expert import CanLinProtocolExpertAgent
from agents.safety import SafetyAgent
from core.logger import WorkflowLogger
from core.state import State, WorkflowStatus
from llm.client import LLMConfig

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


class Orchestrator:
    """协调 Coder、Safety Officer、协议专家和 Architect。"""

    def __init__(
        self,
        log_dir: str = "log",
        output_dir: str = "output",
        use_llm: Optional[bool] = None,
        agent_llm_configs: Optional[dict[str, LLMConfig]] = None,
    ):
        if use_llm is None:
            use_llm = bool(os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY"))

        self.use_llm = use_llm
        self.agent_llm_configs = agent_llm_configs or {}
        self.protocol_expert = CanLinProtocolExpertAgent(
            use_llm=use_llm,
            llm_config=self.agent_llm_configs.get("protocol_expert"),
        )
        self.coder = CoderAgent(
            use_llm=use_llm,
            llm_config=self.agent_llm_configs.get("coder"),
        )
        self.safety = SafetyAgent(
            use_llm=use_llm,
            llm_config=self.agent_llm_configs.get("safety"),
        )
        self.architect = ArchitectAgent(
            use_llm=use_llm,
            llm_config=self.agent_llm_configs.get("architect"),
        )
        self.logger = WorkflowLogger(log_dir=log_dir, output_dir=output_dir)

    def run(self, requirement: str, language: str = "c", context: str = "") -> State:
        """运行完整的代码生成、审查和决策工作流。"""

        state = State(
            user_requirement=requirement,
            language=language,
            context=context,
            status=WorkflowStatus.DRAFTING,
        )

        session_id = self.logger.start_session(requirement, language)

        print("=" * 60)
        print("V-Pilot 多智能体工作流启动")
        print("=" * 60)
        print(f"模式: {'真实 LLM' if self.use_llm else 'Mock'}")
        print(f"需求: {requirement}")
        print(f"语言: {language}")
        print(f"会话 ID: {session_id}")
        print(f"日志文件: {self.logger.get_log_path()}")
        print("-" * 60)

        while state.status not in {WorkflowStatus.FINISHED, WorkflowStatus.FAILED}:
            state.increment_iteration()
            iteration = state.iteration_count

            print(f"\n{'=' * 60}")
            print(f"迭代 {iteration}")
            print(f"{'=' * 60}")
            self.logger.log_iteration_start(iteration)

            if state.status == WorkflowStatus.DRAFTING:
                print("\n[阶段 0] 车载协议专家建议")
                print("-" * 60)
                finding_count_before = len(state.protocol_findings)
                state = self.protocol_expert.process(state)
                new_findings = state.protocol_findings[finding_count_before:]
                if new_findings:
                    print(state.get_protocol_findings_summary())
                    self.logger.log_protocol_findings(
                        self.protocol_expert.name,
                        new_findings,
                    )

                print("\n[阶段 1] 代码生成")
                print("-" * 60)
                state = self.coder.process(state)
                self.logger.log_code_generation(
                    self.coder.name,
                    requirement,
                    state.source_code or "",
                )

            if state.status == WorkflowStatus.REVIEWING:
                print("\n[阶段 2] 安全审查")
                print("-" * 60)
                state = self.safety.process(state)
                if state.reviews:
                    print(f"\n{state.get_reviews_summary()}")
                self.logger.log_safety_review(
                    self.safety.name,
                    state.reviews,
                    not state.has_critical_issues(),
                )

            if state.status in {WorkflowStatus.REVIEWING, WorkflowStatus.FIXING}:
                print("\n[阶段 3] 架构决策")
                print("-" * 60)
                state = self.architect.process(state)
                decision = "APPROVE" if state.status == WorkflowStatus.FINISHED else "REJECT"
                reason = "代码通过审查" if decision == "APPROVE" else "代码需要继续修改"
                self.logger.log_architect_decision(self.architect.name, decision, reason)

            if (
                state.iteration_count >= state.max_iterations
                and state.status == WorkflowStatus.DRAFTING
            ):
                print("\n达到最大迭代次数，仍未通过审查。")
                state.status = WorkflowStatus.FAILED

        self.logger.log_workflow_end(
            state.status.value,
            state.iteration_count,
            state.source_code,
        )

        print(f"\n{'=' * 60}")
        print("工作流结束")
        print(f"{'=' * 60}")
        print(f"最终状态: {state.status.value}")
        print(f"迭代次数: {state.iteration_count}")
        print(f"\n{state.get_summary()}")

        output_file = None
        if state.source_code:
            output_file = self.logger.save_output(
                state.source_code,
                requirement,
                state.status.value,
                state.iteration_count,
                language,
            )
            print(f"\n代码已保存到: {output_file}")
            print(f"日志已保存到: {self.logger.get_log_path()}")

        state.output_file = output_file
        state.log_file = self.logger.get_log_path()
        return state

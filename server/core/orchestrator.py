"""
Orchestrator (调度器)
控制多智能体协作流程
"""
import os
import sys
from typing import Optional
from core.state import State, WorkflowStatus
from core.logger import WorkflowLogger
from agents.coder import CoderAgent
from agents.safety import SafetyAgent
from agents.architect import ArchitectAgent

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


class Orchestrator:
    """
    调度器
    
    职责：
    1. 管理智能体的执行顺序
    2. 控制工作流循环
    3. 处理状态转换
    4. 记录工作流日志
    """
    
    def __init__(
        self,
        log_dir: str = "log",
        output_dir: str = "output",
        use_llm: Optional[bool] = None
    ):
        """
        初始化调度器
        
        Args:
            log_dir: 日志文件夹路径
            output_dir: 输出文件夹路径
        """
        if use_llm is None:
            use_llm = bool(os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY"))

        self.use_llm = use_llm
        self.coder = CoderAgent(use_llm=use_llm)
        self.safety = SafetyAgent(use_llm=use_llm)
        self.architect = ArchitectAgent(use_llm=use_llm)
        self.logger = WorkflowLogger(log_dir=log_dir, output_dir=output_dir)
    
    def run(self, requirement: str, language: str = "c", context: str = "") -> State:
        """
        执行完整的代码生成工作流
        
        Args:
            requirement: 用户需求描述
            language: 编程语言
            context: 上下文信息
            
        Returns:
            最终状态
        """
        # 初始化状态
        state = State(
            user_requirement=requirement,
            language=language,
            context=context,
            status=WorkflowStatus.DRAFTING
        )
        
        # 开始日志会话
        session_id = self.logger.start_session(requirement, language)
        
        print("=" * 60)
        print("🚀 V-Pilot 多智能体工作流启动")
        print("=" * 60)
        mode = "LLM 真实 AI" if self.use_llm else "Mock 本地 AI"
        print(f"模式: {mode}")
        print(f"需求: {requirement}")
        print(f"语言: {language}")
        print(f"会话 ID: {session_id}")
        print(f"日志文件: {self.logger.get_log_path()}")
        print("-" * 60)
        
        # 主循环
        iteration = 0
        while state.status not in [WorkflowStatus.FINISHED, WorkflowStatus.FAILED]:
            iteration += 1
            state.increment_iteration()  # 更新状态中的迭代计数
            
            print(f"\n{'='*60}")
            print(f"📍 迭代 {iteration}")
            print(f"{'='*60}")
            
            # 记录迭代开始
            self.logger.log_iteration_start(iteration)
            
            # 根据当前状态决定下一步
            if state.status == WorkflowStatus.DRAFTING:
                print("\n[阶段 1] 代码生成")
                print("-" * 60)
                state = self.coder.process(state)
                print(f"\n生成的代码:\n{state.source_code}")
                
                # 记录代码生成
                self.logger.log_code_generation(
                    self.coder.name, 
                    requirement, 
                    state.source_code or ""
                )
            
            if state.status == WorkflowStatus.REVIEWING:
                print("\n[阶段 2] 安全审查")
                print("-" * 60)
                state = self.safety.process(state)
                
                if state.reviews:
                    print(f"\n{state.get_reviews_summary()}")
                
                # 记录安全审查
                self.logger.log_safety_review(
                    self.safety.name,
                    state.reviews,
                    not state.has_critical_issues()
                )
            
            if state.status in [WorkflowStatus.REVIEWING, WorkflowStatus.FIXING]:
                print("\n[阶段 3] 架构决策")
                print("-" * 60)
                old_status = state.status
                state = self.architect.process(state)
                
                # 记录架构决策
                decision = "APPROVE" if state.status == WorkflowStatus.FINISHED else "REJECT"
                reason = "代码通过审查" if decision == "APPROVE" else "需要修复问题"
                self.logger.log_architect_decision(self.architect.name, decision, reason)
            
            # 防止无限循环
            if iteration > 10:
                print("\n⚠️ 达到最大循环次数限制")
                state.status = WorkflowStatus.FAILED
                break
        
        # 记录工作流结束
        self.logger.log_workflow_end(
            state.status.value,
            state.iteration_count,
            state.source_code
        )
        
        # 输出最终结果
        print(f"\n{'='*60}")
        print("🏁 工作流结束")
        print(f"{'='*60}")
        print(f"最终状态: {state.status.value}")
        print(f"总迭代次数: {state.iteration_count}")
        print(f"\n{state.get_summary()}")
        
        if state.status == WorkflowStatus.FINISHED:
            print("\n✅ 最终代码:")
            print("-" * 60)
            print(state.source_code)
            print("-" * 60)
        else:
            print("\n❌ 代码生成失败")
            if state.reviews:
                print(f"\n未解决的问题:")
                print(state.get_reviews_summary())
        
        print("=" * 60)
        
        # 保存最终代码到 output 文件夹
        output_file = None
        if state.source_code:
            output_file = self.logger.save_output(
                state.source_code,
                requirement,
                state.status.value,
                state.iteration_count,
                language
            )
            print(f"\n💾 代码已保存到: {output_file}")
            print(f"📝 日志已保存到: {self.logger.get_log_path()}")
        
        # 将输出路径存入状态
        state.output_file = output_file
        state.log_file = self.logger.get_log_path()
        
        return state

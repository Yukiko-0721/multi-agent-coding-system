"""
V-Pilot 状态机定义
Sprint 1: 定义多智能体系统的共享状态
"""
from enum import Enum
from typing import List, Optional
from dataclasses import dataclass, field
from datetime import datetime


class WorkflowStatus(Enum):
    """工作流状态枚举"""
    DRAFTING = "drafting"       # 初稿编写中
    REVIEWING = "reviewing"     # 审查中
    FIXING = "fixing"           # 修复中
    FINISHED = "finished"       # 已完成
    FAILED = "failed"           # 失败


class ReviewSeverity(Enum):
    """审查问题严重程度"""
    INFO = "info"               # 信息
    WARNING = "warning"         # 警告
    ERROR = "error"             # 错误
    CRITICAL = "critical"       # 严重错误


@dataclass
class Review:
    """审查意见"""
    agent: str                  # 审查者（智能体名称）
    severity: ReviewSeverity    # 严重程度
    message: str                # 审查意见
    line_number: Optional[int] = None  # 相关行号
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    
    def __str__(self):
        line_info = f" (Line {self.line_number})" if self.line_number else ""
        return f"[{self.severity.value.upper()}] {self.agent}{line_info}: {self.message}"


@dataclass
class State:
    """
    多智能体系统的共享状态
    
    这是整个工作流的核心数据结构，所有智能体都基于这个状态工作
    """
    # 用户输入
    user_requirement: str = ""           # 用户需求描述
    language: str = "c"                  # 编程语言
    context: str = ""                    # 上下文信息
    
    # 代码状态
    source_code: str = ""                # 当前代码
    previous_code: str = ""              # 上一版本代码（用于对比）
    
    # 审查状态
    reviews: List[Review] = field(default_factory=list)  # 审查意见列表
    architect_suggestions: List[str] = field(default_factory=list)  # Architect 的建议
    
    # 工作流状态
    status: WorkflowStatus = WorkflowStatus.DRAFTING
    iteration_count: int = 0             # 迭代次数
    max_iterations: int = 5              # 最大迭代次数（增加到5次）
    
    # 元数据
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    
    # 输出文件路径
    output_file: Optional[str] = None    # 最终代码输出文件
    log_file: Optional[str] = None       # 日志文件路径
    
    def update_code(self, new_code: str):
        """更新代码"""
        self.previous_code = self.source_code
        self.source_code = new_code
        self.updated_at = datetime.now().isoformat()
    
    def add_review(self, review: Review):
        """添加审查意见"""
        self.reviews.append(review)
        self.updated_at = datetime.now().isoformat()
    
    def clear_reviews(self):
        """清空审查意见（用于新一轮迭代）"""
        self.reviews.clear()
        self.updated_at = datetime.now().isoformat()
    
    def has_critical_issues(self) -> bool:
        """检查是否有严重问题"""
        return any(
            r.severity in [ReviewSeverity.ERROR, ReviewSeverity.CRITICAL]
            for r in self.reviews
        )
    
    def increment_iteration(self):
        """增加迭代计数"""
        self.iteration_count += 1
        self.updated_at = datetime.now().isoformat()
    
    def is_max_iterations_reached(self) -> bool:
        """是否达到最大迭代次数"""
        return self.iteration_count >= self.max_iterations
    
    def get_summary(self) -> str:
        """获取状态摘要"""
        return f"""
=== V-Pilot 工作流状态 ===
状态: {self.status.value}
迭代次数: {self.iteration_count}/{self.max_iterations}
审查意见数: {len(self.reviews)}
严重问题: {self.has_critical_issues()}
代码行数: {len(self.source_code.splitlines()) if self.source_code else 0}
========================
        """.strip()
    
    def get_reviews_summary(self) -> str:
        """获取审查意见摘要"""
        if not self.reviews:
            return "无审查意见"
        
        summary = ["审查意见列表:"]
        for i, review in enumerate(self.reviews, 1):
            summary.append(f"{i}. {review}")
        
        return "\n".join(summary)

"""V-Pilot 多智能体系统的共享工作流状态。"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional


class WorkflowStatus(Enum):
    """代码生成工作流使用的有限状态。"""

    DRAFTING = "drafting"
    REVIEWING = "reviewing"
    FIXING = "fixing"
    FINISHED = "finished"
    FAILED = "failed"


class ReviewSeverity(Enum):
    """审查问题严重级别。"""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass
class Review:
    """由智能体或静态规则产生的一条审查意见。"""

    agent: str
    severity: ReviewSeverity
    message: str
    line_number: Optional[int] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def __str__(self) -> str:
        line_info = f" (Line {self.line_number})" if self.line_number else ""
        return f"[{self.severity.value.upper()}] {self.agent}{line_info}: {self.message}"


@dataclass
class ProtocolFinding:
    """协议专家产生的一条结构化检查项或发现。"""

    protocol: str
    check_id: str
    category: str
    severity: ReviewSeverity
    message: str
    recommendation: str
    source: str = "CAN/LIN Protocol Expert"
    line_number: Optional[int] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def __str__(self) -> str:
        line_info = f" (Line {self.line_number})" if self.line_number else ""
        return (
            f"[{self.severity.value.upper()}] {self.protocol}:{self.check_id}"
            f"{line_info} {self.message} -> {self.recommendation}"
        )


@dataclass
class State:
    """一次工作流运行中传递给所有智能体的共享状态。"""

    user_requirement: str = ""
    language: str = "c"
    context: str = ""

    source_code: str = ""
    previous_code: str = ""

    reviews: List[Review] = field(default_factory=list)
    architect_suggestions: List[str] = field(default_factory=list)
    protocol_findings: List[ProtocolFinding] = field(default_factory=list)

    status: WorkflowStatus = WorkflowStatus.DRAFTING
    iteration_count: int = 0
    max_iterations: int = 5

    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    output_file: Optional[str] = None
    log_file: Optional[str] = None

    def update_code(self, new_code: str) -> None:
        """保存新代码版本，并保留上一版用于修复提示。"""

        self.previous_code = self.source_code
        self.source_code = new_code
        self.updated_at = datetime.now().isoformat()

    def add_review(self, review: Review) -> None:
        """追加一条审查意见。"""

        self.reviews.append(review)
        self.updated_at = datetime.now().isoformat()

    def add_protocol_finding(self, finding: ProtocolFinding) -> None:
        """追加一条协议专家结构化检查项，避免重复写入。"""

        exists = any(
            item.protocol == finding.protocol and item.check_id == finding.check_id
            for item in self.protocol_findings
        )
        if not exists:
            self.protocol_findings.append(finding)
            self.updated_at = datetime.now().isoformat()

    def clear_reviews(self) -> None:
        """在新一轮审查前清空旧审查意见。"""

        self.reviews.clear()
        self.updated_at = datetime.now().isoformat()

    def has_critical_issues(self) -> bool:
        """存在阻塞级问题时返回 True。"""

        return any(
            review.severity in {ReviewSeverity.ERROR, ReviewSeverity.CRITICAL}
            for review in self.reviews
        )

    def increment_iteration(self) -> None:
        """增加工作流迭代次数。"""

        self.iteration_count += 1
        self.updated_at = datetime.now().isoformat()

    def is_max_iterations_reached(self) -> bool:
        """达到配置的最大迭代次数时返回 True。"""

        return self.iteration_count >= self.max_iterations

    def get_summary(self) -> str:
        """返回简洁的人类可读工作流摘要。"""

        code_lines = len(self.source_code.splitlines()) if self.source_code else 0
        return (
            "=== V-Pilot 工作流状态 ===\n"
            f"状态: {self.status.value}\n"
            f"迭代次数: {self.iteration_count}/{self.max_iterations}\n"
            f"审查意见数: {len(self.reviews)}\n"
            f"存在阻塞问题: {self.has_critical_issues()}\n"
            f"代码行数: {code_lines}\n"
            "=============================="
        )

    def get_reviews_summary(self) -> str:
        """以展示文本形式返回所有审查意见。"""

        if not self.reviews:
            return "无审查意见。"

        lines = ["审查意见:"]
        for index, review in enumerate(self.reviews, 1):
            lines.append(f"{index}. {review}")
        return "\n".join(lines)

    def get_protocol_findings_summary(self) -> str:
        """以展示文本形式返回协议专家结构化检查项。"""

        if not self.protocol_findings:
            return "无协议专家检查项。"

        lines = ["协议专家检查项:"]
        for index, finding in enumerate(self.protocol_findings, 1):
            lines.append(f"{index}. {finding}")
        return "\n".join(lines)

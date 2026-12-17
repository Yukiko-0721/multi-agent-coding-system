"""V-Pilot 多智能体系统的共享工作流状态。"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional
from uuid import uuid4


class WorkflowStatus(Enum):
    """代码生成工作流使用的有限状态。"""

    DRAFTING = "drafting"
    REVIEWING = "reviewing"
    FIXING = "fixing"
    FINISHED = "finished"
    FAILED = "failed"


class ReviewSeverity(Enum):
    """审查问题的严重级别。"""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


SEVERITY_RANK = {
    ReviewSeverity.INFO: 0,
    ReviewSeverity.WARNING: 1,
    ReviewSeverity.ERROR: 2,
    ReviewSeverity.CRITICAL: 3,
}


@dataclass
class Review:
    """由智能体或确定性规则产生的一条审查意见。"""

    agent: str
    severity: ReviewSeverity
    message: str
    line_number: Optional[int] = None
    source_type: str = "general"
    review_id: str = field(default_factory=lambda: uuid4().hex)
    first_seen_iteration: int = 0
    last_seen_iteration: int = 0
    occurrence_count: int = 0
    archived_at_iteration: Optional[int] = None
    archive_reason: Optional[str] = None
    resolved_at_iteration: Optional[int] = None
    resolution_reason: Optional[str] = None
    active: bool = True
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def __str__(self) -> str:
        line_info = f"（第 {self.line_number} 行）" if self.line_number else ""
        return f"[{self.severity.value.upper()}] {self.agent}{line_info}: {self.message}"


@dataclass
class ProtocolFinding:
    """一条结构化的车载协议检查项或发现。"""

    protocol: str
    check_id: str
    category: str
    severity: ReviewSeverity
    message: str
    recommendation: str
    source: str = "Vehicle Protocol Expert"
    line_number: Optional[int] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def __str__(self) -> str:
        line_info = f"（第 {self.line_number} 行）" if self.line_number else ""
        return (
            f"[{self.severity.value.upper()}] {self.protocol}:{self.check_id}"
            f"{line_info} {self.message} -> {self.recommendation}"
        )


@dataclass
class State:
    """在整个工作流中传递的共享可变状态。"""

    user_requirement: str = ""
    language: str = "c"
    context: str = ""

    source_code: str = ""
    previous_code: str = ""

    reviews: List[Review] = field(default_factory=list)
    review_history: List[Review] = field(default_factory=list)
    protocol_reviews: List[Review] = field(default_factory=list)
    static_reviews: List[Review] = field(default_factory=list)
    llm_reviews: List[Review] = field(default_factory=list)
    architect_suggestions: List[str] = field(default_factory=list)
    protocol_findings: List[ProtocolFinding] = field(default_factory=list)

    status: WorkflowStatus = WorkflowStatus.DRAFTING
    iteration_count: int = 0
    max_iterations: int = 10

    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    output_file: Optional[str] = None
    log_file: Optional[str] = None

    def update_code(self, new_code: str) -> None:
        """保存新版本代码，并保留上一版用于返工。"""

        self.previous_code = self.source_code
        self.source_code = new_code
        self.updated_at = datetime.now().isoformat()

    def _review_key(self, review: Review) -> tuple[str, str, Optional[int], str]:
        return (review.agent, review.message, review.line_number, review.source_type)

    def _find_matching_review(self, review: Review) -> Optional[Review]:
        target_key = self._review_key(review)
        for existing in self.review_history:
            if self._review_key(existing) == target_key:
                return existing
        return None

    def _merge_severity(
        self,
        current: ReviewSeverity,
        incoming: ReviewSeverity,
    ) -> ReviewSeverity:
        if SEVERITY_RANK[incoming] > SEVERITY_RANK[current]:
            return incoming
        return current

    def _get_review_bucket(self, source_type: str) -> List[Review]:
        if source_type == "protocol":
            return self.protocol_reviews
        if source_type == "static":
            return self.static_reviews
        if source_type == "llm":
            return self.llm_reviews
        return []

    def add_review(self, review: Review) -> Review:
        """追加或重新激活一条审查意见，并自动去重。"""

        current_iteration = self.iteration_count
        if review.first_seen_iteration == 0:
            review.first_seen_iteration = current_iteration
        review.last_seen_iteration = current_iteration

        existing = self._find_matching_review(review)
        if existing:
            existing.severity = self._merge_severity(existing.severity, review.severity)
            existing.last_seen_iteration = current_iteration
            existing.occurrence_count += 1
            existing.active = True
            existing.archived_at_iteration = None
            existing.archive_reason = None
            existing.resolved_at_iteration = None
            existing.resolution_reason = None
            existing.timestamp = review.timestamp

            if existing not in self.reviews:
                self.reviews.append(existing)

            bucket = self._get_review_bucket(existing.source_type)
            if existing.source_type != "general" and existing not in bucket:
                bucket.append(existing)

            self.updated_at = datetime.now().isoformat()
            return existing

        review.last_seen_iteration = current_iteration
        review.occurrence_count = 1
        review.active = True

        self.reviews.append(review)
        bucket = self._get_review_bucket(review.source_type)
        if review.source_type != "general":
            bucket.append(review)
        self.review_history.append(review)

        self.updated_at = datetime.now().isoformat()
        return review

    def add_protocol_finding(self, finding: ProtocolFinding) -> None:
        """追加一条协议检查项，并避免重复写入。"""

        exists = any(
            item.protocol == finding.protocol and item.check_id == finding.check_id
            for item in self.protocol_findings
        )
        if not exists:
            self.protocol_findings.append(finding)
            self.updated_at = datetime.now().isoformat()

    def archive_reviews(self, reason: str = "superseded") -> None:
        """归档当前活动审查意见，等待下一轮复检。"""

        for review in self.reviews:
            review.active = False
            review.archived_at_iteration = self.iteration_count
            review.archive_reason = reason

        self.reviews.clear()
        self.protocol_reviews.clear()
        self.static_reviews.clear()
        self.llm_reviews.clear()
        self.updated_at = datetime.now().isoformat()

    def resolve_stale_reviews(self, reason: str = "fixed_in_revision") -> None:
        """将本轮未再出现的旧问题标记为已解决。"""

        for review in self.review_history:
            if review.active:
                continue
            if review.archived_at_iteration is None:
                continue
            if review.archived_at_iteration >= self.iteration_count:
                continue
            if review.last_seen_iteration >= self.iteration_count:
                continue
            if review.resolved_at_iteration is not None:
                continue
            review.resolved_at_iteration = self.iteration_count
            review.resolution_reason = reason
        self.updated_at = datetime.now().isoformat()

    def get_unresolved_review_history(self) -> List[Review]:
        """返回仍未解决的历史问题。"""

        return [
            review
            for review in self.review_history
            if review.resolved_at_iteration is None
        ]

    def has_critical_issues(self) -> bool:
        """当前是否存在阻塞级问题。"""

        return any(
            review.severity in {ReviewSeverity.ERROR, ReviewSeverity.CRITICAL}
            for review in self.reviews
        )

    def has_high_confidence_issues(self) -> bool:
        """当前是否已有高置信度阻塞问题。"""

        return any(
            review.severity in {ReviewSeverity.ERROR, ReviewSeverity.CRITICAL}
            for review in (self.protocol_reviews + self.static_reviews)
        )

    def increment_iteration(self) -> None:
        """增加工作流迭代次数。"""

        self.iteration_count += 1
        self.updated_at = datetime.now().isoformat()

    def is_max_iterations_reached(self) -> bool:
        """是否达到配置的最大迭代次数。"""

        return self.iteration_count >= self.max_iterations

    def get_summary(self) -> str:
        """返回简洁的人类可读工作流摘要。"""

        code_lines = len(self.source_code.splitlines()) if self.source_code else 0
        resolved_count = sum(
            1 for review in self.review_history
            if review.resolved_at_iteration is not None
        )
        return (
            "=== V-Pilot 工作流状态 ===\n"
            f"状态: {self.status.value}\n"
            f"迭代次数: {self.iteration_count}/{self.max_iterations}\n"
            f"当前活动问题总数: {len(self.reviews)}\n"
            f"协议问题数: {len(self.protocol_reviews)}\n"
            f"静态规则问题数: {len(self.static_reviews)}\n"
            f"LLM 问题数: {len(self.llm_reviews)}\n"
            f"未解决历史问题数: {len(self.get_unresolved_review_history())}\n"
            f"已解决历史问题数: {resolved_count}\n"
            f"存在阻塞问题: {self.has_critical_issues()}\n"
            f"代码行数: {code_lines}\n"
            "=============================="
        )

    def get_reviews_summary(self) -> str:
        """以展示文本形式返回当前活动审查意见总视图。"""

        if not self.reviews:
            return "当前没有活动审查意见。"

        lines = ["当前活动审查意见："]
        for index, review in enumerate(self.reviews, 1):
            lines.append(f"{index}. {review}")
        return "\n".join(lines)

    def get_review_group_summary(self, source_type: str, title: str) -> str:
        """以展示文本形式返回指定来源的审查意见。"""

        bucket = self._get_review_bucket(source_type)
        if not bucket:
            return f"{title}：无"

        lines = [f"{title}："]
        for index, review in enumerate(bucket, 1):
            lines.append(f"{index}. {review}")
        return "\n".join(lines)

    def get_protocol_findings_summary(self) -> str:
        """以展示文本形式返回协议检查项。"""

        if not self.protocol_findings:
            return "当前没有协议检查项。"

        lines = ["协议检查项："]
        for index, finding in enumerate(self.protocol_findings, 1):
            lines.append(f"{index}. {finding}")
        return "\n".join(lines)

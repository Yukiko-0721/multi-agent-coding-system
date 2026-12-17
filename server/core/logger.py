"""V-Pilot 工作流 Markdown 日志记录器。"""
import os
import unicodedata
from datetime import datetime
from typing import Optional


class WorkflowLogger:
    """将工作流轨迹和生成代码产物写入项目根目录。"""

    def __init__(self, log_dir: str = "log", output_dir: str = "output"):
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))

        self.log_dir = os.path.abspath(os.path.join(project_root, log_dir))
        self.output_dir = os.path.abspath(os.path.join(project_root, output_dir))
        self.log_file: Optional[str] = None
        self.session_id: Optional[str] = None
        self.language: str = "text"

        os.makedirs(self.log_dir, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)

    @staticmethod
    def _normalize_text(content: str) -> str:
        """统一换行和 Unicode 规范，减少跨平台显示异常。"""

        return unicodedata.normalize(
            "NFC",
            content.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff"),
        )

    def start_session(self, requirement: str, language: str) -> str:
        """创建新的日志文件并返回会话 ID。"""

        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        self.language = language
        self.log_file = os.path.join(self.log_dir, f"workflow_{self.session_id}.md")

        self._write(
            "# V-Pilot 工作流日志\n"
            f"**会话 ID**: {self.session_id}\n"
            f"**开始时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"**需求**: {requirement}\n"
            f"**语言**: {language}\n\n"
            "---\n\n"
        )
        return self.session_id

    def log_iteration_start(self, iteration: int) -> None:
        self._write(
            f"\n## 迭代 {iteration}\n\n"
            f"**时间**: {datetime.now().strftime('%H:%M:%S')}\n\n"
        )

    def log_code_generation(self, agent_name: str, requirement: str, code: str) -> None:
        self._write(
            "### 阶段 1：代码生成\n\n"
            f"**智能体**: {agent_name}\n"
            f"**需求**: {requirement}\n\n"
            f"**生成代码**:\n```{self.language}\n{code}\n```\n\n"
        )

    def log_protocol_findings(self, agent_name: str, findings: list) -> None:
        """记录协议专家产出的结构化检查项。"""

        if not findings:
            return

        content = (
            "### 阶段 0：车载协议专家检查项\n\n"
            f"**智能体**: {agent_name}\n\n"
            "**检查项**:\n\n"
        )
        for index, finding in enumerate(findings, 1):
            severity = getattr(getattr(finding, "severity", None), "value", "info")
            content += (
                f"{index}. [{severity.upper()}] "
                f"{finding.protocol}:{finding.check_id} "
                f"({finding.category}) {finding.message}\n"
                f"   建议: {finding.recommendation}\n"
            )
        content += "\n"
        self._write(content)

    def log_safety_review(self, state, agent_name: str, passed: bool) -> None:
        """按来源分组记录 Safety 审查结果。"""

        issues = state.reviews
        result = "通过" if passed else f"未通过（{len(issues)} 条问题）"
        content = (
            "### 阶段 2：安全审查\n\n"
            f"**智能体**: {agent_name}\n"
            f"**结果**: {result}\n\n"
        )

        groups = [
            ("协议规则问题", state.protocol_reviews),
            ("静态规则问题", state.static_reviews),
            ("LLM 审查问题", state.llm_reviews),
        ]

        for title, group in groups:
            content += f"**{title}**:\n\n"
            if not group:
                content += "无\n\n"
                continue
            for index, issue in enumerate(group, 1):
                severity = getattr(getattr(issue, "severity", None), "value", "info")
                message = getattr(issue, "message", str(issue))
                line = getattr(issue, "line_number", None)
                line_text = f" 第 {line} 行" if line else ""
                content += f"{index}. [{severity.upper()}]{line_text} {message}\n"
            content += "\n"

        self._write(content)

    def log_architect_decision(self, agent_name: str, decision: str, reason: str) -> None:
        self._write(
            "### 阶段 3：架构决策\n\n"
            f"**智能体**: {agent_name}\n"
            f"**决策**: {decision}\n"
            f"**原因**: {reason}\n\n"
            "---\n\n"
        )

    def log_workflow_end(
        self,
        status: str,
        iteration_count: int,
        final_code: Optional[str] = None,
    ) -> None:
        content = (
            "\n## 工作流结束\n"
            f"**结束时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"**最终状态**: {status}\n"
            f"**迭代次数**: {iteration_count}\n\n"
        )

        if final_code:
            content += f"### 最终代码\n```{self.language}\n{final_code}\n```\n"

        self._write(content)

    def save_output(
        self,
        code: str,
        requirement: str,
        status: str,
        iteration_count: int,
        language: str = "c",
    ) -> str:
        """保存最终生成代码并返回输出路径。"""

        ext_map = {
            "c": (".c", "//"),
            "cpp": (".cpp", "//"),
            "c++": (".cpp", "//"),
            "python": (".py", "#"),
            "python-carla": (".py", "#"),
            "carla": (".py", "#"),
            "java": (".java", "//"),
            "javascript": (".js", "//"),
            "typescript": (".ts", "//"),
        }
        ext, comment = ext_map.get(language.lower(), (".txt", "#"))

        output_file = os.path.join(self.output_dir, f"code_{self.session_id}{ext}")
        header = (
            f"{comment} V-Pilot 生成代码\n"
            f"{comment} 会话 ID: {self.session_id}\n"
            f"{comment} 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"{comment} 需求: {requirement}\n"
            f"{comment} 状态: {status}\n"
            f"{comment} 迭代次数: {iteration_count}\n\n"
        )

        with open(output_file, "w", encoding="utf-8") as file:
            file.write(self._normalize_text(header))
            file.write(self._normalize_text(code))

        return output_file

    def _write(self, content: str) -> None:
        if self.log_file:
            with open(self.log_file, "a", encoding="utf-8") as file:
                file.write(self._normalize_text(content))

    def get_log_path(self) -> Optional[str]:
        return self.log_file

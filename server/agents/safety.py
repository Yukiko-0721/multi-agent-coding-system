"""
Safety Officer Agent (安全官智能体)
使用 LLM 进行代码安全审查
"""
import json
import re
from agents.base import Agent
from core.state import State, Review, ReviewSeverity, WorkflowStatus
from llm.prompts import get_safety_system_prompt, SAFETY_REVIEW_PROMPT_TEMPLATE
from rules import run_compliance_checks


class SafetyAgent(Agent):
    """
    安全官智能体
    
    职责：使用 LLM 审查代码的安全性和合规性（MISRA C 等标准）
    """
    
    def __init__(self, use_llm: bool = True):
        super().__init__("Safety Officer", use_llm=use_llm)
    
    def process(self, state: State) -> State:
        """审查代码安全性"""
        self.log("开始安全审查...")
        
        self._review_with_static_rules(state)
        self._review_with_llm(state)
        
        if state.has_critical_issues():
            self.log(f"❌ 发现 {len(state.reviews)} 个问题，需要修复")
            state.status = WorkflowStatus.FIXING
        else:
            self.log("✅ 安全审查通过")
        
        return state

    def _review_with_static_rules(self, state: State):
        """Run deterministic MISRA/AUTOSAR checks before LLM review."""

        issues = run_compliance_checks(state.source_code, state.language)
        for issue in issues:
            review = Review(
                agent=self.name,
                severity=issue.severity,
                message=f"[{issue.rule_id}] {issue.message}",
                line_number=issue.line_number
            )
            state.add_review(review)
            self.log(f"规则库发现问题: {review.message}")

        if not issues:
            self.log("规则库审查: 未发现 MISRA/AUTOSAR 阻塞问题")
    
    def _review_with_llm(self, state: State):
        """使用 LLM 审查"""
        # 获取语言特定的系统 prompt
        system_prompt = get_safety_system_prompt(state.language)
        
        prompt = SAFETY_REVIEW_PROMPT_TEMPLATE.format(code=state.source_code)
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt}
        ]
        
        response = self.llm_client.chat(messages, temperature=0.3)
        self._parse_review_response(response, state)
    
    def _parse_review_response(self, response: str, state: State):
        """解析 LLM 返回的审查结果"""
        try:
            json_match = re.search(r'\{[\s\S]*\}', response)
            if json_match:
                data = json.loads(json_match.group())
            else:
                data = json.loads(response)
            
            issues = data.get("issues", [])
            for issue in issues:
                severity_str = issue.get("severity", "WARNING").upper()
                severity = ReviewSeverity[severity_str] if severity_str in ReviewSeverity.__members__ else ReviewSeverity.WARNING
                
                review = Review(
                    agent=self.name,
                    severity=severity,
                    message=issue.get("message", "未知问题"),
                    line_number=issue.get("line")
                )
                state.add_review(review)
                self.log(f"发现问题: {review.message}")
            
            if not issues:
                self.log("LLM 审查: 无问题发现")
        
        except json.JSONDecodeError:
            self.log("无法解析 LLM 响应")

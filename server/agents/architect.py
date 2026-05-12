"""
Architect Agent (架构师智能体)
使用 LLM 进行智能决策
"""
import json
import re
from agents.base import Agent
from core.state import State, WorkflowStatus
from llm.prompts import ARCHITECT_SYSTEM_PROMPT, ARCHITECT_REVIEW_PROMPT_TEMPLATE, format_reviews_for_prompt


class ArchitectAgent(Agent):
    """
    架构师智能体
    
    职责：
    1. 评估审查结果
    2. 决定是否需要重新生成代码
    3. 控制迭代流程
    4. 最终批准或拒绝代码
    """
    
    def __init__(self, use_llm: bool = True):
        super().__init__("Architect", use_llm=use_llm)
    
    def process(self, state: State) -> State:
        """做出架构决策"""
        self.log("开始架构审查...")
        return self._decide_with_llm(state)
    
    def _decide_with_llm(self, state: State) -> State:
        """使用 LLM 进行智能决策"""
        user_prompt = ARCHITECT_REVIEW_PROMPT_TEMPLATE.format(
            iteration=state.iteration_count,
            max_iteration=state.max_iterations,
            code=state.source_code,
            reviews=format_reviews_for_prompt(state.reviews),
            requirement=state.user_requirement
        )
        
        messages = [
            {"role": "system", "content": ARCHITECT_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ]
        response = self.llm_client.chat(messages)
        
        decision_data = self._parse_decision(response)
        decision = decision_data.get("decision", "REJECT")
        reason = decision_data.get("reason", "未提供理由")
        
        self.log(f"LLM 决策: {decision}")
        self.log(f"理由: {reason}")
        
        if decision == "APPROVE":
            self.log("✅ 代码通过审核")
            state.status = WorkflowStatus.FINISHED
            return state
        
        elif decision == "ABANDON":
            self.log("❌ 放弃优化")
            state.status = WorkflowStatus.FAILED
            return state
        
        else:  # REJECT
            if state.is_max_iterations_reached():
                self.log(f"❌ 已达到最大迭代次数 ({state.max_iterations}), 放弃优化")
                state.status = WorkflowStatus.FAILED
                return state
            
            self.log("📝 要求 Coder 重新生成代码")
            
            # 保存 Architect 的建议供 Coder 参考
            if "suggestions" in decision_data:
                state.architect_suggestions = decision_data["suggestions"]
            
            # 注意：不清空 reviews，让 Coder 能看到上一轮的审查意见
            state.status = WorkflowStatus.DRAFTING
            return state
    
    def _parse_decision(self, response: str) -> dict:
        """解析 LLM 返回的决策 JSON"""
        try:
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                json_str = json_match.group()
                # 修复常见的 JSON 转义问题
                # 将未转义的反斜杠替换为双反斜杠（但保留已转义的）
                json_str = re.sub(r'\\(?!["\\/bfnrtu])', r'\\\\', json_str)
                return json.loads(json_str)
        except json.JSONDecodeError:
            pass  # 解析失败，使用关键字推断
        
        response_lower = response.lower()
        if "approve" in response_lower or "通过" in response_lower:
            return {"decision": "APPROVE", "reason": "从响应推断"}
        elif "abandon" in response_lower or "放弃" in response_lower:
            return {"decision": "ABANDON", "reason": "从响应推断"}
        else:
            return {"decision": "REJECT", "reason": "从响应推断"}

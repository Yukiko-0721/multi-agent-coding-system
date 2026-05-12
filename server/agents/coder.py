"""
Coder Agent (程序员智能体)
使用 LLM 调用真实 AI 生成代码
"""
import re
from agents.base import Agent
from core.state import State, WorkflowStatus
from llm.prompts import get_coder_system_prompt, CODER_FIX_PROMPT_TEMPLATE, format_reviews_for_prompt


class CoderAgent(Agent):
    """
    程序员智能体
    
    职责：根据用户需求，使用 LLM 生成代码
    """
    
    def __init__(self, use_llm: bool = True):
        super().__init__("Coder", use_llm=use_llm)
    
    def process(self, state: State) -> State:
        """生成代码"""
        self.log(f"收到需求: {state.user_requirement}")
        
        # 如果有上一轮的审查意见，显示出来
        if state.reviews:
            self.log(f"收到 {len(state.reviews)} 条审查意见，正在修复...")
            for review in state.reviews:
                self.log(f"  - [{review.severity.value}] {review.message}")
        
        if state.architect_suggestions:
            self.log(f"收到 Architect 建议: {state.architect_suggestions}")
        
        code = self._generate_with_llm(state)
        
        # 生成新代码后，清空旧的审查意见
        state.clear_reviews()
        state.architect_suggestions = []
        
        state.update_code(code)
        state.status = WorkflowStatus.REVIEWING
        
        return state
    
    def _generate_with_llm(self, state: State) -> str:
        """使用 LLM 生成代码"""
        # 获取语言特定的系统 prompt
        system_prompt = get_coder_system_prompt(state.language)
        
        # 首次生成（第一轮迭代，没有之前的代码）
        if not state.previous_code:
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"需求: {state.user_requirement}\n语言: {state.language}"}
            ]
        else:
            # 修复代码 - 包含 Safety 的审查意见和 Architect 的建议
            reviews_text = format_reviews_for_prompt(state.reviews)
            
            # 添加 Architect 的建议
            suggestions_text = ""
            if state.architect_suggestions:
                suggestions_text = "\n\nArchitect 的额外建议：\n" + "\n".join(
                    f"- {s}" for s in state.architect_suggestions
                )
            
            fix_prompt = CODER_FIX_PROMPT_TEMPLATE.format(
                code=state.previous_code,
                reviews=reviews_text + suggestions_text,
                requirement=state.user_requirement
            )
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": fix_prompt}
            ]
        
        response = self.llm_client.chat(messages)
        code = self._extract_code_from_response(response)
        return code
    
    def _extract_code_from_response(self, response: str) -> str:
        """从 LLM 响应中提取代码"""
        if "```" in response:
            # 支持多种语言的代码块标记
            pattern = r"```(?:c|cpp|python|java|javascript|typescript)?\n?([\s\S]*?)```"
            matches = re.findall(pattern, response)
            if matches:
                return matches[0].strip()
        return response.strip()

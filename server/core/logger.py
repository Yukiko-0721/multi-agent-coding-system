"""
日志记录器
实时记录 LLM 迭代过程
"""
import os
from datetime import datetime
from typing import Optional


class WorkflowLogger:
    """
    工作流日志记录器
    
    将迭代过程实时写入日志文件
    """
    
    def __init__(self, log_dir: str = "log", output_dir: str = "output"):
        """
        初始化日志记录器
        
        Args:
            log_dir: 日志文件夹路径
            output_dir: 输出文件夹路径
        """
        self.log_dir = log_dir
        self.output_dir = output_dir
        self.log_file: Optional[str] = None
        self.session_id: Optional[str] = None
        self.language: str = "text"
        
        # 确保目录存在
        os.makedirs(log_dir, exist_ok=True)
        os.makedirs(output_dir, exist_ok=True)
    
    def start_session(self, requirement: str, language: str) -> str:
        """
        开始新的日志会话
        
        Args:
            requirement: 用户需求
            language: 编程语言
            
        Returns:
            会话 ID
        """
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        self.language = language
        self.log_file = os.path.join(self.log_dir, f"workflow_{self.session_id}.md")
        
        # 写入日志头部
        header = f"""# V-Pilot 工作流日志

**会话 ID**: {self.session_id}
**开始时间**: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
**需求**: {requirement}
**语言**: {language}

---

"""
        self._write(header)
        return self.session_id
    
    def log_iteration_start(self, iteration: int):
        """记录迭代开始"""
        content = f"""
## 迭代 {iteration}

**时间**: {datetime.now().strftime("%H:%M:%S")}

"""
        self._write(content)
    
    def log_code_generation(self, agent_name: str, requirement: str, code: str):
        """
        记录代码生成阶段
        
        Args:
            agent_name: 智能体名称
            requirement: 需求描述
            code: 生成的代码
        """
        content = f"""### 阶段 1: 代码生成

**智能体**: {agent_name}
**需求**: {requirement}

**生成的代码**:
```{self.language}
{code}
```

"""
        self._write(content)
    
    def log_safety_review(self, agent_name: str, issues: list, passed: bool):
        """
        记录安全审查阶段
        
        Args:
            agent_name: 智能体名称
            issues: 发现的问题列表
            passed: 是否通过审查
        """
        status = "✅ 通过" if passed else f"❌ 发现 {len(issues)} 个问题"
        
        content = f"""### 阶段 2: 安全审查

**智能体**: {agent_name}
**结果**: {status}

"""
        if issues:
            content += "**问题列表**:\n\n"
            for i, issue in enumerate(issues, 1):
                severity = getattr(issue, 'severity', 'INFO')
                message = getattr(issue, 'message', str(issue))
                line = getattr(issue, 'line', 0)
                content += f"{i}. [{severity}] Line {line}: {message}\n"
            content += "\n"
        
        self._write(content)
    
    def log_architect_decision(self, agent_name: str, decision: str, reason: str):
        """
        记录架构决策阶段
        
        Args:
            agent_name: 智能体名称
            decision: 决策结果 (APPROVE/REJECT)
            reason: 决策理由
        """
        icon = "✅" if decision == "APPROVE" else "🔄"
        content = f"""### 阶段 3: 架构决策

**智能体**: {agent_name}
**决策**: {icon} {decision}
**理由**: {reason}

---

"""
        self._write(content)
    
    def log_workflow_end(self, status: str, iteration_count: int, final_code: Optional[str] = None):
        """
        记录工作流结束
        
        Args:
            status: 最终状态
            iteration_count: 总迭代次数
            final_code: 最终代码
        """
        end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        status_icon = "✅" if status == "finished" else "❌"
        
        content = f"""
## 工作流结束

**结束时间**: {end_time}
**最终状态**: {status_icon} {status}
**总迭代次数**: {iteration_count}

"""
        if final_code:
            content += f"""### 最终代码

```{self.language}
{final_code}
```
"""
        
        self._write(content)
    
    def save_output(self, code: str, requirement: str, status: str, 
                    iteration_count: int, language: str = "c") -> str:
        """
        保存最终代码到 output 文件夹
        
        Args:
            code: 最终代码
            requirement: 用户需求
            status: 最终状态
            iteration_count: 迭代次数
            language: 编程语言
            
        Returns:
            输出文件路径
        """
        # 确定文件扩展名和注释风格
        ext_map = {
            "c": (".c", "//"),
            "cpp": (".cpp", "//"),
            "python": (".py", "#"),
            "java": (".java", "//"),
            "javascript": (".js", "//"),
            "typescript": (".ts", "//"),
        }
        ext, comment = ext_map.get(language.lower(), (".txt", "#"))
        
        # 生成输出文件名
        output_file = os.path.join(
            self.output_dir, 
            f"code_{self.session_id}{ext}"
        )
        
        # 写入代码文件（根据语言使用不同的注释风格）
        header = f"""{comment} V-Pilot 生成的代码
{comment} 会话 ID: {self.session_id}
{comment} 生成时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
{comment} 需求: {requirement}
{comment} 状态: {status}
{comment} 迭代次数: {iteration_count}

"""
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(header)
            f.write(code)
        
        return output_file
    
    def _write(self, content: str):
        """写入日志文件"""
        if self.log_file:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(content)
    
    def get_log_path(self) -> Optional[str]:
        """获取当前日志文件路径"""
        return self.log_file

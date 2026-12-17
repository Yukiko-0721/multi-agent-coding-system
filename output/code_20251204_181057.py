# V-Pilot 生成的代码
# 会话 ID: 20251204_181057
# 生成时间: 2025-12-04 18:14:43
# 需求: 写一个使用 Pydantic 的数据验证类
# 状态: finished
# 迭代次数: 3

from typing import Annotated, Optional
from pydantic import BaseModel, EmailStr, Field, model_validator

class UserRegistrationModel(BaseModel):
    """用户注册数据验证模型，遵循PEP 8和Google Python Style规范"""
    
    username: Annotated[str, Field(
        min_length=3,
        max_length=20,
        description="用户名长度必须在3-20字符之间，包含字母数字及下划线"
    )]
    
    email: Annotated[EmailStr, Field(
        description="必须为有效的电子邮件地址格式"
    )]
    
    age: Optional[Annotated[int, Field(
        ge=18,
        le=100,
        description="年龄必须在18-100岁之间"
    )]] = None

    @model_validator(mode='after')
    def validate_age_range(self) -> 'UserRegistrationModel':
        """验证年龄字段的业务规则"""
        if self.age is not None and not (18 <= self.age <= 100):
            raise ValueError("年龄必须在18-100岁之间")
        return self

    def __repr__(self) -> str:
        """返回简洁的类信息表示，用于调试"""
        return f"UserRegistrationModel(username={self.username}, email={self.email}, age={self.age})"
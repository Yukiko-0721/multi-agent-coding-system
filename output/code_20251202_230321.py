# V-Pilot 生成的代码
# 会话 ID: 20251202_230321
# 生成时间: 2025-12-02 23:03:55
# 需求: 写一个使用 Pydantic 的数据验证类
# 状态: finished
# 迭代次数: 1

from typing import Literal, Optional
from pydantic import BaseModel, EmailStr, Field, validator, confloat, conint

class UserModel(BaseModel):
    """
    用户信息验证模型，用于确保输入数据符合业务规则。
    
    该模型对用户数据进行严格验证，包括：
    - 用户名长度校验
    - 邮箱格式校验
    - 年龄范围校验
    - 性别枚举值校验
    - 必填字段验证
    """
    
    # 用户名：3-20字符，字母数字组合，首字符不能为数字
    username: str = Field(
        ...,
        min_length=3,
        max_length=20,
        pattern=r'^[a-zA-Z][a-zA-Z0-9_]*$',
        description="用户名必须以字母开头，仅允许字母、数字和下划线"
    )
    
    # 邮箱：符合标准格式
    email: EmailStr = Field(
        ...,
        description="有效的电子邮件地址，支持国际化域名"
    )
    
    # 年龄：18-100岁
    age: conint(ge=18, le=100) = Field(
        ...,
        description="用户年龄必须在18-100岁之间"
    )
    
    # 性别：限定为特定枚举值
    gender: Literal['male', 'female', 'other'] = Field(
        ...,
        description="用户性别，仅允许male/female/other"
    )
    
    # 可选字段：用户类型（默认普通用户）
    user_type: Optional[str] = Field(
        default="regular",
        description="用户类型，可选值：regular/admin/anonymous"
    )
    
    # 个人简介：100-500字符
    bio: Optional[str] = Field(
        default=None,
        min_length=100,
        max_length=500,
        description="个人简介，长度限制在100-500字符"
    )
    
    @validator('username')
    def validate_username(cls, v: str) -> str:
        """自定义用户名验证逻辑"""
        if not v[0].isalpha():
            raise ValueError("用户名必须以字母开头")
        return v
    
    @validator('age')
    def validate_age(cls, v: int) -> int:
        """自定义年龄验证逻辑（示例）"""
        if v < 18:
            raise ValueError("用户必须年满18岁")
        return v

    class Config:
        """配置模型行为"""
        extra = 'forbid'  # 禁止额外字段
        allow_population_by_field_name = True
        validate_assignment = True  # 支持属性赋值验证
        schema_extra = {
            "example": {
                "username": "johndoe",
                "email": "johndoe@example.com",
                "age": 28,
                "gender": "male",
                "user_type": "admin",
                "bio": "Python Developer with 5 years experience"
            }
        }
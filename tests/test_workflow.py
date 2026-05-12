"""
V-Pilot 工作流测试
Sprint 1: 验证多智能体协作流程
"""
import sys
import os

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# 添加 server 目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))

from core.orchestrator import Orchestrator
from core.state import WorkflowStatus


def test_can_message_workflow():
    """测试 CAN 消息发送函数的生成流程"""
    print("\n" + "="*80)
    print("测试案例 1: CAN 消息发送函数")
    print("="*80)
    
    orchestrator = Orchestrator()
    state = orchestrator.run(
        requirement="帮我写一个 CAN 消息发送函数",
        language="c"
    )
    
    # 验证结果
    assert state.status == WorkflowStatus.FINISHED, f"期望状态为 FINISHED，实际为 {state.status}"
    assert "malloc" not in state.source_code, "最终代码不应包含 malloc"
    assert state.iteration_count > 0, "应该至少迭代一次"
    
    print("\n✅ 测试通过!")
    return state


def test_generic_function_workflow():
    """测试通用函数的生成流程"""
    print("\n" + "="*80)
    print("测试案例 2: 通用数据处理函数")
    print("="*80)
    
    orchestrator = Orchestrator()
    state = orchestrator.run(
        requirement="写一个处理字符串数据的函数",
        language="c"
    )
    
    # 验证结果
    assert state.status == WorkflowStatus.FINISHED, f"期望状态为 FINISHED，实际为 {state.status}"
    assert "strcpy" not in state.source_code or "strncpy" in state.source_code, \
        "应该使用安全的字符串函数"
    
    print("\n✅ 测试通过!")
    return state


def test_max_iterations():
    """测试最大迭代次数限制"""
    print("\n" + "="*80)
    print("测试案例 3: 最大迭代次数限制")
    print("="*80)
    
    from core.state import State
    
    # 创建一个会一直失败的场景（手动设置）
    state = State(
        user_requirement="测试最大迭代",
        max_iterations=2
    )
    
    print(f"设置最大迭代次数: {state.max_iterations}")
    print(f"是否达到最大迭代: {state.is_max_iterations_reached()}")
    
    state.increment_iteration()
    print(f"迭代 1 次后: {state.is_max_iterations_reached()}")
    
    state.increment_iteration()
    print(f"迭代 2 次后: {state.is_max_iterations_reached()}")
    
    assert state.is_max_iterations_reached(), "应该达到最大迭代次数"
    
    print("\n✅ 测试通过!")


def main():
    """运行所有测试"""
    print("\n" + "🧪"*40)
    print("V-Pilot Sprint 1 集成测试")
    print("🧪"*40)
    
    try:
        # 测试 1
        test_can_message_workflow()
        
        # 测试 2
        test_generic_function_workflow()
        
        # 测试 3
        test_max_iterations()
        
        print("\n" + "="*80)
        print("🎉 所有测试通过!")
        print("="*80)
        
    except AssertionError as e:
        print(f"\n❌ 测试失败: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ 发生错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()

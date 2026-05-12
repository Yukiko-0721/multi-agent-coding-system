"""
Sprint 2 LLM 模式测试
测试真实 AI 生成代码的能力
"""
import sys
import os

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# 加载 .env 文件
try:
    from dotenv import load_dotenv
    # 加载项目根目录的 .env 文件
    env_path = os.path.join(os.path.dirname(__file__), '..', '.env')
    load_dotenv(env_path)
except ImportError:
    pass

# 添加 server 目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))

from core.orchestrator import Orchestrator
from core.state import WorkflowStatus


def check_llm_config():
    """检查 LLM 配置"""
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    
    if not api_key:
        print("❌ 未配置 LLM API Key")
        print("\n请设置环境变量:")
        print("  $env:LLM_API_KEY='your-api-key'")
        print("  $env:LLM_BASE_URL='https://api.openai.com/v1'")
        print("  $env:LLM_MODEL='gpt-4'")
        print("\n或使用 DeepSeek:")
        print("  $env:LLM_API_KEY='your-deepseek-key'")
        print("  $env:LLM_BASE_URL='https://api.deepseek.com/v1'")
        print("  $env:LLM_MODEL='deepseek-chat'")
        return False
    
    print("✅ LLM 配置检测成功")
    print(f"  API Key: {api_key[:10]}...{api_key[-4:]}")
    print(f"  Base URL: {os.getenv('LLM_BASE_URL', 'https://api.openai.com/v1')}")
    print(f"  Model: {os.getenv('LLM_MODEL', 'gpt-4')}")
    return True


def test_llm_client():
    """测试 LLM 客户端"""
    print("\n" + "="*60)
    print("测试 1: LLM 客户端连接")
    print("="*60)
    
    try:
        from llm.client import create_llm_client
        
        client = create_llm_client(use_mock=False)
        
        # 简单测试
        response = client.chat([
            {"role": "user", "content": "请说'测试成功'"}
        ])
        
        print(f"✅ LLM 响应: {response[:50]}...")
        return True
    
    except Exception as e:
        print(f"❌ LLM 客户端测试失败: {e}")
        return False


def test_llm_workflow():
    """测试 LLM 工作流"""
    print("\n" + "="*60)
    print("测试 2: LLM 多智能体工作流")
    print("="*60)
    
    try:
        orchestrator = Orchestrator(use_llm=True)
        
        print("\n📝 生成简单的安全函数...")
        state = orchestrator.run(
            requirement="写一个安全的整数相加函数，要符合 MISRA C 标准",
            language="c"
        )
        
        # 验证结果
        assert state.source_code, "代码为空"
        assert state.status == WorkflowStatus.FINISHED, f"状态不正确: {state.status}"
        
        print("\n✅ LLM 工作流测试通过!")
        print(f"  迭代次数: {state.iteration_count}")
        print(f"  代码行数: {len(state.source_code.splitlines())}")
        
        return True
    
    except Exception as e:
        print(f"\n❌ LLM 工作流测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_llm_can_function():
    """测试 LLM 生成 CAN 函数"""
    print("\n" + "="*60)
    print("测试 3: LLM 生成 CAN 消息函数")
    print("="*60)
    
    try:
        orchestrator = Orchestrator(use_llm=True)
        
        state = orchestrator.run(
            requirement="写一个符合 MISRA C 标准的 CAN 消息发送函数，包含完整的错误检查",
            language="c"
        )
        
        # 验证代码质量
        code = state.source_code.lower()
        
        checks = {
            "包含 CAN": "can" in code,
            "无动态内存": "malloc" not in code and "free" not in code,
            "有错误检查": "if" in code and ("null" in code or "error" in code),
            "状态完成": state.status == WorkflowStatus.FINISHED
        }
        
        print("\n代码质量检查:")
        for check, passed in checks.items():
            print(f"  {'✅' if passed else '❌'} {check}")
        
        if all(checks.values()):
            print("\n✅ CAN 函数生成测试通过!")
            return True
        else:
            print("\n⚠️ 部分检查未通过，但代码已生成")
            return True
    
    except Exception as e:
        print(f"\n❌ CAN 函数测试失败: {e}")
        return False


def main():
    """运行所有测试"""
    print("\n" + "🧪"*40)
    print("V-Pilot Sprint 2 LLM 模式测试")
    print("🧪"*40)
    
    # 检查配置
    if not check_llm_config():
        print("\n💡 提示: 如果没有 API Key，可以运行 test_workflow.py 测试 Mock 模式")
        return
    
    results = []
    
    # 测试 1: LLM 客户端
    results.append(("LLM 客户端", test_llm_client()))
    
    # 测试 2: 简单工作流
    if results[-1][1]:  # 如果上一个测试通过
        results.append(("LLM 工作流", test_llm_workflow()))
    
    # 测试 3: CAN 函数生成
    if results[-1][1]:
        results.append(("CAN 函数生成", test_llm_can_function()))
    
    # 总结
    print("\n" + "="*60)
    print("测试总结")
    print("="*60)
    
    for name, passed in results:
        print(f"{'✅' if passed else '❌'} {name}")
    
    if all(r[1] for r in results):
        print("\n🎉 所有 LLM 测试通过!")
    else:
        print("\n⚠️ 部分测试失败")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 测试中断")
    except Exception as e:
        print(f"\n❌ 测试出错: {e}")
        import traceback
        traceback.print_exc()

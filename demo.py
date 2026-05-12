"""
V-Pilot 演示脚本
快速演示多智能体协作流程
"""
import sys
import os

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# 加载 .env 文件
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # 如果没安装 python-dotenv，跳过

# 添加 server 目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from core.orchestrator import Orchestrator


def main():
    """运行演示"""
    print("\n" + "🚀"*40)
    print("欢迎使用 V-Pilot - 多智能体编程助手")
    print("🚀"*40)
    
    # 检查 API Key
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("\n❌ 错误: 未检测到 API Key")
        print("请在 .env 文件中设置 LLM_API_KEY")
        return
    
    print("\n✅ 已检测到 API Key")
    
    # 选择编程语言
    print("\n📝 选择编程语言:")
    print("1. C (MISRA C 标准)")
    print("2. C++ (AUTOSAR C++14)")
    print("3. Python (PEP 8)")
    print("4. Java (Google Style)")
    
    lang_choice = input("\n请选择语言 (1-4, 默认1): ").strip() or "1"
    
    language_map = {
        "1": ("c", "C"),
        "2": ("cpp", "C++"),
        "3": ("python", "Python"),
        "4": ("java", "Java")
    }
    
    if lang_choice not in language_map:
        print("❌ 无效的选择，使用默认语言 C")
        lang_choice = "1"
    
    language, lang_name = language_map[lang_choice]
    print(f"\n✅ 已选择: {lang_name}")
    
    # 选择演示案例
    print("\n📋 可用的演示案例:")
    
    # 根据语言显示不同的示例
    examples = {
        "c": [
            ("CAN 消息发送函数", "帮我写一个符合 MISRA C 标准的 CAN 消息发送函数"),
            ("安全字符串处理", "写一个安全的字符串拷贝函数，避免缓冲区溢出"),
        ],
        "cpp": [
            ("智能指针资源管理", "写一个使用智能指针管理资源的类"),
            ("线程安全单例模式", "实现一个线程安全的单例模式"),
        ],
        "python": [
            ("数据验证类", "写一个使用 Pydantic 的数据验证类"),
            ("异步HTTP客户端", "写一个异步的 HTTP 客户端封装"),
        ],
        "java": [
            ("Builder 模式", "实现一个使用 Builder 模式的用户类"),
            ("线程池服务", "写一个线程池任务执行服务"),
        ]
    }
    
    lang_examples = examples.get(language, examples["c"])
    for i, (name, _) in enumerate(lang_examples, 1):
        print(f"{i}. {name}")
    print(f"{len(lang_examples) + 1}. 自定义需求")
    print("0. 退出")
    
    choice = input(f"\n请选择 (0-{len(lang_examples) + 1}): ").strip()
    
    if choice == "0":
        print("👋 再见!")
        return
    
    orchestrator = Orchestrator()
    
    try:
        choice_idx = int(choice)
        if 1 <= choice_idx <= len(lang_examples):
            requirement = lang_examples[choice_idx - 1][1]
        elif choice_idx == len(lang_examples) + 1:
            requirement = input("\n请输入你的需求: ").strip()
            if not requirement:
                print("❌ 需求不能为空")
                return
        else:
            print("❌ 无效的选择")
            return
    except ValueError:
        print("❌ 无效的选择")
        return
    
    # 执行工作流
    state = orchestrator.run(requirement, language=language)
    
    # 显示保存结果
    if state.output_file:
        print(f"\n📁 文件保存位置:")
        print(f"   代码文件: {state.output_file}")
        print(f"   日志文件: {state.log_file}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 用户中断，再见!")
    except Exception as e:
        print(f"\n❌ 发生错误: {e}")
        import traceback
        traceback.print_exc()

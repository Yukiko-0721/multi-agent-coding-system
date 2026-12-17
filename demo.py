"""V-Pilot 多智能体工作流交互式演示脚本。"""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "server"))

from core.orchestrator import Orchestrator


EXAMPLES = {
    "c": [
        ("CAN 消息发送函数", "编写一个符合 MISRA C 的 CAN 消息发送辅助函数。"),
        ("安全字符串拷贝", "编写一个安全的 C 语言有界字符串拷贝函数。"),
    ],
    "cpp": [
        ("RAII 资源封装", "编写一个用于资源所有权管理的 C++ RAII 类。"),
        ("线程安全单例", "实现一个 C++ 线程安全单例。"),
    ],
    "python": [
        ("Pydantic 数据模型", "编写一个用于用户数据校验的 Pydantic 模型。"),
        ("异步 HTTP 客户端", "编写一个小型异步 HTTP 客户端封装。"),
    ],
    "java": [
        ("Builder 模式", "实现一个使用 Builder 模式的 Java 用户类。"),
        ("任务执行器", "编写一个 Java 任务执行服务。"),
    ],
}


def main() -> None:
    print("\n" + "=" * 60)
    print("欢迎使用 V-Pilot")
    print("=" * 60)

    language_map = {
        "1": ("c", "C"),
        "2": ("cpp", "C++"),
        "3": ("python", "Python"),
        "4": ("java", "Java"),
    }

    print("\n请选择编程语言:")
    print("1. C (MISRA C)")
    print("2. C++ (AUTOSAR C++14)")
    print("3. Python (PEP 8)")
    print("4. Java (Google Style)")

    lang_choice = input("\n请选择语言 (1-4，默认 1): ").strip() or "1"
    language, language_name = language_map.get(lang_choice, language_map["1"])
    print(f"已选择: {language_name}")

    examples = EXAMPLES[language]
    print("\n可用示例:")
    for index, (name, _) in enumerate(examples, 1):
        print(f"{index}. {name}")
    print(f"{len(examples) + 1}. 自定义需求")
    print("0. 退出")

    choice = input(f"\n请选择 (0-{len(examples) + 1}): ").strip()
    if choice == "0":
        print("再见。")
        return

    try:
        choice_index = int(choice)
    except ValueError:
        print("无效选择。")
        return

    if 1 <= choice_index <= len(examples):
        requirement = examples[choice_index - 1][1]
    elif choice_index == len(examples) + 1:
        requirement = input("\n请输入你的需求: ").strip()
        if not requirement:
            print("需求不能为空。")
            return
    else:
        print("无效选择。")
        return

    has_api_key = bool(os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY"))
    orchestrator = Orchestrator(use_llm=has_api_key)
    state = orchestrator.run(requirement, language=language)

    if state.output_file:
        print("\n文件已保存:")
        print(f"代码: {state.output_file}")
        print(f"日志: {state.log_file}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n用户已中断。")
    except Exception as exc:
        print(f"\n发生错误: {exc}")
        import traceback

        traceback.print_exc()

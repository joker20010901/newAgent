"""
Visual-Agent-V5.0 主程序入口
"""
import argparse
import sys
import io
from pathlib import Path
from dotenv import load_dotenv

# 设置控制台UTF-8编码（Windows兼容）
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# 首先加载环境变量（必须在导入其他模块之前）
load_dotenv()

# 添加项目根目录到Python路径（vlm_demo目录）
sys.path.insert(0, str(Path(__file__).parent.parent))

from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.probe import Probe
from newAgent.src.agent.planner import planner
from newAgent.src.utils.logger import logger


def main():
    """函数"""
    # 解析"主命令行参数
    parser = argparse.ArgumentParser(description="Visual-Agent-V5.0")
    parser.add_argument(
        "--mode",
        type=str,
        default="interactive",
        choices=["interactive", "explore", "deploy", "layered"],
        help="运行模式",
    )
    parser.add_argument(
        "--url",
        type=str,
        default=None,
        help="目标URL"
    )
    parser.add_argument("--task", type=str, help="任务描述")
    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info("Visual-Agent-V5.0 Started")
    logger.info(f"Mode: {args.mode}")
    logger.info("=" * 60)

    # 初始化浏览器
    browser = BrowserManager()

    try:
        browser.start()

        if args.mode == "interactive":
            run_interactive_mode(browser, args)
        elif args.mode == "explore":
            run_explore_mode(browser, args)
        elif args.mode == "deploy":
            run_deploy_mode(browser, args)
        elif args.mode == "layered":
            run_layered_mode(browser, args)

    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
    finally:
        browser.close()
        logger.info("Visual-Agent-V5.0 Stopped")


def run_interactive_mode(browser: BrowserManager, args):
    """交互模式 - 从前端控制面板获取命令"""
    logger.info("Running in interactive mode")

    if not args.url:
        print("Error: --url is required in interactive mode")
        return

    logger.info(f"Navigating to: {args.url}")
    browser.goto(args.url)

    # 注入前端控制面板
    if not browser.inject_control_panel():
        logger.error("Failed to inject control panel, exiting interactive mode")
        print("\n无法注入控制面板，请检查页面是否正常加载")
        return

    # 发送欢迎消息到前端
    browser.send_output_to_panel("=" * 50, "#00ff00")
    browser.send_output_to_panel("Visual-Agent-V5.0 已启动", "#00ff00")
    browser.send_output_to_panel("在输入框中输入命令，按 Ctrl+Enter 执行", "#888")
    browser.send_output_to_panel("=" * 50, "#00ff00")

    print("\n" + "=" * 60)
    print("Visual-Agent-V5.0 - 交互模式（前端控制）")
    print("=" * 60)
    print("请在浏览器页面右上角的控制面板中输入命令")
    print("等待前端命令...")

    # 交互循环 - 轮询前端命令
    import time
    while True:
        try:
            # 检查页面是否仍然存活
            if not browser.is_page_alive():
                logger.warning("Page is no longer alive, exiting interactive mode")
                print("\n浏览器页面已关闭，程序退出")
                break

            # 从前端获取命令
            command = browser.get_user_command()

            if command:
                command_lower = command.strip().lower()
                logger.info(f"Received command from frontend: {command}")
                browser.send_output_to_panel(f"执行命令: {command}", "#00ff00")

                try:
                    if command_lower in ["help", "h"]:
                        help_text = """可用命令:
  perceive / p    - 视觉感知当前页面
  execute / e     - 执行任务（直接输入任务描述）
  screenshot / s  - 截图
  quit / q        - 退出"""
                        browser.send_output_to_panel(help_text, "#00ffff")

                    elif command_lower in ["perceive", "p"]:
                        browser.send_output_to_panel("正在进行视觉感知...", "#ffff00")
                        screenshot_path = browser.screenshot()
                        probe = Probe(browser)
                        probe.inject_general_probe()
                        dom_hint = probe.generate_hint()

                        understanding = planner.perceive(screenshot_path, dom_hint)
                        browser.send_output_to_panel("感知结果:", "#00ff00")
                        browser.send_output_to_panel(understanding[:500] + "...", "#ffffff")

                    elif command_lower in ["screenshot", "s"]:
                        screenshot_path = browser.screenshot()
                        browser.send_output_to_panel(f"截图已保存: {screenshot_path}", "#00ff00")

                    elif command_lower in ["quit", "q", "exit"]:
                        browser.send_output_to_panel("正在退出...", "#ff0000")
                        break

                    else:
                        # 默认作为任务执行（支持自进化循环）
                        max_retries = 2  # 最多重试2次
                        retry_count = 0
                        last_task = command
                        last_reflection = None

                        while retry_count <= max_retries:
                            if retry_count > 0:
                                browser.send_output_to_panel(f"\n=== 第 {retry_count} 次重试 ===", "#ffaa00")
                                browser.send_output_to_panel(f"基于反思改进执行策略...", "#ffaa00")

                            browser.send_output_to_panel(f"正在规划任务: {last_task}", "#ffff00")

                            # 如果有上次的反思结果，将其作为上下文
                            context = {}
                            if last_reflection:
                                context["previous_attempt"] = {
                                    "feedback": last_reflection.get("feedback", ""),
                                    "suggestions": last_reflection.get("suggestions", [])
                                }

                            steps = planner.plan(last_task, context=context)
                            browser.send_output_to_panel(f"生成了 {len(steps)} 个步骤", "#00ff00")

                            for i, step in enumerate(steps, 1):
                                desc = step.get('description', step.get('skill', ''))
                                browser.send_output_to_panel(f"步骤 {i}: {desc}", "#00ffff")

                            browser.send_output_to_panel("开始执行...", "#ffff00")
                            results = planner.execute_plan(browser, steps, task_id=last_task)

                            browser.send_output_to_panel("执行完成!", "#00ff00")
                            for i, result in enumerate(results, 1):
                                status = "✓" if result.get("success") else "✗"
                                browser.send_output_to_panel(f"步骤 {i}: {status}",
                                                             "#00ff00" if result.get("success") else "#ff0000")

                            # 反思阶段
                            browser.send_output_to_panel("\n正在反思执行结果...", "#ffff00")
                            reflection = planner.reflect(last_task, steps, results, browser=browser)

                            # VLM返回的字段名是confidence_score，不是confidence
                            confidence = reflection.get("confidence_score", 0.5)
                            success = reflection.get("success", True)
                            feedback = reflection.get("lessons_learned", "")  # 使用lessons_learned作为反馈
                            suggestions = reflection.get("improvement_areas", [])  # 使用improvement_areas作为建议

                            if success and confidence > 0.7:
                                browser.send_output_to_panel(f"✓ 任务成功完成 (置信度: {confidence:.0%})", "#00ff00")
                                browser.send_output_to_panel(f"反馈: {feedback}", "#00ff00")
                                break  # 成功，退出循环
                            else:
                                browser.send_output_to_panel(f"⚠ 任务未达预期 (置信度: {confidence:.0%})", "#ffaa00")
                                browser.send_output_to_panel(f"反馈: {feedback}", "#ffaa00")

                                if suggestions:
                                    browser.send_output_to_panel("改进建议:", "#00ffff")
                                    for suggestion in suggestions:
                                        browser.send_output_to_panel(f"  - {suggestion}", "#888888")

                                # 检查是否还能重试
                                if retry_count < max_retries:
                                    browser.send_output_to_panel(f"\n将根据反思结果自动重试...", "#ffaa00")
                                    last_reflection = reflection
                                    retry_count += 1
                                else:
                                    browser.send_output_to_panel(f"\n已达最大重试次数 ({max_retries})，任务结束", "#ff0000")
                                    browser.send_output_to_panel("提示: 可以手动输入改进后的命令重新执行", "#888888")
                                    break

                except Exception as e:
                    error_msg = f"执行出错: {str(e)}"
                    logger.error(error_msg, exc_info=True)
                    browser.send_output_to_panel(error_msg, "#ff0000")

        except Exception as e:
            # 捕获页面崩溃等严重错误
            error_msg = str(e)
            if any(keyword in error_msg for keyword in ["Target crashed", "Target closed", "Page closed", "has been closed"]):
                logger.info("Browser page closed, exiting interactive mode")
                print("\n浏览器页面已关闭，程序退出")
                break
            else:
                logger.error(f"Error during command polling: {e}")

        # 短暂休眠，避免CPU占用过高
        time.sleep(0.5)


def run_explore_mode(browser: BrowserManager, args):
    """探索模式（自动探索页面）"""
    logger.info("Running in explore mode")

    if not args.url:
        print("Error: --url is required in explore mode")
        return

    browser.goto(args.url)

    state = planner.build_state(browser, "explore current page")
    understanding = planner.perceive(state.screenshot_path, state.dom_hint)
    print(f"\n[Page Understanding]:\n{understanding}")

    print("\n[Suggested Actions]:")
    print("  - Inspect visible patterns or trends")
    print("  - Interact with UI controls or chart regions")
    print("  - Scroll or navigate to reveal more context")


def run_deploy_mode(browser: BrowserManager, args):
    """部署模式（执行预定义任务）"""
    logger.info("Running in deploy mode")

    if not args.url or not args.task:
        print("Error: --url and --task are required in deploy mode")
        return

    browser.goto(args.url)

    # 执行任务
    print(f"\n[Task]: {args.task}")
    steps = planner.plan(args.task)

    print(f"\n[Plan]: {len(steps)} steps")
    for i, step in enumerate(steps, 1):
        print(f"  {i}. {step.get('description', step.get('skill'))}")

    # 执行
    results = planner.execute_plan(browser, steps, task_id=args.task)

    # 反思
    reflection = planner.reflect(args.task, steps, results, browser=browser)
    print(f"\n[Reflection]:\n{reflection}")


def run_layered_mode(browser: BrowserManager, args):
    """Layered 模式（state -> analysis -> decision -> execution）"""
    logger.info("Running in layered mode")

    if not args.url or not args.task:
        print("Error: --url and --task are required in layered mode")
        return

    browser.goto(args.url)

    print(f"\n[Layered Task]: {args.task}")
    run = planner.run_layered_task(browser, args.task, task_id=args.task)

    print(f"\n[Stage Trace]: {' -> '.join(run.get('stage_trace', []))}")
    analysis_result = run.get("analysis", {}).get("result", {})
    if analysis_result.get("success"):
        payload = analysis_result.get("result", {})
        print(f"\n[Analysis Decision Type]: {payload.get('decision_type', 'unknown')}")
        if payload.get("decision"):
            print(f"[Analysis Decision]: {payload.get('decision')}")

    steps = run.get("steps", [])
    if steps:
        print(f"\n[Plan]: {len(steps)} steps")
        for i, step in enumerate(steps, 1):
            print(f"  {i}. {step.get('description', step.get('skill'))}")

    results = run.get("results", [])
    if results:
        print("\n[Execution Results]:")
        for i, result in enumerate(results, 1):
            status = "✓" if result.get("success") else "✗"
            print(f"  {i}. {status} {result.get('error', '')}")

    if not run.get("analysis_only") and steps:
        reflection = planner.reflect(args.task, steps, results, browser=browser)
        print(f"\n[Reflection]:\n{reflection}")


if __name__ == "__main__":
    main()

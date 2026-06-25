"""
浏览器管理器
封装Playwright浏览器操作
"""
from playwright.sync_api import sync_playwright, Browser, Page, BrowserContext
from typing import Optional, Dict, Any
import yaml
from pathlib import Path
from newAgent.src.utils.logger import logger
from datetime import datetime


class BrowserManager:
    """浏览器管理器"""

    def __init__(self):
        """初始化浏览器管理器"""
        # 加载配置（获取newAgent目录路径）
        newagent_dir = Path(__file__).parent.parent.parent
        config_path = newagent_dir / "config" / "settings.yaml"
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
            self.browser_config = config.get("browser", {})

        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None

    def start(self):
        """启动浏览器"""
        try:
            self.playwright = sync_playwright().start()

            # 获取浏览器类型
            browser_type = self.browser_config.get("type", "chromium")
            headless = self.browser_config.get("headless", False)
            slow_mo = self.browser_config.get("slow_mo", 100)

            # 启动浏览器（添加启动参数以支持窗口最大化）
            launch_args = ["--start-maximized"] if not headless else []

            if browser_type == "chromium":
                self.browser = self.playwright.chromium.launch(
                    headless=headless,
                    slow_mo=slow_mo,
                    args=launch_args
                )
            elif browser_type == "firefox":
                self.browser = self.playwright.firefox.launch(
                    headless=headless, slow_mo=slow_mo
                )
            elif browser_type == "webkit":
                self.browser = self.playwright.webkit.launch(
                    headless=headless, slow_mo=slow_mo
                )

            # 创建上下文（不设置固定viewport，让它使用窗口大小）
            if not headless:
                self.context = self.browser.new_context(no_viewport=True)
            else:
                viewport = self.browser_config.get("viewport", {})
                self.context = self.browser.new_context(
                    viewport={
                        "width": viewport.get("width", 1920),
                        "height": viewport.get("height", 1080),
                    }
                )

            # 创建页面
            self.page = self.context.new_page()

            # 设置超时
            timeout = self.browser_config.get("timeout", 30000)
            self.page.set_default_timeout(timeout)

            logger.info(f"Browser started: {browser_type}")

        except Exception as e:
            logger.error(f"Failed to start browser: {e}", exc_info=True)
            raise

    def close(self):
        """关闭浏览器"""
        try:
            if self.page:
                self.page.close()
            if self.context:
                self.context.close()
            if self.browser:
                self.browser.close()
            if self.playwright:
                self.playwright.stop()
            logger.info("Browser closed")
        except Exception as e:
            logger.error(f"Error closing browser: {e}")

    def goto(self, url: str, wait_until: str = "networkidle") -> bool:
        """导航到URL

        Args:
            url: 目标URL
            wait_until: 等待条件 (load, domcontentloaded, networkidle)

        Returns:
            是否成功
        """
        try:
            self.page.goto(url, wait_until=wait_until)
            logger.info(f"Navigated to: {url}")
            return True
        except Exception as e:
            logger.error(f"Failed to navigate to {url}: {e}")
            return False

    def screenshot(self, path: Optional[str] = None, full_page: bool = False) -> str:
        """截图

        Args:
            path: 保存路径（可选，自动生成）
            full_page: 是否全页截图

        Returns:
            截图路径
        """
        if path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = f"logs/screenshots/screenshot_{timestamp}.png"

        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=path, full_page=full_page)
        logger.debug(f"Screenshot saved: {path}")
        return path

    def click(self, x: int, y: int):
        """点击坐标

        Args:
            x: x坐标（像素）
            y: y坐标（像素）
        """
        self.page.mouse.click(x, y)
        logger.debug(f"Clicked at ({x}, {y})")

    def hover(self, x: int, y: int):
        """悬停在坐标

        Args:
            x: x坐标（像素）
            y: y坐标（像素）
        """
        self.page.mouse.move(x, y)
        logger.debug(f"Hovered at ({x}, {y})")

    def scroll(self, delta_x: int = 0, delta_y: int = 0):
        """滚动页面

        Args:
            delta_x: 水平滚动量
            delta_y: 垂直滚动量
        """
        self.page.mouse.wheel(delta_x, delta_y)
        logger.debug(f"Scrolled by ({delta_x}, {delta_y})")

    def execute_script(self, script: str) -> Any:
        """执行JavaScript

        Args:
            script: JavaScript代码

        Returns:
            执行结果
        """
        result = self.page.evaluate(script)
        logger.debug(f"Executed script: {script[:50]}...")
        return result

    def inject_probe(self, probe_script: str):
        """注入DOM探针脚本

        Args:
            probe_script: 探针JavaScript代码
        """
        self.page.evaluate(probe_script)
        logger.debug("Probe script injected")

    def get_probe_data(self) -> Dict:
        """获取探针数据

        Returns:
            探针收集的数据
        """
        data = self.page.evaluate("window.__probe_data__ || {}")
        return data

    def wait(self, milliseconds: int):
        """等待指定时间

        Args:
            milliseconds: 等待时间（毫秒）
        """
        self.page.wait_for_timeout(milliseconds)

    def is_page_alive(self) -> bool:
        """检查页面是否仍然存活

        Returns:
            True if page is alive, False otherwise
        """
        try:
            if not self.page or self.page.is_closed():
                return False
            # 尝试执行一个简单的JavaScript来验证页面是否响应
            self.page.evaluate("() => true")
            return True
        except Exception as e:
            error_msg = str(e)
            if any(keyword in error_msg for keyword in ["Target crashed", "Target closed", "Page closed", "has been closed"]):
                return False
            # 其他错误也认为页面不可用
            logger.warning(f"Page health check failed: {e}")
            return False

    def inject_control_panel(self, max_retries: int = 3):
        """注入前端控制面板UI，执行后输入框会自动变透明

        Args:
            max_retries: 最大重试次数（默认3次）
        """
        ui_script = """
        (function() {
            // 避免重复注入
            if (document.getElementById('agent-control-panel')) {
                return true;
            }

            // 确保 document.body 已加载
            if (!document.body) {
                return false;
            }

            // 创建控制面板容器
            const panel = document.createElement('div');
            panel.id = 'agent-control-panel';
            panel.style.cssText = `
                position: fixed;
                top: 10px;
                right: 10px;
                width: 400px;
                background: rgba(0, 0, 0, 0.9);
                border: 2px solid #00ff00;
                border-radius: 8px;
                padding: 15px;
                z-index: 999999;
                font-family: 'Consolas', monospace;
                color: #00ff00;
                box-shadow: 0 4px 20px rgba(0, 255, 0, 0.3);
            `;

            // 创建标题
            const title = document.createElement('div');
            title.textContent = '🤖 Visual-Agent Control';
            title.style.cssText = `
                font-size: 16px;
                font-weight: bold;
                margin-bottom: 10px;
                text-align: center;
                border-bottom: 1px solid #00ff00;
                padding-bottom: 8px;
            `;
            panel.appendChild(title);

            // 创建输入区域
            const inputLabel = document.createElement('div');
            inputLabel.textContent = '命令输入:';
            inputLabel.style.cssText = 'font-size: 12px; margin-bottom: 5px;';
            panel.appendChild(inputLabel);

            const input = document.createElement('textarea');
            input.id = 'agent-command-input';
            input.placeholder = '输入命令...';
            input.style.cssText = `
                width: 100%;
                height: 60px;
                background: #000;
                color: #00ff00;
                border: 1px solid #00ff00;
                border-radius: 4px;
                padding: 8px;
                font-family: 'Consolas', monospace;
                font-size: 12px;
                resize: vertical;
                box-sizing: border-box;
                transition: opacity 0.5s ease; /* 添加平滑过渡效果 */
                opacity: 1;
            `;
            panel.appendChild(input);

            // 当输入框获得焦点时，恢复不透明度
            input.onfocus = () => {
                input.style.opacity = '1';
            };

            // 创建按钮容器
            const buttonContainer = document.createElement('div');
            buttonContainer.style.cssText = 'margin: 10px 0; display: flex; gap: 10px;';

            // 执行按钮
            const executeBtn = document.createElement('button');
            executeBtn.textContent = '执行 (Ctrl+Enter)';
            executeBtn.style.cssText = `
                flex: 1;
                background: #00ff00;
                color: #000;
                border: none;
                border-radius: 4px;
                padding: 8px;
                font-weight: bold;
                cursor: pointer;
                font-size: 12px;
            `;

            executeBtn.onclick = () => {
                const command = input.value.trim();
                if (command) {
                    window.__agent_command__ = command;
                    addOutput('> ' + command, '#00ff00');
                    input.value = '';

                    // --- 修改点：执行后变透明 ---
                    input.style.opacity = '0.1';
                    input.blur(); // 失去焦点，触发透明
                }
            };
            buttonContainer.appendChild(executeBtn);

            // 清空按钮
            const clearBtn = document.createElement('button');
            clearBtn.textContent = '清空';
            clearBtn.style.cssText = `
                background: #ff4444;
                color: #fff;
                border: none;
                border-radius: 4px;
                padding: 8px 15px;
                cursor: pointer;
                font-size: 12px;
            `;
            clearBtn.onclick = () => {
                output.innerHTML = '';
            };
            buttonContainer.appendChild(clearBtn);

            panel.appendChild(buttonContainer);

            // 创建输出区域
            const outputLabel = document.createElement('div');
            outputLabel.textContent = '执行结果:';
            outputLabel.style.cssText = 'font-size: 12px; margin-bottom: 5px;';
            panel.appendChild(outputLabel);

            const output = document.createElement('div');
            output.id = 'agent-output';
            output.style.cssText = `
                width: 100%;
                height: 200px;
                background: #000;
                color: #00ff00;
                border: 1px solid #00ff00;
                border-radius: 4px;
                padding: 8px;
                font-family: 'Consolas', monospace;
                font-size: 11px;
                overflow-y: auto;
                box-sizing: border-box;
                white-space: pre-wrap;
                word-wrap: break-word;
            `;
            panel.appendChild(output);

            // 添加输出函数
            window.addAgentOutput = function(text, color = '#00ff00') {
                const line = document.createElement('div');
                line.textContent = text;
                line.style.color = color;
                line.style.marginBottom = '4px';
                output.appendChild(line);
                output.scrollTop = output.scrollHeight;
            };

            function addOutput(text, color) {
                window.addAgentOutput(text, color);
            }

            // 快捷键支持
            input.addEventListener('keydown', (e) => {
                if (e.ctrlKey && e.key === 'Enter') {
                    executeBtn.click();
                }
            });

            // 添加到页面
            document.body.appendChild(panel);

            // 初始化消息
            addOutput('Visual-Agent 控制面板已就绪', '#00ff00');
            addOutput('输入命令后按 Ctrl+Enter 执行并自动隐藏输入框', '#888');

            return true;
        })();
        """

        for attempt in range(max_retries):
            try:
                # 检查页面是否已关闭
                if self.page.is_closed():
                    logger.error("Cannot inject control panel: page is closed")
                    return False

                # 等待页面加载完成
                if attempt > 0:
                    import time
                    time.sleep(1)  # 重试前等待1秒
                    logger.info(f"Retrying control panel injection (attempt {attempt + 1}/{max_retries})")

                # 执行注入脚本
                result = self.page.evaluate(ui_script)

                if result:
                    logger.info("Control panel UI injected successfully")
                    return True
                else:
                    logger.warning("Control panel injection returned false (document.body not ready)")

            except Exception as e:
                error_msg = str(e)
                if any(keyword in error_msg for keyword in ["Target crashed", "Target closed", "Page closed", "has been closed"]):
                    logger.error("Cannot inject control panel: page is closed")
                    return False
                else:
                    logger.warning(f"Failed to inject control panel (attempt {attempt + 1}/{max_retries}): {e}")

        logger.error(f"Failed to inject control panel after {max_retries} attempts")
        return False

    def get_user_command(self) -> Optional[str]:
        """获取用户在前端输入的命令

        Returns:
            用户命令，如果没有则返回None
        """
        try:
            # 检查页面是否仍然存活
            if self.page.is_closed():
                raise RuntimeError("Page closed")

            command = self.page.evaluate("""
                () => {
                    const cmd = window.__agent_command__;
                    window.__agent_command__ = null;
                    return cmd;
                }
            """)
            return command
        except Exception as e:
            error_msg = str(e)
            # 如果是页面崩溃或关闭，直接抛出异常让上层处理（不记录日志，避免重复）
            if "Target crashed" in error_msg or "Target closed" in error_msg or "Page closed" in error_msg or "has been closed" in error_msg:
                raise RuntimeError("Page closed")
            else:
                logger.error(f"Failed to get user command: {e}")
            return None

    def send_output_to_panel(self, text: str, color: str = "#00ff00"):
        """发送输出到前端面板

        Args:
            text: 输出文本
            color: 文本颜色（默认绿色）
        """
        try:
            # 检查页面是否仍然存活
            if self.page.is_closed():
                return  # 静默返回，不记录日志

            # 转义文本中的特殊字符
            import json
            text_escaped = json.dumps(text)
            color_escaped = json.dumps(color)

            self.page.evaluate(f"""
                () => {{
                    if (window.addAgentOutput) {{
                        window.addAgentOutput({text_escaped}, {color_escaped});
                    }} else {{
                        console.error('addAgentOutput function not found');
                    }}
                }}
            """)
        except Exception as e:
            error_msg = str(e)
            # 如果是页面关闭相关错误，静默忽略
            if any(keyword in error_msg for keyword in ["Target crashed", "Target closed", "Page closed", "has been closed"]):
                pass  # 静默忽略，不记录日志
            else:
                logger.error(f"Failed to send output to panel: {e}")

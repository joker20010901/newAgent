"""
代码检查技能
让 Agent 能够读取和分析技能代码，检测错误
"""
from typing import Dict, Any
import traceback
import ast
from pathlib import Path
from newAgent.src.utils.logger import logger


class CodeInspectSkill:
    """代码检查技能 - 读取和分析技能代码"""

    name = "code_inspect"
    description = "代码检查：读取指定技能的源代码，分析代码结构，检测潜在错误（如缺失的方法、错误的导入等）。适合在技能执行失败时诊断问题。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "skill_name": {
                "type": "string",
                "description": "要检查的技能名称（如 'vision_locate_subgraph'）",
            },
            "error_message": {
                "type": "string",
                "description": "错误信息（可选，用于针对性分析）",
            },
        },
        "required": ["skill_name"],
    }

    @staticmethod
    def execute(browser, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行代码检查

        Args:
            browser: 浏览器管理器（未使用）
            params: {
                "skill_name": str,
                "error_message": str (optional)
            }

        Returns:
            执行结果，包含代码分析信息
        """
        try:
            skill_name = params.get("skill_name", "")
            error_message = params.get("error_message", "")

            if not skill_name:
                return {"success": False, "result": None, "error": "Missing skill_name"}

            logger.info(f"Code inspect: skill='{skill_name}', error='{error_message}'")

            # 1. 查找技能文件
            skills_dir = Path(__file__).parent
            skill_file = skills_dir / f"{skill_name}.py"

            if not skill_file.exists():
                return {
                    "success": False,
                    "result": None,
                    "error": f"Skill file not found: {skill_file}"
                }

            # 2. 读取代码
            with open(skill_file, "r", encoding="utf-8") as f:
                code = f.read()

            logger.info(f"Read {len(code)} characters from {skill_file}")

            # 3. 解析代码（检查语法错误）
            try:
                tree = ast.parse(code)
                syntax_valid = True
                syntax_error = None
            except SyntaxError as e:
                syntax_valid = False
                syntax_error = str(e)

            # 4. 分析代码结构
            imports = []
            classes = []
            functions = []

            if syntax_valid:
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            imports.append(alias.name)
                    elif isinstance(node, ast.ImportFrom):
                        module = node.module or ""
                        for alias in node.names:
                            imports.append(f"{module}.{alias.name}")
                    elif isinstance(node, ast.ClassDef):
                        classes.append(node.name)
                    elif isinstance(node, ast.FunctionDef):
                        functions.append(node.name)

            # 5. 分析错误信息
            analysis = {
                "file_path": str(skill_file),
                "code_length": len(code),
                "syntax_valid": syntax_valid,
                "syntax_error": syntax_error,
                "imports": imports,
                "classes": classes,
                "functions": functions,
            }

            # 6. 针对性分析错误
            suggestions = []
            if error_message:
                # 检查是否是属性错误
                if "has no attribute" in error_message:
                    # 提取缺失的属性名
                    import re
                    match = re.search(r"has no attribute '(\w+)'", error_message)
                    if match:
                        missing_attr = match.group(1)
                        suggestions.append(f"检测到缺失的属性或方法: '{missing_attr}'")

                        # 检查代码中是否使用了这个属性
                        if missing_attr in code:
                            suggestions.append(f"代码中使用了 '{missing_attr}'，但该方法可能不存在")
                            suggestions.append(f"建议检查导入的类是否有 '{missing_attr}' 方法")

                # 检查是否是导入错误
                elif "No module named" in error_message:
                    match = re.search(r"No module named '([\w.]+)'", error_message)
                    if match:
                        missing_module = match.group(1)
                        suggestions.append(f"检测到缺失的模块: '{missing_module}'")
                        suggestions.append(f"建议检查导入路径是否正确")

            logger.info(f"Code analysis: {analysis}")
            logger.info(f"Suggestions: {suggestions}")

            return {
                "success": True,
                "result": {
                    "analysis": analysis,
                    "suggestions": suggestions,
                    "code_preview": code[:500] + "..." if len(code) > 500 else code
                },
                "error": None
            }

        except Exception as e:
            logger.error(f"Code inspect failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出实例
code_inspect = CodeInspectSkill()
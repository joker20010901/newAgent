"""
代码修复技能
让 Agent 能够根据错误信息自动修复代码
"""
from typing import Dict, Any
import re
from pathlib import Path
from newAgent.src.utils.logger import logger


class CodeFixSkill:
    """代码修复技能 - 自动修复代码错误"""

    name = "code_fix"
    description = "代码修复：根据错误信息和代码分析结果，自动修复技能代码中的错误（如替换错误的方法调用、修正导入路径等）。适合在检测到代码错误后自动修复。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "skill_name": {
                "type": "string",
                "description": "要修复的技能名称（如 'vision_locate_subgraph'）",
            },
            "error_message": {
                "type": "string",
                "description": "错误信息",
            },
            "fix_description": {
                "type": "string",
                "description": "修复描述（如 '将 vlm.analyze 替换为 vlm.chat'）",
            },
        },
        "required": ["skill_name", "error_message", "fix_description"],
    }

    @staticmethod
    def execute(browser, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行代码修复

        Args:
            browser: 浏览器管理器（未使用）
            params: {
                "skill_name": str,
                "error_message": str,
                "fix_description": str
            }

        Returns:
            执行结果，包含修复信息
        """
        try:
            skill_name = params.get("skill_name", "")
            error_message = params.get("error_message", "")
            fix_description = params.get("fix_description", "")

            if not skill_name or not error_message:
                return {"success": False, "result": None, "error": "Missing required parameters"}

            logger.info(f"Code fix: skill='{skill_name}', error='{error_message}', fix='{fix_description}'")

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
                original_code = f.read()

            logger.info(f"Read {len(original_code)} characters from {skill_file}")

            # 3. 根据错误类型应用修复
            fixed_code = original_code
            fix_applied = False
            fix_details = []

            # 修复类型1: 属性/方法不存在
            if "has no attribute" in error_message:
                match = re.search(r"'(\w+)' object has no attribute '(\w+)'", error_message)
                if match:
                    class_name = match.group(1)
                    missing_attr = match.group(2)

                    logger.info(f"Detected missing attribute: {class_name}.{missing_attr}")

                    # 常见修复模式
                    fix_patterns = {
                        "VLMClient.analyze": {
                            "old": r"response = vlm\.analyze\(screenshot_path, prompt\)",
                            "new": """response = vlm.chat(
                messages=[{"role": "user", "content": prompt}],
                images=[screenshot_path],
                response_format="json"
            )""",
                            "description": "将 vlm.analyze() 替换为 vlm.chat()"
                        }
                    }

                    # 应用修复
                    fix_key = f"{class_name}.{missing_attr}"
                    if fix_key in fix_patterns:
                        pattern = fix_patterns[fix_key]
                        if re.search(pattern["old"], fixed_code):
                            fixed_code = re.sub(pattern["old"], pattern["new"], fixed_code)
                            fix_applied = True
                            fix_details.append(pattern["description"])
                            logger.info(f"Applied fix: {pattern['description']}")

            # 修复类型2: 导入错误
            elif "No module named" in error_message:
                match = re.search(r"No module named '([\w.]+)'", error_message)
                if match:
                    missing_module = match.group(1)
                    logger.info(f"Detected missing module: {missing_module}")

                    # 常见导入修复
                    import_fixes = {
                        "newAgent.src.core.vlm_client": "newAgent.src.utils.vlm_client"
                    }

                    if missing_module in import_fixes:
                        correct_import = import_fixes[missing_module]
                        fixed_code = fixed_code.replace(
                            f"from {missing_module}",
                            f"from {correct_import}"
                        )
                        fix_applied = True
                        fix_details.append(f"修正导入路径: {missing_module} -> {correct_import}")
                        logger.info(f"Fixed import: {missing_module} -> {correct_import}")

            # 4. 如果应用了修复，保存文件
            if fix_applied:
                # 备份原文件
                backup_file = skill_file.with_suffix(".py.bak")
                with open(backup_file, "w", encoding="utf-8") as f:
                    f.write(original_code)
                logger.info(f"Backup saved to: {backup_file}")

                # 保存修复后的代码
                with open(skill_file, "w", encoding="utf-8") as f:
                    f.write(fixed_code)
                logger.info(f"Fixed code saved to: {skill_file}")

                return {
                    "success": True,
                    "result": {
                        "fix_applied": True,
                        "fix_details": fix_details,
                        "backup_file": str(backup_file),
                        "changes_count": len(fix_details)
                    },
                    "error": None
                }
            else:
                return {
                    "success": False,
                    "result": {
                        "fix_applied": False,
                        "reason": "No applicable fix pattern found for this error"
                    },
                    "error": "Unable to automatically fix this error"
                }

        except Exception as e:
            logger.error(f"Code fix failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出实例
code_fix = CodeFixSkill()
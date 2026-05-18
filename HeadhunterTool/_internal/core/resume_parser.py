"""AI 简历解析 — 使用 API 提取结构化字段（增强版）"""

import json
import re
from typing import Dict, Optional, Tuple

from core.ai_chat import chat as ai_chat
from core.company_db import classify_company, is_big_company

RESUME_PARSE_PROMPT = """你是一个顶级猎头公司的简历解析专家。请从以下简历文本中提取信息，返回纯 JSON。

=== 提取规则 ===

1. **姓名**: 简历开头的姓名，如果没有找到则写空字符串 ""
2. **phone**: 手机号码（11位中国大陆手机号或带区号的号码），没有写 ""
3. **email**: 邮箱地址，没有写 ""
4. **current_company**: 最近一家公司名称（如: 腾讯科技、华为技术），没有写 ""
5. **current_title**: 最近一个职位名称（如: 高级Java工程师、算法专家），没有写 ""
6. **total_years**: 总工作年限，如 "5年"，如果能从经历推算就写，否则写 ""
7. **education**: 学历全称，从以下选一个: "博士","硕士","本科","大专","高中及以下"。不确定填 ""
8. **school**: 毕业院校全称，没有写 ""
9. **skills**: 技能标签，逗号分隔。提取所有提到的技术关键词（语言、框架、工具、平台、认证等），如 "Java,Python,Spring,Kubernetes,AWS"
10. **tech_direction**: 技术方向，从以下选一个: "后端","前端","算法/AI","测试","数据","运维/DevOps","移动端","嵌入式","产品","设计","其他"。根据 skills 和 work_history 中的 title 综合判断。
11. **work_history**: 工作经历数组，每项含 company, title, duration（如 "2019.06-2022.03"）。从简历中提取每一段工作经历。
12. **job_hopping_risk**: 跳槽频率判断。统计 work_history 中每段工作时长：
    - 如果有 3 段及以上工作，且其中多段不足 1 年 → "频繁（五年三跳以上）"
    - 如果每段都在 2 年以上 → "稳定"
    - 其他情况 → "正常"
13. **work_duration_category**: 工作年限分类: "1-3年","3-5年","5-10年","10年以上"。根据 total_years 推断。
14. **summary**: 一句话总结这个候选人的核心优势（50字以内，中文）

=== 输出格式（必须严格 JSON，不要任何额外文字）===

{
  "name": "",
  "phone": "",
  "email": "",
  "current_company": "",
  "current_title": "",
  "total_years": "",
  "education": "",
  "school": "",
  "skills": "",
  "tech_direction": "",
  "work_history": [],
  "job_hopping_risk": "",
  "work_duration_category": "",
  "summary": ""
}

不确定的字段填空字符串 ""，不要编造。
只返回 JSON，不要写 "```json" 或其他 markdown。"""


def classify_tech_direction(text: str) -> str:
    """本地兜底：根据文本推断技术方向"""
    if not text:
        return ""
    text_lower = text.lower()
    scores = {}
    keywords_map = {
        "后端": ["java", "golang", "go语言", "python", "c++", "rust", "php", "node",
                 "spring", "django", "微服务", "分布式", "kafka", "redis", "mysql",
                 "postgresql", "mongodb", "后端", "服务端", "rpc"],
        "前端": ["react", "vue", "angular", "javascript", "typescript", "html",
                 "css", "webpack", "小程序", "h5", "flutter", "electron", "前端"],
        "算法/AI": ["算法", "机器学习", "深度学习", "nlp", "cv", "计算机视觉",
                 "推荐系统", "数据挖掘", "pytorch", "tensorflow", "大模型", "llm",
                 "transformer", "神经网络", "模型训练", "模型部署"],
        "测试": ["测试", "qa", "selenium", "appium", "jmeter", "自动化测试",
                "性能测试", "测试开发", "质量保障"],
        "数据": ["数据仓库", "etl", "hadoop", "spark", "flink", "数据分析",
                "数据平台", "数据工程", "数仓", "bi", "tableau"],
        "运维/DevOps": ["运维", "devops", "sre", "kubernetes", "k8s", "docker",
                     "ci/cd", "jenkins", "terraform", "aws", "azure", "gcp", "linux"],
        "移动端": ["android", "ios", "swift", "kotlin", "移动端", "客户端",
                  "objective-c", "react native"],
        "嵌入式": ["嵌入式", "单片机", "mcu", "rtos", "arm", "fpga", "dsp",
                  "linux内核", "bsp", "驱动开发"],
    }
    for direction, keywords in keywords_map.items():
        score = sum(1 for kw in keywords if kw in text_lower)
        if score > 0:
            scores[direction] = score
    if not scores:
        return "其他"
    return max(scores, key=scores.get)


def parse_resume_with_ai(raw_text: str) -> Tuple[Optional[Dict], str]:
    """使用 AI 解析简历文本，返回 (结构化数据, 错误信息)"""
    if not raw_text or len(raw_text.strip()) < 20:
        return None, "简历文本太短，无法解析"

    text = raw_text[:5000]

    try:
        reply = ai_chat([{"role": "user", "content": RESUME_PARSE_PROMPT + "\n\n=== 待解析简历 ===\n" + text}])

        # 提取 JSON
        start = reply.find('{')
        end = reply.rfind('}') + 1
        if start < 0 or end <= start:
            return None, f"AI 返回格式异常: {reply[:200]}"

        data = json.loads(reply[start:end])

        # ---- AI 未给出或为空的字段，用本地规则补充 ----

        if not data.get("tech_direction") or data.get("tech_direction") == "其他":
            local_tech = classify_tech_direction(raw_text)
            if local_tech and local_tech != "其他":
                data["tech_direction"] = local_tech

        # 公司背景：用 AI 给出的 current_company + work_history 中的所有公司
        all_companies = [data.get("current_company", "")]
        for wh in data.get("work_history", []):
            c = wh.get("company", "")
            if c:
                all_companies.append(c)

        bg_results = []
        for c in all_companies:
            if c:
                bg = classify_company(c)
                if bg != "其他公司":
                    bg_results.append(bg)

        if "软件大厂" in bg_results:
            data["company_bg"] = "软件大厂"
        elif "硬件大厂" in bg_results:
            data["company_bg"] = "硬件大厂"
        else:
            data["company_bg"] = "其他公司"

        # work_duration: 优先用 AI 给的 category
        wd = data.get("work_duration_category", "")
        if not wd:
            total = data.get("total_years", "")
            wd = _classify_years(total)
        data["work_duration"] = wd or ""

        # job_hopping
        hopping = data.get("job_hopping_risk", "")
        if not hopping or hopping == "正常":
            hopping = _classify_hopping(data.get("work_history", []))
        data["job_hopping"] = hopping or "正常"

        # AI 评分
        score = 50
        if data.get("company_bg") in ("软件大厂", "硬件大厂"):
            score += 20
        edu = data.get("education", "")
        if any(d in edu for d in ["硕士", "博士"]):
            score += 15
        elif "本科" in edu:
            score += 10
        skills = data.get("skills", "")
        if len(skills.split(",")) >= 5:
            score += 10
        if data.get("total_years", ""):
            score += 5
        data["ai_score"] = min(score, 100)

        return data, ""

    except json.JSONDecodeError as e:
        return None, f"JSON 解析失败: {e}"
    except Exception as e:
        return None, f"AI 解析异常: {e}"


def _classify_years(total_years_str: str) -> str:
    """从 '5年' 这样的字符串推断工作年限分类"""
    if not total_years_str:
        return ""
    m = re.search(r'(\d+)', str(total_years_str))
    if not m:
        return ""
    y = int(m.group(1))
    if y <= 3:
        return "1-3年"
    elif y <= 5:
        return "3-5年"
    elif y <= 10:
        return "5-10年"
    else:
        return "10年以上"


def _classify_hopping(work_history: list) -> str:
    """根据 work_history 判断跳槽频率"""
    if not work_history or len(work_history) < 3:
        return "正常"
    short_stints = 0
    for wh in work_history:
        dur = wh.get("duration", "")
        if not dur:
            continue
        # 尝试从 duration 计算时长
        parts = re.findall(r'(\d{4})', dur)
        if len(parts) >= 2:
            try:
                y1, y2 = int(parts[0]), int(parts[1])
                if y2 - y1 <= 1:
                    short_stints += 1
            except:
                pass
    if short_stints >= 2:
        return "频繁（五年三跳以上）"
    return "正常"

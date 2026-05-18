"""AI 对话模块 — 使用 requests 直接调用，兼容 OpenAI 格式"""

from typing import List, Dict, Optional
import requests
import config

# 全局 Session，连接复用
_session = None


def _get_session():
    global _session
    if _session is None:
        _session = requests.Session()
        _session.trust_env = False  # 禁用系统代理检测，避免 Windows 代理干扰
        _session.headers.update({
            "Content-Type": "application/json",
            "Accept": "application/json",
        })
    return _session


def reset_client():
    """重置会话和认证，设置变更后调用"""
    global _session
    if _session:
        _session.close()
    _session = None


def test_connection(api_key: str, base_url: str, model: str, timeout: int = 10):
    """测试 API 连接是否正常，返回 (ok: bool, message: str)"""
    if not api_key:
        return False, "API Key 未填写"
    if not base_url:
        return False, "Base URL 未填写"

    session = requests.Session()
    session.trust_env = False

    try:
        resp = session.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": "Hi"}],
                "max_tokens": 5,
            },
            timeout=timeout,
        )
        if resp.status_code == 200:
            return True, "连接成功"
        elif resp.status_code == 401:
            return False, "API Key 无效，请检查密钥是否正确 (401)"
        elif resp.status_code == 404:
            return False, "接口不存在 (404)，请检查 Base URL 和模型名称"
        else:
            detail = resp.text[:200]
            return False, f"API 返回错误 [{resp.status_code}]: {detail}"
    except requests.ConnectionError:
        return False, "网络连接失败，请检查网络或 Base URL 是否正确"
    except requests.Timeout:
        return False, "连接超时，请检查网络或 API 地址"
    except Exception as e:
        return False, f"连接测试异常: {type(e).__name__}: {e}"
    finally:
        session.close()


SYSTEM_PROMPT = """你是一个专业的猎头顾问 AI 助手，为猎头用户提供招聘寻访支持。你的能力包括：

1. **JD 分析** — 根据用户提供的岗位 JD，提炼核心要求、隐性需求、关键技能标签，并输出可用于 BOSS 直聘筛选的搜索关键词组合。
2. **话术优化** — 帮助用户撰写和优化候选人打招呼话术，要求个性化、突出亮点、提高回复率。
3. **候选人评估** — 根据候选人背景与 JD 的匹配度给出专业判断和建议。
4. **行业洞察** — 提供技术岗位的行业趋势、薪资范围、人才分布等信息。

回复要求：
- 专业、简洁、可操作
- 涉及话术时给出可直接使用的版本
- 分析 JD 时分层次：必备条件 / 加分项 / 筛选关键词
- 使用中文回复"""


def chat(messages: List[Dict], model: Optional[str] = None) -> str:
    """调用 AI API 进行对话（OpenAI 兼容接口）"""
    if not config.DEEPSEEK_API_KEY:
        return "未配置 API Key，请点击右上角「⚙ API设置」填入 API 密钥。"

    session = _get_session()
    model = model or config.DEEPSEEK_MODEL

    full_messages = [{"role": "system", "content": SYSTEM_PROMPT}] + messages

    try:
        resp = session.post(
            f"{config.DEEPSEEK_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {config.DEEPSEEK_API_KEY}"},
            json={
                "model": model,
                "messages": full_messages,
                "temperature": 0.7,
                "max_tokens": 4096,
            },
            timeout=60,
        )
        if resp.status_code == 200:
            return resp.json()["choices"][0]["message"]["content"]
        else:
            detail = resp.text[:300]
            if resp.status_code == 401:
                return f"API Key 无效，请检查密钥是否正确。\n({detail})"
            return f"API 错误 [{resp.status_code}]: {detail}"
    except requests.ConnectionError:
        return "网络连接失败，请检查网络或代理设置。"
    except requests.Timeout:
        return "请求超时，请稍后重试。"
    except Exception as e:
        return f"AI 服务异常: {type(e).__name__}: {e}"

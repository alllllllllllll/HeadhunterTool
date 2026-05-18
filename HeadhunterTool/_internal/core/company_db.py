"""大厂数据库 — 硬件/软件/互联网知名企业分类"""

# 软件/互联网大厂
SOFTWARE_BIGS = [
    # 国内互联网巨头
    "腾讯", "阿里巴巴", "阿里", "淘宝", "天猫", "蚂蚁集团", "支付宝", "字节跳动",
    "百度", "美团", "京东", "网易", "拼多多", "快手", "滴滴", "小米",
    "哔哩哔哩", "B站", "小红书", "携程", "去哪儿", "唯品会", "苏宁",
    "58同城", "贝壳找房", "知乎", "虎牙", "斗鱼", "陌陌", "探探",
    "汽车之家", "易车", "瓜子二手车", "货拉拉", "满帮", "BOSS直聘", "猎聘",
    "360", "奇虎", "搜狗", "新浪", "微博", "搜狐", "凤凰网",
    # 国际互联网巨头
    "Google", "谷歌", "Microsoft", "微软", "Apple", "苹果", "Amazon", "亚马逊",
    "Meta", "Facebook", "Netflix", "奈飞", "Uber", "优步", "Airbnb", "爱彼迎",
    "LinkedIn", "领英", "Twitter", "X", "Spotify", "Stripe",
    # 游戏
    "腾讯游戏", "网易游戏", "米哈游", "莉莉丝", "鹰角网络", "叠纸", "完美世界",
    "三七互娱", "IGG", "FunPlus", "趣加",
    # AI/大模型
    "月之暗面", "智谱AI", "百川智能", "Minimax", "零一万物", "阶跃星辰",
    "深度求索", "DeepSeek", "科大讯飞", "商汤科技", "旷视科技", "依图科技",
]

# 硬件/制造大厂
HARDWARE_BIGS = [
    # 通信/手机
    "华为", "荣耀", "OPPO", "vivo", "传音", "中兴", "努比亚", "一加",
    "联想", "摩托罗拉", "TCL", "创维", "康佳", "海信",
    # 半导体/芯片
    "海思", "中芯国际", "华虹半导体", "紫光展锐", "兆易创新", "汇顶科技",
    "韦尔股份", "卓胜微", "北方华创", "中微公司", "长电科技", "通富微电",
    "NVIDIA", "英伟达", "Intel", "英特尔", "AMD", "Qualcomm", "高通",
    "MediaTek", "联发科", "Broadcom", "博通", "台积电", "TSMC", "三星",
    # 智能硬件/IoT
    "大疆", "安克创新", "Anker", "影石", "Insta360", "追觅", "石头科技",
    "科沃斯", "云鲸", "九号", "Segway", "绿米", "Aqara", "萤石",
    # 汽车/新能源
    "比亚迪", "蔚来", "小鹏", "理想", "特斯拉", "Tesla", "极氪", "哪吒",
    "零跑", "问界", "阿维塔", "宁德时代", "CATL", "亿纬锂能", "中创新航",
    "地平线", "黑芝麻智能", "禾赛科技", "速腾聚创",
    # 安防/工业
    "海康威视", "大华", "宇视", "旷视", "霍尼韦尔", "西门子", "施耐德",
    "博世", "ABB", "三菱", "富士康", "立讯精密", "歌尔股份",
    # 显示/面板
    "京东方", "华星光电", "天马微电子", "维信诺",
]

# 游戏/文娱
ENTERTAINMENT_BIGS = [
    "米哈游", "网易游戏", "腾讯游戏", "莉莉丝", "鹰角网络",
    "完美世界", "三七互娱", "叠纸", "IGG", "FunPlus",
    "紫龙游戏", "西山居", "沐瞳科技", "友塔游戏",
]

BIG_COMPANY_NAMES = SOFTWARE_BIGS + HARDWARE_BIGS + ENTERTAINMENT_BIGS


def classify_company(company_name: str) -> str:
    """给定公司名，返回分类: 软件大厂 / 硬件大厂 / 其他"""
    if not company_name or not company_name.strip():
        return "其他公司"
    name = company_name.strip()
    for n in SOFTWARE_BIGS:
        if n.lower() in name.lower() or name.lower() in n.lower():
            return "软件大厂"
    for n in HARDWARE_BIGS:
        if n.lower() in name.lower() or name.lower() in n.lower():
            return "硬件大厂"
    # 模糊匹配: 知名 = 也算大厂
    known = {"字节", "腾讯", "阿里", "百度", "华为", "小米", "京东", "美团", "滴滴",
             "快手", "拼多多", "网易", "大疆", "OPPO", "vivo", "BYD", "蔚来", "理想"}
    for k in known:
        if k in name:
            return "软件大厂" if k not in {"华为", "大疆", "OPPO", "vivo", "BYD", "蔚来", "理想"} else "硬件大厂"
    return "其他公司"


def is_big_company(company_name: str) -> bool:
    """检查是否为大厂"""
    if not company_name or not company_name.strip():
        return False
    name = company_name.strip()
    for n in BIG_COMPANY_NAMES:
        if n.lower() in name.lower() or name.lower() in n.lower():
            return True
    known_short = {"字节", "腾讯", "阿里", "百度", "华为", "小米", "京东", "美团", "滴滴",
                   "快手", "拼多多", "网易", "大疆", "OPPO", "vivo", "BYD", "蔚来", "理想",
                   "B站", "360", "联想"}
    for k in known_short:
        if k in name:
            return True
    return False

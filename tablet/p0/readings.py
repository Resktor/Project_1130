"""Keep words and names together when rendering the fixed bilingual prompts."""
import re

# Punctuation and word boundaries affect both prosody and pronunciation in Kokoro.
# Use the bundled phoneme inventory, including its compact symbols for compound finals.
READINGS = {
    "重说": "ㄔ中2ㄕ我1", "重音": "ㄓ中4阴1", "重读": "ㄓ中4ㄉㄨ2",
    "看重": "ㄎㄢ4ㄓ中4", "目的地": "ㄇㄨ4ㄉㄧ4ㄉㄧ4", "时间差": "ㄕ十2ㄐ言1ㄔㄚ1",
    "行李": "ㄒ应2ㄌㄧ5", "行程": "ㄒ应2ㄔㄥ2", "举行": "ㄐㄩ3ㄒ应2",
    "角色": "ㄐ月2ㄙㄜ4", "偏好": "ㄆ言1ㄏㄠ4", "空": "ㄎ中4",
    "填空": "ㄊ言2ㄎ中4", "悟空": "ㄨ4ㄎ中1", "当": "ㄉㄤ1",
    "哪里": "ㄋㄚ2ㄌㄧ3", "哪个": "ㄋㄚ3ㄍㄜ4", "教室": "ㄐ要4ㄕ十4",
    "一起来": "ㄧ4ㄑㄧ3ㄌㄞ2", "一句": "ㄧ2ㄐㄩ4", "一回": "ㄧ4ㄏ为2",
    "一节": "ㄧ4ㄐㄝ2", "一次": "ㄧ2ㄘㄭ4",
    "一空": "ㄧ2ㄎ中4", "那一面": "ㄋㄚ4ㄧ2ㄇ言4", "哪一方面": "ㄋㄚ3ㄧ4ㄈㄤ1ㄇ言4",
    "地标": "ㄉㄧ4ㄅ要1", "多长": "ㄉ我1ㄔㄤ2", "计划": "ㄐㄧ4ㄏ穵4",
    "重读词": "ㄓ中4ㄉㄨ2ㄘㄭ2", "差值": "ㄔㄚ1ㄓ十2", "相差": "ㄒ阳1ㄔㄚ1",
    "填写": "ㄊ言2ㄒㄝ3",
    "一条": "ㄧ4ㄊ要2", "同一个": "ㄊ中2ㄧ2ㄍㄜ5", "有把握": "又2ㄅㄚ3我4",
    "一点": "ㄧ4ㄉ言3", "一两句": "ㄧ4ㄌ阳3ㄐㄩ4", "不适合": "ㄅㄨ2ㄕ十4ㄏㄜ2",
    "图书馆": "ㄊㄨ2ㄕㄨ1ㄍ万3", "志愿者": "ㄓ十4元4ㄓㄜ3",
    "告诉": "ㄍㄠ4ㄙㄨ5", "什么": "ㄕㄣ2ㄇㄜ5", "打招呼": "ㄉㄚ3ㄓㄠ1ㄏㄨ5",
}
GROUPS = set("""
录音 两个 英文单词 写出 故事 主题 听完 名称 最先 提到 最后 复数 形式 第二件
表格 数据 路线 台阶 承载 主要 信息 题目 草稿 社交生活 连词 动词 名词
形容词 选择 小组 顺序 合适 地方 先后 核心词汇 时态 细节 听写
咱们 我是 来练 你好 英语 例子 小例子 写清 校门 出发 说清 第一个 地标
你的 想法 已经 写好了 前面 大学生 平时 怎样 社交媒体 四个 前两个 找出 题目
讲的 第三个 看看 他们 生活 哪一方面 影响 最后 最少 最多 多少 词 先选 那一面
交往 变化 判断 正误 计划 四点半 门口 碰面 可以 想象 两位 群里 聊天 第一格
发生 第二格 交流 听写 补全 对话 第十句 提到 最后 一节 学科 名称 英文 单词
听到 这个 线索 问她 是否 方便 楼梯 向导 你要 避开 台阶 询问 可走 路线
小读者 先看 两个 有没有 讲清 原因 结尾 回答 开头 问题 复述 需求 她的 优先
考虑 记反了 方向 礼貌 纠正 主动 新生 想去 先后 顺序 依次 点击 下列 活动 理清
下午 安排 刚才 说明 广场 开始 分支 核实 改道 走法 明确 确认 友好 道别
根据 录音 阅读 社团 将在 哪间 预测 同学们 到达 最合理 准备 比较 两条 给出
准确 播放 听音辨词 表示 自信 有把握 标选 句中 承载 动作 具体 时刻 三个 需要
核心 实词 主语 动词 地点 点选 地图 坡道 位置 独立 带路 终点 现在 你是 完整
问句 问路 说清楚 突发情况 封路 回到 替代 说出 结合 推荐 理由 课文 原句 横线
填入 正确 过去式 说说 同学 下次 怎么 共同 特点 每句话 选个 标签 还是 同一个
好几次 视频 老师 第一次 哪类 故事 主题 解释 平台 为什么 哪条路 更远 改道后
多花 时间 多走 距离 带上 单位 读读 小故事 接下来 写出来 四句话 哪一句 午餐 邀请
交朋友 这次 至少 三句 讲讲 追问 这条路 多长 多远 走路 早点 除了 笔记本 平板
提醒 哪件 物品
""".split()) | set(READINGS)
PUNCTUATION = str.maketrans("，。：、！？；（）“”", ",.,,!?,,,  ")


def phonemes(line, lexicon):
    text = line.translate(PUNCTUATION)
    phones = []
    for word in re.findall(r"[a-zA-Z]+|[\u4e00-\u9fff]+|[^\s]", text):
        if word in ",.!?":
            if phones and phones[-1] in ",.!?":
                phones[-1] = word
            else:
                phones.append(word)
        elif word.isascii():
            phones.append(lexicon[word.lower()])
        else:
            while word:
                part = next((word[:n] for n in range(min(6, len(word)), 1, -1)
                             if word[:n] in GROUPS), word[0])
                value = READINGS.get(part) or lexicon.get(part)
                phones.append(value or "".join(lexicon[c] for c in part))
                word = word[len(part):]
    if phones[-1] == ",":
        phones[-1] = "."
    return " ".join(phones)

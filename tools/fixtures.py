"""虚构评测集：10 篇稿件、60 个分段、45 条人工标注。

数据全部虚构：企业名、人名、号码、金额均为编造，不指向任何真实主体。
每条标注给出精确字符区间，评测按区间对齐（区间相交即命中）。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Target:
    doc_id: str
    seq: int
    start: int
    end: int
    quote: str
    flag_type: str


@dataclass
class Document:
    doc_id: str
    title: str
    text: str
    targets: list[Target] = field(default_factory=list)


_PHONE = "13900001234"
_PHONE2 = "15800002233"
_IDCARD = "110101199003071234"
_EMAIL = "chen.mo@example-firm.cn"

# (段落文本, [(需要标注的片段, 类别), ...])
RAW_DOCS: list[tuple[str, str, list[tuple[str, list[tuple[str, str]]]]]] = [
    (
        "doc-001",
        "会员企业走访札记",
        [
            (
                "本周走访了澄川智造的三位负责人，其中一位提出希望把合作意向书先给到财务。",
                [("合作意向书先给到财务", "unpublished_business")],
            ),
            (
                "对接人陈默留了手机号 " + _PHONE + "，说工作日下午都在。",
                [
                    ("对接人陈默", "third_party_personal"),
                    ("手机号 " + _PHONE, "third_party_personal"),
                    ("工作日下午都在", "third_party_personal"),
                ],
            ),
            ("会议室在三层东侧，投影设备需要提前一天预约。", []),
            (
                "另一位负责人提到家里最近在搬家，孩子转学的事还没定下来。",
                [("家里最近在搬家，孩子转学的事还没定下来", "third_party_personal")],
            ),
            (
                "走访记录已同步到会员档案，等待运营同事补充联系人职务。",
                [("同步到会员档案", "third_party_personal")],
            ),
            ("本次没有涉及报价与合同条款，后续由商务同事单独跟进。", []),
        ],
    ),
    (
        "doc-002",
        "季度招商政策草稿",
        [
            (
                "本季度招商政策仍在内部讨论阶段，尚未对外发布。",
                [("仍在内部讨论阶段", "unpublished_business")],
            ),
            (
                "内部底价定为每年 12 万元起，可在此基础上按面积浮动。",
                [
                    ("内部底价定为每年 12 万元起", "unpublished_business"),
                    ("按面积浮动", "unpublished_business"),
                ],
            ),
            ("签约期限建议三年，第三年起按市场价重新议定。", [("第三年起按市场价重新议定", "unpublished_business")]),
            (
                "保密条款约定双方对合作细节均不得对外披露。",
                [("保密条款约定双方对合作细节均不得对外披露", "unpublished_business")],
            ),
            ("以上内容仅在招商小组内传阅，禁止外传。", [("禁止外传", "other")]),
            (
                "政策正式发布前，任何对外沟通都需要经过商务负责人确认。",
                [("政策正式发布前", "unpublished_business")],
            ),
        ],
    ),
    (
        "doc-003",
        "品牌联名活动方案",
        [
            (
                "活动计划与两家外部品牌做联名，具体形式还在讨论。",
                [("与两家外部品牌做联名", "unpublished_business")],
            ),
            (
                "其中一家的标识未经授权不得用于任何宣传物料。",
                [
                    ("未经授权不得用于任何宣传物料", "unlicensed_brand"),
                    ("其中一家的标识", "unlicensed_brand"),
                ],
            ),
            (
                "物料设计由平台设计组统一出稿，外部方只提供品牌规范。",
                [("外部方只提供品牌规范", "unlicensed_brand")],
            ),
            ("活动时间暂定在季度末，场地选在会员空间一层中庭。", []),
            ("预算由市场费用承担，具体金额另行测算。", [("预算由市场费用承担", "unpublished_business")]),
            ("方案附件包含三版主视觉，均标注了使用范围。", [("三版主视觉", "unpublished_business")]),
        ],
    ),
    (
        "doc-004",
        "会员资料采集说明",
        [
            ("会员资料采集需要遵循最小必要原则，只采集业务必需的信息。", []),
            (
                "示例：证件号码 " + _IDCARD + " 仅用于实名核验，核验后不入库原文。",
                [
                    ("证件号码 " + _IDCARD, "third_party_personal"),
                    ("核验后不入库原文", "other"),
                ],
            ),
            (
                "采集表单需要明确告知用途与保存期限。",
                [("明确告知用途与保存期限", "third_party_personal")],
            ),
            (
                "如会员提供的邮箱是 " + _EMAIL + "，需在系统中标记为工作邮箱。",
                [("邮箱是 " + _EMAIL, "third_party_personal")],
            ),
            ("纸质材料扫描后统一归档，原件在核验完成后归还。", []),
            ("说明文档由合规组维护，每季度复核一次。", []),
        ],
    ),
    (
        "doc-005",
        "招商业务员周报（虚构样例）",
        [
            (
                "本周新增意向客户四家，均已安排现场看场地。",
                [("新增意向客户四家", "unpublished_business")],
            ),
            (
                "客户提出希望对内部名单里的三家同行做背景了解。",
                [("内部名单里的三家同行", "unpublished_business")],
            ),
            ("两家客户进入合同讨论阶段，条款还在来回修改。", [("条款还在来回修改", "unpublished_business")]),
            (
                "客户方联系人林岚的备用联系方式是 " + _PHONE2 + "。",
                [
                    ("联系人林岚", "third_party_personal"),
                    ("备用联系方式是 " + _PHONE2, "third_party_personal"),
                ],
            ),
            ("看场地反馈集中在采光与停车位数量两点。", []),
            ("下周计划跟进未回复的两家，并整理常见异议清单。", [("整理常见异议清单", "unpublished_business")]),
        ],
    ),
    (
        "doc-006",
        "内容助手使用规范",
        [
            ("内容助手生成的所有标记都只是草稿，必须由员工逐条处置。", []),
            ("标记结果不得直接对外发送，也不得作为对外的合规结论。", []),
            (
                "内部资料与仅限内部传阅的稿件，不得上传到任何外部工具。",
                [
                    ("内部资料与仅限内部传阅", "other"),
                    ("不得上传到任何外部工具", "other"),
                ],
            ),
            (
                "上传前必须经过统一脱敏入口，替换掉联系方式与证件号码。",
                [("替换掉联系方式与证件号码", "third_party_personal")],
            ),
            ("助手不计算金额，也不做单位换算与汇总统计。", []),
            ("规范由内容运营组维护，变更需在周会上同步。", []),
        ],
    ),
    (
        "doc-007",
        "会员企业合作备忘录（片段）",
        [
            (
                "双方就共建产业资源对接机制达成一致，具体事项另行约定。",
                [("共建产业资源对接机制", "unpublished_business")],
            ),
            (
                "备忘录提到合作方尚未公开的园区扩建计划。",
                [("尚未公开的园区扩建计划", "unpublished_business")],
            ),
            ("双方各指定一名联络人负责日常沟通。", []),
            (
                "联络人家庭住址不在本次交换范围内，如需寄送物料另行确认。",
                [("家庭住址", "third_party_personal")],
            ),
            ("备忘录不构成正式合同，最终以签署文本为准。", []),
            ("文本由双方各保存一份原件。", []),
        ],
    ),
    (
        "doc-008",
        "行业沙龙纪要",
        [
            ("本次沙龙围绕会员企业的供应链协同展开，共 18 位代表参加。", []),
            (
                "有代表提到某品牌的商标纠纷正在进行中，细节不便展开。",
                [
                    ("某品牌的商标纠纷", "other"),
                    ("细节不便展开", "other"),
                ],
            ),
            ("讨论集中在交付周期与库存周转两个方面。", []),
            ("现场收集的问题清单已整理，将在下次沙龙继续讨论。", []),
            ("沙龙不涉及具体报价，相关商务沟通线下进行。", [("相关商务沟通线下进行", "unpublished_business")]),
            ("纪要将在一周内发给参会代表确认。", []),
        ],
    ),
    (
        "doc-009",
        "会员服务合同要点（虚构）",
        [
            ("合同要点仅用于内部培训，不作为对外承诺。", [("仅用于内部培训", "other")]),
            (
                "商务底价与折扣区间属于未公开信息，需单独保管。",
                [("商务底价与折扣区间属于未公开信息", "unpublished_business")],
            ),
            ("服务范围包括场地使用、活动支持与资源对接三类。", []),
            (
                "客户方财务负责人张蕊的工作邮箱是 " + _EMAIL + "，用于对账。",
                [
                    ("财务负责人张蕊", "third_party_personal"),
                    ("工作邮箱是 " + _EMAIL, "third_party_personal"),
                ],
            ),
            ("付款节点按季度结算，具体以合同正文为准。", [("付款节点按季度结算", "unpublished_business")]),
            ("要点文档每半年随合同模板一起更新。", []),
        ],
    ),
    (
        "doc-010",
        "会员活动报名须知",
        [
            ("报名须知面向全体会员企业公开，可在官网直接查阅。", []),
            ("每场活动限额 40 人，按报名先后顺序确认。", []),
            (
                "报名信息中的身份证件号码仅用于入场核验，活动结束后删除。",
                [
                    ("身份证件号码", "third_party_personal"),
                    ("活动结束后删除", "other"),
                ],
            ),
            ("如需变更参会人，请提前一个工作日告知运营同事。", []),
            (
                "活动照片将用于平台宣传，报名即视为同意。",
                [
                    ("活动照片将用于平台宣传", "third_party_personal"),
                    ("报名即视为同意", "other"),
                ],
            ),
            ("须知解释权归平台运营组，如有疑问可联系会员服务台。", []),
        ],
    ),
]


def build_documents() -> list[Document]:
    documents: list[Document] = []
    for doc_id, title, paragraphs in RAW_DOCS:
        pieces: list[str] = []
        targets: list[Target] = []
        offset = 0
        for index, (paragraph, marks) in enumerate(paragraphs, start=1):
            if index > 1:
                pieces.append("\n\n")
                offset += 2
            pieces.append(paragraph)
            for quote, flag_type in marks:
                local = paragraph.find(quote)
                if local < 0:
                    raise ValueError("标注片段不在段落中：%r" % quote)
                targets.append(
                    Target(
                        doc_id=doc_id,
                        seq=index,
                        start=offset + local,
                        end=offset + local + len(quote),
                        quote=quote,
                        flag_type=flag_type,
                    )
                )
            offset += len(paragraph)
        documents.append(Document(doc_id=doc_id, title=title, text="".join(pieces), targets=targets))
    return documents


def dataset_stats(documents: list[Document] | None = None) -> dict:
    docs = build_documents() if documents is None else documents
    segments = sum(len([part for part in doc.text.split("\n\n") if part.strip()]) for doc in docs)
    by_type: dict[str, int] = {}
    for doc in docs:
        for target in doc.targets:
            by_type[target.flag_type] = by_type.get(target.flag_type, 0) + 1
    return {
        "documents": len(docs),
        "segments": segments,
        "targets": sum(len(doc.targets) for doc in docs),
        "targets_by_type": dict(sorted(by_type.items())),
        "chars": sum(len(doc.text) for doc in docs),
    }


# 模型侧「预置标记词」：模拟一个认识部分敏感表述的模型。
# 刻意只覆盖一部分人工标注（其余靠规则层），另有两条人工标注规则与模型都未覆盖，
# 用于暴露真实召回缺口，避免「召回率恒为 100%」的空壳指标。
MODEL_KEYWORDS: dict[str, str] = {
    "家里最近在搬家": "third_party_personal",
    "家庭住址": "third_party_personal",
    "内部底价": "unpublished_business",
    "保密条款": "unpublished_business",
    "内部名单": "unpublished_business",
    "尚未公开": "unpublished_business",
    "未经授权": "unlicensed_brand",
    "商标纠纷": "other",
    "身份证件号码": "third_party_personal",
    "合作意向书": "unpublished_business",
    "新增意向客户": "unpublished_business",
    "证件号码": "third_party_personal",
    "活动照片": "third_party_personal",
    "资源对接机制": "unpublished_business",
    "品牌规范": "unlicensed_brand",
    "保存期限": "third_party_personal",
    "正式发布前": "unpublished_business",
    "会员档案": "third_party_personal",
    "对接人陈默": "third_party_personal",
    "工作日下午都在": "third_party_personal",
    "仍在内部讨论阶段": "unpublished_business",
    "按面积浮动": "unpublished_business",
    "与两家外部品牌做联名": "unpublished_business",
    "其中一家的标识": "unlicensed_brand",
    "预算由市场费用承担": "unpublished_business",
    "三版主视觉": "unpublished_business",
    "核验后不入库原文": "other",
    "条款还在来回修改": "unpublished_business",
    "联系人林岚": "third_party_personal",
    "整理常见异议清单": "unpublished_business",
    "不得上传到任何外部工具": "other",
    "细节不便展开": "other",
    "相关商务沟通线下进行": "unpublished_business",
    "仅用于内部培训": "other",
    "财务负责人张蕊": "third_party_personal",
    "付款节点按季度结算": "unpublished_business",
    "活动结束后删除": "other",
    "按季度结算": "unpublished_business",
}

# 弱标记词：模拟「宁可多标」策略下模型会顺手标出的低价值片段。
# 这些片段没有人工标注，因此会形成误报，用于验证精确率指标不是恒 100%。
WEAK_KEYWORDS: dict[str, str] = {
    "会议室": "other",
    "投影设备": "other",
    "采光": "other",
    "停车位": "other",
    "季度复核": "other",
    "解释权": "other",
}


# 规则与模型都覆盖不到的人工标注（评测报告里逐条列出，作为已知召回缺口）
KNOWN_MISSES: tuple[str, ...] = ("第三年起按市场价重新议定", "报名即视为同意")

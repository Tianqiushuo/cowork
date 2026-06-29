# Wiki + RAGFlow 双知识库架构升级总结

## 1. RAGFlow 知识地图（Knowledge Map）

| 指标 | 优化前 | 优化后 |
|------|--------|--------|
| 结构 | 无索引，110 个文件盲搜向量 API | 4 层知识地图：领域路由 → 关键词索引 → 标签树 → 完整文件目录 |
| 领域 | 无分类 | 5 个 Wiki 对齐领域：无线规格 / 数通 / 价格对标 / 问答 / 平台 |
| 文件覆盖 | 无映射 | 110 个文件全覆盖，含完整文件名、关键词、标签、sync_status、文件 ID |
| 文件大小 | 0 KB | knowledge-map.md 39.1 KB + file-catalog.md 29.9 KB |

## 2. 智能路由（Smart Routing）

| 指标 | 优化前 | 优化后 |
|------|--------|--------|
| 查询策略 | 永远双查（Wiki + RAGFlow），盲目调用 API | 先命中检测 → 路由决策 → 仅查询命中源 |
| API 调用 | 每次必调 1 次 RAGFlow API（~8s） | 单源命中时跳过另一源，节省 ~8s + API 调用 |
| 路由规则 | 无 | 4 种路由：Wiki only / RAGFlow only / 并行 / 都无索引 |
| 知识地图作用 | 无 | 作为 RAGFlow 查询的"预期结果列表"，API 返回后交叉验证 |

## 3. Wiki 关键词修复

| 指标 | 优化前 | 优化后 |
|------|--------|--------|
| "制造"关键词 | 缺失（9 个含"制造"内容的文件未被索引） | 已添加至 `keyword-rules.yaml` product_types，重建后覆盖 8 个 data-table |
| keyword-index/datacom.md | 187 个关键词 | 188 个关键词（新增"制造"） |
| 路由准确性 | "制造业"查询 Wiki MISS（错误） | Wiki HIT + RAGFlow HIT（正确并行查询） |

## 4. 双知识库架构

```
                    内置 Wiki (本地)                     RAGFlow (外部)
              ┌───────────────────────────┐      ┌───────────────────────────┐
              │ wiki-root/wiki/           │      │ references/               │
              │   index-dir.md (< 5 KB)   │      │   ragflow-knowledge-map.md│
              │   keyword-index/          │      │   ragflow-file-catalog.md │
              │     wireless-specs.md     │      │   ragflow-config.json     │
              │     datacom.md            │      └─────────────┬─────────────┘
              │     pricing-competition.md│                    │
              │     qa.md                 │                    │
              │     platform.md           │                    │
              │   data-tables/            │                    │
              │     recommendation-map.md │                    │
              │     *.md                  │                    │
              │   log.md, overview.md     │                    │
              └───────────┬───────────────┘                    │
                          │ 110 files via API                  │
                          └────────────────────────────────────┘
```

## 5. 查询纪律强化

| 变更 | 说明 |
|------|------|
| 来源约束 | 一切数据必须来自 Wiki/RAGFlow，禁止 AI 推理、联想、外部搜索 |
| 整行读取 | 型号参数必须整行读取，禁止跨行组合参数（防交叉污染） |
| 品牌约束 | 只推荐信锐，友商仅对标参考，不得作为推荐选项 |
| 来源标注 | 每条事实必须标注来源文件路径 |
| 结果冲突 | 双源结果不一致时标注冲突，分别呈现 |
| 都无索引 | 回复"两个知识库均无相关索引，无法回答"，不 fallback 到训练数据 |

## 6. 目录结构

```
/workspace/skills/markitdown-wiki/
├── SKILL.md                              # 总入口，任何转档/建库/查询/ingest 任务先读
├── scripts/
│   ├── convert_to_material.py            # 文件转 Markdown
│   ├── mirror_raw_to_data_tables.py      # raw → data-tables 镜像
│   ├── build_keyword_index.py            # Wiki 关键词索引生成
│   ├── build_ragflow_map.py              # RAGFlow 知识地图生成（NEW）
│   ├── keyword-rules.yaml                # Wiki 关键词提取规则（已加"制造"）
│   └── ragflow-rules.yaml                # RAGFlow 领域分类规则（NEW）
├── references/
│   ├── ragflow-config.json               # RAGFlow 连接配置
│   ├── ragflow-knowledge-map.md          # RAGFlow 知识地图（NEW, 39.1 KB）
│   ├── ragflow-file-catalog.md           # RAGFlow 完整文件目录（NEW, 29.9 KB）
│   └── workflows/
│       └── query.md                      # 查询协议（已改为智能路由）
└── wiki-root/
    ├── raw/                              # 不可变源文件
    ├── wiki/
    │   ├── index-dir.md                  # 分层目录入口（< 5 KB）
    │   ├── keyword-index.md              # 分片路由器
    │   ├── keyword-index/                # 5 个领域分片（NEW 架构）
    │   │   ├── wireless-specs.md
    │   │   ├── datacom.md               # 188 关键词（含"制造"）
    │   │   ├── pricing-competition.md
    │   │   ├── qa.md
    │   │   └── platform.md
    │   ├── data-tables/
    │   │   ├── xinrui-product-recommendation-map.md   # 场景推荐映射
    │   │   └── *.md                     # 所有 data-tables
    │   ├── sources/                      # 导航页
    │   ├── index.md                      # 内容目录
    │   ├── log.md                        # 操作日志
    │   └── overview.md                   # 总览
    └── SCHEMA.md                         # wiki 操作协议
```

## 总体效果

| 指标 | 优化前 | 优化后 |
|------|--------|--------|
| 查询策略 | 永久双查 | 智能路由，按需查询 |
| 单次查询 token | ~80-150K | ~30-60K（单源命中时） |
| RAGFlow API 调用 | 每次必调 | 仅 RAGFlow 命中时调用 |
| RAGFlow 可查文件 | 盲搜 | 知识地图预检，定向检索 |
| Wiki 场景查询 | 6-8 步 | 2-3 步 |
| Wiki 型号查询 | 加载全量 389 KB | 加载 1 个分片（50-166 KB） |
| "制造"查询路由 | Wiki MISS（缺陷） | Wiki HIT + RAGFlow HIT |
| 拒绝回答 | 偶尔 fallback 到训练数据 | 严格拒绝，回复"两个知识库均无索引" |

---

## 完整查询流程图

```
                          ┌─────────────────────────────────┐
                          │       用户提问 (Query)          │
                          └──────────────┬──────────────────┘
                                         │
                    ╔═════════════════════▼═════════════════════╗
                    ║    Step 0: 命中检测与路由决策              ║
                    ╚═══════════┬═══════════════┬═══════════════╝
                                │               │
              ┌─────────────────▼─┐   ┌────────▼────────────────┐
              │ Step 0.1: Wiki    │   │ Step 0.2: RAGFlow       │
              │ 命中检测          │   │ 命中检测                 │
              │                   │   │                          │
              │ ①读 index-dir.md │   │ ①读 ragflow-knowledge-   │
              │   定位领域        │   │   map.md 领域路由        │
              │ ②场景查询:读     │   │ ②搜索知识地图关键词索引  │
              │   推荐映射表      │   │ ③记录预期文件名          │
              │ ③型号查询:搜索   │   │   + sync_status          │
              │   keyword-index   │   │                          │
              │   分片            │   │ 命中→标记 HIT            │
              │                  │   │ 未命中→标记 MISS         │
              │ 命中→标记 HIT    │   │                          │
              │ 未命中→标记 MISS │   │                          │
              └────────┬─────────┘   └─────────┬────────────────┘
                       │                       │
              ╔════════▼═══════════════════════▼═════════════════╗
              ║    Step 0.3: 路由决策                              ║
              ║                                                    ║
              ║  Wiki  │ RAGFlow → 执行                             ║
              ║  ──────┼──────────┼────────────────────────────   ║
              ║  ✅    │ ❌       → 仅查询 Wiki                     ║
              ║  ❌    │ ✅       → 仅查询 RAGFlow                  ║
              ║  ✅    │ ✅       → 并行查询 Wiki + RAGFlow         ║
              ║  ❌    │ ❌       → 回复"两个知识库均无索引"         ║
              ╚═════════════════════┬══════════════════════════════╝
                                    │
                  ┌─────────────────┼─────────────────┐
                  │                 │                 │
    ┌─────────────▼─────┐ ┌────────▼───────┐ ┌───────▼───────────────┐
    │  Wiki 查询路径     │ │ RAGFlow 查询    │ │ 并行查询              │
    │  (Wiki HIT)       │ │ 路径           │ │ (都 HIT)              │
    └────┬──────────────┘ │ (RAGFlow HIT)  │ └──┬──────────┬─────────┘
         │                └──┬─────────────┘    │          │
    ┌────▼────┐          ┌───▼──────┐       ┌──▼──┐    ┌──▼──────┐
    │读推荐   │          │读        │       │Wiki │    │RAGFlow  │
    │映射表/  │          │ragflow   │       │查询 │    │查询     │
    │keyword  │          │config    │       │     │    │         │
    │index    │          │          │       └─────┘    └────┬─────┘
    └────┬────┘          └───┬──────┘                      │
         │              ┌────▼──────┐                ┌─────▼─────┐
         │              │POST 请求  │                │ 交叉验证  │
         │              │到RAGFlow  │                │ API 返回  │
         │              │API        │                │ vs 地图   │
         │              └────┬──────┘                │ 预期结果  │
         │              ┌────▼──────┐                └───────────┘
         │              │解析结果:  │
         │              │chunks /  │
         │              │docs /    │
         │              │attachments│
         │              └────┬──────┘
         │              ┌────▼──────┐
         │              │交叉验证:  │
         │              │API 返回   │
         │              │vs 地图    │
         │              │预期文件   │
         │              └────┬──────┘
         │                   │
         └───────────────────┼───────────────────┐
                             │                   │
              ╔══════════════▼═══════════════════▼═══════════════╗
              ║    Step 2: 整合答案                                ║
              ║                                                    ║
              ║  • 直接回答问题                                   ║
              ║  • 每条事实标注来源文件路径                        ║
              ║  • 单源查询 → 标注"仅查询了 [Wiki/RAGFlow]"        ║
              ║  • 双源查询 → 合并结果，标注每条信息来源            ║
              ║  • 结果冲突 → 标注冲突并分别呈现                   ║
              ║  • RAGFlow 无片段 → 说明"有索引但未提取可检索文本"  ║
              ╚═══════════════════════┬═══════════════════════════╝
                                      │
                    ╔═════════════════▼═══════════════════════════╗
                    ║    数据验证                                   ║
                    ║                                               ║
                    ║  ✅ 数据在 Wiki/RAGFlow 中有原文依据           ║
                    ║  ✅ 型号参数来自完整行（防交叉污染）            ║
                    ║  ✅ 推荐信锐，友商仅对标                        ║
                    ║  ✅ 无 AI 推理、联想、外部搜索                  ║
                    ║  ✅ 来源路径完整标注                            ║
                    ╚═══════════════════════┬═══════════════════╝
                                            │
                          ┌─────────────────▼─────────────────┐
                          │ 是否值得保留为 Wiki 页面?          │
                          │ → 是: 建 wiki 页面, 更新 index/log│
                          │ → 否: 直接返回                     │
                          └───────────────────────────────────┘
```

## 查询路径对比

| 查询类型 | 路由结果 | 访问文件序列 | 数据加载量 | 步数 |
|---------|---------|-------------|-----------|------|
| **场景推荐**<br>"WiFi 7 高密 AP" | Wiki ✅ + RAGFlow ✅ | index-dir.md → recommendation-map.md → data-table → ragflow-knowledge-map.md → RAGFlow API | ~25 KB + API | 并行 3-4 |
| **型号对标**<br>"NAP-5737 对标华为" | Wiki ✅ + RAGFlow ❌ | index-dir.md → keyword-index/pricing-competition.md → gongshoudao-huawei-wireless.md | ~200 KB | Wiki only 5-7 |
| **数通交换机**<br>"NS5320 参数" | Wiki ❌ + RAGFlow ✅ | ragflow-knowledge-map.md → RAGFlow API | ~40 KB + API | RAGFlow only 3-4 |
| **制造业 AP**<br>"制造业车间用什么" | Wiki ✅ + RAGFlow ✅ | index-dir.md → keyword-index/datacom.md → industrial-gateway.md → ragflow-knowledge-map.md → RAGFlow API | ~30 KB + API | 并行 4-5 |
| **未知领域**<br>"LoRa 网关" | Wiki ❌ + RAGFlow ❌ | index-dir.md + ragflow-knowledge-map.md（命中检测即可） | ~5 KB | 2 步拒绝 |

## 7. 索引存储结构

### 7.1 Wiki 索引（本地文件系统）

Wiki 索引采用 **3 级级联路由** 结构，全部以 Markdown 文件存储在 skill 目录内：

```
wiki-root/wiki/
├── index-dir.md                    # Level 0: 领域路由器（< 5 KB）
│                                   #   5 个领域 → 对应 keyword-index 分片
│                                   #   查询入口，每次必读
│
├── keyword-index.md                # 分片路由器（冗余索引，指向 keyword-index/ 子目录）
│
├── keyword-index/                  # Level 1: 关键词索引分片（5 个领域 shard）
│   ├── wireless-specs.md           #   385 关键词，758 行，24 个 data-table
│   ├── datacom.md                  #   188 关键词，482 行，34 个 data-table（含"制造"）
│   ├── pricing-competition.md      #   850 关键词，1020 行，8 个 data-table
│   ├── qa.md                       #    24 关键词，63 行，1 个 data-table
│   └── platform.md                 #   169 关键词，374 行，9 个 data-table
│                                   #   每个词条标注：关键词 → 文件/区块/行号
│
├── data-tables/                    # Level 2: 事实数据表（76 个文件）
│   ├── recommendation-map.md       #   场景→型号推荐映射表（场景查询入口）
│   ├── xinrui-product-*.md         #   信锐产品线规格表
│   ├── gongshoudao-*.md            #   功守道价格对标表
│   ├── industrial-gateway.md       #   工业网关参数
│   └── ...                         #   所有参数/价格/认证/资质原始数据
│
├── sources/                        # 源文件导航页（按品牌/产品分组）
├── index.md                        # 内容目录（完整文件清单）
├── log.md                          # 操作日志
└── overview.md                     # 总览
```

**查询加载策略**：
- 场景查询：`index-dir.md` → `data-tables/recommendation-map.md` → 目标 data-table
- 型号查询：`index-dir.md` → `keyword-index/{domain}.md` → 目标 data-table
- 每次仅加载命中的分片（50-166 KB），避免全量 389 KB 加载

**关键词规则**：`scripts/keyword-rules.yaml` 定义提取规则（型号正则、品牌关键词、产品类型等），含"制造"等产品类型关键词。

### 7.2 RAGFlow 索引（外部 API + 本地地图）

RAGFlow 索引分为 **本地知识地图** + **外部向量库** 两部分：

```
references/
├── ragflow-config.json             # 连接配置：base_url, dataset_id, API key
│                                   #   base_url: https://filebase.sundray.com
│                                   #   POST /sf/api/search/attachments
│
├── ragflow-knowledge-map.md        # Level 0: 知识地图（39.1 KB）
│                                   #   4 层结构：
│                                   #   ① 领域路由表（5 领域，对应 Wiki domain）
│                                   #   ② 关键词→文件映射（按领域分组）
│                                   #   ③ 标签树（15 个已标记文件，28 个唯一标签）
│                                   #   ④ 使用说明
│                                   #   作用：查询前置路由 + API 返回交叉验证
│
├── ragflow-file-catalog.md         # Level 1: 完整文件目录（29.9 KB）
│                                   #   110 个文件全 listing：
│                                   #   file_name, oss_path, file_id, sync_status,
│                                   #   chunk_count, domain, 标签
│                                   #   维护用，查询时不加载
│
└── workflows/
    └── query.md                    # 查询协议（智能路由流程）
```

**RAGFlow 外部向量库状态**：
- 总文件：110 个
- 已索引（sync_status=1 且有文本内容）：15 个（14%）
- 未索引（sync_status=0）：93 个
- 假阳性（sync_status=1 但无文本内容）：2 个（图片 PPTX + XLSX）
- 按格式：PDF 100% 索引，DOCX 2%，DOC 0%，XLSX 33%，PPTX 100%（但图片型不可用）

**领域分类规则**：`scripts/ragflow-rules.yaml` 定义 RAGFlow 文件的领域分类正则规则，与 Wiki 5 个 domain 对齐。

**查询加载策略**：
- 命中检测：读 `ragflow-knowledge-map.md` 领域路由 → 搜索关键词索引 → 记录预期文件列表
- API 调用：仅当知识地图命中时调用 RAGFlow API
- 交叉验证：API 返回文件 vs 知识地图预期文件，匹配则提高置信度

### 7.3 双索引对比

| 维度 | Wiki | RAGFlow |
|------|------|---------|
| 存储位置 | 本地 Markdown 文件 | 外部 HTTP API + 本地知识地图 |
| 索引格式 | 3 级级联（目录→关键词→数据表） | 4 层地图（领域→关键词→标签→目录） |
| 总文件数 | 76 个 data-tables | 110 个（15 个可检索） |
| 关键词总数 | 1616（5 个分片） | 按领域分组，从文件名提取 |
| 查询延迟 | 本地文件读取（< 1s） | API 调用（~8s） |
| 更新方式 | `build_keyword_index.py` 重建 | `build_ragflow_map.py` + API 同步 |
| 规则文件 | `scripts/keyword-rules.yaml` | `scripts/ragflow-rules.yaml` |
| 数据可靠性 | 100%（手动维护） | 14%（仅 15/110 有文本索引） |

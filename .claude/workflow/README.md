# 规格目录（Workflow）

本目录存放规格驱动开发（SDD）的分层产物，**随 Git 提交**。

```
.claude/workflow/
├── constitution.md            # L0 常驻原则（≤60 行，经 CLAUDE.md @import 常驻）
├── current                    # 一行纯文本，指向当前规格：003-user-auth
└── specs/
    └── 003-user-auth/
        ├── spec.md            # L1 需求   —— EARS + GWT + NFR + Out-of-Scope
        ├── architecture.md    # L2 架构   —— 组件图 + ADR 表
        ├── tasks.md           # L3 任务   —— TDD 式可勾选清单
        └── status.md          # L4 状态   —— S0..S7 阶段机 + 门禁签名
```

## 读写规则

| 层 | 谁写 | 谁读 | 怎么读 |
|---|---|---|---|
| L0 `constitution.md` | 用户 + `/wrap` 建议修订 | 全阶段 | **常驻**（体积小，≤60 行） |
| L1 `spec.md` | `/spec` | arch / tasks / impl / verify / review / ops | **按段读**，见下 |
| L2 `architecture.md` | `/arch` | tasks / impl / review | 全文 |
| L3 `tasks.md` | `/tasks` | impl | **只 grep 未勾选的第一项** |
| L4 `status.md` | 各阶段命令追加 | `/orient` | 只读它（不读 spec 全文） |

## 段锚点（spec.md 强制这 4 个 H2）

| 锚点 | 命令读取范围 |
|---|---|
| `## 1. 需求 (EARS)` | `/arch` |
| `## 2. 验收场景 (Given-When-Then)` | `/verify`、`/review` |
| `## 3. 非功能约束` | `/arch`、`/review`、`/ops` |
| `## 4. Out-of-Scope` | `/review`（查越界）、`/spec`（写） |

段锚点 + `current` 指针：恢复上下文 ≈1.5K token，比读 spec 全文（≈8K）省 5×。

## 命名

`NNN-slug`，NNN 三位递增。新建规格时同步更新 `current`。

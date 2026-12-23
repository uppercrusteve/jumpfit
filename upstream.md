# 上游与灵感来源

## 灵感条目（不是代码上游）

- 仓库：`ndragun92/gamedev-craft`
- 地址：https://github.com/ndragun92/gamedev-craft
- 记录时元数据（来自 2026-12-23 的 `radar/2026-12-23/scored.json`）：
  - tier：B；score：50.9
  - stars：304
  - license：MIT（`mit`）
  - 语言：Python
  - 描述："Practical game development skills and guidelines for AI coding agents. Lessons from building and shipping real games. Compatible with Claude Code, Codex and other AI agents."
- 关系：仅借用“游戏手感需要定量分析、关卡难度需要被讨论”这一**问题域启发**。`jumpfit` 不是其 fork、衍生作品、插件或依赖，也不冒充它的官方工具。

## 原创范围

- `jumpfit/` 下的模型、求解器、CLI、全部测试、示例和文档均为本项目原创实现。
- 未复制上游仓库的提示词、技能正文、指南文本或代码；元数据只用于理解选题背景，见上。
- 物理模型为初等运动学（匀重力、瞬时水平速度），不是对 Unity、Godot、GameMaker、Unreal 等任何商业引擎的源码移植、实测或行为兼容承诺。

## 运行时依赖

- Python 标准库；无第三方运行时依赖。
- 测试使用标准库 `unittest`；CI 中的 `actions/checkout` 与 `actions/setup-python` 是 GitHub 官方 action，与本地上游仓库无耦合。

## 许可

- 本项目：MIT，见 [LICENSE](LICENSE)。
- 灵感条目：MIT（仅记录元数据；本项目未包含其版权代码）。

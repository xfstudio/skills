# 帮助与版本更新

- [help](#help)
- [self update](#self-update)

## 跨平台执行

Skill 内容跨平台共用，只有安装路径和 Shell 语法不同。Windows 用 `install.ps1` 安装二进制及 Skill，macOS/Linux 用 `install.sh`；详细安装步骤读取发行目录中的 `douyin-open-cli-installation-guide.md`，安装脚本和发行包来自同一可信 CDN 前缀。

Windows 安装器默认把可执行文件放在 `%LOCALAPPDATA%\douyin-open-cli\bin`，Skill 放在 `%USERPROFILE%\.agents\skills\douyin-open-cli`。按宿主 Agent 的约定用 `-SkillsDir` 指定位置；Codex 专用目录可为 `$HOME\.codex\skills`，设置了 `CODEX_HOME` 时用其下的 `skills`。不要把一个 Agent 的目录当作所有 Agent 的固定目录。

`-AddToPath` 是可选的用户级 PATH 更新，不需要管理员权限，也不改系统 PATH。安装后其他终端及 Agent 可能需要重启。没有 PATH 时，PowerShell 用 `&` 调用真实完整路径；当前目录中的文件使用 `& .\douyin-open-cli.exe`。

```powershell
& "$env:LOCALAPPDATA\douyin-open-cli\bin\douyin-open-cli.exe" --help
douyin-open-cli video text --data '{"item_id":"123"}' --dry-run
douyin-open-cli video text --data '@C:\Users\demo\request.json' --dry-run
```

PowerShell 示例优先单行；需要换行时使用反引号，而不是 Bash 的 `\`。环境变量用 `$env:NAME`；文件路径含空格时加引号。`--data @FILE` 文件使用无 BOM 的 UTF-8，尤其注意 Windows PowerShell 5.1 的 `Set-Content -Encoding UTF8` 会写 BOM。需要由 Agent 生成 JSON 文件时可用：

```powershell
$json = @{ item_id = '123' } | ConvertTo-Json -Depth 20
[IO.File]::WriteAllText((Join-Path $PWD 'request.json'), $json, [Text.UTF8Encoding]::new($false))
```

这些示例不代表写入授权。实际写入操作仍需按所属任务文件核对目标并取得用户确认。

## help

查看命令帮助。

```sh
douyin-open-cli --help
douyin-open-cli help
douyin-open-cli help video text
douyin-open-cli video text --help
```

`help [命令路径...]` 接受任意层级的命令和子命令，用于查看当前安装真实的参数、默认值和用法，不执行业务请求。根命令 `--version` 显示版本；分组的 help 列出其子命令。

用户统一使用 douyin-open-cli，不把开发二进制名称当作安装版命令。Skill 与 help 不一致时，以本次实际安装的 help 为准并说明版本差异，不臆造命令。

执行一个任务时固定 CLI 路径，按当前 help 和返回判断，不用旧 Skill 猜命令。完整请求字段直接读取 [Skill 命令索引](../SKILL.md) 指向的对应命令章节，与用法和结果处理在同一个 Markdown 文件中。判断重登只比较本次必要 scope，不要求每次查询都重新申请全量权限。

## self update

检查和更新版本。

```sh
douyin-open-cli --version
douyin-open-cli self update --check
douyin-open-cli self update
```

| 参数 | 用途 |
| --- | --- |
| `--check` | 只查询 Passport 版本接口，返回当前版本、最新版本和 update_available，不替换文件 |
| `--output` | 默认 json，仅支持 json |

不带 check 时更新安装脚本管理的 CLI 和 Skill；开发二进制、改名安装或缺安装记录时使用安装脚本重装，不覆盖用户自行维护的 Skill。校验或版本检查失败要报告，不绕过校验。

Windows 暂不支持 `self update`；重新下载可信 CDN 的 `install.ps1` 后以 `-Force` 更新已管理的二进制与 Skill，沿用首次安装的 `-BinDir`、`-SkillsDir`。手动 ZIP 安装没有安装记录，需要重新下载 ZIP 或选择一个空目录由脚本安装，不绕过现有文件保护。

普通命令每 24 小时检测一次版本；有新版时，macOS/Linux 先尝试升级二进制和 Skill，再由新版执行原命令。可修复的安装失败会刷新版本元数据、清理临时下载并重试一次；仍失败则提示手动升级，旧版继续执行业务。升级等待、失败原因和手动提示在 stderr，stdout 仍为业务结果。Agent 根据最终业务 JSON 判断成功与否，不把升级警告当作业务失败，不因此重新授权或重复写入。新版一旦启动，不因其业务或输出错误回退重跑。Windows 尚不支持自升级，提示按上面的 PowerShell 流程更新，同时继续执行旧版命令。未受安装器管理的发行版需手动重新安装；开发构建不检查。

help 和版本查询不访问网络；`self update --check` 只报告版本。最新版本从 `https://open.douyin.com/api/douyin/v1/cli/version/` 获取，CDN 只用于下载签名发行包。离线或自动升级失败不阻止业务命令；已经检测到的新版本不会因断网被忘记。显式 `self update` 的失败仍按错误报告。`DOUYIN_OPEN_CLI_NO_UPDATE_CHECK` 不再关闭检测。发行包来源默认 https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/，更新沿用安装记录中的 HTTPS 地址。

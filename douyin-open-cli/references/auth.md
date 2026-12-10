# 认证与账号

- [auth login](#auth-login)
- [auth status](#auth-status)
- [auth logout](#auth-logout)

## auth login

扫码登录。

```sh
douyin-open-cli auth login
douyin-open-cli auth login --begin
douyin-open-cli auth login --complete
```

人类终端直接登录会等待扫码；Agent 使用非阻塞的 begin / complete。macOS 不会自动打开图片窗口，可扫描终端二维码或手动打开输出的 PNG。已保存的有效票据覆盖默认全部 scope 时直接成功，不重新请码；正常登录申请全部默认 scope，不让用户提供应用、设备或授权范围参数。复用已有有效票据时无需展示二维码或要求扫码确认。

发码、轮询和刷新 token 自动携带 PC 设备 SDK 通参：`did` 映射为表单的 `device_id`，`iid`、`os` 也在表单中。业务 `aid` 保留原名和位置；query 的 `version_code` 使用配置的 CLI 版本。新增 query 只保留 `package`（来自 SDK 的 `app_package`）、`app_version`、`device_platform`、`os_version`、`app_language`、`device_model`、`sdk_version`、`device_type`、`channel`，保留空值和 `"0"`。`channel` 和 `app_channel` 在每次请求组装时共用一次安装渠道读取，缺失或非法时两项均为 `cli`，不沿用设备快照中的旧渠道值。Passport query 还携带 `agent_sandbox`、`save_type` 和 `app_channel`；`agent_sandbox=0` 仅表示未识别到已知沙箱标志，`save_type` 表示 Keychain、文件或 Windows 注册表等配置后端，不表示凭据一定保存成功。设备注册、query 和 UA 的 `app_language` 均为 `CN`。`device_model` 和 `device_type` 都取 SDK 的 `device_model`，例如 `Mac16,8`。账号接口使用 `User-Agent: aweme_cli ${package} ${app_version} (${device_platform} ${os_version} ${app_language} ${device_model} ${sdk_version})`。

这四个账号接口会同步等待 PC 设备 SDK 返回有效 DID 和 IID，采集失败则返回 `AUTH_DEVICE_UNAVAILABLE`。等待受命令取消和续轮询时的二维码有效期约束；续期的请求超时从采集完成后开始计算。PC 设备 SDK 当前不支持 Linux arm64；已有有效 Access Token 时，仍可调用不依赖这四个账号接口的业务接口。续轮询时，旧记录未保存设备身份或当前 DID/IID 已变化，使用 `auth login --begin --force` 重新发码；已有设备身份但暂时采集失败，恢复后可在二维码过期前再次 `--complete`。

SDK 初始化使用 `devicepc.ForceNetwork`，有缓存时也执行设备采集和网络注册；允许携带已有 DID/IID，最终身份由服务端决定。`os_version` 直接使用 SDK 返回值。该策略绕过原生缓存快路，SDK 缓存缺字段的问题仍然存在。

刷新仅在 access token 过期且 refresh token 可用时采集设备信息；同一请求已有有效快照则复用。采集失败时保留原凭据，停止本次续期和业务请求。刷新签名仍以原 refresh token 为签名内容，保存新凭据后再发送业务请求。

### 参数

| 参数 | 用途 |
| --- | --- |
| `--begin` | 发起或复用待确认流程，返回二维码及到期时间，不阻塞 |
| `--no-wait` | `--begin` 的别名 |
| `--complete` | 检查当前 pending 一次；与 begin/no-wait 互斥 |
| `--force` | 强制重新授权，仅确有需要时使用 |
| `--key-dir` | 可选的本地 PEM 目录；正常登录不需要，SDK 自动生成密钥 |
| `--output` | 默认 json，仅支持 json |

### 展示二维码和完成流程

首次登录、升级后的重新授权及重发二维码都遵循以下流程。以本次命令最终 JSON 的 `data.status` 判断：`--begin` 返回 `success` 表示复用已有登录态，不需要扫码；`pending` 才使用返回的 `data.qr_image_path` 和 `data.expires_at` 展示并等待。`--complete` 返回成功则按已完成授权处理。不要把升级提示、工具输出中的二维码路径或助手查看图片的结果当作用户已看到二维码。

1. pending 且能够展示图片时，在用户可见的消息正文中显示以下文案：

   请用抖音「扫一扫」扫描下方二维码，完成登录。在使用前请阅读[CLI使用说明](https://lf3-cdn-tos.draftstatic.com/obj/ies-hotsoon-draft/microapp/86028a46-aa98-44d8-96eb-7b6add11cbe9.html)并知悉可能风险，完成后回复「已确认」，我会核对登录结果。

2. 紧接着展示本次 `data.qr_image_path` 的 PNG，必须嵌入在发给用户的同一条消息正文中。支持本地图片的宿主使用 Markdown 图片语法：依次拼接 `![抖音登录二维码]`、`(`、本次返回的真实绝对路径和 `)`；不要包含代码标记或放进代码块。Windows 路径使用正斜杠。有效期只依据本次 `expires_at`，不猜测时间。
3. 如果宿主不能渲染本地文件，使用宿主提供的私有附件或产物通道展示同一张 PNG，不上传到公开或不受信任的外部服务。图片无法提供时，如返回了 `verification_url`，向发起登录的用户提供本次链接并明确说明二维码未能展示；也可提供真实本地路径供同机用户打开。没有可用图片或链接时说明无法展示，不声称“下方有二维码”。不要为了图片展示问题新建授权；仅调用查看图片工具、输出路径或说“扫描上面”不算展示。
4. 展示图片或提供兜底链接后，等待用户回复“已确认”，再按返回的 `retry_after_seconds` 串行调用同一可执行文件的 complete，不能并发轮询。仍 pending 时保留原流程，不重复请码、不删除有效二维码。
5. 只有确认登录成功后才说明登录成功，pending 不算成功；成功后二维码可能已清理，不再引用旧路径。

若测试脚本已管理等待，只展示脚本返回的同一张二维码，由原脚本继续轮询，不额外运行 complete。二维码是短期授权信息，只向发起登录的用户展示，不公开传播。

Windows PowerShell 使用同一命令和流程。人类终端可用 `Start-Process` 打开返回的 PNG；Agent 仍须按上面的规则直接展示二维码，不能把打开图片当作已经扫码或登录完成：

```powershell
$login = douyin-open-cli auth login --begin | ConvertFrom-Json
if ($login.data.qr_image_path) { Start-Process -FilePath $login.data.qr_image_path }
# 用户完成扫码后，只检查原 pending：
douyin-open-cli auth login --complete
```

登录失败检查错误和 LogID；需要判断是否缺票据、过期或缺当前任务 scope 时使用 [auth status](#auth-status)，不因任意 API 错误自动重新登录。一个任务固定使用同一可执行文件、系统用户及凭据环境。不要输出 token 或密钥。

业务命令在发送每个已授权请求前检查本地 Access Token。过期时尝试一次续期，保存新令牌后再发请求。续期凭据缺失或失效时返回 `AUTH_REQUIRED`，此时才需重新扫码。`AUTH_REFRESH_FAILED` 表示本次续期未完成，当前请求未发送；网络或服务故障可稍后重试，凭据保存或配置问题先按错误提示处理。多步命令出错时，先核对前面步骤的结果。

## auth status

查看登录状态。

```sh
douyin-open-cli auth status
```

只检查本地正式票据和权限元数据，不发起授权或续期。参数只有 `--output`，默认 json，仅支持 json。

### 返回及处理

| 字段或原因 | 含义与下一步 |
| --- | --- |
| `logged_in` / `credential_status` | 是否有有效正式票据；刚扫码但无票据时，先检查原 pending |
| `open_id` | 本地票据保存的用户 OpenID；票据过期仍可显示，旧票据未保存时省略 |
| `expires_at` / `token_expired` | 本地 Access Token 已过期。若已覆盖本次任务的 scope，先由业务命令尝试续期，再决定是否需要扫码 |
| `credentials_missing` / `token_missing` | 当前路径和用户环境没有正式票据，不代表其它安装也未登录 |
| `scope_insufficient` / `missing_scopes` | 登录可能仍有效；只在本次任务确实缺必要 scope 时重新授权 |
| `scope_metadata_missing` | 旧记录无法证明请求范围，解释后重新授权 |
| `reauthorization_required` / `required_scopes` | 相对于当前 CLI 全部默认范围计算，不是每个接口都需要重登 |
| `requested_scopes` | 曾申请的范围，不证明服务端实际授予 |

有效票据覆盖本次接口所需 scope 时直接继续，不因新增无关权限要求重新登录。旧版缺少诊断字段时结合票据有效期和当前任务范围判断，不能把缺字段当未登录。

“刚登录又要求登录”先比较 CLI 路径、版本内置身份、系统用户/容器及凭据可读性，不先 logout、清空凭据或更换密钥。需要登录时使用 [auth login](#auth-login) 的同一 pending 流程。

macOS SDK 使用 Keychain，Windows 使用注册表和 DPAPI，Linux 默认使用用户文件；不显示 token 或私钥。面向用户说明状态与具体原因，不贴凭据。

沙箱禁止写入系统缓存或访问 Keychain 时，可显式指定沙箱可写的私有目录，例如 `export DOUYIN_OPEN_CLI_AUTH_DIR="$(mktemp -d "${TMPDIR:-/tmp}/douyin-open-cli-auth.XXXXXXXX")"`，然后重新执行登录。该环境变量必须是绝对路径，begin、complete、业务命令及 logout 都要使用同一个值，不要每次命令都新建目录；此存储与默认 Keychain 独立，需要重新登录。文件包含未加密的 token 和私钥，不要放进仓库或共享目录，也不要提交；临时目录可能被系统清理。

## auth logout

退出登录。

```sh
douyin-open-cli auth logout
```

删除当前本地登录态和待确认流程，有副作用，应符合用户明确的退出意图；不要把退出作为一般接口错误的排障步骤。参数只有 `--output`，默认 json，仅支持 json。

执行后按返回结果说明“已退出登录”，必要时用 [auth status](#auth-status) 检查。再次使用业务接口时通过 [auth login](#auth-login) 扫码。不要打印、备份或传播被移除的凭据。

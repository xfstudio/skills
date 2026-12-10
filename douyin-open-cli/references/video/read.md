# 作品查询与文本

- [video list](#video-list)
- [video text](#video-text)
- [video parse](#video-parse)

## 原始输入与结果约定

本文件包含各命令的用法、快捷参数、完整请求字段及结果处理。`--data` 支持 JSON、`@文件`、`-` stdin：单个 UTF-8 对象，最大 1 MiB，不允许重复键；使用真实 wire 字段名，保留嵌套结构与整数精度，不补快捷默认值。与业务字段 flags 互斥；认证配置由 CLI 管理，header/cookie/path 表是契约说明，不是原始 JSON 字段。隐藏字段及子树、隐藏枚举已排除，未隐藏不代表已获权。

`--dry-run` 只做本地预览，不证明远端成功。写入前确认真实目标及内容，再加 `--yes`；失败也检查服务端 `data`、详细错误及 LogID。超时或结果不确定不能自动重试写入。

## video list

查询自己的作品。

```sh
douyin-open-cli video list --count 10
douyin-open-cli video list --data '{"Count":10,"MaxTime":1800000000000}'
```

时间单位毫秒，范围为 `[MinTime, MaxTime)`；未设置最大时间时快捷方式用当前时间。服务端 `Cursor` 可作为下一次 `--max-time`，保留相同下界，按需串行分页。过滤后结果可能少于 Count，不等于没有登录。`--type image` 尚未确认支持，不能据此声称完成图文筛选。

原始参数不补默认值，须自行提供 Count 和 MaxTime 等必要字段。整理用户需要的作品、标题及实际 ID，不默认抓取全部作品，不公开原始用户数据。按需使用脱敏 `--debug` 查看请求和 LogID。

<!-- BEGIN GENERATED PARAMETERS video.list -->

### 命令参数

| 参数 | 类型 | 默认值 | 要求与用途 |
| --- | --- | --- | --- |
| `--output` | `string` | json | Output format (json) |
| `--dry-run` | `boolean` | false | Preview without sending |
| `--yes` | `boolean` | false | Confirm write operation |
| `--count` | `integer` | 20 | Maximum results (1-30) |
| `--min-time` | `integer` | 0 | Inclusive lower timestamp in milliseconds |
| `--max-time` | `integer` | 0 | Exclusive upper timestamp (defaults to now) |
| `--extra` | `string` | 空字符串 | Business extension |
| `--type` | `string` | 空字符串 | Media type filter |
| `--data` | `string` | 空字符串 | Complete OpenAPI parameters (JSON, @FILE or -) |
| `--debug` | `boolean` | false | Print redacted curl request |

### 完整公开请求字段

字段可用性以实际授权及接口响应为准。

`POST /dy_open_api/v1/doubao/video/publish_list/`；CLI scope：`user.video.list.info`。

#### body

| 字段路径 | 类型 | 要求 | 开放状态 | 说明 |
| --- | --- | --- | --- | --- |
| `Count` | `i32` | 必填 | 公开 | 1–30；过滤后可能少于 Count，不自动补齐 |
| `Extra` | `string` | 可选 | 公开 | 业务扩展字符串 |
| `MaxTime` | `i64` | 必填 | 公开 | 投稿发布时间上界，Unix 毫秒（ms），不包含；须大于实际下界 |
| `MinTime` | `i64` | 可选 | 公开 | 投稿发布时间下界，Unix 毫秒（ms），包含；不传或 0 表示不限制下界 |

#### header

| 字段路径 | 类型 | 要求 | 开放状态 | 说明 |
| --- | --- | --- | --- | --- |
| `content-type` | `string` | 必填 | 公开 | 固定值"application/json" |

<!-- END GENERATED PARAMETERS video.list -->

## video text

获取作品文本。

```sh
douyin-open-cli video text --video-id ID
douyin-open-cli video text --data '{"item_id":"作品ID"}'
```

快捷作品 ID 转为字符串 item_id；原始输入只接受非空字符串 item_id。返回 high_quality_text，不等于获取或发布视频文件。请求使用 POST JSON body。

如果视频搜索结果已包含可用的 `high_quality_text`，直接使用该字段，不再为同一作品重复请求；仅在确有需要且字段缺失时调用本命令。作品 ID 只能来自用户或真实查询结果，不使用上传媒体 ID 代替。接口返回 `item_id not available` 时说明当前作品不可用，保留 LogID，不对同一 ID 自动重复请求，也不猜测具体不可用原因。`video parse` 是同接口的另一条命令，不是离线解析器。

<!-- BEGIN GENERATED PARAMETERS video.text -->

### 命令参数

| 参数 | 类型 | 默认值 | 要求与用途 |
| --- | --- | --- | --- |
| `--video-id` | `integer` | - | 必填（使用字段参数时）；Positive numeric video-id；最小值 1 |
| `--data` | `string` | 空字符串 | 完整业务参数：JSON、@FILE 或 -；与字段参数互斥 |
| `--output` | `string` | json | 输出格式，只支持 json |
| `--dry-run` | `boolean` | false | 本地预览，不发送请求 |
| `--debug` | `boolean` | false | 输出脱敏 curl |
| `--yes` | `boolean` | false | 确认写操作 |

### 完整公开请求字段

字段可用性以实际授权及接口响应为准。

`POST /dy_open_api/v1/search/video/high_quality_text/`；CLI scope：`user.video.engagement.records`。

CLI 的 `--data` 和快捷字段参数均通过 body 发送 `item_id`。

#### query

| 字段路径 | 类型 | 要求 | 开放状态 | 说明 |
| --- | --- | --- | --- | --- |
| `item_id` | `string` | 必填 | 公开 | 视频id 当前 CLI 实测发送位置：body。 |

#### header

| 字段路径 | 类型 | 要求 | 开放状态 | 说明 |
| --- | --- | --- | --- | --- |
| `content-type` | `string` | 必填 | 公开 | 固定值"application/json" |

<!-- END GENERATED PARAMETERS video.text -->

## video parse

获取作品文本。

```sh
douyin-open-cli video parse --video-id ID
douyin-open-cli video parse --data '{"item_id":"作品ID"}'
```

与 video text 调用同一接口，不是下载视频或本地解析。快捷 ID 转为字符串，原始参数只接受非空字符串 item_id。请求使用 POST JSON body。

读取 high_quality_text，按实际内容回答；无文本或错误说明原因和 LogID，不猜测正文，不因参数不合法重新登录。

<!-- BEGIN GENERATED PARAMETERS video.parse -->

### 命令参数

| 参数 | 类型 | 默认值 | 要求与用途 |
| --- | --- | --- | --- |
| `--video-id` | `integer` | - | 必填（使用字段参数时）；Positive numeric video-id；最小值 1 |
| `--data` | `string` | 空字符串 | 完整业务参数：JSON、@FILE 或 -；与字段参数互斥 |
| `--output` | `string` | json | 输出格式，只支持 json |
| `--dry-run` | `boolean` | false | 本地预览，不发送请求 |
| `--debug` | `boolean` | false | 输出脱敏 curl |
| `--yes` | `boolean` | false | 确认写操作 |

### 完整公开请求字段

字段可用性以实际授权及接口响应为准。

`POST /dy_open_api/v1/search/video/high_quality_text/`；CLI scope：`user.video.engagement.records`。

CLI 的 `--data` 和快捷字段参数均通过 body 发送 `item_id`。

#### query

| 字段路径 | 类型 | 要求 | 开放状态 | 说明 |
| --- | --- | --- | --- | --- |
| `item_id` | `string` | 必填 | 公开 | 视频id 当前 CLI 实测发送位置：body。 |

#### header

| 字段路径 | 类型 | 要求 | 开放状态 | 说明 |
| --- | --- | --- | --- | --- |
| `content-type` | `string` | 必填 | 公开 | 固定值"application/json" |

<!-- END GENERATED PARAMETERS video.parse -->

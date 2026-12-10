# 收藏作品

- [user favorites](#user-favorites)

## 原始输入与结果约定

本文件包含各命令的用法、快捷参数、完整请求字段及结果处理。`--data` 支持 JSON、`@文件`、`-` stdin：单个 UTF-8 对象，最大 1 MiB，不允许重复键；使用真实 wire 字段名，保留嵌套结构与整数精度，不补快捷默认值。与业务字段 flags 互斥；认证配置由 CLI 管理，header/cookie/path 表是契约说明，不是原始 JSON 字段。隐藏字段及子树、隐藏枚举已排除，未隐藏不代表已获权。

`--dry-run` 只做本地预览，不证明远端成功。写入前确认真实目标及内容，再加 `--yes`；失败也检查服务端 `data`、详细错误及 LogID。超时或结果不确定不能自动重试写入。

## user favorites

查询收藏的作品。

```sh
douyin-open-cli user favorites --count 10
```

时间单位微秒；范围 `[MinTime, MaxTime)`，Count 范围 1-30。保持相同单位与范围串行分页。原始参数不补快捷默认值，须提供必要时间和 Count。

展示实际收藏作品，不误称点赞，不默认抓取用户全部收藏。空列表不代表未登录，错误按实际返回和 LogID 解释。

<!-- BEGIN GENERATED PARAMETERS user.favorites -->

### 命令参数

| 参数 | 类型 | 默认值 | 要求与用途 |
| --- | --- | --- | --- |
| `--count` | `integer` | 20 | count；最小值 1；最大值 30 |
| `--min-time` | `integer` | 0 | Inclusive lower timestamp；最小值 0；最大值 9223372036854775807 |
| `--max-time` | `integer` | 0 | Exclusive upper timestamp (defaults to now)；最小值 0；最大值 9223372036854775807 |
| `--extra` | `string` | 空字符串 | extra |
| `--data` | `string` | 空字符串 | 完整业务参数：JSON、@FILE 或 -；与字段参数互斥 |
| `--output` | `string` | json | 输出格式，只支持 json |
| `--dry-run` | `boolean` | false | 本地预览，不发送请求 |
| `--debug` | `boolean` | false | 输出脱敏 curl |
| `--yes` | `boolean` | false | 确认写操作 |

### 完整公开请求字段

字段可用性以实际授权及接口响应为准。

`POST /dy_open_api/v1/doubao/video/collect_list/`；CLI scope：`user.video.engagement.records`。

#### body

| 字段路径 | 类型 | 要求 | 开放状态 | 说明 |
| --- | --- | --- | --- | --- |
| `Count` | `i32` | 必填 | 公开 | 1–30；过滤后可能少于 Count，不自动补齐 |
| `Extra` | `string` | 可选 | 公开 | 业务扩展字符串，缺省保持原行为 |
| `MaxTime` | `i64` | 必填 | 公开 | 收藏行为时间上界，Unix 微秒（µs），包含；必须大于实际下界 |
| `MinTime` | `i64` | 可选 | 公开 | 收藏行为时间下界，Unix 微秒（µs），不包含；不传或传 0 表示不限制下界 |

#### header

| 字段路径 | 类型 | 要求 | 开放状态 | 说明 |
| --- | --- | --- | --- | --- |
| `content-type` | `string` | 必填 | 公开 | 固定值"application/json" |

<!-- END GENERATED PARAMETERS user.favorites -->

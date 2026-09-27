# 在线 DOI 元数据核对

`scripts/verify_doi.py` 接受 [CATALOG.md](CATALOG.md) 的记录数组或 `{"records": [...]}`，逐条向 Crossref 核对 DOI、题名、发表年份、载体类型及已提供的刊物名。只回报差异，不修改输入，不补写旧书目或 Zotero。

```sh
python3 scripts/verify_doi.py /absolute/path/records.json --limit 10
python3 scripts/verify_doi.py /absolute/path/records.json --limit 1 --output /absolute/path/new-check.json
```

默认处理输入顺序中的前 10 条，`--limit` 可设 1–50；不是自动找出前 10 条有 DOI 的记录。`omitted_by_limit` 显示限额外记录数。默认每次请求超时 10 秒，`--timeout` 只接受大于 0、至多 15 秒。请求串行，相邻请求间隔 1 秒。429 后本轮停止请求，不重试；其余已选记录标为 `skipped_rate_limit`。稍后是否再试由实际限流状态决定。

输出文件必须是新路径，父目录需已存在。脚本先以排他模式创建输出，已有文件或符号链接会在联网前被拒绝。被外部中断的运行可能留下不完整结果，应检查后另选新路径；不会自动覆盖。省略 `--output` 时只向标准输出写 JSON。退出码 0 表示本次所选记录全部确认；1 表示有差异、未完成或空输入；2 表示输入、参数或文件操作失败。0 不表示限额以外的记录已经核对。

## 结果怎么用

| status | 含义 |
|---|---|
| `confirmed` | 已提供的核对字段与本次 Crossref 返回相符；缺少输入刊物名时不核对刊物 |
| `needs_review` | 字段不符、必要字段缺失、日期口径不同或存在更新信息，需要复核 |
| `not_found_in_crossref` | Crossref 返回 404；不证明 DOI 不存在，也没有查其他登记机构 |
| `rate_limited` / `skipped_rate_limit` | 本条受到限流／后续请求已停止 |
| `transport_error` | 网络、TLS 或超时失败，未得到元数据结论 |
| `http_error` / `invalid_response` | 其他 HTTP 状态／返回内容无法作为 Crossref 文献记录解析 |
| `invalid_input` | 缺少 DOI、形状不合法或记录不是对象，未发送请求 |

题名与刊物比较仅折叠大小写、空白、HTML 展示标签和常用标点；不做模糊匹配，不把不同措辞自动视为同题。类型对应 journal → journal-article、conference → proceedings-article、preprint → posted-content；posted-content 还需返回 subtype=preprint，否则待审。作者、卷期页码不在本次核对范围。

年份只和 `published-online`、`published-print`、`published`、`issued`、`posted` 比较，不拿创建、入库或索引年份替代发表年份。若在线和印刷等日期跨年，即使输入年份匹配其中之一，也列为 `needs_review`，保留日期供选择引用版本。创建、入库、索引及接收日期有提供时保留，但不用于年份匹配。

JSON 仅保留核对字段、DOI 关系及 `update-to` / `updated-by` 中的 DOI、类型、标签、更新日期；不保存摘要、参考文献、全文链接、作者联系方式或原始返回全集。关系只保留 DOI 标识，未继续抓取关联版本；未知或非 DOI 关系可能未被纳入。更新字段缺失不等于没有更正或撤稿，输出始终标明 `retraction_status_verified: false`。`confirmed` 也不证明全文已读取、来源当前有效或文献结论可靠。

## 请求边界与官方依据

仅 GET `https://api.crossref.org/works/{encoded DOI}`，不发送整条记录或私有字段，不带身份凭据；DOI 是唯一随输入变化的请求数据。DOI 先沿用离线脚本的外形规范化，再完整 URL 编码。关闭 HTTP 重定向，不访问元数据中的 URL。返回体上限 2 MiB；错误页不写出。公开 DOI 字段中仍不应放入秘密。

- [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)：单条 DOI 查询端点。
- [Crossref 官方 API 文档](https://github.com/CrossRef/rest-api-doc)：DOI URL 编码、非 Crossref DOI 的 404 语义及日期字段。
- [Crossref 访问方式](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/)：公开 API 可不登录使用；当前脚本使用公开访问，不自动发送邮箱。

维护时可给 `verify_records(..., get=fake_http, sleep=fake_sleep)` 注入伪 HTTP；`get(url, timeout)` 返回 `(HTTP状态码, headers字典, JSON字节串)`，网络异常抛出 `URLError` / `OSError` / `HTTPException`。单测不接入真实网络。

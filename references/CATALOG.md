# 离线书目检查与 RIS 导出

`scripts/catalog.py` 只读取明确给定的 JSON 文件，不访问网络、扫描目录或调用 Zotero。检查通过仅表示元数据结构可用，不代表论文真实存在、来源正式、版本准确或全文合法。

```sh
python3 scripts/catalog.py audit /absolute/path/records.json
python3 scripts/catalog.py ris /absolute/path/records.json /absolute/path/new-export.ris
```

输入可以是记录数组，也可以是 `{"records": [...]}`。以下为格式示例，示例 DOI 不是经核验的论文标识：

```json
{
  "records": [
    {
      "id": "local-record-001",
      "title": "示例论文标题",
      "authors": [{"family": "张", "given": "三"}, "Research Group"],
      "year": "2026",
      "carrier_type": "preprint",
      "venue": "示例预印本平台",
      "doi": null,
      "official_url": "https://example.org/paper/001",
      "version": "v1",
      "pdf_path": "/absolute/path/paper.pdf"
    }
  ]
}
```

## 输入字段

必需字段为 `id`、`title`、`authors`、`year`、`carrier_type`。`id` 是本次输入中唯一、非空的本地字符串标识；`title` 是非空字符串；`year` 是四位整数或字符串。`authors` 是非空数组，每位作者可用姓名字符串或 `{"family": "姓", "given": "名"}`；`given` 可省略。单个字符串形式的 `authors` 按一个作者保留，不猜测姓名或拆分机构名。中文 `"欧阳修"` 会原样写为一条 `AU`；结构化的 `{"family": "欧阳", "given": "修"}` 则写为 `AU  - 欧阳, 修`。若要控制 Zotero 的姓、名字段，优先提供已核实的结构化姓名，并在实际导入后读回核对；本工具没有验证 Zotero 导入行为。

| carrier_type | 兼容写法 | RIS 类型 |
|---|---|---|
| `journal` | `journal_article`、`JOUR` | `JOUR` |
| `conference` | `conference_paper`、`CONF` | `CONF` |
| `preprint` | `working_paper`、`GEN` | `GEN` |

载体分类由输入提供，程序不验证期刊、会议或预印本身份。`venue`、`publisher`、`doi`、`official_url`、`volume`、`issue`、`pages` 均可省略。`version`、`pdf_path` 和其他字段保留在原输入中，工具不读取附件，也不将这些字段或任意笔记写进 RIS。

`volume` 和 `issue` 接受字符串或整数，分别写为 `VL` 和 `IS`，例如 `"volume": "12"`、`"issue": "Suppl 1"`。`pages` 接受字符串或整数；明确的数字区间 `"123-129"`、同前缀区间 `"S1–S9"` 和罗马数字区间 `"iii-xii"` 分别拆为原样的 `SP`、`EP`。不扩写缩略尾页，例如 `"123-9"` 保留 `SP  - 123` 和 `EP  - 9`。单页、文章编号 `"100804"` / `"e100804"`、不连续页码或其他未识别形式整体写为 `SP`，不强制转为数字；空值不导出。未提供的卷、期、起止页不会补猜。

DOI 可写为裸 DOI、`doi:` 前缀、`http(s)://doi.org/` 或 `http(s)://dx.doi.org/` URL。程序去除复制时带入的空白及识别出的前缀，转为小写；不猜测或删除后缀标点。解析器 URL 的路径解码一次，如 `%2F` 还原为 `/`；裸 DOI 内的百分号序列不解码。解码后含空白、控制字符或非法 UTF-8 的输入拒绝处理。含查询参数、片段、凭据、显式端口或非 DOI 解析器主机的 URL 不接受，以免把 URL 参数误作 DOI。正则检查只检查 DOI 外形，不证明 DOI 已登记或可以解析。

## 检查结果

`audit` 在标准输出写 JSON，保留原记录顺序；索引从 1 开始。结构错误和重复本地 `id` 会使 `ok` 为 `false`，退出码为 `2`；检查成功为 `0`。缺少 DOI 是提示，不阻止导出。

- `duplicate_doi_groups`：规范化后相同 DOI 的记录索引。
- `title_year_candidates`：折叠空白、大小写及 Unicode 规范等价编码后标题、年份相同，且至少一条没有有效 DOI 的候选组。例如组合重音与预组合重音按 NFC 归一后匹配；不去掉重音，不把上标或不同数学符号折成普通字符。可能包括一条有 DOI、一条无 DOI 的记录。归一只用于候选匹配，原输入与 RIS 标题不因此改写。

标题候选是逐条核对的线索，不表示组内条目彼此相同；同名组含不同作者或不同 DOI 时，分别核实缺 DOI 副本应对应哪条。不同 DOI 的正式版与预印本可能不在这两类分组中，版本关联仍按 [选文与证据](SOURCES.md#版本和书目) 核对。

这些分组供人工或后续来源核验使用，程序不合并、删除、改写或重排记录。重复 DOI 或同名年份候选不阻止导出，RIS 仍保留所有输入记录。输出 `source_authenticity_verified: false` 明示未做来源真实性核验。

## 导出边界

`ris` 先执行同一套结构检查，再以 UTF-8 写入一个新文件；遇到结构错误或已有输出路径即失败，不覆盖已有文件，不创建上级目录。成功只表示 RIS 文件已写出，不表示已导入 Zotero。输出后可用 Zotero 的文件导入功能检查条目。

RIS 只写 `TY`、`AU`、`TI`、`JO`、`PY`、可选 `VL`、`IS`、`SP`、`EP`、`PB`、`DO`、`UR`、`ER`。作者顺序、条目顺序不变；所有文本字段压平换行及控制字符，避免伪造额外 RIS 标签或条目。

`official_url` 只接受有主机名的 HTTP(S) URL，不接受用户名密码、片段、空白或控制字符。查询参数只允许常见书目标识字段：`id`、`article_id`、`articleid`、`aid`、`doi`、`pii`、`isbn`、`issn`、`pmid`、`pmcid`、`volume`、`issue`、`page`、`lang`；其他参数的 URL 整体省略，避免导出登录、会话或签名链接。路径及已解码的查询值中发现 `;jsessionid=`、`/token/` 等凭据或会话字段时，也会省略整个链接。此规则检查 URL 结构，不能识别任意伪装的秘密，也不能证明输入网址确实是官方网站或公共资源。没有可用 `official_url` 时，如有 DOI，则使用正确转义后的 DOI 链接。不要在任何书目字段中放入密码或其他机密。

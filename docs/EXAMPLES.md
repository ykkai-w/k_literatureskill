# 使用示例

以下示例根据已有阅读与试用记录重新编辑，展示问题、材料与交付之间的关系，不是未经修改的首次模型输出。真实文献列出正式来源，合成阅读卡单独说明，不为虚构材料补作者或 DOI。

## 中文选文服务于研究问题

### 任务

为中文新闻能否增加 A 股收益预测信息选择相关文献，说明阅读顺序，并给出下一项可以实施的比较。

### 经编辑的回答

① 先读张晓燕、葛慧敏（2022）。论文在控制历史收益、换手率等变量后，发现网络新闻语调与次日个股收益仍有显著关系；报刊新闻单独进入回归时显著，同时纳入网络新闻后则不显著。可借鉴媒体来源分组、新闻时间窗和无新闻样本的处理。表 3 的条件预测关系与量价模型加入文本后的样本外改善需要分别评价。

② 再读 Tetlock、Saar-Tsechansky 与 Macskassy（2008）。论文将新闻内容与企业基本面、价格反应联系起来，在收益预测前设置新闻截止时刻，并考察交易成本对策略表现的影响。阅读重点是信息何时可用，以及统计预测与投资结果怎样分别评价；美国历史样本中的成本参数需要按新市场重新确定。

③ 将 Zhou、Fan 与 Xue（2024）作为文本建模候选。FarmPredict 用文本因子与稀疏正则化从中文新闻提取收益信号，可以与情绪词典方法比较。该次阅读取得的是正式摘要，复现前需要补读时间切分、文本特征估计和基准设置。

④ 用 Gu、Kelly 与 Xiu（2020）安排评价。论文区分训练、验证和最终测试，并在年度更新中扩展训练窗口、滚动验证窗口。这里需要在同一测试样本上比较仅量价与量价加文本，直接回答文本是否带来增量。

首轮研究方案先固定股票池、新闻可用时刻、预测区间和时间切分，在同一模型族及搜索预算下比较仅量价、仅文本、量价加文本。需要拟合的文本词表、因子和预处理由训练期估计，验证期选择配置，最终测试期评价。无新闻与中性新闻分别保留，记录转载关系和媒体来源，并分别比较误差、排序表现、换手与扣费收益。这是根据阅读结果组织的方案，尚未运行实验。

### 来源与阅读范围

张晓燕、葛慧敏。新闻语调与中国股票市场收益率。经济管理学刊，2022，1（1），55—80。[期刊页面](https://ccj.pku.edu.cn/article/info?id=505400392126533)。已读相关模型和结果，重点核对表 3。

Tetlock, P. C., Saar-Tsechansky, M., and Macskassy, S. More Than Words: Quantifying Language to Measure Firms’ Fundamentals. The Journal of Finance, 2008, 63(3), 1437–1467. [DOI: 10.1111/j.1540-6261.2008.01362.x](https://doi.org/10.1111/j.1540-6261.2008.01362.x).

已读与新闻时间、收益预测和成本相关的正文及表 IV。

Zhou, Y., Fan, J., and Xue, L. How Much Can Machines Learn Finance from Chinese Text Data? Management Science, 2024, 70(12), 8962–8987. [DOI: 10.1287/mnsc.2022.01468](https://doi.org/10.1287/mnsc.2022.01468).

本例采用正式摘要确定选文用途。

Gu, S., Kelly, B., and Xiu, D. Empirical Asset Pricing via Machine Learning. The Review of Financial Studies, 2020, 33(5), 2223–2273. [DOI: 10.1093/rfs/hhaa009](https://doi.org/10.1093/rfs/hhaa009).

已读与评价设计相关的第 1.1 节、第 2.1 节及相关脚注，训练、验证和测试安排见印刷页 2232、2249。

## English citation checking

### Task and synthetic material

Revise a review paragraph claiming that text signals work only for small stocks, have been proved ineffective in another market, and are supported by all English-language studies.

The reading cards are synthetic. In study A, small-stock predictions improve significantly over a price-and-volume baseline. The large-stock estimate is also positive but is not significant; the 95% interval for the difference between the two groups is [−0.010, 0.016]. Study B reports an interval of [−0.004, 0.006], compared with a prespecified negligible-effect range of [−0.005, 0.005], and supplies no equivalence-test conclusion. Search record C contains 20 English-language hits, of which six have been read: four report support for prediction and two do not find significant effects.

### Edited replacement paragraph

Text signals improved prediction relative to the price-and-volume baseline in the small-stock group. The estimated improvement was also positive for large stocks, although it was not statistically significant. The direct comparison did not establish a difference between the groups, so these results do not locate predictive value exclusively in small stocks. In another market, the full-sample estimate did not show a significant improvement, and the reported interval did not establish that the effect lay within the prespecified negligible range. The six English-language studies read so far include both supportive findings and results without significant effects.

### Why the wording changes

A difference in statistical significance is not a significant difference between groups. Study A provides the relevant direct comparison, whose interval includes zero. Study B neither detects an improvement nor establishes equivalence under the supplied margin. The six papers in record C describe the completed reading, rather than the 20 search hits or the English-language literature as a whole.

The paragraph preserves what each card supports. These cards have no real authors, publication records or DOI identifiers.

## 版本关系与参考文献整理

### 任务

已有三条 TabPFN 记录，分别为早期预印本、ICLR 正式论文与后续 Nature 论文。判断哪些是同一工作的版本，哪些需要分别保留，暂不修改文献库。

### 经编辑的回答

早期 TabPFN 的 arXiv 记录与 ICLR 2023 论文属于同一项工作的不同版本，可建立关联，常规综述以正式会议版为主引用。预印本的首版题名与后续版本不同，已有附件和笔记应保留实际阅读版本。arXiv 的 DOI 不应填为会议 DOI；正式会议记录可直接使用官方入口。

2025 年 Nature 论文把 ICLR 2023 研究列为前序工作，并扩展了回归、类别数据和缺失值处理等能力，应作为后续研究独立保留。DOI 中的年份片段不能替代出版年份，也不宜用后续论文的书目信息覆盖早期论文。若引用早期版本特有的样本数量、速度或页码，应回到该版本核对。

### 正式入口

Hollmann, N., Müller, S., Eggensperger, K., and Hutter, F. TabPFN: A Transformer That Solves Small Tabular Classification Problems in a Second. The Eleventh International Conference on Learning Representations, 2023. [Official paper](https://openreview.net/forum?id=cp5PvcI6w8_).

Hollmann, N., Müller, S., Purucker, L., Krishnakumar, A., Körfer, M., Hoo, S. B., Schirrmeister, R. T., and Hutter, F. Accurate predictions on small data with a tabular foundation model. Nature, 2025, 637(8045), 319–326. [DOI: 10.1038/s41586-024-08328-6](https://doi.org/10.1038/s41586-024-08328-6).

版本判断采用 [arXiv 版本历史](https://arxiv.org/abs/2207.01848)、[ICLR 正式页面](https://iclr.cc/virtual/2023/poster/12113)以及 Nature 正文的前序研究说明。本例核对版本关系与选文用途，不是对两项研究的完整效果复现。

## 从阅读到自己的研究

上述示例分别交付阅读顺序、可替换段落和版本整理建议。需要进一步借鉴方法时，可以要求模型说明论文实际采用的设计、自己任务的不同之处，以及据此应怎样安排下一项比较。已有阅读卡和原文位置可以继续使用，新的研究结果仍需由相应实验产生。

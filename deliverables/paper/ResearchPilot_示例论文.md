# Wine 数据集上小样本与 MCAR 特征缺失的实测比较：逻辑回归、随机森林及两种插补流程

## Abstract

本研究在 Wine 数据集上完成了两种分类器、两种插补方法、两档训练比例、三档 MCAR 缺失率和三个随机种子的72次实测，形成24组描述性汇总。每个种子使用固定的25%分层留出测试集，预处理仅在训练子集拟合。所有流程的平均准确率均随缺失率增加而下降，但增加训练样本或改用 KNN 插补并不总能改善结果。40%缺失时，中位数插补逻辑回归的准确率由半训练池的0.9259降至全训练池的0.8889；全训练池改用 KNN 后为0.9407。逻辑回归各条件的平均联合拟合预测耗时为0.0159—0.0267秒，随机森林为0.1376—0.1583秒。结果说明固定流程的效果依赖样本量、缺失程度和插补选择的组合，不构成总体推断。

## Introduction

小样本分类中，增加训练数据是否能够抵消特征缺失造成的信息损失，需要在固定数据划分与预处理规则下检验。模型复杂程度也不能直接替代准确率与耗时的实测比较。本研究使用 scikit-learn 内置 Wine 数据集的178个样本、13个特征和3个类别，考察训练池缩减及完全随机缺失（MCAR）条件下的分类表现。
研究依据最终执行方案，同时纳入中位数与 KNN 插补，而非仅研究最初主题中的中位数流程。比较重点是缺失增加后的性能变化、训练规模扩大后的收益及其例外，以及联合拟合预测时间的差异。全部模型参数固定，不通过留出集选择模型或超参数；以下结论限于已完成的比较网格。

## Related work

返回文献没有直接覆盖本研究的 Wine 数据集、划分规则及固定模型组合。《Beyond Accuracy》的摘要讨论多种缺失机制下插补重建准确性、不确定性校准与耗时的权衡，但重建准确性不等于本研究的分类准确率，不能据此预判模型排序[@doi:10.1109/bigdata66926.2025.11401828]。Golchian 的论文摘要区分单次与多重插补，并讨论医疗数据稀缺及解释不确定性，其结论也不能直接迁移到本实验[@doi:10.26092/elib/6231]。
LLM-Forest 是受随机森林启发的语言模型插补集成，不是本研究的随机森林分类器对照[@doi:10.18653/v1/2025.findings-acl.361]。本次检索仅提供摘要或元数据，并非系统综述；未返回直接证据不代表相关研究不存在。本文的数值结论均来自实验记录，而非上述文献。

## Methods

实验设计与抽样。最终网格为2种模型×2种插补×2档训练比例（0.5、1.0）×3档缺失率（0、0.2、0.4）×3个种子（11、23、37）。每个种子先作25%分层留出，得到45个测试样本和133个训练池样本；同一种子的测试集在比较中复用，但不用于选择。导出代码以 SeedSequence([seed,1907]) 初始化子集随机流，逐类别打乱索引，按类别样本数乘比例向下取整，并限定至少2例且不超过该类总数，取排列前缀构成嵌套子集。半训练池实际为66例，占133例的0.49624，而非精确一半。
缺失与预处理。训练和测试预测变量均注入合成 MCAR，标签不变。代码对有限值单元以均匀随机数小于目标缺失率生成掩码，随机流包含种子、量化缺失率及常数641；不同缺失率并非要求嵌套的掩码。同种子、同缺失率的比较方法共享掩码。目标比例是生成概率，实际比例随抽样浮动。所有插补器及缩放器只在训练子集拟合。中位数流程使用 SimpleImputer(strategy='median')；KNNImputer 使用 nan_euclidean 距离、uniform 权重和 min(5,n_train) 个邻居，两者均保留全空特征且不增加缺失指示变量。
实际估计器。逻辑回归在插补后使用 StandardScaler，再以 LogisticRegression 的 lbfgs 求解器拟合，C=1、max_iter=1000、tol=0.0001、l1_ratio=0，记录的 penalty 参数为 'deprecated'，不采用类别权重。随机森林不缩放，使用100棵树、gini 准则、max_features='sqrt'、bootstrap=True、无限制树深、min_samples_split=2、min_samples_leaf=1及 n_jobs=1。分类器随机状态均取对应种子，未作超参数搜索。
指标与计时。accuracy 为45例测试集的正确分类比例，balanced accuracy 为类别召回率宏平均，macro-F1 为类别 F1 的无权平均。每个条件汇总三个种子的算术均值及样本标准差（分母为3−1），不是置信区间。CPU线程池限制为1，fit_predict_seconds 联合计时 Pipeline.fit 与 Pipeline.predict，包含插补及适用的缩放，不分别计时训练和预测。记录每次实验的联合耗时，再按种子取均值；未将其解释为重复计时中位数，也未实施显著性检验。
复现材料包含 plan.json、experiment_runner.py、reproduce.py 和 requirements-reproduce.txt。运行版本记录为 Python 3.12.3、NumPy 2.5.4、scikit-learn 1.9.1、SciPy 1.18.1、joblib 1.6.0及 threadpoolctl 3.7.0，其余依赖亦已锁定。划分、训练子集和数据指纹可用于追溯；本报告未声称完成独立复现。

## Results

72次实验全部完成，失败记录为空。无缺失时，同一模型和训练比例下两种插补的预测指标一致。逻辑回归由66例训练时的0.9778±0.0222提升到133例的0.9926±0.0128；随机森林两档训练比例均为0.9852±0.0257。这里及下文的“±”均表示跨种子样本标准差。
缺失增加时，全部八条模型—插补—训练比例组合的平均准确率均从0到20%再到40%递减。相对无缺失，20%缺失的平均准确率损失为2.96—5.19个百分点，40%时为5.19—13.33个百分点；balanced accuracy 与 macro-F1 对应均值也下降。最明显的损失出现在半训练池、KNN 插补随机森林：准确率由0.9852降至0.8519。均值趋势并不代表逐种子严格单调，例如种子37的半训练池、中位数逻辑回归在20%和40%缺失时分别为0.9111和0.9333。
扩大训练规模的收益有明确例外。40%缺失下，随机森林的中位数和 KNN 流程分别由0.8667升至0.9185、由0.8519升至0.9185；KNN 逻辑回归由0.9037升至0.9407。相反，中位数逻辑回归由0.9259降至0.8889，三个种子均下降，种子11由0.9333降至0.8667。20%缺失时，随机森林两种插补各自的平均准确率在增加样本后不变，但这不意味着逐种子结果都相同。
插补方法也不存在全面优势。20%缺失下 KNN 在各组合的平均准确率略高于中位数，但全训练池逻辑回归的种子23反而由0.9778降至0.9556。40%缺失下，半训练池改用 KNN 后逻辑回归下降2.22个百分点、随机森林下降1.48个百分点；全训练池逻辑回归则提高5.19个百分点，随机森林均值持平。后者的 KNN 标准差为0.0463，中位数为0.0257，均值相同不等于跨种子离散程度相同。
时间方面，所有对应条件的随机森林平均联合耗时均高于逻辑回归。存在缺失时，逻辑回归中位数流程约为0.0159—0.0169秒，KNN 约为0.0248—0.0267秒。KNN 并非每个条件都更慢：半训练池、40%缺失的随机森林中位数与 KNN 均值分别为0.1557和0.1510秒，其中中位数流程种子37耗时0.1894秒。增加样本或缺失率同样没有形成普遍单调的耗时变化，因此不能仅凭这些短时测量推断复杂度规律。

### Measured results by condition

| Evidence | Model | Imputation | Train fraction | Added missingness | Seeds | Accuracy (mean +/- SD) | Balanced accuracy | Macro-F1 | Mean fit/predict (s) |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C01 | logistic_regression | knn | 50% | 0% | 3 | 0.9778 +/- 0.0222 | 0.9753 +/- 0.0233 | 0.9776 +/- 0.0219 | 0.0159 |
| C02 | logistic_regression | knn | 50% | 20% | 3 | 0.9481 +/- 0.0339 | 0.9512 +/- 0.0350 | 0.9517 +/- 0.0324 | 0.0248 |
| C03 | logistic_regression | knn | 50% | 40% | 3 | 0.9037 +/- 0.0257 | 0.9043 +/- 0.0236 | 0.9058 +/- 0.0264 | 0.0256 |
| C04 | logistic_regression | knn | 100% | 0% | 3 | 0.9926 +/- 0.0128 | 0.9907 +/- 0.0160 | 0.9922 +/- 0.0136 | 0.0177 |
| C05 | logistic_regression | knn | 100% | 20% | 3 | 0.9630 +/- 0.0339 | 0.9636 +/- 0.0345 | 0.9652 +/- 0.0323 | 0.0260 |
| C06 | logistic_regression | knn | 100% | 40% | 3 | 0.9407 +/- 0.0128 | 0.9426 +/- 0.0158 | 0.9437 +/- 0.0134 | 0.0267 |
| C07 | logistic_regression | median | 50% | 0% | 3 | 0.9778 +/- 0.0222 | 0.9753 +/- 0.0233 | 0.9776 +/- 0.0219 | 0.0193 |
| C08 | logistic_regression | median | 50% | 20% | 3 | 0.9333 +/- 0.0222 | 0.9414 +/- 0.0233 | 0.9370 +/- 0.0218 | 0.0159 |
| C09 | logistic_regression | median | 50% | 40% | 3 | 0.9259 +/- 0.0128 | 0.9272 +/- 0.0155 | 0.9302 +/- 0.0124 | 0.0161 |
| C10 | logistic_regression | median | 100% | 0% | 3 | 0.9926 +/- 0.0128 | 0.9907 +/- 0.0160 | 0.9922 +/- 0.0136 | 0.0168 |
| C11 | logistic_regression | median | 100% | 20% | 3 | 0.9556 +/- 0.0222 | 0.9599 +/- 0.0233 | 0.9574 +/- 0.0218 | 0.0169 |
| C12 | logistic_regression | median | 100% | 40% | 3 | 0.8889 +/- 0.0222 | 0.8926 +/- 0.0218 | 0.8932 +/- 0.0200 | 0.0166 |
| C13 | random_forest | knn | 50% | 0% | 3 | 0.9852 +/- 0.0257 | 0.9877 +/- 0.0214 | 0.9865 +/- 0.0233 | 0.1378 |
| C14 | random_forest | knn | 50% | 20% | 3 | 0.9407 +/- 0.0128 | 0.9407 +/- 0.0160 | 0.9431 +/- 0.0141 | 0.1470 |
| C15 | random_forest | knn | 50% | 40% | 3 | 0.8519 +/- 0.0513 | 0.8593 +/- 0.0513 | 0.8579 +/- 0.0525 | 0.1510 |
| C16 | random_forest | knn | 100% | 0% | 3 | 0.9852 +/- 0.0257 | 0.9864 +/- 0.0235 | 0.9864 +/- 0.0235 | 0.1568 |
| C17 | random_forest | knn | 100% | 20% | 3 | 0.9407 +/- 0.0339 | 0.9395 +/- 0.0350 | 0.9430 +/- 0.0336 | 0.1533 |
| C18 | random_forest | knn | 100% | 40% | 3 | 0.9185 +/- 0.0463 | 0.9222 +/- 0.0438 | 0.9223 +/- 0.0458 | 0.1576 |
| C19 | random_forest | median | 50% | 0% | 3 | 0.9852 +/- 0.0257 | 0.9877 +/- 0.0214 | 0.9865 +/- 0.0233 | 0.1376 |
| C20 | random_forest | median | 50% | 20% | 3 | 0.9333 +/- 0.0000 | 0.9346 +/- 0.0053 | 0.9353 +/- 0.0014 | 0.1379 |
| C21 | random_forest | median | 50% | 40% | 3 | 0.8667 +/- 0.0588 | 0.8691 +/- 0.0611 | 0.8708 +/- 0.0570 | 0.1557 |
| C22 | random_forest | median | 100% | 0% | 3 | 0.9852 +/- 0.0257 | 0.9864 +/- 0.0235 | 0.9864 +/- 0.0235 | 0.1583 |
| C23 | random_forest | median | 100% | 20% | 3 | 0.9333 +/- 0.0222 | 0.9327 +/- 0.0279 | 0.9351 +/- 0.0247 | 0.1436 |
| C24 | random_forest | median | 100% | 40% | 3 | 0.9185 +/- 0.0257 | 0.9210 +/- 0.0311 | 0.9223 +/- 0.0259 | 0.1454 |

## Discussion

结果支持缺失损害平均分类表现，但不支持“更多数据必然更准”或“KNN 必然优于中位数”的笼统判断。半训练池、重度缺失时，邻居插补未带来收益；全训练池下逻辑回归的相对优势则发生转变。这与可用于估计插补值和分类边界的信息随样本规模改变相容，但实验未分解插补误差与分类器误差，不能将变化归因于某个已证实的机制。
中位数逻辑回归在40%缺失时扩大训练池反而下降，是需要保留的实测负结果，而非应被均值叙述掩盖的例外。原始尺度邻居距离也使 KNN 比较同时受特征单位影响。逻辑回归在本实验中耗时较低，却并非所有条件准确率最高；因此实践取舍应同时考虑准确率、离散程度和整体流程成本，而不是仅依据模型名称选择。

## Conclusion

已完成的72次实测显示，MCAR 缺失增加时，各固定流程的平均分类指标均下降；扩大训练池和采用 KNN 的收益则依赖具体组合，并存在均值持平与准确率下降。逻辑回归在对应条件中具有较低的平均联合拟合预测耗时。上述结论仅适用于本次 Wine 数据、固定参数及原始尺度 KNN 流程，不构成统计显著性或普遍优越性的证据。

## Limitations

本研究仅含一个小型数据集、三个随机种子及每次45例测试样本，单次 accuracy 的一步变化即为1/45。固定留出在网格内复用，结果是相关的描述性比较；样本标准差不代表总体不确定性的置信区间，也未进行显著性检验。MCAR 不能代表 MAR、MNAR 或真实采集故障，固定参数结果不能外推为模型家族优劣。
本研究的 KNN 插补在后续缩放步骤之前依据原始特征值计算邻居距离，因此数值范围较大的特征可能主导邻居选择；这些结果仅是对当前固定流程的描述性比较，并非对经过尺度归一化或优化的 KNN 插补方法的评估。
联合计时不能拆解训练与预测成本，证据未提供独立的重复计时分布或硬件对照，短时波动限制速度结论的外推。实际代码和依赖版本已有导出，但材料可用不等于已经由独立环境验证。

## Experimental figure

![Holdout accuracy by added simulated feature-missingness rate, faceted by classifier and imputation method. Each point is the mean over 3 seeds; error bars show sample standard deviation. Each seed uses one stratified holdout reused across the declared grid, so comparisons are descriptive.](figures/figure-1-classification-performance.png)

Holdout accuracy by added simulated feature-missingness rate, faceted by classifier and imputation method. Each point is the mean over 3 seeds; error bars show sample standard deviation. Each seed uses one stratified holdout reused across the declared grid, so comparisons are descriptive.

## Study integrity notes

The numerical table is computed from the saved per-seed experiment rows. The fixed holdout is reused across the declared comparison grid; summary spreads are descriptive sample standard deviations, not confidence intervals. No significance test was run.

Bibliographic metadata resolution confirms that listed records were returned by a public scholarly metadata provider. It does not establish that a source supports a specific claim; claim support requires full-text review.

## References

[doi:10.1109/bigdata66926.2025.11401828] Zarin Tahia Hossain, Mostafa Milani (2025). Beyond Accuracy: An Empirical Study of Uncertainty Estimation in Imputation. https://doi.org/10.1109/bigdata66926.2025.11401828 Available text scope: abstract.
[doi:10.18653/v1/2025.findings-acl.361] Xinrui He, Yikun Ban, Jiaru Zou, Tianxin Wei, Curtiss Bela Cook, Jingrui He (2025). LLM-Forest: Ensemble Learning of LLMs with Graph-Augmented Prompts for Data Imputation. https://doi.org/10.18653/v1/2025.findings-acl.361 Available text scope: abstract.
[doi:10.26092/elib/6231] Pegah Golchian (2026). Missing Data in Machine Learning -- Tree-based generative imputation, uncertainty in explanation and data augmentation in healthcare application. https://doi.org/10.26092/elib/6231 Available text scope: abstract.
[doi:10.48550/arxiv.2610.10021] Jiahao Yu, Song Liu, José Miguel Hernández-Lobato, RuiKang OuYang (2026). Controlling Dependence in Implicit Generative Models via Spread Mutual Information. https://doi.org/10.48550/arxiv.2610.10021 Available text scope: abstract.
[doi:10.7717/peerj-cs.3566/fig-3] Unknown author (n.d.). Figure 3: SVM, logistic regression KNN, random forest and DOPSO-LightGBM results: accuracy.. https://doi.org/10.7717/peerj-cs.3566/fig-3 Available text scope: metadata.
[doi:10.16929/ajas/241.213] Lotsi Anani (2017). Comparison of Imputation Methods for Missing Values in Longitudinal Data Under Missing Completely at Random (mcar) mechanism. https://doi.org/10.16929/ajas/241.213 Available text scope: metadata.

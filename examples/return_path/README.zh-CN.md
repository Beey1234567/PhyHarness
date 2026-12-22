# 从零开始：你的第一次高频仿真

<p align="center"><a href="README.md">English</a> | <strong>简体中文</strong></p>

不需要仿真经验，不需要软件授权，前三步连求解器都不用装。大约 15 分钟，你会亲眼看到同一块铜皮在高频下有什么不同，动手修好一块板，并得到一份看得懂的报告。

**这块板：** 20 x 20 mm，一条 14 mm 长的走线，下方 0.2 mm 处是地平面。信号从一端进、另一端出。下文所有高频数据都来自开源求解器 [openEMS](https://www.openems.de/) 的三维仿真，结果保存在 [`data/`](data)。

## 第 1 步：拿到报告（2 分钟）

```bash
git clone https://github.com/Fierceman26/PhyHarness.git
cd PhyHarness
pip install -e ".[viz,skrf]"
python examples/return_path/analyze.py
```

打开 `return_path_report/report.html`，里面有本页的全部数据和图，并说明怎么读（报告为英文）。

## 第 2 步：看看高频下什么变了

![完整地平面在直流与 5.5 GHz 下的对比](dc_vs_high_frequency.png)

**回流电流换了位置。** 每个信号都需要回来的路，这里就是地平面。直流时电流铺满整个平面，只有 17% 留在走线两侧 1 mm 以内；到 5.5 GHz，这个比例是 87%。铜皮完全没变：直流走电阻最小的路，高频走环路最小的路，也就是走线正下方。

**短走线变"长"了。** 0.1 GHz 时，走线两端几乎同步变化；5.5 GHz 时，远端落后 168°，近端到达最高点时，远端接近最低点。它不再"只是一根导线"。

## 第 3 步：切断地平面，再修好它

现在用一条 2 mm 宽的槽把地平面切成两半，然后用同样的办法修补：搭一座 2 mm 宽的铜桥，但放在两个不同的位置。

![四块板的地电流、S21 与码流](boards.png)

```text
Board               Check  Ground at DC  Arrives at 1 GHz  2.45 GHz  5.5 GHz
Solid ground        PASS   1.0 mohm                  99 %      99 %     98 %
2 mm slot           FAIL   open circuit              14 %      77 %      9 %
Bridge 10 mm away   FAIL   2.7 mohm                  78 %      22 %     23 %
Bridge under trace  PASS   1.9 mohm                  99 %      99 %     98 %
```

（各列依次为：板子、布局检查、直流地电阻、在 1 / 2.45 / 5.5 GHz 到达的功率。四块板依次为：完整地平面、2 mm 开槽、铜桥离走线 10 mm、铜桥在走线正下方。）

- **开槽不修：** 5.5 GHz 时只有 9% 的功率到达，62% 被反射，29% 被辐射或损耗。
- **铜桥离走线 10 mm：** 万用表会告诉你地已经接好，1 Gbit/s 的码流看起来也正常。但在 2.45 GHz 只有 22% 到达，*比不修还差*，因为回流电流要绕一大圈。
- **铜桥在走线正下方：** 用的铜一样多，信号恢复到与完整地平面相同。

**记住一点：** 高频下，地*在哪里*连通，和*是否*连通同样重要。要让回流电流在走线正下方有一条不间断的路。

### 术语怎么读

| 术语 | 含义 |
|---|---|
| S21 | 到达的信号与发出的信号之比。0 dB 表示全部到达，-3 dB 表示一半功率，-10 dB 表示十分之一 |
| S11 | 反弹回发送端的部分 |
| 辐射或损耗 | 剩下的部分。超出完整板 1% 至 2% 的那部分大多以无线电波的形式跑掉，可能干扰其他电路 |
| Check | 框架的布局检查，只看几何形状，不运行求解器 |

## 第 4 步：仿真你自己的改动

移动铜桥，或改变槽宽。**先猜结果**，再对比。如果把铜桥放在 y = 7，也就是紧挨着走线的一侧，够好吗？

**没有求解器，用 GitHub 的机器：** Fork 本仓库，打开 **Actions** 页面（如有提示，先启用工作流），选择 **Simulate my board**，点击 **Run workflow**，填入槽宽和铜桥位置，运行结束后下载报告。

**在自己的电脑上：** 安装 [openEMS](https://github.com/thliebig/openEMS-Project/releases) 及其 Python 包（Windows 安装包已自带，适用于 Python 3.13 和 3.14），再执行 `pip install h5py`，然后：

```bash
python examples/return_path/simulate.py --quick --bridge-y 7 --name my_board --out my_run
python examples/return_path/analyze.py --data my_run
```

快速模式在一台 32 线程台式机上约需 1.5 分钟。你的板会和四块已保存的板一起出现在报告里。

## 第 5 步：变成你自己的流程

到这里，你已经用过了仿真流程的每个环节：

| 环节 | 本例 | 你的项目 |
|---|---|---|
| 描述设计 | [`check_board.py`](../check_board.py) 中的 `build_board()` | 用 [`HardwareIR`](../../schemas/hardware_ir.py) 描述你的板子 |
| 仿真前检查 | 布局检查，PASS 或 FAIL | [`hooks/`](../../hooks) 中的检查 |
| 仿真 | [`simulate.py`](simulate.py) | 通过 [`SolverAdapter`](../../docs/node_plugin_sdk.zh-CN.md) 接入你的求解器 |
| 读结果、出报告 | [`analyze.py`](analyze.py) | 你自己的指标和图 |
| 做决定 | 哪种修法有效？ | 没有证据就不放行的[门禁](../../docs/architecture_ipd_matrix.zh-CN.md) |

## 这些数据的适用范围

数据只适用于这块小板。模型采用无损介质和理想 50 欧姆端口，覆盖 0.05 至 7 GHz，尚未与实测对比。直流数据由 `analyze.py` 在相同的铜皮形状上计算得到。`--quick` 使用粗网格，适合比较想法，不适合作为最终数据。

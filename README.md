# 实验四 · 字发生器微程序控制

基于 Multisim 14.3 的 8 位数据通路，用字发生器依次输出控制字。Python 汇编器将每条指令展开成五拍，生成可导入的 `.dp` 文件。

![数据通路示意](images/data-path.svg)

## 文件

- `circuit/controller.ms14` 和 `circuit/blocks/` 保存主电路与层次块。
- `assembler/` 包含 Python 汇编器和电路写入工具。
- `docs/指令集.md` 说明寄存器、指令格式及控制位。
- `examples/` 提供 14、52 号汇编示例。
- [开发记录](docs/开发记录.md) 介绍从手动接线到汇编的过程。

## 使用

使用 Python 3.10 或更新版本，在仓库根目录运行

```powershell
python assembler/assemble.py examples/52.asm -o examples/52.dp
```

在 Multisim 打开 `circuit/controller.ms14`，保留其旁边的 `blocks` 目录。在 XWG1 中导入生成的 DP 文件，启动仿真并点击 Burst。结果保存在最后一条指令的目标寄存器。

需要将控制字写入电路副本时，可以指定模板和一个尚不存在的项目文件

```powershell
python assembler/assemble.py examples/52.asm -o examples/52.dp --template circuit/controller.ms14 --project run/52-run.ms14
```

先创建 `run` 目录。生成的项目会在同目录复制层次块。电路中的层次文件使用相对路径。

## 验证范围

52 号示例使用 `A=0xD6`、`B=0x35`，最终 GR1 为 `0x1C`。此前在 Multisim XSPICE 中以电路网表、器件模型及保存的控制字进行器件级仿真，核对了中间值和最终结果。字发生器面板的 Burst 播放需要在 Multisim 中操作验证。

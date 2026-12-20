# DM-MC02 Enclosure (达妙 H7 控制板 3D 打印硬壳改进版)

基于达妙科技官方 **DM-MC02（STM32H723VGT6）** 参考外壳二次改进的 3D 打印硬壳方案，经 **`REV V1.1` 实板正反面透视配准复核**，提供 **免螺丝自锁卡扣版（推荐日常/调试使用）** 与 **M2 螺丝固定版（备选赛场刚性安装）** 两套文件，包含 **STL 直接打印文件**、**STEP 通用工程文件**、**SolidWorks 2026 原生模型** 及 **Python 自动化重建脚本**。

---

## 预览图

| 免螺丝版整体装配（推荐） | 免螺丝版前壳内侧（四柱完全对称） |
| :---: | :---: |
| ![Tool-Free Assembly Isometric](docs/images/preview_toolfree_iso.png) | ![Tool-Free Front Inside](docs/images/preview_toolfree_front_inside.png) |

| 免螺丝版后壳内侧（FPC1 槽 + 6R8 电感浅槽 + 散热槽） | `-X` 侧（XT30 / CAN1 / CAN2 / 卡扣） |
| :---: | :---: |
| ![Tool-Free Back Inside](docs/images/preview_toolfree_back_inside.png) | ![Tool-Free Minus X Side](docs/images/preview_toolfree_minusX.png) |

| `+X` 侧（U13 顶部抬高 + PWM 扩宽） | 螺丝固定版对比（M2 过孔） |
| :---: | :---: |
| ![Tool-Free Plus X Side](docs/images/preview_toolfree_plusX.png) | ![Screwed Assembly Isometric](docs/images/preview_screwed_iso.png) |

---

## 两个版本对比

| 版本 | 目录 | 尺寸（mm） | 适用场景 | 备注 |
| :--- | :--- | :--- | :--- | :--- |
| **免螺丝自锁卡扣版**（推荐） | `stl/toolfree/`、`solidworks/toolfree/` | `59.40 × 48.00 × 12.10` | 桌面调试、免工具快速拆装 | **最新 `screwless_v4`**：已完成全部实板核对、四柱对称化与 6 项余量/散热修复 |
| **螺丝固定版**（备选） | `stl/screwed/`、`solidworks/screwed/` | `59.40 × 43.40 × 12.10` | RoboMaster 赛场刚性安装（依赖板载 BMI088 IMU） | `modified_v4`：含主要开窗/FPC1 槽/底板加厚，暂未同步免螺丝版后续的 4 项余量微调（见下方说明） |

---

## 相对官方外壳的主要改进

### 通用改进（两个版本均包含）
- **填平官方顶面浅凹字**：消除 `0.5 mm` 半截“达妙科技”凹刻导致的打印碎边。
- **顶部功能开窗补齐**：
  - MCU 散热窗（`15.4 × 14.8 mm`）
  - `2×12` 排针窗（`5.9 × 11.9 mm`）
  - `WS2812` RGB 灯窗（`Ø3.4 mm`）
  - `BOOT0` DFU 短接焊盘口（`3.2 × 4.4 mm`）
  - 3 条蜂鸣器发声 / 散热槽
- **侧面接口优化**：
  - `+Y` 侧 `USB-C / RS485` 改为连续敞口，去除原版易断 `0.75 mm` 细立柱；
  - 扩宽 `UART7 / CAN3+UART10 / CAN1 / CAN2` 与 `+X` 侧 `PWM / SBUS` 开口。
- **后壳关键修复与强化**：
  - **彻底删除官方后壳自带的幽灵曲面 `Surface-Imported1`**（原版若不删除会在装配和切片导出中产生封口遮挡面片）；
  - 底板向外加厚 `+0.60 mm`（总厚 `1.60 mm`）；
  - 增加 **5 条 MCU / 降压电感背面散热槽**；
  - 新增 **`FPC1` 24-pin DCMI 排线口**（`15.2 × 4.0 mm`，直通上沿免支撑，`0` 遮挡面片）。

### 免螺丝卡扣版（`toolfree/`，`screwless_v4`）专属改进
- **0 螺丝 4 组外置悬臂卡扣**：分布于 `±Y` 实体墙避开所有接口的位置，壁厚 `1.20 mm`、臂长 `9.00 mm`、咬合深度 `0.42 mm`（名义最大弯曲应变约 `0.93%`），根部带 `45°` 抗应力斜面、顶部 `45°` 指甲拨片，前壳对应 `45°` 外凸扣台（不削弱原 `1.50 mm` 侧壁厚度）。
- **四角完全对称压板柱 + 定位销**：前壳四角统一 `Ø4.00 mm` 压板柱（内含 `Ø2.10 mm` 盲孔，壁厚 `0.95 mm`），后壳四角统一 `Ø2.10 mm` PCB 定位台阶 + `Ø1.70 mm` 加长对位销（插入 `0.80 mm`、底隙 `0.50 mm`），距实板最近器件均 ≥ `2.49 mm`。
- **实板配准余量微调**（仅 `toolfree/` 最新版包含）：
  - 背面 `6R8` 大电感（`L3`）内底面挖 `0.35 mm` 浅让位槽（净空提升至 `0.44 mm`，剩余底厚 `1.25 mm`）；
  - `+X` 侧白色 12-pin 卧式插座（`U13`）开口顶沿由 `4.00 mm` 抬高至 `4.50 mm`（防刮插头）；
  - `+X` 侧弯针 `PWM` 让位窗口扩至 `Y=[0.85, 14.55]`；
  - `-X` 侧 `CAN1 / CAN2` 靠 XT30 侧收至 `±6.55 mm`，恢复 `1.20 mm` 结实立筋；
  - `UART7 / CAN3+UART10` 左界收回 `-12.30 mm`，消除与电源口窗口角部打通。

---

## 目录结构

```text
DM-MC02-Enclosure/
├── stl/
│   ├── toolfree/                          # 推荐直接切片：免螺丝卡扣版 (screwless_v4)
│   │   ├── DM-MC02_Front_ToolFree.STL
│   │   └── DM-MC02_Back_ToolFree.STL
│   └── screwed/                           # 备选：M2 螺丝固定版 (modified_v4)
│       ├── DM-MC02_Front_Mod.STL
│       └── DM-MC02_Back_Mod.STL
├── step/
│   ├── DM-MC02_Assembly_ToolFree.STEP     # 免螺丝版通用 STEP
│   └── DM-MC02_Assembly_Mod.STEP          # 螺丝版通用 STEP
├── solidworks/                            # SolidWorks 2026 原生可编辑模型
│   ├── toolfree/
│   │   ├── DM-MC02_Front_ToolFree.SLDPRT
│   │   ├── DM-MC02_Back_ToolFree.SLDPRT
│   │   └── DM-MC02_Assembly_ToolFree.SLDASM
│   └── screwed/
│       ├── DM-MC02_Front_Mod.SLDPRT
│       ├── DM-MC02_Back_Mod.SLDPRT
│       └── DM-MC02_Assembly_Mod.SLDASM
├── scripts/                               # SolidWorks 2026 Python COM 自动化脚本
│   ├── build_screwless_case.py
│   └── modify_official_case.py
└── docs/images/                           # 渲染预览图
```

---

## STL 工程校验摘要（免螺丝版 `screwless_v4`）

| 零件 | 三角面数 | 体积 | 贴床面积 | 拓扑检查 | >48° 悬垂 | 遮挡/干涉 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `DM-MC02_Front_ToolFree.STL` | `4,312` | `2.470 cm³` | `1,677.6 mm²` (`Z=0.00`) | 0 破边 / 0 非流形 / 0 反向 | `0` | 装配干涉 `0` |
| `DM-MC02_Back_ToolFree.STL` | `3,382` | `5.903 cm³` | `2,516.4 mm²` (`Z=0.60`) | 0 破边 / 0 非流形 / 0 反向 | `0` | `FPC1` 遮挡 `0` |

---

## 3D 打印建议（FDM）

- **摆放方向（免支撑）**：
  - **前壳（Front）**：大平顶面朝下贴热床；
  - **后壳（Back）**：大平底面朝下贴热床。
- **推荐参数**：
  - 材料：**PETG**（弹性与耐温均优于 PLA，尤其适合卡扣与靠散热区）
  - 喷嘴：`0.4 mm`
  - 层高：`0.20 mm`（或 `0.16 mm`）
  - 墙数 / 生成器：`4` 墙，**`Arachne`**
  - 顶/底壳层数：`5–6` 层，填充 `25%–35%`
  - 象脚补偿：`0.15–0.20 mm`
  - **支撑：关闭**，**Brim：不需要**
  - **韧性小技巧**：后壳打印时可将喷嘴温度略提高 `+5°C`、风扇压到 `30%–40%`，增强卡扣臂的 Z 轴层间结合力。

---

## 二次修改与自动化重建

仓库未重复分发达妙官方原始 `.sldprt` 与 39 MB 开发板 STEP 文件。如需运行脚本重新生成：
1. 从达妙官方仓库 **[kit-miao/dm-mc02](https://gitee.com/kit-miao/dm-mc02)** 下载官方前/后壳零件，放入 `./official/` 并命名为：
   - `official/front_shell_official.sldprt`
   - `official/back_shell_official.sldprt`
2. 安装依赖（`pywin32`、`Pillow`），启动 SolidWorks 2026 后运行：
   ```powershell
   python scripts/build_screwless_case.py
   ```
   输出将生成在 `./build_out/toolfree/` 下（已加入 `.gitignore`，不会覆盖现有发布文件）。

---

## 来源与协议

- 上游硬件与参考外壳：**达妙科技 [kit-miao/dm-mc02](https://gitee.com/kit-miao/dm-mc02)**。上游仓库未附带开源许可证，原始外壳几何权利归达妙科技所有；本仓库修改模型仅供非商业个人学习、RoboMaster 开发及 DIY 3D 打印交流。
- 本仓库自动化重建脚本（`scripts/`）与文档采用 **MIT License**，详见 [LICENSE](LICENSE)。

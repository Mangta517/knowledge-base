---
title: "STM32F103 FreeRTOS 学习模板"
description: "公开快照保留 STM32F103C8 的 Keil 工程配置、启动文件和编译产物目录，可用于定位 RTOS 学习工程依赖。"
type: "project"
id: "freertos-beginer"
tags: ["stm32","freertos","cmsis-rtos2","learning"]
created: "2026-11-21"
updated: "2026-12-04"
draft: false
repo: "Mangta517/freertos-beginer"
repo_url: "https://github.com/Mangta517/freertos-beginer"
visibility: "public"
publish_policy: "public"
tier: "active"
status: "experimental"
domains: ["embedded"]
primary_language: "Makefile"
stars: 0
synced_commit: "88e3c2fa9133c614d937a5e172fbd0aabd3204b8"
featured: false
tech_stack: ["Keil MDK","FreeRTOS","CMSIS-RTOS2","STM32 HAL"]
related_topics: ["task-and-bus-ownership"]
related_adrs: []
mcu: "STM32F103C8"
signal_flow: ["向量表", "Reset_Handler", "SystemInit", "ARMCC __main"]
highlights:
  - { label: "内核", value: "Cortex-M3" }
  - { label: "工程接口", value: "CMSIS-RTOS2 声明" }
  - { label: "证据范围", value: "Keil 配置与启动汇编" }
---

## 项目定位与工程组成

`01_freertos_template.uvprojx`、Cortex-M3 启动汇编、RTE 头文件与旧构建产物组成公开快照。它可以用来审计 Keil 如何组织一个 CMSIS-RTOS2 目标，运行任务的业务定义需要从对应版本的工程源目录补齐。

> [!NOTE] 工程清单的审计基线
> 对 `88e3c2fa9133c614d937a5e172fbd0aabd3204b8` 的 [Keil XML](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template.uvprojx) 解析全部分组，并按该文件所在目录检查依赖文件是否存在。产物中的文件名只作为历史线索。

## 硬件资源与外设映射

| 项目字段 | 快照中可证实的范围 |
| --- | --- |
| 设备 | STM32F103C8，Cortex-M3；设备宏 `STM32F103xB` |
| HAL 选择 | `USE_HAL_DRIVER`；工程引用 STM32F1xx HAL 及 CMSIS |
| 外设线索 | `adc.c`、`gpio.c`、`i2c.c`、`spi.c`、`tim.c`、`usart.c`、`usb.c` 被列为源文件 |
| 板级功能线索 | DshanMCU-F103 分组声明 OLED、MPU6050、LCD、蜂鸣器、按键等 |
| 引脚与时钟 | 需取得实际 `Core` 和 BSP 定义后，从初始化配置读取 |

`RTE/_01_freertos_template/RTE_Components.h` 将 `CMSIS_device_header` 指向 `stm32f10x.h`。该 RTE 头与 HAL 设备宏分别来自不同层的配置。异机补工程时同时核查器件包和 ST CMSIS 头的选择。[`RTE_Components.h`](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/RTE/_01_freertos_template/RTE_Components.h)

## 逐项外设配置流程

### 工程声明和历史镜像各能回答什么

Keil 工程列出了 21 个 DshanMCU-F103 板级驱动；这个公开提交保存了工程文件、启动汇编和链接器输出，所引用的 `../Core/Src` 与 `../Drivers/DshanMCU-F103` 源目录缺失。下表用随仓 **map 的三个不同部分**还原配置：`Section Cross References` 给出函数依赖，`Removing Unused input sections` 记录链接裁剪，`ER_IROM1` 列出最终进入该次镜像的代码段。对象文件存在只能证明参与过构建。[Keil 板级清单](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template.uvprojx#L1336-L1444) · [链接交叉引用](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L32-L65) · [Flash 执行区](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L4530-L4910)

**MCU 配置入口。** 历史 `main.o` 引用 `HAL_Init`、系统时钟配置、GPIO、I2C1、ADC1、SPI1、USB PCD、TIM1/2/3 及 USART1 的 `MX_*_Init`，还有内核初始化、`MX_FREERTOS_Init` 和内核启动。USB 可确认初始化到设备控制器层，公开材料没有提供 USB 应用类的枚举记录。HAL 时基另有 `HAL_InitTick → HAL_TIM_Base_Start_IT`，TIM4 中断接到 HAL 定时器处理，板级计时也引用 `htim4`。工程列入 DMA、Flash、电源和 RCC 的 HAL 库；具体业务 DMA 通道应从该业务的配置证据确定。[主入口引用](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L32-L45) · [HAL 时基](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L119-L139) · [工程源文件](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template.uvprojx#L391-L760)

### 历史镜像保留的 12 个板级驱动

| 外设／驱动 | 从配置到使用能追到哪里 |
| --- | --- |
| LCD 接口、OLED（两项） | `MX_FREERTOS_Init` 引用 `LCD_Init`、清屏和字符串输出。此构建的 LCD 包装函数转调 `OLED_Init`；OLED 有设置位置、写命令、更新 framebuffer 等接口，写命令最终引用 `HAL_I2C_Master_Transmit`。可据此确认显示走 OLED 的 I2C 路径。[OLED 和 LCD 包装层](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L1504-L1531) · [LCD 转调](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L1621-L1633) |
| MPU6050 | 初始化引用写寄存器、队列和事件组，镜像同时保留 `MPU6050_ReadData`、解析、回调和任务。检查顺序可从初始化、数据就绪回调、任务读取一路追到队列；具体量程、引脚仍需要该版 C 定义。[初始化与任务依赖](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L1532-L1571) |
| 普通 LED、彩色 LED（两项） | 普通 LED 保留 `Led_Init / Led_Control / Led_Test`。彩色 LED 保留 `ColorLED_Test / ColorLED_Set`，设置函数调用停止 PWM、配置通道、启动 PWM。调色与普通输出分别有不同入口。[两类灯的任务引用](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L50-L66) · [彩灯 PWM](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L1678-L1696) |
| DHT11 | `DHT11_Init`、引脚读写及 `DHT11_Read` 均进入镜像，驱动引用 GPIO 输入输出、毫秒和微秒延时。定位采样从主机拉线、切到读电平，再到定时读位。[传感器驱动与链接段](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map) |
| 无源蜂鸣器 | `PlayMusic` 引用 `PassiveBuzzer_Init`，音符解析引用 `PassiveBuzzer_Set_Freq_Duty`。初始化依赖 GPIO、定时器基准和 PWM 通道，音乐层通过频率及占空比控制输出。[音乐入口](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L22-L26) · [蜂鸣器和定时器](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L1660-L1678) |
| 红外接收、旋转编码器、IRQ 分发（三项） | RTOS 初始化引用 `IRReceiver_Init` 和 `RotaryEncoder_Init`，分别创建接收队列和静态编码器队列。`driver_irq` 提供 HAL EXTI 回调，交叉引用可见它分发到编码器与 MPU 的回调。红外部分可确认接收初始化和队列，具体 GPIO 极性、协议时序待源文件核对。[初始化引用](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L49-L57) · [IRQ 与编码器对象](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map) |
| 板级计时、UART 输出（两项） | `driver_timer` 提供 `mdelay / udelay / system_get_ns`，可追到 HAL tick 和 `htim4`。`driver_uart` 的 `fputc` 转调 `HAL_UART_Transmit`，主入口有 USART1 初始化依赖。[板级计时](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map#L1572-L1575) · [链接符号和调用](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map) |

### 另外 9 个驱动的配置线索

以下对象列在工程内，map 提供其函数依赖，但在该次 `ER_IROM1` 中未找到这些对象的独立 Code 段。表中给出可从对象追到的操作；若要填该板实际引脚、频率或验证波形，需要补回与工程匹配的驱动源码。[板级文件分组](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template.uvprojx#L1336-L1444) · [对象引用、裁剪和最终内存分配](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/01_freertos_template/01_freertos_template.map)

| 外设 | 该工程对象暴露的操作 |
| --- | --- |
| DS18B20 | 初始化释放单总线，起始事务调用引脚释放、微秒延时和引脚读；测试函数另引用 ROM 及温度读取。 |
| 有源蜂鸣器 | 初始化 GPIO，再用 `HAL_GPIO_WritePin` 控制通断；对象还使用毫秒延时。 |
| 红外发送 | 配定时器基准和 PWM 通道，启动／停止载波，借助延时安排发送间隔。 |
| 光敏传感器 | ADC 校准后，读函数启动转换、轮询完成、读取 ADC 值。 |
| 红外避障 | 驱动读取 GPIO 电平；遮挡对应的极性和接线引脚未从 map 判定。 |
| SR04 超声波 | GPIO 写触发信号，使用微秒延时、读回波电平并调用 `system_get_ns` 计时。 |
| W25Q64 SPI Flash | 驱动依赖 GPIO 片选、SPI 发送／接收／收发及延时；SPI1 初始化另可在主入口找到。 |
| 电机 | GPIO 初始化和写引脚配合 PWM 通道配置、启动和停止；该次镜像无此驱动独立代码段。 |
| 按键 | GPIO 初始化并读电平。能够确认对象的输入路径，无法据此填出按键接在哪一脚或消抖时间。 |

## 架构与执行机制

| 配置项 | 固定工程声明 |
| --- | --- |
| Keil target | `01_freertos_template`，工具集 `ARM-ADS` |
| 编译器 | `uAC6=0`，`ARMCC 5.06 update 5 build 528` |
| 预处理宏 | `USE_HAL_DRIVER,STM32F103xB` |
| 应用头 | `../Core/Inc` |
| HAL/CMSIS 头 | `../Drivers/STM32F1xx_HAL_Driver/Inc`、其 `Legacy` 子目录、`../Drivers/CMSIS/Include`、`../Drivers/CMSIS/Device/ST/STM32F1xx/Include` |
| RTOS 头 | `../Middlewares/Third_Party/FreeRTOS/Source/` 下的 `include`、`CMSIS_RTOS_V2`、`portable/RVDS/ARM_CM3` |
| 板级与应用资源 | `../Drivers/DshanMCU-F103`、`../nwatch` |

```mermaid
flowchart LR
    V["向量表提供初始 MSP 与 Reset_Handler"] --> S["SystemInit"]
    S --> C["ARMCC __main 与 C 运行时"]
    C --> M["应用 main 依赖上一级 Core"]
    M --> R["RTOS 配置由缺失的应用与移植源码决定"]
```

## 关键协议、存储布局与算法设计

### 启动汇编的可见行为

| 汇编定义或入口 | 值与职责 |
| --- | --- |
| `Stack_Size` | `0x400`，启动文件保留 1024 B |
| `Heap_Size` | `0x200`，启动文件保留 512 B C 运行时堆 |
| 向量字 0 / 1 | `__initial_sp` / `Reset_Handler` |
| 系统异常 | 向量包含 `SVC_Handler`、`PendSV_Handler`、`SysTick_Handler` |
| `Reset_Handler` | `BLX` 调 `SystemInit`，随后 `BX` 转 `__main` |
| C 库内存接口 | 按汇编条件汇出 MicroLIB 所需符号或 `__user_initial_stackheap` |

C 运行时保留区与 FreeRTOS `heap_4` 的分配区域由不同定义决定。工程声明 `heap_4.c`，实际 RTOS 堆大小、任务栈余量及 tick 和中断配置都需要 `FreeRTOSConfig.h` 与应用源码。[`startup_stm32f103xb.s`](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/startup_stm32f103xb.s)

## 源码入口与核心调用链

| Keil File Group | 条目 | 公开树审计 |
| --- | --- | --- |
| `Application/MDK-ARM` | 1 项，`startup_stm32f103xb.s` | 仓库已包含 |
| `Application/User/Core` | 13 项，包括 `main.c`、`freertos.c`、`music.c`、外设初始化和 HAL 时基 | `../Core/Src` 引用均缺失 |
| `Drivers/STM32F1xx_HAL_Driver` | 21 项，GPIO、UART、USB、DMA、Flash、时钟等 | `../Drivers/STM32F1xx_HAL_Driver/Src` 引用均缺失 |
| `Drivers/CMSIS` | 1 项，`system_stm32f1xx.c` | `../Core/Src` 引用缺失 |
| `Middlewares/FreeRTOS` | 10 项，7 个内核源文件及 `cmsis_os2.c`、`heap_4.c`、ARM_CM3 `port.c` | `../Middlewares/Third_Party/FreeRTOS/Source` 引用均缺失 |
| `Drivers/DshanMCU-F103` | 21 项，板载和外接器件驱动 | `../Drivers/DshanMCU-F103` 引用均缺失 |
| `nwatch` | 6 项，`draw.c`、`game1.c`、`game2.c`、`resources.c`、`beep.c/.h` | `../nwatch` 引用均缺失 |
| `::CMSIS` | Keil 组件分组，无 `FilePath` | RTE 头随仓，组件依设备包解析 |

存有同名 `.o`、`.d` 或 AXF 的子目录是构建输出。反查 `.uvprojx` 可以确认期望的源路径和组别，补工程时应核对文件实际内容和版本。

## 构建方式与验证边界

> [!TIP] 历史构建产物
> [`README.md`](https://github.com/Mangta517/freertos-beginer/blob/88e3c2fa9133c614d937a5e172fbd0aabd3204b8/README.md) 是模板式简介，公开树还保留旧 AXF、HEX、map 和链接散布文件。文件存在可确认曾保存构建产物，复现仍需对应源树。

1. 按工程根目录层级恢复 `Core/Inc` 与 `Core/Src`，包含应用入口、FreeRTOS 配置、异常桥接和厂商初始化。
2. 恢复匹配版本的 STM32F1 HAL、CMSIS、FreeRTOS、CMSIS-RTOS2、RVDS Cortex-M3 port 与 `heap_4`。
3. 补齐 DshanMCU-F103 板级驱动及 `nwatch` 代码和资源，保持 Keil 文件分组中的相对路径或相应调整工程组织。
4. 在安装所需器件包及 AC5 的环境打开目标并全量重建，核对 map 的 Flash/RAM 布局、`SystemInit` 和异常处理符号的提供者。
5. 进调度器前后记录系统时钟、栈和第一次任务切换，逐一确认 `SysTick`、`PendSV`、`SVC` 对应最终链接符号。

> [!WARNING] 完整构建与实板验证
> 快照允许审计工程声明与启动汇编。任务数、优先级、周期、内存余量及板级功能要等完整源树和重新构建后核对。

## 相关知识

| 对照项目 | 可沿公开源码继续确认 |
| --- | --- |
| [[flight|飞控与遥控端]] | `application_freertos_task.c/.h` 的原生 FreeRTOS 任务创建、栈及周期 |
| [[watch|F411 手表]] | `app_task.c` 里的 LVGL、采样任务创建、DMA 与应用层交接 |
| [[task-and-bus-ownership|任务与外设所有权]] | 从配置声明进到调用链时，应如何核对执行上下文 |

<!-- HUMAN-NOTES:START -->
## 个人复盘与后续思考
（由人工补充与维护）
<!-- HUMAN-NOTES:END -->

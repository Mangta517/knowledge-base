---
title: "STM32F407 Bootloader 与串口恢复"
description: "按 EEPROM 状态分流启动，将 CAN 接收的镜像暂存到 W25Q16，并保留独立 USART 恢复程序。"
type: "project"
id: "bootloader"
tags: ["stm32","bootloader","can","flash"]
created: "2026-11-21"
updated: "2026-12-04"
draft: false
repo: "Mangta517/bootloader"
repo_url: "https://github.com/Mangta517/bootloader"
visibility: "public"
publish_policy: "public"
tier: "core"
status: "maintained"
domains: ["embedded"]
primary_language: "C"
stars: 0
synced_commit: "6d5aebc586133f383908581183b44e6572b7be06"
featured: true
tech_stack: ["STM32 HAL","Keil MDK","bxCAN","USART DMA","W25Q16","24C02"]
related_topics: ["embedded-stream-framing","peripheral-bus-and-storage-drivers"]
related_adrs: ["ADR-0001-stage-image-before-boot"]
mcu: "STM32F407VET6"
signal_flow: ["CAN 接收", "W25Q16 暂存", "EEPROM 提交", "片内 Flash 搬运", "向量校验与跳转"]
highlights:
  - { label: "CAN 速率", value: "200 kbit/s" }
  - { label: "外部暂存", value: "W25Q16 · 2 MiB" }
  - { label: "APP 分区", value: "480 KiB" }
---

## 项目定位与工程组成

一个 STM32F407VET6 承载三个独立链接目标，STM32F103 提供 CAN 发送端。更换测试 APP 时只部署对应 APP 镜像，主引导和串口恢复保留各自的 Flash 起点。

> [!NOTE] 更新与恢复的源码基线
> 本页对应 `6d5aebc586133f383908581183b44e6572b7be06`。区分 LED APP 的 CAN 缓冲上限和主引导可搬运的分区容量。

| Keil 子工程 | 职责 | 入口或产物 |
| --- | --- | --- |
| `stm32f407vet6` | 上电读取状态、检查外部镜像、搬运与跳转 | [`stm32f407vet6.uvprojx`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/MDK-ARM/stm32f407vet6.uvprojx) |
| `stm32f407vet6reset` | 单独运行的 `USART1` DMA 恢复程序 | [`stm32f407vet6reset.uvprojx`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6reset/MDK-ARM/stm32f407vet6reset.uvprojx) |
| `stm32f407vet6led` | 正常 APP，等待 `cmd` 后走 CAN 暂存流程 | [`stm32f407vet6led.uvprojx`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/MDK-ARM/stm32f407vet6led.uvprojx) |
| `STM32F103CAN` | 等待 `hyf`，从本机片内 Flash 提取 BIN 并发送 | [`STM32F103CAN.uvprojx`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/MDK-ARM/STM32F103CAN.uvprojx) |
| `stm32f407vet6led_blink` | 单灯替换样本，`PE5` 每 500 ms 翻转 | [`stm32f407vet6led_blink.uvprojx`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led_blink/MDK-ARM/stm32f407vet6led_blink.uvprojx) |

## 硬件资源与外设映射

| 资源 | F407 端配置 | F103 或台架侧 |
| --- | --- | --- |
| 系统时钟 | 主引导、恢复、LED APP 用 8 MHz HSE，`SYSCLK` 168 MHz | F103 用 8 MHz HSE，`SYSCLK` 72 MHz；替换 Blink 用 HSI 16 MHz |
| `USART1` | `PA9` TX、`PA10` RX，115200 bit/s、`8N1` | F103 也用 `USART1`，串口装载入口在默认流程中未启用 |
| W25Q16 | `SPI1` `PB3` SCK、`PB4` MISO、`PB5` MOSI；`PB0` 低有效 CS，2 MiB | 文件偏移按字节，页 256 B，扇区 4 KiB |
| 24C02 | `I2C1` `PB6` SCL、`PB7` SDA，7 位地址 `0x50` | 上拉与低电平 WP 需实物确认 |
| `KEY1` | `PE0` / `EXTI0` 设置本次启动恢复请求 | 观察上电检查窗口内的有效边沿 |
| `LED0` / `LED1` | `PE5` / `PE6`，低电平点亮 | 恢复程序 `PE6` 常亮，更新 APP 空闲交替闪烁 |
| bxCAN | LED APP 的 CAN1 `PB8` RX、`PB9` TX；42 MHz / 42 / 5 = 200 kbit/s | F103 `PA11` RX、`PA12` TX，同为 200 kbit/s；两端收发器和终端电阻 |

时钟和复用入口见 [主引导 CubeMX](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/stm32f407vet6.ioc)、[LED APP 接线](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/CAN_RECEIVE.md)、[F103 CAN 配置](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/CAN_README.md)。

从 LED APP 的 `main` 跟到 `int_can_init`，可以看到报文怎样进入 FIFO0。接着跟 `app_update_save_image`，可以看到哪一步才允许提交镜像。[[peripheral-bus-and-storage-drivers|查看 CAN 接收、W25Q16 分页写入与状态提交]]。

## 逐项外设配置流程

### 先选正在运行的固件

同一块 F407 在主引导、恢复程序和 LED APP 中使用不同的中断及接收方式。调试时先核对链接地址和实际进入的 `main`，再按下表找外设初始化。

| 固件目标 | 上电后的配置与第一笔业务 |
| --- | --- |
| F407 主引导 `stm32f407vet6` | 先设时钟，再开 GPIO、DMA、USART1、I2C1、SPI1。`App_bootloader_check_update` 先读 EEPROM，再由 `App_bootloader_check_default` 延时 3000 ms 供按键请求进入，随后判断搬运及跳转。串口已配 RX DMA，但主引导正常入口不启动恢复接收。[实际调用顺序](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/Core/Src/main.c#L97-L135) |
| F407 恢复 `stm32f407vet6reset` | 同样初始化五项接口。主循环进入 `App_bootloader_work`，先用串口识别长度命令，再擦 APP 区、启动循环 DMA、消费数据并写片内 Flash。工程保留的外部 Flash 和 EEPROM 上电读写示例处于注释中。[恢复入口](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6reset/Core/Src/main.c#L102-L147) · [恢复状态机](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6reset/application/app_reset.c) |
| F407 LED 接收 APP | 初始化 GPIO、USART1、CAN1、SPI1、CRC、I2C1；启动 CAN 过滤器和串口空闲中断。串口收到命令后进入 CAN 更新流程，先在 RAM 收 BIN，CRC 正确后暂存 W25Q16、记录元数据，最后回读 EEPROM 状态。[APP 入口](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/Core/Src/main.c#L105-L128) · [接收与提交](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/application/app_update.c) |
| F103 CAN 发送端 | 初始化 GPIO、DMA、CAN、USART1、CRC，打开 CAN 后等待标准 ID 0 的 `hyf` 数据帧。默认从本机片内 Flash 读已装载的镜像，组帧发送，末帧单独发送 CRC；仓内另有串口装载逻辑。[发送端入口](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/Core/Src/main.c#L93-L115) · [CAN 发送与 CRC](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/appliaction/app_update.c) |
| F407 Blink 样本 | 使用 HSI 16 MHz，直接开 GPIOE 时钟、设 `PE5` 推挽输出，`SysTick_Config(SystemCoreClock / 1000)` 建毫秒计时，每 500 ms 翻转一次。可据此观察跳转后是否跑进替换镜像。[完整寄存器入口](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led_blink/Core/Src/main.c) |

### 各外设怎样接到更新链

| 外设 | 项目实际怎样配 | 运行时看哪里 |
| --- | --- | --- |
| RCC、GPIO、EXTI 与指示灯 | 主引导、恢复和 LED APP 的 F407 主频 168 MHz，F103 为 72 MHz。F407 主引导把 `PE0/KEY1` 配成上拉、下降沿 EXTI0，`PE1/KEY0` 配为普通输入。`PE5/PE6` 为低有效 LED。 | KEY1 回调登记 `BOOT_RESET`，EEPROM 状态交接保留已登记的按键请求。恢复入口点亮 PE6，LED APP 空闲时交替指示。[按键配置](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/Core/Src/gpio.c#L55-L88) · [中断与状态交接](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/application/app_bootloader.c#L159-L199) |
| USART1、RX DMA 和空闲检测 | F407 的 `PA9/PA10` 配 115200、8N1；恢复目标将 RX 句柄接到 `DMA2 Stream2 Channel4`，外设到内存、字节宽度、内存自增、循环模式。F103 的串口 RX 则配置 `DMA1 Channel5`。 | 恢复程序收到合法命令后才调用 `HAL_UART_Receive_DMA`。半满、全满和 NDTR 共同确定环中新增的数据；F407 LED APP 用 `HAL_UARTEx_ReceiveToIdle_IT` 收短命令。分别看 DMA 剩余计数与 UART 空闲回调。[F407 接收通道](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6reset/Core/Src/usart.c) · [环形接收](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6reset/interface/int_bootloader.c) · [F103 通道](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/Core/Src/usart.c) |
| bxCAN 收发器接口 | LED APP 用 `PB8/PB9`，42 MHz 外设时钟除以 42；F103 用 `PA11/PA12`，36 MHz 除以 36。两端均为正常模式、每位 5 TQ，得到 200 kbit/s。F407 把过滤器组 0 的掩码置零，收进 FIFO0。 | CAN 启动后查 FIFO 填充量，再看帧头。上位短命令、对端请求和数据的判定分属各自阶段。[[peripheral-bus-and-storage-drivers|查看接收端的过滤器与业务筛选]]。[F103 位时序](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/Core/Src/can.c) · [F407 过滤器](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/interface/int_can.c) |
| CRC 单元 | 两端使能片内 CRC，对 BIN 的完整 32 位字计算。尾部不足 4 B 时发送端在 RAM 拼成补零尾字，接收端在对齐的 RAM 缓冲末端补零。 | 比较双方对相同有效长度算出的 32 位结果；补零只服务计算，写镜像和登记长度仍用 BIN 实际字节数。[发送端](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/appliaction/app_update.c#L62-L82) · [接收端](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/application/app_update.c#L113-L128) |
| 硬件 I2C1、24C02 | `PB6/PB7`、7 位地址 `0x50`、单字节片内偏移。主引导与恢复配置 400 kHz，LED APP 配置 100 kHz。此驱动按 **8 B 页**切分写入，每页后固定等待 10 ms。 | LED APP 在 `0x10` 写更新状态和两个标记字节并回读；主引导复位后从同一位置读取。该项目的页长、等待方式与手表 BL24C02 不同。[主引导配置](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/Core/Src/i2c.c) · [LED APP 配置](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/Core/Src/i2c.c) · [容量与页长](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/interface/int_eeprom.h) · [EEPROM 读写](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/interface/int_eeprom.c) |
| SPI1、W25Q16 | `PB3/4/5` 分别接时钟、MISO、MOSI，`PB0` 软件控制低有效 CS，SPI 主机模式 0、8 位。暂存流程按 4 KiB 擦扇区，发写使能，按 256 B 页编程，拉高 CS 后读忙位。 | LED APP 把正文存入 `0x1000` 起的区域；主引导读取起点、长度及向量，预检通过后才进入搬运。[SPI 及片选](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/Core/Src/spi.c) · [暂存器件驱动](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/interface/int_w25q16.c) |
| 片内 Flash、向量表与 SysTick | 主引导从 APP 首扇区 2 开始，以镜像末地址确定擦除范围，分块取 W25Q16 数据、按半字编程再上锁。恢复目标接收串口字节后写同一 APP 分区。 | 跳转前核对 MSP 和复位入口，停 SysTick、处理 NVIC，再切换 VTOR 和栈。把“已写完”与“已运行 APP”分别观察。[扇区擦写](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/application/app_bootloader.c#L59-L157) · [跳转收尾](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/interface/int_bootloader.c) |

## 架构与执行机制

| F407 区域 | 字节区间，左闭右开 | 扇区 | 容量 | `VTOR` 相对 Flash 基址 |
| --- | --- | --- | --- | --- |
| 主 Bootloader | `[0x08000000, 0x08004000)` | 0 | 16 KiB | `0x0000` |
| 串口恢复 | `[0x08004000, 0x08008000)` | 1 | 16 KiB | `0x4000` |
| APP | `[0x08008000, 0x08080000)` | 2–7 | 480 KiB | `0x8000` |

APP 扇区 2、3 各 16 KiB，4 为 64 KiB，5–7 各 128 KiB。主引导按最后一个镜像字节定位终止扇区，擦除从扇区 2 开始的连续区间。串口恢复按同一 APP 分区部署，恢复入口留在扇区 1。两条更新路径的完成条件和擦除时机不同。[搬运与擦除函数](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/application/app_bootloader.c)

主引导先执行 `App_bootloader_check_update` 读取 EEPROM，再在 `App_bootloader_check_default` 等待 3000 ms，随后执行 `App_bootloader_update` 和 `App_bootloader_jump_app`。EXTI 回调可以在启动期间登记恢复请求。USART 命令解析和 CAN 接收由 LED APP 推进。

### EEPROM 状态交接

| `0x10` | `0x11–0x12` | 启动分流 | 后续状态 |
| --- | --- | --- | --- |
| `01` | `5A 6B` | `BOOT_UPDATE`，检查 W25Q16 并更新 | 成功仅写 `0x10=02`；搬运失败保留 `01` 并选恢复入口 |
| `02` | `5A 6B` | `BOOT_NO_UPDATE`，选择内部 APP | 检查内部向量后跳转 |
| `03` | `5A 6B` | `BOOT_RESET`，选择串口恢复区 | 可由 `KEY1` 在 RAM 中设置本次恢复请求 |
| 任意 | 不匹配 | 写入 `01 5A 6B` 并等待 10 ms，RAM 状态维持默认 `02` 或已收到的 `03` | 下次读到有效密钥和 `01` 时才尝试搬运 |

`0x5A6B` 是两字节有效性标记，存储顺序为高字节在前。有效密钥分支在短 `PRIMASK` 保护区内读取状态，保留已有 `KEY1` 请求。若状态字节既非 `01` 也非 `03`，最终跳转选择 APP。主引导的清标记调用无读回确认，LED APP 的提交则会比对全部三个字节。[状态定义](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/application/app_bootloader.h)

## 关键协议、存储布局与算法设计

### W25Q16 暂存格式与读取约束

| 字节位置 | 值或作用 | 主引导检查 |
| --- | --- | --- |
| `0x000000–0x000003` | 32 位小端正文起点 | `0x001000 <= start < 0x200000` |
| `0x000004–0x000007` | 32 位小端真实字节数 | `0x0800 < len <= 0x78000`，并且 `len <= 0x200000 - start` |
| `0x001000` 起 | LED APP 当前写入的 BIN 正文 | 先读首 8 B 检查初始 `MSP`、复位入口 |
| 以 4480 B 为例 | 元数据 `00 10 00 00 80 11 00 00` | CRC 和 CRC 计算填充值均不随暂存记录写入 |

LED APP 先擦元数据扇区和正文覆盖扇区，按页写正文，最后发布元数据并读回 EEPROM。主引导将正文分批读入 512 B 静态缓冲。Flash 按小端半字写，只有奇数长度尾块在 RAM 中补一个 `0xFF`，偏移仍按真实字节数前进。外部读取或片内编程失败会退出搬运并选择恢复。

### CAN 更新与 `USART1` 恢复

```mermaid
sequenceDiagram
    participant H as 串口主机
    participant A as F407 LED APP
    participant F as F103 CAN 发送端
    participant W as W25Q16 与 EEPROM
    H->>A: cmd
    A->>F: 标准 ID 0 DLC 3 hyf
    loop BIN 数据帧
        F->>A: 标准 ID 1 DLC 1 至 8
        Note over F,A: 相邻 BIN 帧间隔 10 ms
    end
    A-->>H: 1000 ms 无有效数据后报告 CAN receive done,len:
    F->>A: 最后一帧后 1100 ms 发送独立小端 CRC
    A->>W: CRC 通过后写正文、元数据和更新标志
    A-->>H: Update save OK
```

| CAN 阶段 | 检查 | 失败走向 |
| --- | --- | --- |
| 开始 | USART `IDLE` 收 `cmd`，空闲状态才触发 `hyf` | 其他命令不推进更新 |
| 收 BIN | 标准数据帧 ID 1，DLC 1–8，以实际 DLC 加入 5120 B 缓冲 | 无关帧不刷新时限；溢出、无有效数据转错误 |
| 等 CRC | 1 s 边界先于 FIFO 读取判断，CRC 必须 ID 1 且 DLC 4 | 最后有效数据后 2 s 未通过则清本轮缓存、回空闲 |
| 校验与保存 | CRC 多项式 `0x04C11DB7`、初值 `0xFFFFFFFF`，按小端 32 位字输入，尾字零补齐；保存长度 2049–5120 B | `CRC FAIL` 或 `Update save FAIL` 对应不同阶段 |

F103 当前使用预装的 4480 B 镜像，正常发送 560 个满载数据帧和一个 CRC 帧。更换预装文件时核对 `APP_UPDATE_STORED_SIZE_BYTES`。F103 装载说明记录独立的串口接收流程。[F103 片内装载](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/FLASH_RECEIVE.md)

```mermaid
sequenceDiagram
    participant H as 串口主机
    participant R as F407 串口恢复
    participant A as APP 分区
    H->>R: start:实际字节数
    R->>A: 擦除 APP 覆盖的扇区
    R-->>H: Flash erased，主机可发送数据
    H->>R: 原始 BIN 字节
    R->>A: DMA 环形接收并写入
    Note over H,R: 达到声明长度后观察 2 s 空闲及多余数据
    R-->>H: ok,len:
    R->>A: 检查向量并跳转
```

恢复命令允许 1–491520 B。先解析长度再擦除，接收按原始字节流处理。`ok,len:` 之后仍可因向量无效出现 `jump error`。[恢复协议](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6reset/SERIAL_UPGRADE.md)

## 源码入口与核心调用链

1. [主引导入口](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/Core/Src/main.c)初始化后进入检查、更新、跳转，外部校验拒绝与内部跳转失败可在不同阶段观测。
2. [更新状态机](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/application/app_update.c)从 `app_update_work` 进入接收、`app_crc_cal` 和 `app_update_save_image`。成功时保持完成态，复位由外部发起。
3. [F103 CAN 发送](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/appliaction/app_update.c)处理 `hyf`、源镜像验证、数据帧逐次发送和延后 CRC。
4. [恢复状态机](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6reset/application/app_reset.c)解析命令、启动 DMA、收尾并调用恢复工程的跳转接口。
5. [主引导跳转接口](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/interface/int_bootloader.c)检查对齐后的 `MSP` 落在 `(0x20000000, 0x20020000]` 或 `(0x10000000, 0x10010000]`，并检查复位向量 Thumb 位及目标分区范围。外部预检查另以实际镜像长度约束入口，检查精度与最终跳转入口不同。

跳转关闭 IRQ，调用 `HAL_DeInit`，清 `SysTick`、NVIC 及系统挂起状态，写 `VTOR` 后做 `DSB` / `ISB`，再切 `MSP` 调目标入口。现有目标入口负责重新开启全局中断，失败时打印落点并留在当前主循环。恢复入口可用时，单独的 `KEY1` 请求可协助确认是搬运失败还是 APP 无法启动。

## 构建方式与验证边界

> [!TIP] 历史构建与联调记录
> [构建与联调记录](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/README.md)使用 Keil µVision 5、Arm Compiler 5.06 update 5 build 528。LED APP 的 After Build 工具路径需在异机按安装位置配置。Blink 的旧记录中 1360 B 原始镜像补到 4480 B，当前打包时以实际构建产物为准。

| 验证工具 | 证据对象 |
| --- | --- |
| [`test_bootloader_jump.py`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6/tools/test_bootloader_jump.py) | 目标分区与向量拒绝、跳转准备 |
| [`test_update_crc.py`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/tools/test_update_crc.py) | CRC、帧时限、页/扇区、元数据和提交失败 |
| [`test_uart_ring.py`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6reset/tools/test_uart_ring.py) | USART DMA 环形缓存与接收边界 |
| [`test_app_update.py`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/tools/test_app_update.py) 与 [`test_app_flash.py`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/STM32F103CAN/tools/test_app_flash.py) | 发送端和装载路径的独立回归 |
| [`make_update_bin.py`](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led_blink/tools/make_update_bin.py) | 目标向量与 4480 B 替换样本 |

各脚本用 Python 3 调用主机 GCC 和模拟桩。Keil 工程分别构建后核对 map 中的链接地址与 BIN 的向量字。主机回归覆盖逻辑路径，实板还需确认擦写电压、收发器、`KEY1` 和启动时序。

> [!WARNING] 掉电与跳转的实板验证
> 分别在提交前、片内擦除后、最后一个半字写入后和清标记时记录掉电点。重启观察状态字、外部元数据、实际跳转分区与 APP 的可运行性。留存更新标志只提示重试，搬运过程中原 APP 可能已被擦除。

## 相关知识

- [[ADR-0001-stage-image-before-boot|外部镜像暂存决策]]
- [[embedded-stream-framing|CAN 与串口组帧]]
- [[TS-0001-bootloader-update-phase|按升级阶段定位故障]]

<!-- HUMAN-NOTES:START -->
## 个人复盘与后续思考
（由人工补充与维护）
<!-- HUMAN-NOTES:END -->

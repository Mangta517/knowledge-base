---
title: "总线与存储驱动配置流程"
description: "从 F411 手表的 EEPROM、F407 更新程序的 CAN 与 SPI Flash，以及 LAN8720A 的 RMII 配置，追到第一次有效读写。"
type: topic
id: "peripheral-bus-and-storage-drivers"
tags: ["i2c","spi","can","eeprom","rmii"]
created: "2026-12-04"
updated: "2026-12-04"
draft: false
domain: "embedded"
related_projects: ["bootloader","iwip","watch"]
---

## 按项目查全部外设

每篇项目档案的「逐项外设配置流程」从本机启动入口写到首次读数、输出或通信，并标出备用接口。

| 项目档案 | 配置范围 |
| --- | --- |
| [[watch|F411 智能手表]] | 三组软件 I2C、显示与触摸、五种传感器、校准 EEPROM、电池、蓝牙、RTC、电源和按键 |
| [[bootloader|F407／F103 Bootloader]] | 五个固件目标的 CAN、串口与 DMA、SPI Flash、I2C EEPROM、CRC、片内 Flash 和 GPIO |
| [[flight|F103 飞控与遥控器]] | 两端时钟与射频、IMU 与气压计、电机 PWM、摇杆 ADC/DMA、OLED、按键、蜂鸣器和调试串口 |
| [[iwip|F407 以太网与画板]] | RMII、PHY、ETH DMA、FSMC 显示与 SRAM、触摸、字库 Flash、串口、LED 和备用 I2C |
| [[mspm0g3507|MSPM0G3507 与 K230]] | 四路 UART、DMA、两路 I2C、PWM、编码器、八路红外、步进、GPIO 输出、相机、显示及 SD 卡 |
| [[freertos-beginer|F103 FreeRTOS 教学模板]] | Keil 声明的全部 21 个板级驱动、MCU 初始化入口及历史镜像实际保留的代码 |

## 从哪一层开始读

要看一次校准数据怎样保存，从手表的 `bl24c02_init` 开始。要看固件如何从 CAN 进入 Flash，打开 Bootloader 仓的 `stm32f407vet6led` 接收应用。要看网口怎样建立链路，从 lwIP 的 `ethernetif_init` 跟到板级 ETH 和 PHY。下面按这三个工程实际执行的顺序展开。

## 手表如何跨页保存校准记录

1. **先找对 GPIO。** 手表把 EEPROM 的 SCL 接在 `PA12`，SDA 接在 `PA11`。`bl24c02_init` 选择 `MY_I2C_BUS_EEPROM`，进入 `my_i2c_init` 打开 GPIOA 时钟，SCL 配开漏上拉，SDA 随收发阶段切换方向。初始化最后释放两根线。传感器在另一对引脚，触摸还使用自己的位操作函数。[引脚定义](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/Core/Inc/main.h#L88-L103) · [总线选择与初始化](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/common/my_i2c.c#L141-L177) · [驱动入口](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/bl24c02.c#L26-L43)
2. **认清地址的两层含义。** `BL24C02_ADDR=0x50` 是器件的 7 位地址，校准记录的 `0x60` 则是片内字节偏移。以读 `0x60` 为例，总线先发 START、`0xA0`、`0x60`，再发重复 START、`0xA1`。主机对中间字节回 ACK，最后一字节回 NACK，然后 STOP。逻辑分析仪用 7 位显示时，两段都会标成设备 `0x50`。[器件常量](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/bl24c02.h#L11-L13) · [组合读事务](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/common/my_i2c.c#L374-L422)
3. **写入时按页拆开。** 这个驱动按 256 B 容量、16 B 页计算。工程保存一条 28 B 的 MPU 记录时，若目标槽从 `0x60` 开始，第一笔写 `0x60–0x6F` 的 16 B，第二笔从 `0x70` 写余下 12 B。每段 STOP 后，驱动反复发器件写地址探测 ACK，每次失败让出约 1 ms，等待窗口为 10 ms。收到 ACK 才推进地址和数据指针。[记录与槽布局](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/application/app_imu_store.c) · [分页和就绪轮询](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/bl24c02.c#L71-L112)
4. **应用层读回才确认保存。** `app_imu_store.c` 选目标槽，写完后原址读回，先比较记录字节，再解码校验。定位保存失败时，先看 `bl24c02_get_error` 记录的错误和地址，再区分页写 NACK、等待超时、读回内容不一致。这里的 16 B 是本项目驱动采用的页长。[写入和读回判定](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/application/app_imu_store.c#L171-L205)

## F407 如何从 CAN 收到一块数据

1. **在接收端配 CAN1。** `stm32f407vet6led/Core/Src/main.c` 先调 `MX_CAN1_Init`，随后才调 `int_can_init`。前者把 `PB8/PB9` 配为 `AF9` 的 RX/TX，控制器用正常模式。CAN 外设时钟为 42 MHz，预分频 42，一个位为同步段 1 TQ、BS1 2 TQ、BS2 2 TQ，所以位速率为 `42 MHz ÷ 42 ÷ 5 = 200 kbit/s`。[接收应用入口](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/Core/Src/main.c#L103-L127) · [位时序及引脚](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/Core/Src/can.c#L40-L84)
2. **让帧真正进入 FIFO。** `int_can_init` 选过滤器组 0、32 位掩码模式，把 ID 和掩码都置零，目标设为 `FIFO0`，启用过滤器，再调 `HAL_CAN_Start`。这个配置会放行所有 ID。运行时由 `int_can_receive_msg` 查询 FIFO 填充量，有数据就取一帧。[过滤器、启动和轮询](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/interface/int_can.c#L4-L59)
3. **确认这一帧是否被业务接收。** 更新状态机处在接收阶段时，只累计标准 ID `1` 的数据帧，要求 DLC 为 1–8 且剩余缓冲够用。排查“总线上有帧但进度不动”，依次看 FIFO0 填充量、取出的帧头、`can_rx_len`。若 1000 ms 静默窗口已到，函数先切阶段，本轮不再取 FIFO。[[bootloader|Bootloader 项目档案]]给出了发送端和完整更新流程。[接收阶段判断](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/application/app_update.c#L73-L110)

## F407 如何把接收结果写进 W25Q16

接收时，BIN 先保存在 RAM。CRC 通过后应用将正文和元数据写入 W25Q16，最后在 EEPROM 登记更新状态，主引导在下次启动时读取该状态。

```mermaid
flowchart LR
    A["FIFO0 取帧"] --> B["RAM 拼出 BIN"]
    B --> C{"CRC 匹配"}
    C -->|是| D["W25Q16 擦扇区并分页写正文"]
    D --> E["W25Q16 写起点和长度"]
    E --> F["EEPROM 写更新状态并读回"]
    C -->|否| G["本次更新报错"]
```

1. **配 SPI 并单独控制片选。** 同一个 LED APP 使用 SPI1 主机、双线、8 位、MSB 先行、模式 0、二分频和软件 NSS。`PB3/PB4/PB5` 分别走 SCK/MISO/MOSI，驱动用 `PB0` 拉低选中、拉高结束命令。需要识别器件时，驱动另有 `int_w25q16_read_id`，它发送 `0x9F` 并读回厂商与器件 ID。[SPI 配置](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/Core/Src/spi.c#L40-L85) · [片选和读 ID](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/interface/int_w25q16.c#L7-L62)
2. **先擦扇区，再逐页编程。** 擦除和页编程前各自发送 `0x06` 写使能。擦除用 `0x20` 加 24 位地址，粒度 4 KiB。编程用 `0x02` 加地址和数据，单笔只发到当前 256 B 页尾。拉高 CS 后内部操作才开始，驱动用 `0x05` 读状态寄存器 1，等待 BUSY 位清零，再访问下一页。[命令定义](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/interface/int_w25q16.h#L9-L25) · [忙状态与超时](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/interface/int_w25q16.c#L64-L105) · [分页与擦除](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/interface/int_w25q16.c#L151-L231)
3. **最后提交镜像的位置与长度。** CRC 检查通过后，应用先擦旧元数据所在扇区及正文所占扇区，从 `0x1000` 写正文，成功后在地址 `0` 写 8 B 小端元数据（起点和实际长度），最后才写 EEPROM 更新状态并回读。若抓到正文的最后一次 SPI 写入，还要继续查看元数据和 EEPROM 回读结果，才能判断应用有没有提交这次更新。[保存与提交的调用顺序](https://github.com/Mangta517/bootloader/blob/6d5aebc586133f383908581183b44e6572b7be06/stm32f407vet6led/application/app_update.c#L131-L189)

## F407 如何识别 LAN8720A 并启用链路

1. **让 MAC 具备收发条件。** `ethernet_init` 等待 50 ms，把 MAC 地址、RMII 模式、收发 DMA 描述符和接收缓冲长度交给 `HAL_ETH_Init`。MSP 回调打开 ETH 和相关 GPIO 时钟，选择 `AF11` 并启用 ETH 中断。按板级设计，`PA1` 输入 PHY 的 50 MHz 参考时钟，`PA2/PC1` 为 MDIO/MDC。描述符需在 ETH DMA 可达的 SRAM。[MAC 与引脚初始化](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Drivers/BSP/ETHERNET/ethernet.c#L30-L85)
2. **通过 MDIO 找到实际地址。** `ethernetif_init` 注册 PHY 的读写和计时函数，调用 `eth_chip_init` 扫描地址。读到匹配的 `PHYID1`、屏蔽修订号后匹配的 `PHYID2` 才记下地址。接着写 BCR 软件复位位，轮询到该位清零，再启动自协商。如果扫描失败，应先查 MDIO 管理事务和 PHY 时钟。[调用顺序](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Middlewares/Iwip/arch/ethernetif.c#L182-L221) · [地址扫描与复位](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Drivers/BSP/ETHERNET/ethernet_chip.c#L65-L126)
3. **按协商结果启用数据通路。** 链路服务读两次 BSR，以第二次判断当前链路，再取速率和双工模式。链路建立时配置 MAC，`HAL_ETH_Start_IT` 成功后才设置 `netif` 链路已连接。如果能读到 PHY ID 却没有 IP，下一测点是协商结果、MAC 启动和输入线程，再看 [[ethernet-link-and-ip|链路与 IP 地址获取]]。[PHY 状态解码](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Drivers/BSP/ETHERNET/ethernet_chip.c#L253-L316) · [MAC 启动与链路更新](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Middlewares/Iwip/arch/ethernetif.c#L259-L313)

以上步骤按各项目公开提交核对。文中的引脚电平、帧和状态位是可以在板上核对的测点；总线波形及耗时需要在对应硬件上采集。显示、触摸和串口电机的配置见 [[sensor-display-and-actuator-drivers|传感、显示与执行器驱动配置流程]]。

<!-- HUMAN-NOTES:START -->
## 个人复盘与后续思考
（由人工补充与维护）
<!-- HUMAN-NOTES:END -->

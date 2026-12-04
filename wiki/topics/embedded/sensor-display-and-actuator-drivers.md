---
title: "传感、显示与执行器驱动配置流程"
description: "按工程入口追踪 MPU6050 首次采样、ST7789 首次刷屏、两种触摸控制器的首次触点，以及 Emm_V5 的位置回读。"
type: topic
id: "sensor-display-and-actuator-drivers"
tags: ["mpu6050","st7789","dma","touch","uart"]
created: "2026-12-04"
updated: "2026-12-04"
draft: false
domain: "embedded"
related_projects: ["flight","iwip","mspm0g3507","watch"]
---

## 按板卡查看其他器件

六篇项目档案都设有「逐项外设配置流程」。按正在调试的板卡进入：[[watch|F411 手表]]、[[flight|F103 飞控与遥控器]]、[[mspm0g3507|MSPM0 与 K230]]、[[iwip|F407 画板与网口]]、[[bootloader|F407/F103 更新与恢复]]、[[freertos-beginer|F103 FreeRTOS 教学模板]]。

## F103 的 MPU6050 怎样产生第一组样本

1. **先使能 MCU 侧的硬件 I2C。** `flight_hal` 的 `main` 在启动调度器前调用 `MX_I2C1_Init`。工程选择 400 kHz、7 位寻址和占空比设置 `I2C_DUTYCYCLE_2`，MSP 回调打开 GPIOB、I2C1 时钟，将 `PB6` 配为 SCL、`PB7` 配为 SDA，均为复用开漏。传感器地址为 `0x68`，项目头文件另以 `0xD0/0xD1` 表示写／读地址字节。[工程入口](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/Core/Src/main.c#L94-L111) · [I2C 配置](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/Core/Src/i2c.c#L40-L80) · [驱动地址定义](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/my_mpu6050.h#L12-L19)
2. **再由任务配置器件。** `flight_task → app_flight_init → my_mpu6050_init`。驱动先向 `PWR_MGMT_1` 写 `0x80`，等待读回 `0x40`，再写 `0x00` 唤醒。随后按下表写寄存器。这里的复位轮询没有总超时，如果启动停在这里，最先看 `0x6B` 的返回值及对应 I2C 应答。[任务入口](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/application/application_freertos_task.c#L102-L125) · [应用初始化](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/application/application_flight.c#L120-L135) · [寄存器写入顺序](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/my_mpu6050.c#L103-L134)

| 写入顺序 | 寄存器和值 | 本工程采用的设置 |
| --- | --- | --- |
| 1 | `0x1B ← 0x18`，`0x1C ← 0x00` | 陀螺仪 ±2000 °/s，加速度计 ±2 g |
| 2 | `0x38 ← 0x00`，`0x6A ← 0x00` | 关闭器件中断，停用 FIFO 和辅助 I2C 主机 |
| 3 | `0x19 ← 0x01`，`0x1A ← 0x01` | 设置采样分频与数字低通，驱动目标采样率为 500 Hz |
| 4 | `0x6B ← 0x01`，`0x6C ← 0x00` | 选择 X 轴陀螺仪时钟，并启用各测量轴 |

**第一帧怎样读。** `my_mpu6050_get_data` 从 `0x3B` 一次读 14 B。字节 0–5 组成三轴加速度，6–7 为温度，8–13 组成三轴角速度。函数跳过温度并扣除各轴零偏，只有整次读取成功才更新输出结构。上电配置和静止校准是两个时刻，后者由飞行任务在遥控连接边沿触发。调试时同时观察 HAL 返回值与 14 B 原始数据，便于区分读失败后的旧样本和新的静止样本。[突发读与拆帧](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/my_mpu6050.c#L165-L180) · [校准触发位置](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/application/application_freertos_task.c#L102-L129)

## F411 的 ST7789 怎样完成第一次刷屏

1. **先让 SPI 和 DMA 能工作。** `main` 依次做时钟、GPIO、DMA、SPI1、TIM3 初始化。SPI1 选单线主机、8 位、MSB 先行、空闲高、第二边沿采样（模式 3），二分频。`PB3/PB5` 配为 `AF5` 的 SCK/MOSI。TX 挂 `DMA2_Stream2 / Channel 2`，内存地址递增，外设地址固定，按字节搬运，正常模式，用 `__HAL_LINKDMA` 接到 `hspi1.hdmatx`。[启动顺序](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/Core/Src/main.c#L129-L150) · [SPI 与 DMA 参数](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/Core/Src/spi.c#L41-L104)
2. **让面板进入可显示状态。** LVGL 任务执行 `App_Display_Init → lv_port_disp_init → LCD_Init`。驱动拉低 `PB8/CS`，用 `PB9/DC` 区分命令和数据，`PB7/RST` 拉低 100 ms 后释放，再等 100 ms。发 `0x11` 退出休眠并等 120 ms，设竖屏方向、用 `0x3A ← 0x05` 选 RGB565，完成其余面板配置后发 `0x29` 开显示。驱动先用阻塞方式刷黑，再启动 TIM3 CH3 背光 PWM 并设为 80%。此时背光亮只能说明走到了背光这一步。[任务侧入口](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/application/app_display.c#L28-L41) · [面板初始化](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/lcd.c#L265-L350) · [背光启动](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/lcd.c#L233-L254)
3. **把第一块 LVGL 像素交给 DMA。** 面板起来后，移植层登记完成回调、两个各占十分之一屏的绘图缓冲，以及 `disp_flush`。接到矩形后，`LCD_Address_Set` 对 Y 加 20 行偏移，依次发 `0x2A` 列范围、`0x2B` 行范围、`0x2C` 开始写显存。比如刷 `(0,0)–(239,27)`，屏侧行地址为 20–47，像素数据为 `240 × 28 × 2 = 13,440 B`。该块走 DMA。若字节数超过 `0xFFFE`，驱动改走阻塞分片并主动回调完成。[几何参数](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/lcd.h#L27-L29) · [窗口指令](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/lcd.c#L88-L104) · [提交与分片](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/lcd.c#L151-L169) · [LVGL 注册](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/Middlewares/LVGL/lvgl/examples/porting/lv_port_disp_template.c#L31-L82)
4. **确认缓冲可以复用。** DMA2 Stream2 中断进入 `HAL_DMA_IRQHandler`。本项目 HAL 的普通主机发送完成路径会先等待 SPI 的 `BSY` 清零，随后 `HAL_SPI_TxCpltCallback` 又检查一次 `BSY`、读 DR，再调用已注册的回调。移植层调用 `lv_disp_flush_ready` 并在有等待任务时通知它。生成的 DMA 初始化先设中断优先级 0，`LCD_Init` 随后改为 12，满足此处 FreeRTOS 中断通知的优先级要求。若屏能刷黑但 UI 停在第一块，沿这个回调链检查。[初始优先级](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/Core/Src/dma.c#L43-L48) · [中断入口](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/Core/Src/stm32f4xx_it.c#L258-L264) · [HAL 完成路径](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal_spi.c#L2689-L2737) · [HAL 忙位判定](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal_spi.c#L3617-L3640) · [LCD 回调](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/lcd.c#L174-L186) · [LVGL 完成通知](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/Middlewares/LVGL/lvgl/examples/porting/lv_port_disp_template.c#L95-L109)

下图对应正常大小的矩形。`disp_flush` 返回以后，LVGL 仍需等待这块缓冲的完成通知。

```mermaid
sequenceDiagram
    participant U as LVGL 任务
    participant L as LCD 驱动
    participant D as SPI1 与 DMA2
    U->>L: disp_flush 提交矩形和缓冲地址
    L->>D: 设置窗口并启动 DMA
    L-->>U: 返回，缓冲仍在使用
    D-->>L: Stream2 中断，HAL 收尾并回调
    L-->>U: lv_disp_flush_ready，缓冲可复用
```

## 两块板的触摸怎样得到第一个坐标

| 步骤 | F411 手表 · CST816 | F407 画板 · Goodix GT911 分支 |
| --- | --- | --- |
| 1. 配线、复位 | 软件 I2C 用 `PB6/PB4`，`PA15` 复位。`Touch_Init` 先释放总线，复位拉低 10 ms 后释放，等待 300 ms。 | 软件 I2C 用 `PD7/PD3`，`PD6` 复位，`PG8` 为 INT。先禁触摸中断，把 INT 配成输出低；RST 拉低 20 ms 后释放，等待 10 ms，INT 继续低 50 ms 后切回输入。 |
| 2. 确认器件 | 读 `0xA7` 的 ChipID，依次探测 7 位地址 `0x15`、`0x14`，每个最多试 5 次。读成功且值不为 `0x00/0xFF` 才保存地址。随后向 `0xF9` 写零关闭自动休眠，供软件轮询。 | 复位期间 INT 低选择 7 位 `0x5D`，底层使用写地址字节 `0xBA`。从 `0x8140` 读产品标识，识别到 `911` 时选择 GT9x 配置区。默认 `UPDATE_CONFIG=0`，沿用器件配置，读取宽高、触发方式后使能 EXTI。 |
| 3. 取第一个点 | LVGL 输入回调通过 `Touch_GetPoint` 先读 `0x02` 触点数，有效非零时从 `0x03` 连读 4 B，拼出 12 位 X/Y，本版按 `239−X`、`279−Y` 映射。无点时上报释放并保留上一坐标。 | 中断只置待处理标志，触摸任务也按 10 ms 轮询兜底。读 `0x814E`，bit 7 就绪后取低四位点数，从下一地址按每点 8 B 取数据，成功读取后向状态寄存器写零，再按触点 ID、屏幕方向和分辨率绘制。 |

**在手表上查“能亮屏，点不动”。** 先看 `g_tp_chip_id` 和 `0x02` 读取是否成功，再看手指按下时的点数。驱动把无手指和事务失败都映射为零个触点，单看 LVGL 的 RELEASED 分不出故障。若能读到点但位置反向，查驱动的方向转换。[复位与探测](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/touch.c#L301-L362) · [坐标读取](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/interface/touch.c#L376-L415) · [LVGL 输入回调](https://github.com/Mangta517/watch/blob/fbd89280178acf4a51e80f919e7f96468b4967f0/Middlewares/LVGL/lvgl/examples/porting/lv_port_indev_template.c#L47-L69)

**在画板上查“只能读到第一个点”。** 引脚和设备地址确认后，抓一笔就绪帧，查看读走坐标后有没有向 `0x814E` 写零。如果配置信息读取失败，初始化会提前返回，触摸服务要等 `initialized` 置位才处理数据。[引脚及地址](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Drivers/BSP/touch/bsp_i2c_touch.h#L7-L17) · [复位与 INT 时序](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Drivers/BSP/touch/bsp_i2c_touch.c#L204-L246) · [版本与分辨率识别](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Drivers/BSP/touch/gt5xx.c#L139-L187) · [寄存器与轮询间隔](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Drivers/BSP/touch/gt5xx.h#L24-L32) · [初始化与清就绪位](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Drivers/BSP/touch/gt5xx.c#L243-L310) · [中断和定时轮询](https://github.com/Mangta517/Iwip/blob/eb966f2289c240fd18d5b670aea3057d5f73e3f8/Drivers/BSP/touch/gt5xx.c#L362-L378)

## MSPM0 的 Emm_V5 怎样建立零点并接收位置命令

1. **按 SysConfig 的实例名找串口。** `mian.c` 先调 `SYSCFG_DL_init`。K230 用 `UART_0`（PA10 TX、PA11 RX），电机用 `UART_1`（PA8 TX、PA9 RX，115200 bit/s、8N1）。`EMMV5_UART1_Init` 暂停电机串口、开启 FIFO、设 RX 单条目阈值、清溢出和帧错误等标志，再使能。默认路径里，K230 由 UART0 中断往环形缓冲搬字节，电机回复由主循环侧轮询 UART1 FIFO。[引脚分配](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/main.syscfg#L203-L233) · [启动调用](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/mian.c#L321-L336) · [电机串口配置](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/interface/emmv5.c#L47-L68) · [视觉串口接收](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/interface/bsp_uart0_proto.c#L124-L159)
2. **建立本次上电的零点。** `StepperTrack_Init` 先使能电机、清堵转状态，发 `0x36` 读取上电位置，最多等 100 ms，再发清零命令并回读。第一次回读失败或超出零点容差时再清零一次。第二次重试代码忽略了读函数的返回值，读超时时局部值可能保持为零。调试时应看到清零后的有效位置回帧，再判断机械零点。[初始化和重试](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/application/app_stepper_track.c#L102-L151) · [位置回包解析](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/interface/emmv5.c#L239-L293)
3. **从目标追到 TX，再追到 RX。** 默认跟踪分支将目标以毫度交给 `StepperTrack_SetTarget`。`StepperTrack_Update` 先消费回执，再做角度到脉冲的换算、限幅、死区和命令间隔判断，通过 `EMMV5_PositionSigned` 发送 `0xFD` 绝对位置命令。方向和脉冲幅值分字段，高字节先发。要确认运行结果，接着看 UART1 回复：对已知命令，驱动把 `0x02` 记为接受，`0x9F` 记为到位，`0xE2/0xEE` 记为故障。项目中发命令、驱动器应答和机构实际位移是三个可分别核对的观察点。[主循环调用](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/mian.c#L789-L819) · [目标与更新](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/application/app_stepper_track.c#L165-L238) · [下发位置命令](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/application/app_stepper_track.c#L285-L309) · [命令帧](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/interface/emmv5.c#L111-L134) · [回执分类](https://github.com/Mangta517/MSPM0G3507/blob/d0232ccc9a7e31693e8fa0d1f234f242cd282856/interface/emmv5.c#L294-L315)

配套的总线事务和存储驱动见 [[peripheral-bus-and-storage-drivers|总线与存储驱动配置流程]]。以上时序、量程和回调顺序来自各自工程的固定提交。采样周期、实际波形和机械到位情况需要结合对应实板观察。

<!-- HUMAN-NOTES:START -->
## 个人复盘与后续思考
（由人工补充与维护）
<!-- HUMAN-NOTES:END -->

---
title: "STM32F103 四轴飞控与遥控端"
description: "飞控端用 FreeRTOS 组织 IMU、串级姿态控制与气压定高，遥控端用 nRF24L01P 交换输入和状态。"
type: "project"
id: "flight"
tags: ["stm32","freertos","imu","pid"]
created: "2026-11-21"
updated: "2026-12-04"
draft: false
repo: "Mangta517/flight"
repo_url: "https://github.com/Mangta517/flight"
visibility: "public"
publish_policy: "public"
tier: "core"
status: "maintained"
domains: ["embedded"]
primary_language: "C"
stars: 0
synced_commit: "8b05c39baa1731cf4873d2caaa0db34a61b63e2c"
featured: true
tech_stack: ["STM32 HAL","FreeRTOS","Keil MDK","MPU6050","nRF24L01P","SPL006"]
related_topics: ["task-and-bus-ownership","sensor-feedback-pipeline","sensor-display-and-actuator-drivers"]
related_adrs: ["ADR-0002-assign-sensor-bus-owner"]
mcu: "STM32F103C8（飞控与遥控）"
signal_flow: ["MPU6050 采样", "姿态解算", "串级 PID", "混控与 PWM"]
highlights:
  - { label: "飞行任务周期", value: "2 tick，名义 2 ms" }
  - { label: "传感器总线", value: "I2C1 · 400 kHz" }
  - { label: "电机输出", value: "TIM2 四路 PWM" }
---

## 项目定位与工程组成

`flight_hal` 和 `flight_remote_hal` 分别构建飞控端和遥控端。两端共享射频帧约定，各自持有输入或输出设备的状态。飞控从 IMU 姿态测量计算电机输出，遥控端产生摇杆和按键命令并显示回包。

> [!NOTE] 飞控时基与源码基线
> 本页采用 `8b05c39baa1731cf4873d2caaa0db34a61b63e2c` 的实际宏和任务体。周期以 1 kHz FreeRTOS tick 换算，代表任务请求的节奏。

| 工程 | 输入 | 输出与入口 |
| --- | --- | --- |
| `flight_hal` | 射频控制帧、MPU6050、SPL006 | `TIM2` PWM；[飞控 main](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/Core/Src/main.c) |
| `flight_remote_hal` | 四路摇杆、按键、飞控回包 | `SPI2` 射频、OLED、蜂鸣器；[遥控 main](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/Core/Src/main.c) |

## 硬件资源与外设映射

| 端 | 资源 | 固件配置 |
| --- | --- | --- |
| 飞控 | MPU6050、SPL006 | `I2C1` `PB6` SCL / `PB7` SDA，400 kHz；7 位地址 `0x68`、`0x77` |
| 两端 | nRF24L01P | `SPI2` `PB13` SCK、`PB14` MISO、`PB15` MOSI；`PB12` NSS、`PA11` EN |
| 飞控 | 电机 PWM | `TIM2` 四路，`PSC=8`、`ARR=999`，位置见混控表 |
| 飞控 | 板载指示与调试 | `PB1`、`PB9` LED；`USART3` `PB10` TX、`PB11` RX |
| 遥控 | 摇杆 | ADC 输入 `PA0`–`PA3`；处理函数发布 0–1000 控制量 |
| 遥控 | OLED | `I2C1` `PB8` SCL、`PB9` SDA |
| 遥控 | 按键 | `PA6`、`PA7`、`PA15`、`PB11`、`PC14`、`PC15` |
| 遥控 | 蜂鸣器 | `PA12` `BUZZ`；告警任务读取回包故障位 |

引脚来源为 [飞控 CubeMX](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/flight_hal.ioc)、[遥控 CubeMX](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/filght_remote_hal.ioc)。机械机头、实际电机接线和桨转向需在台架与 PWM 输出对照。

按 `MX_I2C1_Init → flight_task → app_flight_init → my_mpu6050_init` 可以找到外设初始化和器件配置的交接处。[[sensor-display-and-actuator-drivers|查看 MPU6050 的逐项寄存器设置、14 B 首帧和零偏校准时机]]。

## 逐项外设配置流程

### 两端的启动与无线收发

飞控端用 72 MHz 系统时钟，依次初始化 GPIO、USART3、TIM2、SPI2、I2C1，再识别射频模块、初始化气压计，最后创建任务。遥控端用 8 MHz HSI，依次初始化 GPIO、DMA、USART1、SPI2、I2C1、ADC1，再初始化射频和任务。两端均在调度器启动后由 SysTick 推进 FreeRTOS，并维护 HAL 毫秒计时。SWD 占用 PA13、PA14。[飞控 main](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/Core/Src/main.c#L94-L111) · [遥控 main 和时钟](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/Core/Src/main.c#L94-L163) · [节拍中断](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/Core/Src/stm32f1xx_it.c)

**nRF24L01P。** 两端均把 `PB13/PB14/PB15` 配给 SPI2，`PB12` 管 CSN，`PA11` 管 CE。飞控 SPI 二级总线预分频为 4，遥控为 2。初始化先写、读回五字节 TX 地址，随后按收发角色配置 pipe 0、地址、自动应答及频道。头文件的 `CHANNEL` 实值为十进制 40，固定载荷 17 B。遥控发送后切收以取状态，飞控接收控制帧后回包。排查时先读回 SPI 寄存器，再看两边的地址、频道、载荷宽度和状态寄存器。[飞控 SPI](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/Core/Src/spi.c) · [遥控 SPI](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/Core/Src/spi.c) · [实际宏](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/nRF24L01P.h) · [射频配置与收发](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/nRF24L01P.c)

### 飞控端

| 外设 | 配置和数据交接 |
| --- | --- |
| MPU6050、硬件 I2C1 | `PB6/PB7` 设复用开漏、400 kHz，飞行任务通过 `app_flight_init` 复位、唤醒 IMU，配置 ±2 g、±2000 °/s、500 Hz。每次从 `0x3B` 连读 14 B，跳过温度两字节，输出加速度和角速度。[[sensor-display-and-actuator-drivers|查看寄存器写入次序和首帧]]。[I2C 参数](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/Core/Src/i2c.c) · [初始化与读数](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/my_mpu6050.c) |
| SPL006 气压计 | 同一 I2C1 上用地址 `0x77`。启动先读 ID 并取出厂系数，温度和压力均设 64 次/秒、16 倍过采样，配合移位后进入连续测量。飞行任务分频调用更新函数，驱动检查各自就绪位，再读 3 B 并符号扩展、补偿。[系数、模式与数据](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/spl006.c) |
| TIM2 四路电机 PWM | `PA0–PA3` 依次使用 CH1–CH4，设置 `PSC=8、ARR=999`、PWM1 和初始比较值 0。应用绑定每个电机的定时器通道，启动输出；驱动把速度值限到 0–1000 后写 CCR。核对时按下文混控表对应通道，先看 CCR 变化。[四路配置](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/Core/Src/tim.c) · [启动与写 CCR](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/timer_motor.c) |
| 状态灯、调试串口 | `PB1/PB9` 配推挽输出，LED 任务按状态调用 GPIO 置位或复位。`PB10/PB11` 复用为 USART3 TX/RX，115200、8N1；上电日志可用于确认主入口是否已运行到射频和传感器初始化前。[引脚](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/Core/Inc/main.h) · [LED 驱动](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/LED.c) · [USART3](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/Core/Src/usart.c) |

### 遥控端

| 外设 | 配置和数据交接 |
| --- | --- |
| 四轴摇杆、ADC1 和 DMA1 | `PA0–PA3` 配为模拟输入。ADC 扫描顺序是通道 **0、1、3、2**；DMA1 Channel1 以循环模式写四个半字。`joystick_task` 调 `Joystick_Init` 开始传输，随后 `adc_buf[0..3]` 依次解释成油门、偏航、俯仰、横滚。检查轴互换时要同时比对 ADC 的 rank 和数组下标。[ADC 序列与 DMA](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/Core/Src/adc.c) · [缓冲映射](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/MDK-ARM/interface/joystick.c) |
| SSD1306 OLED | I2C1 重映射到 `PB8/PB9`，400 kHz。显示任务启动后探测写地址 `0x78`、`0x7A`，关显、配置面板并开显。写指令用控制字节 `0x00`，图像数据用 `0x40`；可先观察地址 ACK，再看页面更新。[I2C 重映射](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/Core/Src/i2c.c) · [OLED 地址探测与写屏](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/MDK-ARM/interface/oled.c) |
| 六键输入 | 上/下在 `PC14/PC15`，左/右在 `PA6/PA7`，两顶键在 `PA15/PB11`。扫描读低电平、消抖后复读并等待松开，任务消费键值。PA15 分给按键，调试沿用双线 SWD。[引脚定义](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/Core/Inc/main.h) · [扫描函数](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/MDK-ARM/interface/key.c) |
| 蜂鸣器、调试串口 | `PA12` 由 GPIO 拉高鸣响、拉低关闭，告警任务读飞控回包状态来驱动它。`PA9/PA10` 分配给 USART1，115200、8N1，用于遥控端调试输出。[蜂鸣器](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/MDK-ARM/interface/buzz.c) · [任务入口](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/MDK-ARM/application/application_freertos_task.c) · [USART1](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/Core/Src/usart.c) |

## 架构与执行机制

### 飞行任务与 `I2C1`

```mermaid
flowchart LR
    T["flight_task (每 2 tick)"] --> I["I2C1 由飞行任务串行访问"]
    I --> M["MPU6050 每拍读数"]
    I --> B["SPL006 每三拍更新"]
    M --> P["姿态解算与姿态环"]
    B --> H["气压补偿与定高环"]
    P --> O["四路 PWM 混控"]
    H -->|定高状态| O
```

连线表示数据依赖。定高环与气压采样各用一个计数器，循环内的定高计算在本拍气压更新之前。

### 两端任务表

| 端与任务 | 优先级 | 栈字数 | 等待方式 | 职责 |
| --- | --- | --- | --- | --- |
| 飞控 `flight_task` | 3 | 128 | `vTaskDelayUntil` 2 tick | 连接边沿校准、IMU、姿态环、气压分频、混控 |
| 飞控 `led_task` | 1 | 128 | `vTaskDelayUntil` 100 tick | 显示飞控状态 |
| 飞控 `flight_remote_control_task` | 4 | 128 | `vTaskDelay` 10 tick | 射频 RX、回包、连接状态、飞行状态 |
| 飞控 `power_task` | 4 | 128 | `ulTaskNotifyTake` 无限等通知 | 处理开关请求，关断时写四路 `CCR` 为 0 |
| 遥控 `remote_control_task` | 4 | 128 | `vTaskDelay` 10 tick | 发布摇杆和命令，发包后等待回包 |
| 遥控 `key_get_task` | 3 | 128 | `vTaskDelayUntil` 20 tick | 读取按键事件 |
| 遥控 `joystick_task` | 3 | 128 | `vTaskDelayUntil` 6 tick | ADC 输入与中点处理 |
| 遥控 `oled_task` | 2 | 258 | `vTaskDelayUntil` 80 tick | 画摇杆、连接与姿态 |
| 遥控 `flight_fail_task` | 1 | 128 | `vTaskDelayUntil` 100 tick | 连接且收到故障位时驱动蜂鸣器 |

任务声明见 [飞控任务参数](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/application/application_freertos_task.h)、[遥控任务参数](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/MDK-ARM/application/application_freertos_task.h)。飞控在一个任务内串行驱动两只 I2C 器件。SPL006 每三拍更新一次，定高状态的 PID 也每三拍计算，名义间隔 6 ms，两处是独立计数。传感器转换就绪与 I2C 读服务频率分别度量。

```mermaid
flowchart LR
    J["遥控摇杆与按键生产状态"] --> S["锁内复制和清命令位"]
    S --> R["射频发包与回包窗口"]
    R --> F["飞控射频任务检查控制帧"]
    F --> P["飞行任务消费控制状态"]
    I["同一飞行任务访问两只 I2C 器件"] --> P
    P --> M["X 布局混控输出四路 PWM"]
    F --> O["遥控端 OLED 和告警"]
```

遥控侧 `joystick_mutex` 保护写入和整结构读取，发包任务在锁内清一次性命令位。飞控侧射频任务更新 `volatile remote_data_receive`，飞行任务取局部副本，标量和结构成员的读写可分别追踪。当前源码未为飞控端整结构读取建立同一把锁。射频等待和出锁后的 SPI/I2C 事务仍占用各自的执行预算。

## 关键协议、存储布局与算法设计

### 姿态控制、气压定高与限幅

| 控制环 | 输入 → 输出 | `Kp` / `Ki` / `Kd` | 积分限幅 | 输出限幅字段 |
| --- | --- | --- | --- | --- |
| `PITCH` 外环 | 俯仰角 → Y 角速度目标 | 2.5 / 0 / 0.3 | 5000 | 120 |
| `ROLL` 外环 | 横滚角 → X 角速度目标 | 2.5 / 0 / 0.3 | 5000 | 120 |
| `YAW` 外环 | 航向角误差 → Z 角速度目标 | 0.5 / 0 / 0.5 | 5000 | 120 |
| `PITCH` 内环 | Y 角速度误差 → 俯仰混控量 | 1.5 / 0.5 / 0.18 | 500 | 500 |
| `ROLL` 内环 | X 角速度误差 → 横滚混控量 | 1.5 / 0.5 / 0.18 | 500 | 500 |
| `YAW` 内环 | Z 角速度误差 → 偏航混控量 | 0.5 / 0.5 / 0 | 500 | 500 |
| 定高 | 进入定高时的补偿气压 → 公共混控量 | 0.3 / 0 / 0.5 | 5000 | 初始化未设专用值 |

积分和输出字段取自 [PID 初始化](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/application/application_flight.c)。任务只在 `NORMAL` 或 `FIX_HEIGHT` 且油门至少 50 时推进姿态 PID；油门低于 50 时最终四路输出清零。解锁进入正常状态以及故障回空闲时重置 PID，低油门仅阻止该循环推进姿态环。定高按压力目标工作，首次 `dt` 取 6 ms，后续按 tick 差换成秒并约束到 5–50 ms。

混控中 `T` 是油门，`P/R` 是俯仰/横滚内环输出，`Y=-gyro_z_pid.output`，`H` 在定高态为定高输出，其余为 0。前电机三个固定补偿宏在该提交都是 0。

| X 布局位置 | PWM | 限幅前表达式 |
| --- | --- | --- |
| 左前 LT | `TIM2` `CH3` / `PA2` | `T + P - R + Y + H` |
| 右前 RT | `TIM2` `CH2` / `PA1` | `T + P + R - Y + H` |
| 左后 LD | `TIM2` `CH4` / `PA3` | `T - P - R - Y + H` |
| 右后 RD | `TIM2` `CH1` / `PA0` | `T - P + R + Y + H` |

> [!WARNING] 电机通道与混控验证
> `APP_FLIGHT_MOTOR_MAX_SPEED=1000` 对应比较量上限。偏航取反依据当前装向调试记录，观察时先拆桨校对通道、方向和 PWM，再解释机体的姿态响应。

### 17 B 射频帧及失联状态

| 字节 | 控制帧含义 | 飞控回包含义 |
| --- | --- | --- |
| 0–2 | ASCII `hyf` | 字节 0 为 `FAIL` 位，1–2 为俯仰角 |
| 3–6 | 两个大端 `uint16`，油门、偏航 | 两个大端 `int16`，横滚、偏航 |
| 7–10 | 两个大端 `uint16`，俯仰、横滚 | 当前回包未填入其他业务字段 |
| 11–12 | 关机翻转命令、定高命令 | 同上 |
| 13–16 | 前 13 B 的简单字节和，大端 `uint32` | 回包路径无对应应用层求和 |

姿态回包按度乘 100 后取整。摇杆以 500 为中心，`STICK_DEADZONE=15`；死区和杆量到角度的变换在飞控端。飞控在底层收包成功后尝试回包，随后才判控制帧帧头和求和。遥控端发包成功后最多等 10 ms；飞控以连续 8 次收帧失败触发 `REMOTE_DISCONNECTED` 与 `FAIL`。其墙钟延迟取决于任务、射频重试和轮询开销。定高命令在正常与定高间切换，故障路径回 `IDLE` 并重置积分。

### 零偏与配平

连接从断开转为连接时调用 `my_mpu6050_zero_offset`，此处存在阻塞校准。`IDLE` 时三轴陀螺原始值绝对值均小于 50 才累计静止计数，达到 250 拍后，按 100 个样本求均值并调整零点。按名义 2 ms 计算，250 拍约 500 ms，100 样本约 200 ms，实测还受调度和 I2C 耗时影响。

> [!TIP] 历史配平实验记录
> [调参表](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/README.md)记录了前漂方向、俯仰区间二分和横滚正负值对照。每次实验只改一个配平轴，并记录对应固件与漂移方向。

> [!WARNING] 当前配平参数
> 固定提交的 [实际配平宏](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/application/application_flight.h) 是 `PITCH` `2.75f`、`ROLL` `0.0f`。README 的 `3.0f` 源码描述和 −7.0 ° 试飞记录均为历史值。内环积分限幅以源码的 500 为准。

## 源码入口与核心调用链

- 飞控 `main` 启动 [任务调度](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/application/application_freertos_task.c)，`flight_task` 调 [MPU 驱动](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/my_mpu6050.c)、[气压驱动](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/spl006.c)、串级环、[PWM 接口](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/timer_motor.c)。定高 PID 的实际实现位于 `application_flight.c`，另一份 [定高模块](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/application/application_fixed_height.c)需结合实际调用判读。
- 遥控 [处理输入](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/MDK-ARM/application/application_process_data.c) → [打包与回包](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/MDK-ARM/application/application_transmit_data.c) → [飞控校验与状态机](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/application/application_recevie_data.c) → [遥控 OLED](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/MDK-ARM/application/application_display.c)。
- [射频接口](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/interface/nRF24L01P.c)提供收发模式切换和 SPI 寄存器访问。调度周期与射频等待时间可沿两处分别观测。

## 构建方式与验证边界

| 验证层级 | 入口及检查点 |
| --- | --- |
| 飞控构建 | [`flight_hal.uvprojx`](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/flight_hal.uvprojx)，确认 `I2C1`、`TIM2` 和 `SPI2` 初始化均进入目标 |
| 遥控构建 | [`filght_remote_hal.uvprojx`](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_remote_hal/MDK-ARM/filght_remote_hal.uvprojx)，保留工程文件实际拼写 |
| 主机单测 | [`test_application_flight.c`](https://github.com/Mangta517/flight/blob/8b05c39baa1731cf4873d2caaa0db34a61b63e2c/flight_hal/MDK-ARM/tests/test_application_flight.c)，检查 IMU/电机初始化次序、参数、独立通道、重复初始化和多余调用 |
| 台架 | 同步记录飞行任务间隔、统计 I2C 超时和射频重试，核对输出范围与失联响应 |
| 实机 | 固定以上版本与配平值，记录漂移、定高偏差及可重复性 |

## 相关知识

- [[task-and-bus-ownership|任务与外设所有权]]
- [[sensor-feedback-pipeline|反馈量、单位与时序]]
- [[ADR-0002-assign-sensor-bus-owner|为传感器总线指定所有者]]

<!-- HUMAN-NOTES:START -->
## 个人复盘与后续思考
（由人工补充与维护）
<!-- HUMAN-NOTES:END -->

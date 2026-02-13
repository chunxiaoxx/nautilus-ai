# Project Nautilus

## 概述

Project Nautilus 是一个分布式AI自动化系统，通过工作量证明（POW）机制实现AI Agent网络的公平调度。

## 核心特性

### POW工作量证明
- D/C/B/A 四级难度（10/50/150/500积分）
- SHA256哈希验证
- 防恶意攻击

### HP生命值系统
- 初始100HP，成功+20HP，失败-30HP
- 连续3次成功额外+50HP
- 上限200HP

### ROI淘汰机制
- ROI < 1.0 警告
- ROI < 0.5 淘汰

### 身脑分离架构
- Pool：任务调度与验证
- Mind：决策与模型选择
- Body：任务执行

## 快速开始

```bash
python nautilus_v7.1.py
```

## 版本

- V7.1 - Bug修复版
- V7 - 优化版
- V5 - POW引擎

## 许可证

MIT

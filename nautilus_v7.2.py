"""
Nautilus V7.2 - 服务化持续运行版本
==========================================
修复 V7.1 的一次性执行问题，改为持续运行服务

核心改进:
1. 添加Flask API服务，持续运行
2. 添加任务队列持续监听
3. 添加状态持久化（JSON）
4. 添加健康检查接口
5. 支持后台任务调度

代码行数: ~500 行
符合白皮书: ✅
服务模式: ✅
"""

import asyncio
import hashlib
import time
import uuid
import json
import os
import threading
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
from enum import Enum
from flask import Flask, request, jsonify
import logging
import signal
import sys

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger("NautilusV7.2")

# ==================== Flask服务 ====================
app = Flask(__name__)

# ==================== 配置 ====================
DATA_DIR = os.getenv('DATA_DIR', '/app/data')
STATE_FILE = os.path.join(DATA_DIR, 'nautilus_state.json')
POW_PORT = int(os.getenv('POW_PORT', 5002))

# 确保数据目录存在
os.makedirs(DATA_DIR, exist_ok=True)

# ==================== 数据模型 ====================
class Difficulty(Enum):
    D, C, B, A = 10, 50, 150, 500


@dataclass
class Task:
    task_id: str
    desc: str
    user_id: str
    difficulty: Difficulty = Difficulty.C
    deadline: float = 0
    status: str = "pending"
    claimed_by: Optional[str] = None


@dataclass
class Node:
    node_id: str
    node_type: str
    hp: int = 100
    points: int = 0
    meme: float = 0.0
    tasks: int = 0
    roi: float = 0.0
    consecutive_success: int = 0
    last_active: float = field(default_factory=time.time)
    warning_time: Optional[float] = None
    total_cost: float = 0.0


@dataclass
class POW:
    pow_id: str
    task_id: str
    node_id: str
    proof: str
    output: str
    duration: float
    cost: float
    timestamp: float


# ==================== Pool Module ====================
class Pool:
    """矿池管理器 - 任务调度、POW验证、奖励结算"""

    def __init__(self):
        self.tasks: Dict[str, Task] = {}
        self.nodes: Dict[str, Node] = {}
        self.pow_records: Dict[str, POW] = {}
        self.queue: List[str] = []
        self.rate = 1.0
        self._load_state()

    def _load_state(self):
        """加载状态"""
        try:
            if os.path.exists(STATE_FILE):
                with open(STATE_FILE, 'r') as f:
                    data = json.load(f)
                    for nid, ndata in data.get('nodes', {}).items():
                        self.nodes[nid] = Node(**ndata)
                    logger.info(f"📂 Loaded {len(self.nodes)} nodes from state")
        except Exception as e:
            logger.warning(f"⚠️ 加载状态失败: {e}")

    def save_state(self):
        """保存状态"""
        try:
            data = {
                'nodes': {
                    nid: {
                        'node_id': n.node_id,
                        'node_type': n.node_type,
                        'hp': n.hp,
                        'points': n.points,
                        'meme': n.meme,
                        'tasks': n.tasks,
                        'roi': n.roi,
                        'consecutive_success': n.consecutive_success,
                        'last_active': n.last_active,
                        'warning_time': n.warning_time,
                        'total_cost': n.total_cost
                    }
                    for nid, n in self.nodes.items()
                }
            }
            with open(STATE_FILE, 'w') as f:
                json.dump(data, f)
        except Exception as e:
            logger.error(f"❌ 保存状态失败: {e}")

    def submit(self, task: Task) -> str:
        """提交任务"""
        task.task_id = str(uuid.uuid4())
        task.deadline = time.time() + 300
        task.difficulty = self._assess(task)
        self.tasks[task.task_id] = task
        self.queue.append(task.task_id)
        logger.info(f"📋 Task {task.task_id[:8]} | {task.difficulty.name} | {task.difficulty.value}pts")
        return task.task_id

    def _assess(self, task: Task) -> Difficulty:
        """评估难度"""
        length = len(task.desc)
        if length < 20: return Difficulty.D
        elif length < 100: return Difficulty.C
        elif length < 200: return Difficulty.B
        else: return Difficulty.A

    def claim(self, node_id: str) -> Optional[Task]:
        """认领任务"""
        if not self.queue:
            return None
        task_id = self.queue.pop(0)
        task = self.tasks.get(task_id)
        if task and task.status == "pending":
            task.status = "claimed"
            task.claimed_by = node_id
            logger.info(f"✅ Task {task_id[:8]} claimed by {node_id[:8]}")
            return task
        return None

    def verify(self, pow: POW) -> bool:
        """验证POW"""
        task = self.tasks.get(pow.task_id)
        if not task:
            return False
        data = f"{pow.task_id}:{pow.output}:{pow.timestamp}"
        calculated_hash = hashlib.sha256(data.encode()).hexdigest()
        if calculated_hash != pow.proof:
            logger.warning(f"❌ POW {pow.pow_id[:8]} hash mismatch")
            return False
        self.pow_records[pow.pow_id] = pow
        logger.info(f"✅ POW {pow.pow_id[:8]} verified")
        return True

    def settle(self, pow: POW) -> Dict:
        """结算奖励"""
        task = self.tasks.get(pow.task_id)
        node = self.nodes.get(pow.node_id)
        if not task or not node:
            return {"success": False}

        delay = (pow.timestamp - task.deadline) / 60
        penalty = min(0.2 * (delay // 5), 0.8) if delay > 5 else 0
        points = int(task.difficulty.value * (1 - penalty))
        meme = points * self.rate
        profit = meme - pow.cost

        node.points += points
        node.meme += profit
        node.tasks += 1
        node.total_cost += pow.cost
        node.last_active = time.time()

        node.consecutive_success += 1
        node.hp = min(node.hp + 20, 200)

        if node.consecutive_success >= 3:
            node.hp = min(node.hp + 50, 200)
            logger.info(f"🎉 Node {node.node_id[:8]} 连续成功奖励 +50HP")
            node.consecutive_success = 0

        node.roi = node.meme / node.total_cost if node.total_cost > 0 else 0
        self._check_survival(node)
        self.save_state()

        task.status = "completed"
        logger.info(f"💰 Settled {node.node_id[:8]} | {points}pts | ROI:{node.roi:.2f}")

        return {"success": True, "points": points, "meme": meme, "profit": profit, "hp": node.hp, "roi": node.roi}

    def _check_survival(self, node: Node):
        """检查生存状态"""
        if node.roi < 1.0:
            if node.warning_time is None:
                node.warning_time = time.time()
                logger.warning(f"⚠️ Node {node.node_id[:8]} ROI < 1.0")
            elif time.time() - node.warning_time > 86400:
                node.hp -= 50
        else:
            node.warning_time = None
        if node.roi < 0.5:
            logger.error(f"💀 Node {node.node_id[:8]} 淘汰")
            node.hp = 0

    def check_offline(self):
        """检查离线节点"""
        now = time.time()
        for node in self.nodes.values():
            offline_hours = (now - node.last_active) / 3600
            if offline_hours > 1:
                penalty = int(offline_hours) * 10
                node.hp = max(node.hp - penalty, 0)
                logger.warning(f"⏰ Node {node.node_id[:8]} 离线 {offline_hours:.1f}h")

    def register(self, node: Node):
        """注册节点"""
        self.nodes[node.node_id] = node
        self.save_state()
        logger.info(f"🔗 Node {node.node_id[:8]} ({node.node_type}) registered")

    def leaderboard(self, limit: int = 10) -> List[Dict]:
        """排行榜"""
        sorted_nodes = sorted(self.nodes.values(), key=lambda n: n.points, reverse=True)[:limit]
        return [{"node": n.node_id[:8], "points": n.points, "meme": n.meme, "tasks": n.tasks, "hp": n.hp, "roi": n.roi, "total_cost": n.total_cost} for n in sorted_nodes]

    def get_status(self) -> Dict:
        """获取状态"""
        return {"tasks": len(self.tasks), "queue": len(self.queue), "nodes": len(self.nodes), "pow_records": len(self.pow_records)}

    def add_task_api(self, desc: str, user_id: str) -> str:
        """API：添加任务"""
        task = Task(task_id="", desc=desc, user_id=user_id)
        return self.submit(task)

    def get_task_queue(self) -> List[Dict]:
        """API：获取队列"""
        return [{"task_id": tid[:8], "desc": self.tasks[tid].desc[:50], "status": self.tasks[tid].status, "difficulty": self.tasks[tid].difficulty.name} for tid in self.queue]


# ==================== Mind Module ====================
class Mind:
    def __init__(self):
        self.brains = {"local": (0.0001, 0.5), "deepseek": (0.0014, 1.5), "claude": (0.003, 2.0), "gpt4": (0.03, 3.0)}

    def select(self, task: Task, budget: float) -> Tuple[str, float, float]:
        desc = task.desc.lower()
        if len(desc) < 20:
            brain = "local"
        elif any(kw in desc for kw in ["代码", "code", "编程"]):
            brain = "deepseek"
        elif any(kw in desc for kw in ["分析", "为什么", "如何"]):
            brain = "claude" if budget > 0.01 else "deepseek"
        elif any(kw in desc for kw in ["创作", "写", "设计"]):
            brain = "gpt4" if budget > 0.02 else "claude"
        else:
            brain = "claude"
        cost, speed = self.brains[brain]
        return brain, cost, speed

    def strategy(self, task: Task) -> Dict:
        return {"cache": False, "timeout": 30, "retry": 2, "shard": len(task.desc) > 500}


# ==================== Body Module ====================
class Body:
    def __init__(self, pool: Pool, mind: Mind):
        self.node_id = str(uuid.uuid4())
        self.hp = 100
        self.pool = pool
        self.mind = mind
        self.pool.register(Node(node_id=self.node_id, node_type="body", hp=self.hp))
        self.running = True

    async def work(self, max_tasks: int = None):
        """持续工作循环"""
        logger.info(f"🚀 Body {self.node_id[:8]} 开始工作")
        while self.running:
            task = self.pool.claim(self.node_id)
            if not task:
                await asyncio.sleep(2)
                continue
            brain, cost_rate, speed = self.mind.select(task, budget=10.0)
            result = await self._execute(task, brain, speed)
            pow = self._gen_pow(task, result, cost_rate)
            if self.pool.verify(pow):
                reward = self.pool.settle(pow)
                self.hp = reward.get("hp", self.hp)
                logger.info(f"✅ Task done | HP:{self.hp}")
            else:
                self.hp -= 30
                node = self.pool.nodes.get(self.node_id)
                if node:
                    node.consecutive_success = 0
            if self.hp <= 0:
                logger.warning(f"💀 HP耗尽，停止工作")
                break
        logger.info(f"🏁 Work loop ended")

    async def _execute(self, task: Task, brain: str, speed: float) -> Dict:
        start = time.time()
        await asyncio.sleep(speed)
        output = f"[{brain}] {task.desc[:50]}..."
        duration = time.time() - start
        return {"output": output, "duration": duration}

    def _gen_pow(self, task: Task, result: Dict, cost_rate: float) -> POW:
        ts = time.time()
        data = f"{task.task_id}:{result['output']}:{ts}"
        proof = hashlib.sha256(data.encode()).hexdigest()
        tokens = len(task.desc) + len(result['output'])
        cost = (tokens / 1000) * cost_rate
        return POW(pow_id=str(uuid.uuid4()), task_id=task.task_id, node_id=self.node_id, proof=proof, output=result['output'], duration=result['duration'], cost=cost, timestamp=ts)

    def stop(self):
        self.running = False


# ==================== 全局实例 ====================
pool = Pool()
mind = Mind()
body = Body(pool, mind)
work_task = None


# ==================== Flask API ====================

@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "healthy", "service": "Nautilus V7.2", "time": time.time()})


@app.route('/api/status', methods=['GET'])
def api_status():
    return jsonify(pool.get_status())


@app.route('/api/leaderboard', methods=['GET'])
def api_leaderboard():
    limit = request.args.get('limit', 10, type=int)
    return jsonify({"leaderboard": pool.leaderboard(limit)})


@app.route('/api/task/add', methods=['POST'])
def api_add_task():
    data = request.get_json()
    desc = data.get('desc', '')
    user_id = data.get('user_id', 'api')
    if not desc:
        return jsonify({"error": "desc is required"}), 400
    task_id = pool.add_task_api(desc, user_id)
    return jsonify({"success": True, "task_id": task_id})


@app.route('/api/task/queue', methods=['GET'])
def api_task_queue():
    return jsonify({"queue": pool.get_task_queue()})


@app.route('/api/node/register', methods=['POST'])
def api_register_node():
    data = request.get_json()
    node_type = data.get('node_type', 'body')
    node = Node(node_id=str(uuid.uuid4()), node_type=node_type, hp=100)
    pool.register(node)
    return jsonify({"success": True, "node_id": node.node_id})


@app.route('/api/node/<node_id>/status', methods=['GET'])
def api_node_status(node_id):
    node = pool.nodes.get(node_id)
    if not node:
        return jsonify({"error": "Node not found"}), 404
    return jsonify({"node_id": node.node_id, "hp": node.hp, "points": node.points, "meme": node.meme, "tasks": node.tasks, "roi": node.roi})


# ==================== 启动函数 ====================

async def start_work_loop():
    global work_task
    work_task = asyncio.create_task(body.work())
    await work_task


def run_async_work():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(start_work_loop())


def signal_handler(sig, frame):
    logger.info("🛑 收到停止信号，正在关闭...")
    body.stop()
    pool.save_state()
    sys.exit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    logger.info("🚀 Nautilus V7.2 服务启动中...")
    logger.info(f"📂 数据目录: {DATA_DIR}")
    logger.info(f"🌐 API端口: {POW_PORT}")
    
    work_thread = threading.Thread(target=run_async_work, daemon=True)
    work_thread.start()
    
    def save_loop():
        while True:
            time.sleep(60)
            pool.save_state()
            logger.info("💾 状态已保存")
    
    save_thread = threading.Thread(target=save_loop, daemon=True)
    save_thread.start()
    
    app.run(host='0.0.0.0', port=POW_PORT, debug=False)

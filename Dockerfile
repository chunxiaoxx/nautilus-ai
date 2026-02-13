# Project Nautilus Dockerfile
# 基于Python镜像，遵循OpenClaw风格

FROM python:3.12-slim

# 设置工作目录
WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .

# 安装Python依赖
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码
COPY *.py ./

# 创建必要目录
RUN mkdir -p /app/data /app/logs /app/workspace

# 设置环境变量
ENV PYTHONUNBUFFERED=1
ENV POW_PORT=5002

# 暴露端口
EXPOSE 5002

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:5002/health || exit 1

# 启动命令
CMD ["python", "pow_api.py"]

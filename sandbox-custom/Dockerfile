FROM agentscope-registry.ap-southeast-1.cr.aliyuncs.com/agentscope/runtime-sandbox-base:custom

# 避免 apt 交互式提示
ENV DEBIAN_FRONTEND=noninteractive

# 安装中文字体 + weasyprint 系统依赖
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
      fonts-wqy-zenhei \
      fonts-noto-cjk \
      wget \
      cabextract \
      libpango-1.0-0 \
      libpangocairo-1.0-0 \
      libcairo2 \
      libgdk-pixbuf-2.0-0 \
      libffi-dev \
      libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && fc-cache -fv

# 安装微软核心字体（手动下载，ttf-mscorefonts-installer 在 bookworm 中已移除）
RUN mkdir -p /usr/share/fonts/truetype/msttcorefonts && \
    cd /usr/share/fonts/truetype/msttcorefonts && \
    wget -q http://sourceforge.net/projects/corefonts/files/The%20Final%20Release/3.2/msttcorefonts_2.5_all.deb -O msttcorefonts.deb && \
    dpkg -i msttcorefonts.deb 2>/dev/null || true && \
    rm -f msttcorefonts.deb && \
    fc-cache -fv

# 安装 Node.js 相关包（需要容器内有 node/npm）
RUN npm install -g react react-dom sharp react-icons

# 安装 Python 包
RUN pip install matplotlib python-docx openpyxl weasyprint requests --break-system-packages

# 保留原镜像的 ENTRYPOINT 和 CMD（启动 nginx + supervisord）
ENTRYPOINT ["/bin/bash"]
CMD ["/usr/local/bin/start.sh"]

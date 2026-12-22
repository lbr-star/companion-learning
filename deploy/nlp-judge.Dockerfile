# NLP 课程编程题判题容器镜像（离线内置 jieba / numpy / pandas / scikit-learn / nltk / CPU-only PyTorch 及常用 NLTK 语料）
#
# 离线可复现构建流程（国内云服务器推荐，避免构建期访问 GitHub/jsDelivr 超时）：
#   1. 在网络通畅的开发机准备离线语料压缩包：
#        python deploy/prepare-nlp-nltk-data.py --archive nltk_data.tar.gz
#   2. 上传 nltk_data.tar.gz 到服务器后执行一键构建与自检：
#        sudo bash deploy/build-nlp-judge.sh --nltk-archive /tmp/nltk_data.tar.gz
#
# 如本机可直接访问外网，也可直接执行（已通过 .dockerignore 限制仅发送语料目录）：
#   docker build -f deploy/nlp-judge.Dockerfile -t companion-nlp-judge:py312 .
#
# 启用示例（在 /etc/companion/companion.env 中配置）：
#   CODE_EXECUTOR_IMAGE=companion-nlp-judge:py312
#   CODE_EXECUTOR_MEMORY=512m
#   CODE_EXECUTOR_TMPFS_SIZE=32m
#   CODE_EXECUTOR_TOTAL_TIMEOUT=20
#   CODE_EXECUTOR_QUEUE_WAIT=5
#
# 注意：2 核 2G 单班部署时，请先用真实 scikit-learn 题实测整机峰值 RSS，
# 确保单容器串行执行时不触发持续 Swap（超过 256 MiB）。

FROM python:3.12-slim

ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu
ARG NLTK_DATA_BASE_URL=https://cdn.jsdelivr.net/gh/nltk/nltk_data@gh-pages/packages

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    NLTK_DATA=/usr/local/share/nltk_data \
    TORCH_HOME=/tmp/torch \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

RUN pip install --no-cache-dir -i "${PIP_INDEX_URL}" \
    "jieba==0.42.1" \
    "numpy>=1.26,<3" \
    "pandas>=2.2,<3" \
    "scikit-learn>=1.5,<2" \
    "nltk>=3.9,<4" \
    && pip install --no-cache-dir \
       --index-url "${TORCH_INDEX_URL}" \
       --extra-index-url "${PIP_INDEX_URL}" \
       "torch>=2.5,<2.9"

# 优先使用本地预先放入 deploy/nlp-judge-nltk/ 的离线语料压缩包；缺失时再回退到在线下载
COPY deploy/nlp-judge-nltk /tmp/nltk_zips
RUN set -e; \
    for spec in \
      tokenizers/punkt_tab \
      corpora/stopwords \
      corpora/wordnet \
      taggers/averaged_perceptron_tagger_eng; do \
      cat="${spec%/*}"; name="${spec#*/}"; \
      mkdir -p "${NLTK_DATA}/${cat}"; \
      local_zip="/tmp/nltk_zips/${cat}/${name}.zip"; \
      if [ -f "${local_zip}" ]; then \
        echo "Extracting offline NLTK ${spec} ..."; \
        python -c "import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" \
          "${local_zip}" "${NLTK_DATA}/${cat}"; \
      else \
        echo "Downloading NLTK ${spec} ..."; \
        python -c "import io, sys, urllib.request, zipfile; url, dst = sys.argv[1], sys.argv[2]; req = urllib.request.Request(url, headers={'User-Agent': 'companion-nlp-judge/1.0'}); data = urllib.request.urlopen(req, timeout=45).read(); zipfile.ZipFile(io.BytesIO(data)).extractall(dst)" \
          "${NLTK_DATA_BASE_URL}/${cat}/${name}.zip" "${NLTK_DATA}/${cat}" \
        || python -c "import io, sys, urllib.request, zipfile; url, dst = sys.argv[1], sys.argv[2]; req = urllib.request.Request(url, headers={'User-Agent': 'companion-nlp-judge/1.0'}); data = urllib.request.urlopen(req, timeout=45).read(); zipfile.ZipFile(io.BytesIO(data)).extractall(dst)" \
          "https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/${cat}/${name}.zip" "${NLTK_DATA}/${cat}"; \
      fi; \
    done; \
    rm -rf /tmp/nltk_zips; \
    chmod -R a+rX "${NLTK_DATA}"

# 静默 jieba 默认的 DEBUG 启动日志（避免污染 stderr 导致判题误判），预编译字节码并预生成只读词典缓存加速启动
RUN python -c "import jieba, pathlib; \
    p = pathlib.Path(jieba.__file__); \
    s = p.read_text(encoding='utf-8'); \
    s = s.replace('default_logger.setLevel(logging.DEBUG)', 'default_logger.setLevel(logging.WARNING)', 1); \
    s = s.replace('self.cache_file = None', \"self.cache_file = '/usr/local/share/jieba.cache'\", 1); \
    p.write_text(s, encoding='utf-8')" \
    && python -m compileall -f -q /usr/local/lib/python3.12/site-packages/jieba /usr/local/lib/python3.12/site-packages/pandas /usr/local/lib/python3.12/site-packages/torch \
    && chmod -R a+rX /usr/local/lib/python3.12/site-packages/jieba /usr/local/lib/python3.12/site-packages/pandas /usr/local/lib/python3.12/site-packages/torch \
    && python -c "import jieba; jieba.initialize()" \
    && chmod 644 /usr/local/share/jieba.cache

#!/usr/bin/env bash
set -euo pipefail

# 在生产或开发机上可复现构建 companion-nlp-judge:py312 并执行离线沙箱自检。
# 用法：
#   sudo bash deploy/build-nlp-judge.sh --nltk-archive /tmp/nltk_data.tar.gz
#   sudo bash deploy/build-nlp-judge.sh

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
image_tag="${CODE_EXECUTOR_IMAGE:-companion-nlp-judge:py312}"
pip_index_url="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
torch_index_url="${TORCH_INDEX_URL:-https://download.pytorch.org/whl/cpu}"
nltk_archive=""
cleanup_zips=0

while (($# > 0)); do
  case "$1" in
    --nltk-archive)
      nltk_archive="${2:?--nltk-archive requires a path}"
      shift 2
      ;;
    --image)
      image_tag="${2:?--image requires a value}"
      shift 2
      ;;
    --pip-index-url)
      pip_index_url="${2:?--pip-index-url requires a value}"
      shift 2
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "${DOCKER_HOST:-}" ]] && id -u companion >/dev/null 2>&1; then
  companion_uid="$(id -u companion)"
  if [[ -S "/run/user/${companion_uid}/docker.sock" ]]; then
    export DOCKER_HOST="unix:///run/user/${companion_uid}/docker.sock"
  fi
fi

if [[ -n "$nltk_archive" ]]; then
  python3 "$repo_root/deploy/prepare-nlp-nltk-data.py" --from-archive "$nltk_archive"
  cleanup_zips=1
fi

cleanup() {
  if (( cleanup_zips == 1 )); then
    find "$repo_root/deploy/nlp-judge-nltk" -type f -name '*.zip' -delete || true
  fi
}
trap cleanup EXIT

docker build \
  -f "$repo_root/deploy/nlp-judge.Dockerfile" \
  --build-arg "PIP_INDEX_URL=${pip_index_url}" \
  --build-arg "TORCH_INDEX_URL=${torch_index_url}" \
  -t "$image_tag" \
  "$repo_root"

echo "=== Running offline NLP sandbox smoke test ==="
docker run --rm \
  --network none --read-only \
  --memory 512m --memory-swap 512m --pids-limit 64 \
  --cap-drop ALL --security-opt no-new-privileges \
  --user 65534:65534 --workdir /tmp \
  --tmpfs /tmp:rw,noexec,nosuid,size=32m \
  -e OPENBLAS_NUM_THREADS=1 -e OMP_NUM_THREADS=1 -e MKL_NUM_THREADS=1 -e NUMEXPR_NUM_THREADS=1 \
  -i "$image_tag" python -I -c '
import contextlib, io, json, resource, time
t0 = time.perf_counter()
out, err = io.StringIO(), io.StringIO()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
    import jieba, numpy as np, pandas as pd, nltk, torch
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    from nltk.corpus import stopwords
    from nltk.stem import WordNetLemmatizer
    segs = jieba.lcut("自然语言处理是一门有趣的课程")
    df = pd.read_csv(io.StringIO("word,cnt\n自然语言,2\n处理,1\n"))
    df_sum = int(df["cnt"].sum())
    X = TfidfVectorizer().fit_transform([" ".join(segs), "自然语言 处理"])
    sim = float(cosine_similarity(X[0], X[1])[0, 0])
    toks = nltk.word_tokenize("Natural language processing is fun!")
    sw = len(stopwords.words("english"))
    lemma = WordNetLemmatizer().lemmatize("studies", pos="n")
    pos = nltk.pos_tag(["Natural", "language"])
    t_sum = float(torch.tensor([1.0, 2.0]).sum().item())
    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    elapsed = time.perf_counter() - t0
    print(f"OK pd={pd.__version__} torch={torch.__version__} t_sum={t_sum:.1f} df_sum={df_sum} segs={len(segs)} sim={sim:.2f} toks={len(toks)} sw={sw} lemma={lemma} pos={len(pos)} rss={rss_mb:.1f}MB dt={elapsed:.2f}s")
res = {"stdout": out.getvalue(), "stderr": err.getvalue()}
print(json.dumps(res, ensure_ascii=False))
assert res["stderr"] == "", f"Non-empty stderr: {res}"
assert res["stdout"].startswith("OK "), f"Unexpected stdout: {res}"
'
echo "NLP_JUDGE_BUILD_OK image=${image_tag}"

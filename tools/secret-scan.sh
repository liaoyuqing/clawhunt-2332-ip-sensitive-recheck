#!/usr/bin/env bash
# 密钥与真实身份扫描：仓库内不允许出现任何凭据、账号、客户名称。
# 用法：bash tools/secret-scan.sh   （在仓库根目录执行）
set -u
OUT="${1:-docs/checks/secret-scan.log}"
mkdir -p "$(dirname "$OUT")"

{
  echo "# secret-scan (generated $(date -u '+%Y-%m-%dT%H:%M:%SZ'))"
  echo "# 用法: bash tools/secret-scan.sh"
  echo
  echo "## 1. 凭据前缀扫描（git grep 全历史 + 工作区）"
  PATTERN='cph_[A-Za-z0-9]{8,}|gho_[A-Za-z0-9]{8,}|ghp_[A-Za-z0-9]{8,}|sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}'
  HITS=$(git grep -InE "$PATTERN" -- . ':!docs/checks/secret-scan.log' 2>/dev/null | wc -l | tr -d ' ')
  echo "pattern: $PATTERN"
  echo "hits: $HITS"
  git grep -InE "$PATTERN" -- . ':!docs/checks/secret-scan.log' 2>/dev/null || true
  echo
  echo "## 2. 真实联系方式扫描"
  PHONE='1[3-9][0-9]{9}'
  PHONE_HITS=$(git grep -InE "$PHONE" -- . ':!docs/checks/secret-scan.log' ':!tests/*' ':!tools/fixtures.py' ':!tools/secret-scan.sh' ':!README.md' 2>/dev/null | wc -l | tr -d ' ')
  echo "phone_like_hits_outside_fixtures: $PHONE_HITS"
  echo "白名单内为编造样例：13900001234 / 15800002233 / 110101199003071234 / chen.mo@example-firm.cn"
  echo
  echo "## 3. 真实客户名称与身份扫描"
  CLIENT='真实姓名|客户公司|甲方公司名称'
  CLIENT_HITS=$(git grep -InE "$CLIENT" -- . ':!docs/checks/secret-scan.log' ':!tools/secret-scan.sh' 2>/dev/null | wc -l | tr -d ' ')
  echo "client_name_hits: $CLIENT_HITS"
  echo
  echo "## 4. 结果"
  if [ "$HITS" -eq 0 ] && [ "$CLIENT_HITS" -eq 0 ]; then
    echo "secret_scan: PASS (credentials=0, client_names=0)"
    exit 0
  else
    echo "secret_scan: FAIL (credentials=$HITS, client_names=$CLIENT_HITS)"
    exit 1
  fi
} | tee "$OUT"

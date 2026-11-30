#!/usr/bin/env bash
# Prepare two demo customers for the live demo and print what to type in the portal.
#   - Sender:   signed up, KYC approved, savings account with at least Nu. 50,000
#   - Receiver: signed up, KYC approved, savings account (the transfer goes here)
# Safe to run again: existing customers are reused, money is topped up only when low.
#
#   GW=http://api.localtest.me ./scripts/demo-customers.sh
set -euo pipefail
GW=${GW:-http://api.localtest.me}
PASS='Passw0rd!'
SENDER_EMAIL=demo.sender@example.com
SENDER_NAME="Dechen Wangmo"
RECEIVER_EMAIL=demo.receiver@example.com
RECEIVER_NAME="Tashi Dorji"

call() { # call METHOD PATH [TOKEN] [BODY] [IDEMPOTENCY_KEY]
  local args=(-s -X "$1" "$GW$2" -H 'Content-Type: application/json')
  [[ -n "${3:-}" ]] && args+=(-H "Authorization: Bearer $3")
  [[ -n "${4:-}" ]] && args+=(-d "$4")
  [[ -n "${5:-}" ]] && args+=(-H "Idempotency-Key: $5")
  curl "${args[@]}"
}
login() { call POST /v1/auth/login "" "{\"email\":\"$1\",\"password\":\"$2\"}" | jq -r '.tokens.access_token // empty'; }

OPS=$(login ops@bank.local Bank@12345)
[[ -n "$OPS" ]] || { echo "Cannot sign in as ops@bank.local. Is the bank running? (GW=$GW)"; exit 1; }

# ensure_customer NAME EMAIL -> prints "token account_id account_number"
ensure_customer() {
  local name=$1 email=$2 tok msg code case_id acc
  tok=$(login "$email" "$PASS")
  if [[ -z "$tok" ]]; then
    msg=$(call POST /v1/auth/register "" "{\"full_name\":\"$name\",\"email\":\"$email\",\"phone\":\"17$RANDOM$RANDOM\",\"password\":\"$PASS\"}" | jq -r '.message // empty')
    code=$(sed -n 's/.*code: \([0-9]\{6\}\).*/\1/p' <<<"$msg")
    call POST /v1/auth/verify-email "" "{\"email\":\"$email\",\"code\":\"$code\"}" >/dev/null
    tok=$(login "$email" "$PASS")
    [[ -n "$tok" ]] || { echo "Could not create $email" >&2; exit 1; }
  fi
  if [[ "$(call GET /v1/customers/me "$tok" | jq -r '.id // empty')" == "" ]]; then
    call POST /v1/customers/me "$tok" "{\"full_name\":\"$name\",\"date_of_birth\":\"1999-03-21\",\"address\":\"Changzamtog\",\"city\":\"Thimphu\"}" >/dev/null
  fi
  if [[ "$(call GET /v1/kyc/me "$tok" | jq -r '.status // empty')" != "APPROVED" ]]; then
    case_id=$(call GET /v1/kyc/me "$tok" | jq -r '.id // empty')
    if [[ -z "$case_id" ]]; then
      case_id=$(call POST /v1/kyc "$tok" "{\"document_type\":\"CID\",\"document_number\":\"1$(printf '%010d' $RANDOM$RANDOM | cut -c1-10)\",\"date_of_birth\":\"1999-03-21\"}" | jq -r .id)
    fi
    call POST "/v1/staff/kyc/$case_id/review" "$OPS" '{"approve":true,"note":"demo"}' >/dev/null
  fi
  acc=$(call GET /v1/accounts "$tok" | jq -r '[.accounts[]? | select(.status=="ACTIVE")][0] | "\(.id) \(.account_number)" // empty')
  if [[ -z "$acc" || "$acc" == "null null" ]]; then
    acc=$(call POST /v1/accounts "$tok" '{"type":"SAVINGS","nickname":"Main"}' | jq -r '"\(.id) \(.account_number)"')
  fi
  echo "$tok $acc"
}

read -r S_TOK S_ACC S_NUM < <(ensure_customer "$SENDER_NAME" "$SENDER_EMAIL")
read -r _ _ R_NUM < <(ensure_customer "$RECEIVER_NAME" "$RECEIVER_EMAIL")

# Top up the sender to keep at least Nu. 50,000 available (amounts are in chhertrum: Nu. 1 = 100).
BAL=$(call GET "/v1/accounts/$S_ACC" "$S_TOK" | jq -r '.available_balance // 0')
if (( BAL < 5000000 )); then
  call POST /v1/staff/transactions/deposit "$OPS" "{\"account_id\":\"$S_ACC\",\"amount\":\"10000000\"}" "demo-topup-$(date +%s)" >/dev/null
  BAL=$(call GET "/v1/accounts/$S_ACC" "$S_TOK" | jq -r '.available_balance')
fi

cat <<EOF

Demo customers are ready.

  Sign in to http://bank.localtest.me as the SENDER:
    Email:     $SENDER_EMAIL
    Password:  $PASS
    Balance:   Nu. $((BAL / 100))

  Send the transfer to the RECEIVER ($RECEIVER_NAME), account number on the next line.
  Double-click it to select only the 12 digits, then copy with Ctrl+Shift+C:

$R_NUM
EOF

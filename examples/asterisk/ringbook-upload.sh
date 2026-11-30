#!/bin/sh
# Sends one finished recording to Ringbook's signed upload endpoint, then deletes the local file.
# Usage: ringbook-upload.sh CALL_ID CALLER CALLED STARTED_AT FILE
# Needs RINGBOOK_URL (for example https://ringbook.example.de) and RINGBOOK_UPLOAD_SECRET,
# plus sh, openssl, sha256sum and curl. Expects 8 kHz 16-bit mono WAV, as MixMonitor writes by default.
set -eu

: "${RINGBOOK_URL:?set RINGBOOK_URL}"
: "${RINGBOOK_UPLOAD_SECRET:?set RINGBOOK_UPLOAD_SECRET}"

call_id=$1
caller=$2
called=$3
started_at=$4
file=$5

bytes=$(wc -c < "$file")
duration=$(( (bytes - 44) / 16000 ))
[ "$duration" -lt 0 ] && duration=0
sha=$(sha256sum "$file" | cut -d ' ' -f 1)
timestamp=$(date +%s)

# The signature covers the timestamp and, one per line: call id, caller, called number,
# start time, duration and the SHA-256 of the audio.
message=$(printf '%s.%s\n%s\n%s\n%s\n%s\n%s' "$timestamp" "$call_id" "$caller" "$called" "$started_at" \
    "$duration" "$sha")
signature=$(printf '%s' "$message" | openssl dgst -sha256 -hmac "$RINGBOOK_UPLOAD_SECRET" -r | cut -d ' ' -f 1)

curl --fail --silent --show-error --max-time 120 --retry 3 \
    -H "X-Ringbook-Timestamp: $timestamp" \
    -H "X-Ringbook-Signature: v1=$signature" \
    --form-string "call_id=$call_id" \
    --form-string "caller=$caller" \
    --form-string "called=$called" \
    --form-string "started_at=$started_at" \
    --form-string "duration_seconds=$duration" \
    -F "audio=@$file;type=audio/wav" \
    "$RINGBOOK_URL/telephony/upload" > /dev/null

rm -f "$file"

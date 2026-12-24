#!/bin/sh
# Starts the server of one local model entry on 127.0.0.1, in the foreground,
# after checking the weights against the entry's hash.
#
#   scripts/local_model.sh SETTINGS NAME WEIGHTS
#
# The server gets no variable of your shell but the ones named here, and
# downloads and usage reports are off, so it reads only the weights given.
set -eu

[ $# -eq 3 ] || { echo "usage: $0 SETTINGS NAME WEIGHTS" >&2; exit 2; }
settings=$1 name=$2 weights=$3
repo="$(cd "$(dirname "$0")/.." && pwd)"

field() {
  uv run --project "$repo" lamplighter models field --settings "$settings" "$name" "$1"
}

want=$(field weights_sha256)
have=$(uv run --project "$repo" lamplighter models weights-hash "$weights")
if [ "$want" != "$have" ]; then
  echo "the weights do not match the settings for $name" >&2
  exit 1
fi

# Each field is read into its own variable first: a failed read in a pipe
# would give the pipe's last status, and `set -e` would not stop.
server=$(field server)
server=${server%% *}
dir=$(field server_dir)
case $dir in
  "~/"*) dir="$HOME/${dir#"~/"}" ;;
esac
url=$(field base_url)
port=${url##*:}
port=${port%/}
model=$(field model)
window=$(field window)
slots=$(field concurrent_requests)
cap=$(field thinking_cap)

# Each model's advised sampling with thinking on, from its model card,
# and the KV cache one token takes, from its config: the full-attention
# layers, KV heads and head size. Qwen3.6 takes the card's setting for
# precise coding, because the work here is tool calls and code; its setting
# for general tasks adds a presence penalty that pushes the model away from
# repeating a path or a key it already wrote. Qwen4 takes its card's
# setting for thinking mode, the one its bench trials ran with. Every
# setting leaves the presence penalty at 0, which every server already
# uses, so it is not sent. Qwen4's recurrent layers keep a state of fixed
# size, which no token adds to. Its KV size is the one llama.cpp b12977
# allocated on this Mac: 20,480 bytes for the keys and values of its 10
# attention layers, and 5,120 for the keys its attention indexer keeps.
#   Qwen4-35B-A3B: https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF (its
#   card, at revision 85a5118, read on 5 December 2026)
#   Qwen3.6-35B-A3B: https://huggingface.co/Qwen/Qwen3.6-35B-A3B
#   Qwen3.8-27B: https://huggingface.co/Qwen/Qwen3.8-27B
#   Qwen3-4B: https://huggingface.co/Qwen/Qwen3-4B (its card's thinking
#   mode; 36 layers, 8 KV heads of 128, so 36 x 8 x 128 x 2 x 2 bytes),
#   the small model a comparison of models was first checked with
case $(basename "$weights") in
  *Qwen4-35B-A3B*) temp=1.0 top_p=0.95 top_k=20 min_p=0 kv_bytes=25600 ;;
  *Qwen3.6-35B-A3B*) temp=0.6 top_p=0.95 top_k=20 min_p=0 kv_bytes=20480 ;;
  *Qwen3.8-27B*) temp=1.0 top_p=0.95 top_k=20 min_p=0 kv_bytes=65536 ;;
  *Qwen3-4B*) temp=0.6 top_p=0.95 top_k=20 min_p=0 kv_bytes=147456 ;;
  *)
    echo "no sampling is known for the weights $(basename "$weights")" >&2
    exit 2
    ;;
esac

# The share of the GPU's working set vllm-metal may take for its weights
# and KV pool together. It takes 0.92 unless told. This Mac's working set
# is 55,662,788,608 bytes, so 0.55 gives 30.6 GB, under the bake-off's
# memory limit of 32 GB, and 0.60 would give 33.4 GB. On another Mac, take
# the largest step of 0.05 that stays under the limit.
vllm_fraction=0.55

case $server in
  llama.cpp)
    # Weights split over several GGUF files are given as their folder, so
    # the hash covers every part. llama-server is given the first part and
    # opens the others itself. Weights in one file can sit in a folder too,
    # as `models fetch` keeps every model's: that file is then its only
    # GGUF file, and no part of a split. The file that lets the model see
    # images, which llama.cpp's own tools name mmproj, is counted apart.
    file=$weights projector=
    if [ -d "$weights" ]; then
      set -- "$weights"/*-00001-of-*.gguf
      if [ ! -f "$1" ]; then
        set --
        for one in "$weights"/*.gguf; do
          case ${one##*/} in mmproj*) ;; *) set -- "$@" "$one" ;; esac
        done
        case ${1-} in
          *-[0-9][0-9][0-9][0-9][0-9]-of-[0-9][0-9][0-9][0-9][0-9].gguf) set -- ;;
        esac
      fi
      if [ $# -ne 1 ] || [ ! -f "${1-}" ]; then
        echo "no single first part of the weights in $weights" >&2
        exit 1
      fi
      file=$1
      set -- "$weights"/mmproj*.gguf
      if [ $# -ne 1 ]; then
        echo "more than one mmproj file in $weights" >&2
        exit 1
      fi
      [ ! -f "$1" ] || projector=$1
    fi
    # The thinking cap: once a reply has thought for this many tokens,
    # llama-server closes the thinking with the note below, and the model
    # answers from what it has. Without a cap, Qwen4 at times thought until
    # the reply's limit and gave an empty or cut reply. The note is the one
    # the bench measured the cap with.
    if [ "$cap" = none ]; then
      set --
    else
      set -- --reasoning-budget "$cap" --reasoning-budget-message \
        "Considering the limited time, I have to give the solution based on the thinking directly now."
    fi
    [ -z "$projector" ] || set -- "$@" --mmproj "$projector"
    # llama-server can keep past prompts in memory beside each slot's own KV
    # cache, up to 8 GiB unless told. Qwen4 gets 4 GiB: without it, going back
    # to an earlier chat of 27,000 tokens read them all again for 21 seconds,
    # and with it for under 1. At 2 GiB two such chats pushed each other out.
    # Qwen4's file also holds a small head that guesses the next tokens, 2 at
    # a time. The model checks each guess and keeps only those it would have
    # written, so its answers are as good, and come at 66 tokens a second
    # in place of 52. Reading a prompt gets about 15% slower. Both were
    # measured with Qwen4 only, so for the others the cache is off, and their
    # memory is the weights, the slots and their buffers.
    case $(basename "$weights") in
      *Qwen4-35B-A3B*)
        set -- --cache-ram 4096 --spec-type draft-mtp --spec-draft-n-max 2 "$@"
        ;;
      *) set -- --cache-ram 0 "$@" ;;
    esac
    bin="$dir/bin"
    exec env -i HOME="$HOME" PATH="$bin:/usr/bin:/bin" \
      HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
      "$bin/llama-server" --host 127.0.0.1 --port "$port" -m "$file" \
      --alias "$model" --jinja -np "$slots" -c "$((window * slots))" --no-webui \
      --temp "$temp" --top-p "$top_p" --top-k "$top_k" --min-p "$min_p" "$@"
    ;;
  vllm-metal)
    # Text only: Qwen3.8's weights name an image processor this vLLM's
    # transformers does not have, and the image parts are not used here.
    bin="$dir/.venv/bin"
    sampling="{\"temperature\": $temp, \"top_p\": $top_p, \"top_k\": $top_k, \"min_p\": $min_p}"
    exec env -i HOME="$HOME" PATH="$bin:/usr/bin:/bin" \
      HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
      VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 \
      "$bin/vllm" serve "$weights" --host 127.0.0.1 --port "$port" \
      --served-model-name "$model" --max-model-len "$window" \
      --max-num-seqs "$slots" --gpu-memory-utilization "$vllm_fraction" \
      --enable-auto-tool-choice --tool-call-parser qwen3_coder \
      --reasoning-parser qwen3 --enable-prompt-tokens-details \
      --language-model-only --override-generation-config "$sampling"
    ;;
  mlx-lm)
    bin="$dir/.venv/bin"
    exec env -i HOME="$HOME" PATH="$bin:/usr/bin:/bin" \
      HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
      "$bin/mlx_lm.server" --host 127.0.0.1 --port "$port" --model "$weights" \
      --decode-concurrency "$slots" --prompt-concurrency "$slots" \
      --prompt-cache-bytes "$((kv_bytes * window * slots))" \
      --allowed-origins "http://127.0.0.1:$port" \
      --temp "$temp" --top-p "$top_p" --top-k "$top_k" --min-p "$min_p"
    ;;
  *)
    echo "unknown server: $server" >&2
    exit 2
    ;;
esac

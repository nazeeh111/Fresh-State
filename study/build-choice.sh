#!/bin/sh
set -eu
# LLAMA_SRC is a checkout of ggml-org/llama.cpp. LLAMA_LIB contains its shared libraries.
: "${LLAMA_SRC:?set LLAMA_SRC}"
: "${LLAMA_LIB:?set LLAMA_LIB}"
mkdir -p .local
c++ -O2 -std=c++17 -I"$LLAMA_SRC/include" -I"$LLAMA_SRC/ggml/include" study/choice.cpp \
  -L"$LLAMA_LIB" -Wl,-rpath,"$LLAMA_LIB" -lllama -o .local/choice-budget

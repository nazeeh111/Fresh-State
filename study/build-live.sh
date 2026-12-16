#!/bin/sh
set -eu
: "${LLAMA_SRC:?set LLAMA_SRC}"
: "${LLAMA_LIB:?set LLAMA_LIB}"
mkdir -p .local
c++ -O2 -std=c++17 -I"$LLAMA_SRC/include" -I"$LLAMA_SRC/ggml/include" study/free.cpp \
    -L"$LLAMA_LIB" -Wl,-rpath,"$LLAMA_LIB" -lllama -o .local/free

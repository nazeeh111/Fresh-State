// Greedy single-token tool routing for local GGUF models. No generated code runs.
// stdin: byte_count count_of_valid_letters remaining_budget newline prompt
// stdout: input_token_count followed by logits for A, B, ... (one line).
#include <llama.h>
#include <algorithm>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    llama_backend_init();
    auto mp = llama_model_default_params();
    ggml_backend_dev_t devices[] = {nullptr};
    mp.devices = devices;
    mp.n_gpu_layers = 0;
    auto model = llama_model_load_from_file(argv[1], mp);
    if (!model) return 3;
    auto vocab = llama_model_get_vocab(model);
    auto cp = llama_context_default_params();
    cp.n_ctx = cp.n_batch = 512;
    cp.n_threads = cp.n_threads_batch = 1;
    cp.offload_kqv = cp.op_offload = false;
    auto ctx = llama_init_from_model(model, cp);
    if (!ctx) return 4;
    auto batch = llama_batch_ext_init(ctx);
    if (!batch) return 5;
    llama_token labels[16];
    for (int i = 0; i < 16; ++i) {
        char c = 'A' + i;
        if (llama_tokenize(vocab, &c, 1, &labels[i], 1, false, false) != 1) return 6;
    }
    std::cout << "READY" << std::endl;
    int bytes, width, remaining;
    while (std::cin >> bytes >> width >> remaining) {
        if (bytes < 1 || bytes > 65536 || width < 2 || width > 16 || std::cin.get() != '\n') return 7;
        std::string input(bytes, ' ');
        if (!std::cin.read(&input[0], bytes)) return 8;
        std::vector<llama_token> tokens(bytes + 32);
        int n = llama_tokenize(vocab, input.data(), bytes, tokens.data(), int(tokens.size()), true, true);
        if (n < 1) return 9;
        if (n + 1 > remaining || n >= 512) {
            std::cout << "OVER " << n + 1 << std::endl;
            continue;
        }
        llama_memory_clear(llama_get_memory(ctx), true);
        llama_batch_ext_clear(batch);
        for (int i = 0; i < n; ++i) {
            int j = llama_batch_ext_add_token(batch, 0, tokens[i]);
            if (j < 0 || !llama_batch_ext_set_pos(batch, j, &i)) return 10;
            if (i == n-1 && !llama_batch_ext_set_output_logits(batch, j, true)) return 11;
        }
        if (llama_process(ctx, LLAMA_PROCESS_TYPE_DECODE, batch)) return 12;
        const float* result = llama_get_logits_ith(ctx, -1);
        if (!result) return 13;
        std::cout << n << std::setprecision(9);
        for (int i = 0; i < width; ++i) std::cout << ' ' << result[labels[i]];
        std::cout << std::endl;
    }
    llama_batch_ext_free(batch);
    llama_free(ctx);
    llama_model_free(model);
    llama_backend_free();
}

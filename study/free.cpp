// Bounded greedy text generation. One admitted completion token per decode step.
// Protocol: utf8_bytes generation_cap total_tokens_left newline prompt.
#include <llama.h>
#include <iostream>
#include <string>
#include <vector>
#include <algorithm>

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    llama_backend_init();
    auto config = llama_model_default_params();
    ggml_backend_dev_t none[] = {nullptr};
    config.devices = none;
    config.n_gpu_layers = 0;
    auto model = llama_model_load_from_file(argv[1], config);
    if (!model) return 3;
    auto vocab = llama_model_get_vocab(model);
    auto params = llama_context_default_params();
    params.n_ctx = params.n_batch = 512;
    params.n_threads = params.n_threads_batch = 1;
    params.op_offload = params.offload_kqv = false;
    auto ctx = llama_init_from_model(model, params);
    if (!ctx) return 4;
    auto batch = llama_batch_ext_init(ctx);
    auto greedy = llama_sampler_init_greedy();
    if (!batch || !greedy) return 5;
    std::cout << "READY" << std::endl;
    int bytes, cap, remaining;
    while (std::cin >> bytes >> cap >> remaining) {
        if (bytes <= 0 || bytes > 65536 || cap < 1 || cap > 128 || std::cin.get() != '\n') return 6;
        std::string prompt(bytes, ' ');
        if (!std::cin.read(&prompt[0], bytes)) return 7;
        std::vector<llama_token> ids(bytes + 512);
        int n = llama_tokenize(vocab, prompt.data(), bytes, ids.data(), int(ids.size()), true, true);
        if (n <= 0) return 8;
        int budget = std::min({cap, remaining - n, 512 - n});
        if (budget <= 0) {
            std::cout << "OVER " << n + 1 << std::endl;
            continue;
        }
        llama_memory_clear(llama_get_memory(ctx), true);
        llama_sampler_reset(greedy);
        int used = 0, begin = 0;
        std::string answer;
        while (used < budget) {
            llama_batch_ext_clear(batch);
            while (begin < n + used) {
                int idx = llama_batch_ext_add_token(batch, 0, ids[begin]);
                if (idx < 0 || !llama_batch_ext_set_pos(batch, idx, &begin)) return 9;
                ++begin;
                if (begin == n + used && !llama_batch_ext_set_output_logits(batch, idx, true)) return 10;
            }
            if (llama_process(ctx, LLAMA_PROCESS_TYPE_DECODE, batch)) return 11;
            auto id = llama_sampler_sample(greedy, ctx, -1);
            ids[n + used++] = id;
            if (llama_vocab_is_eog(vocab, id)) break;
            char piece[4096];
            int size = llama_token_to_piece(vocab, id, piece, sizeof(piece), 0, false);
            if (size < 0) return 12;
            answer.append(piece, size);
            // Permit line breaks when a model fenced the command in Markdown.
            auto start = answer.find_first_not_of(" \n\t\r");
            if (start != std::string::npos && answer.find('\n', start) != std::string::npos
                && answer.compare(start, 3, "```") != 0) break;
        }
        std::cout << n << " " << used << " " << answer.size() << "\n" << answer << std::flush;
    }
    llama_sampler_free(greedy);
    llama_batch_ext_free(batch);
    llama_free(ctx);
    llama_model_free(model);
}

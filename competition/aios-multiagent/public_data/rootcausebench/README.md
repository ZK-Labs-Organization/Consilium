# RootCauseBench public sample snapshot

Source: [edgedelta/root-cause-bench](https://github.com/edgedelta/root-cause-bench), pinned at commit `fee0cc3c9c4c202c3b512d5e50c67d3820339f64`.

This repository includes four scenario snapshots: `checkout-latency-n-plus-one`, `inventory-connection-pool-exhaustion`, `logging-debug-disk-fill`, and `payment-nil-deref-panic`. The source repository is licensed under Apache-2.0; see [LICENSE](LICENSE). The upstream README describes these as synthetic application fault injections or fictional incident reconstructions. They are not presented as production incident telemetry.

Each scenario keeps the model-visible files under `input/` and the benchmark answer under `answers/ground_truth.json`. `integration/public_dataset_adapter.py` loads only the `input/` directory. `integration/public_dataset_eval.py` opens the answer file after inference, then scores the predicted root-cause commit and first failing service.

The four examples are a small, fixed external supplement. Their results are reported separately from the Linux backend evidence and performance benchmark.

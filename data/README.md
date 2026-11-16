# Dataset (keep local only)

Source: https://huggingface.co/datasets/elihoole/asrs-aviation-reports/tree/main

Download all three JSONL files into `data/raw/` on your local machine:
- `asrs-aviation-reports-train.jsonl` — 38,655
- `asrs-aviation-reports-validation.jsonl` — 4,295
- `asrs-aviation-reports-test.jsonl` — 4,773

Initial audit: 47,723 distinct ACNs; median 225 narrative words; no missing or malformed records. After all preprocessing **more than 45,000** distinct documents must survive.

Do not push raw reports, generated indexes or pretrained word vectors to Git. Small synthetic test fixtures may be committed.

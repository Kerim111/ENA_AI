# Benchmark freeze record

STATUS: NOT FROZEN

The held-out run (`--split test`) refuses to start until this file contains the line `STATUS: FROZEN`.
Fill everything below, commit, then change the status line. Any change after freezing is post-hoc exploratory.

| Item | Value |
|---|---|
| Freeze date | |
| Git commit | |
| Model + digest | (from `eval/runs/<val-run>/environment.json`) |
| Model options (num_ctx, num_predict, temperature, top_p, seed) | |
| Embedding model | |
| Index snapshot id | (from `data/index/CURRENT`) |
| Selected prompt variant + version | |
| Prompt template hashes | |
| Rubric version | |
| Number of held-out cases / repeat cases | |
| Exclusion rules for infrastructure failures | |
| Signed by | Kerim Alp Özkan, Joel Siso Giribet |

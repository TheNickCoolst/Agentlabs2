# AgentLab Multi-Seed-Benchmark

- **Seeds:** 1, 2, 3, 4, 5
- **Wiederholungen je Seed:** 1
- **Split:** test
- **Systeme:** single, agentlab_v0, agentlab, agentlab_serial

## Varianz über Seeds

| System | Metrik | Mittel | Std | Min | Max | 95-%-CI (normal) |
|---|---|---:|---:|---:|---:|---:|
| `single` | success_rate | 0.6500 | 0.0000 | 0.6500 | 0.6500 | 0.6500 – 0.6500 |
| `single` | mean_quality | 0.6500 | 0.0000 | 0.6500 | 0.6500 | 0.6500 – 0.6500 |
| `single` | mean_tokens_per_task | 76.4700 | 0.0000 | 76.4700 | 76.4700 | 76.4700 – 76.4700 |
| `agentlab_v0` | success_rate | 1.0000 | 0.0000 | 1.0000 | 1.0000 | 1.0000 – 1.0000 |
| `agentlab_v0` | mean_quality | 1.0000 | 0.0000 | 1.0000 | 1.0000 | 1.0000 – 1.0000 |
| `agentlab_v0` | mean_tokens_per_task | 305.9940 | 0.3708 | 305.3500 | 306.2600 | 305.6690 – 306.3190 |
| `agentlab` | success_rate | 1.0000 | 0.0000 | 1.0000 | 1.0000 | 1.0000 – 1.0000 |
| `agentlab` | mean_quality | 1.0000 | 0.0000 | 1.0000 | 1.0000 | 1.0000 – 1.0000 |
| `agentlab` | mean_tokens_per_task | 226.0600 | 0.0000 | 226.0600 | 226.0600 | 226.0600 – 226.0600 |
| `agentlab_serial` | success_rate | 1.0000 | 0.0000 | 1.0000 | 1.0000 | 1.0000 – 1.0000 |
| `agentlab_serial` | mean_quality | 1.0000 | 0.0000 | 1.0000 | 1.0000 | 1.0000 – 1.0000 |
| `agentlab_serial` | mean_tokens_per_task | 226.0600 | 0.0000 | 226.0600 | 226.0600 | 226.0600 – 226.0600 |

## Seeds

| Seed | Aktive Policy | Aufgaben |
|---:|---|---:|
| 1 | `{'explore': {}, 'prompt_strategy': 'fixed_base'}` | 80 |
| 2 | `{'explore': {}, 'prompt_strategy': 'fixed_base'}` | 80 |
| 3 | `{'explore': {}, 'prompt_strategy': 'fixed_base'}` | 80 |
| 4 | `{'explore': {}, 'prompt_strategy': 'fixed_base'}` | 80 |
| 5 | `{'explore': {}, 'prompt_strategy': 'fixed_base'}` | 80 |

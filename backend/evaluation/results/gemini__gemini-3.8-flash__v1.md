# Evaluation: gemini / gemini-3.8-flash / prompt v1

## Development surveys (seen while revising the prompt)

### Schema validity
- Valid reports: 9 of 9 model answers (100%)
- Refusals: 0
- Not counted (model never answered): 3 busy-server failures or timeouts, 0 provider errors; 4 busy-server retries in total

### Agreement with hand labels (every run)
- Sentiment: accuracy 81%, Cohen's kappa 0.74 (135 response labels)
- Topics: micro-F1 0.65, macro-F1 0.65, exact set match 35%, mean overlap (Jaccard) 0.59

Sentiment confusion (rows = hand label, columns = model):

| hand \ model | mixed | negative | neutral | positive |
|---|---|---|---|---|
| mixed | 13 | 11 | 3 | 0 |
| negative | 0 | 24 | 0 | 0 |
| neutral | 0 | 6 | 36 | 0 |
| positive | 3 | 0 | 3 | 36 |

| topic | precision | recall | F1 | hand-labeled | model-labeled |
|---|---|---|---|---|---|
| accessibility_and_equity | 0.54 | 0.83 | 0.65 | 18 | 28 |
| cost_and_budget | 0.86 | 0.83 | 0.85 | 36 | 35 |
| environment | 0.75 | 1.00 | 0.86 | 6 | 8 |
| housing | 0.33 | 0.67 | 0.44 | 9 | 18 |
| other | 0.81 | 0.62 | 0.70 | 21 | 16 |
| process_and_trust | 0.46 | 1.00 | 0.63 | 12 | 26 |
| quality_of_life | 0.29 | 1.00 | 0.45 | 9 | 31 |
| safety | 0.58 | 0.92 | 0.71 | 12 | 19 |
| transport_and_traffic | 0.35 | 1.00 | 0.52 | 12 | 34 |

### Consistency across repeated runs (same input)
- Sentiment identical in every run: 98% of responses (pairwise agreement 99%)
- Topic set identical in every run: 71% (pairwise overlap 0.89)

### Per survey

| survey | ok runs | valid | sentiment acc. | kappa | topic micro-F1 | sentiment stable | decision_signal (advisory) | overall_sentiment | confidence |
|---|---|---|---|---|---|---|---|---|---|
| rezoning | 3 | 100% | 82% | 0.76 | 0.73 | 93% | 100% same (proceed_with_changes x3) | 100% same (mixed x3) | 67% same (high x2, medium x1) |
| library | 3 | 100% | 87% | 0.82 | 0.67 | 100% | 100% same (proceed_with_changes x3) | 100% same (mixed x3) | 100% same (medium x3) |
| speed_cameras | 3 | 100% | 73% | 0.63 | 0.56 | 100% | 100% same (proceed_with_changes x3) | 100% same (mixed x3) | 100% same (medium x3) |

### Responses where the model's usual sentiment differs from the hand label

- rezoning #4: hand label mixed; model negative x2, mixed x1
- rezoning #6: hand label positive; model neutral x3
- rezoning #8: hand label mixed; model negative x3
- library #6: hand label mixed; model negative x3
- library #9: hand label mixed; model neutral x3
- speed_cameras #3: hand label positive; model mixed x3
- speed_cameras #5: hand label neutral; model negative x3
- speed_cameras #6: hand label mixed; model negative x3
- speed_cameras #8: hand label neutral; model negative x3

Sentiment changed between runs for: rezoning #4

### Speed and tokens (model answers only)
- 9 calls; latency median 108.2s, max 302.9s
- Tokens per call: 798 in, 1439 out; 20132 total

## Held-out survey (never used to revise the prompt)

### Schema validity
- Valid reports: 3 of 3 model answers (100%)
- Refusals: 0
- Not counted (model never answered): 0 busy-server failures or timeouts, 0 provider errors; 3 busy-server retries in total

### Agreement with hand labels (every run)
- Sentiment: accuracy 80%, Cohen's kappa 0.73 (45 response labels)
- Topics: micro-F1 0.55, macro-F1 0.45, exact set match 33%, mean overlap (Jaccard) 0.53

Sentiment confusion (rows = hand label, columns = model):

| hand \ model | mixed | negative | neutral | positive |
|---|---|---|---|---|
| mixed | 9 | 0 | 3 | 0 |
| negative | 0 | 12 | 3 | 0 |
| neutral | 3 | 0 | 6 | 0 |
| positive | 0 | 0 | 0 | 9 |

| topic | precision | recall | F1 | hand-labeled | model-labeled |
|---|---|---|---|---|---|
| accessibility_and_equity | 0.00 | n/a | n/a | 0 | 10 |
| cost_and_budget | 0.75 | 0.80 | 0.77 | 15 | 16 |
| environment | 0.67 | 0.80 | 0.73 | 15 | 18 |
| housing | 0.00 | n/a | n/a | 0 | 3 |
| local_economy | 1.00 | 1.00 | 1.00 | 3 | 3 |
| other | 1.00 | 1.00 | 1.00 | 3 | 3 |
| process_and_trust | 1.00 | 1.00 | 1.00 | 3 | 3 |
| public_health | 0.00 | 0.00 | 0.00 | 3 | 5 |
| quality_of_life | 0.00 | 0.00 | 0.00 | 3 | 12 |
| safety | 0.00 | n/a | n/a | 0 | 3 |

### Consistency across repeated runs (same input)
- Sentiment identical in every run: 100% of responses (pairwise agreement 100%)
- Topic set identical in every run: 80% (pairwise overlap 0.95)

### Per survey

| survey | ok runs | valid | sentiment acc. | kappa | topic micro-F1 | sentiment stable | decision_signal (advisory) | overall_sentiment | confidence |
|---|---|---|---|---|---|---|---|---|---|
| waste_fee | 3 | 100% | 80% | 0.73 | 0.55 | 100% | 100% same (proceed_with_changes x3) | 100% same (mixed x3) | 100% same (medium x3) |

### Responses where the model's usual sentiment differs from the hand label

- waste_fee #3: hand label mixed; model neutral x3
- waste_fee #6: hand label neutral; model mixed x3
- waste_fee #10: hand label negative; model neutral x3

Sentiment changed between runs for: none

### Speed and tokens (model answers only)
- 3 calls; latency median 68.3s, max 442.8s
- Tokens per call: 862 in, 1820 out; 8046 total

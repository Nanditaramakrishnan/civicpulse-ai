# Evaluation: gemini / gemini-3.8-flash / prompt v2

## Development surveys (seen while revising the prompt)

### Schema validity
- Valid reports: 8 of 8 model answers (100%)
- Refusals: 0
- Not counted (model never answered): 24 busy-server failures or timeouts, 0 provider errors; 102 busy-server retries in total

### Agreement with hand labels (every run)
- Sentiment: accuracy 83%, Cohen's kappa 0.76 (120 response labels)
- Topics: micro-F1 0.70, macro-F1 0.69, exact set match 47%, mean overlap (Jaccard) 0.66

Sentiment confusion (rows = hand label, columns = model):

| hand \ model | mixed | negative | neutral | positive |
|---|---|---|---|---|
| mixed | 13 | 6 | 6 | 0 |
| negative | 0 | 23 | 0 | 0 |
| neutral | 0 | 4 | 31 | 0 |
| positive | 2 | 0 | 3 | 32 |

| topic | precision | recall | F1 | hand-labeled | model-labeled |
|---|---|---|---|---|---|
| accessibility_and_equity | 0.79 | 0.88 | 0.83 | 17 | 19 |
| cost_and_budget | 0.87 | 0.84 | 0.86 | 32 | 31 |
| environment | 0.86 | 1.00 | 0.92 | 6 | 7 |
| housing | 0.33 | 0.75 | 0.46 | 8 | 18 |
| other | 0.85 | 0.58 | 0.69 | 19 | 13 |
| process_and_trust | 0.52 | 1.00 | 0.69 | 11 | 21 |
| quality_of_life | 0.32 | 1.00 | 0.49 | 9 | 28 |
| safety | 0.57 | 1.00 | 0.73 | 8 | 14 |
| transport_and_traffic | 0.42 | 1.00 | 0.59 | 10 | 24 |

### Consistency across repeated runs (same input)
- Sentiment identical in every run: 98% of responses (pairwise agreement 98%)
- Topic set identical in every run: 76% (pairwise overlap 0.90)

### Per survey

| survey | ok runs | valid | sentiment acc. | kappa | topic micro-F1 | sentiment stable | decision_signal (advisory) | overall_sentiment | confidence |
|---|---|---|---|---|---|---|---|---|---|
| rezoning | 3 | 100% | 84% | 0.79 | 0.76 | 93% | 100% same (proceed_with_changes x3) | 100% same (mixed x3) | 100% same (medium x3) |
| library | 3 | 100% | 87% | 0.82 | 0.73 | 100% | 100% same (proceed_with_changes x3) | 100% same (mixed x3) | 67% same (high x1, medium x2) |
| speed_cameras | 2 | 100% | 73% | 0.63 | 0.58 | 100% | 100% same (proceed_with_changes x2) | 100% same (mixed x2) | 100% same (medium x2) |

### Responses where the model's usual sentiment differs from the hand label

- rezoning #6: hand label positive; model neutral x3
- rezoning #8: hand label mixed; model neutral x3
- library #6: hand label mixed; model negative x3
- library #9: hand label mixed; model neutral x3
- speed_cameras #3: hand label positive; model mixed x2
- speed_cameras #5: hand label neutral; model negative x2
- speed_cameras #6: hand label mixed; model negative x2
- speed_cameras #8: hand label neutral; model negative x2

Sentiment changed between runs for: rezoning #4

### Speed and tokens (model answers only)
- 8 calls; latency median 85.9s, max 315.1s
- Tokens per call: 1030 in, 1520 out; 20400 total

## Held-out survey (never used to revise the prompt)

### Schema validity
- Valid reports: 3 of 3 model answers (100%)
- Refusals: 0
- Not counted (model never answered): 8 busy-server failures or timeouts, 0 provider errors; 34 busy-server retries in total

### Agreement with hand labels (every run)
- Sentiment: accuracy 80%, Cohen's kappa 0.73 (45 response labels)
- Topics: micro-F1 0.55, macro-F1 0.44, exact set match 33%, mean overlap (Jaccard) 0.52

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
| cost_and_budget | 0.80 | 0.80 | 0.80 | 15 | 15 |
| environment | 0.71 | 0.80 | 0.75 | 15 | 17 |
| housing | 0.00 | n/a | n/a | 0 | 3 |
| local_economy | 1.00 | 1.00 | 1.00 | 3 | 3 |
| other | 1.00 | 0.67 | 0.80 | 3 | 2 |
| process_and_trust | 1.00 | 1.00 | 1.00 | 3 | 3 |
| public_health | 0.00 | 0.00 | 0.00 | 3 | 3 |
| quality_of_life | 0.00 | 0.00 | 0.00 | 3 | 11 |
| safety | 0.00 | n/a | n/a | 0 | 4 |

### Consistency across repeated runs (same input)
- Sentiment identical in every run: 100% of responses (pairwise agreement 100%)
- Topic set identical in every run: 80% (pairwise overlap 0.90)

### Per survey

| survey | ok runs | valid | sentiment acc. | kappa | topic micro-F1 | sentiment stable | decision_signal (advisory) | overall_sentiment | confidence |
|---|---|---|---|---|---|---|---|---|---|
| waste_fee | 3 | 100% | 80% | 0.73 | 0.55 | 100% | 100% same (proceed_with_changes x3) | 100% same (mixed x3) | 67% same (high x1, medium x2) |

### Responses where the model's usual sentiment differs from the hand label

- waste_fee #3: hand label mixed; model neutral x3
- waste_fee #6: hand label neutral; model mixed x3
- waste_fee #10: hand label negative; model neutral x3

Sentiment changed between runs for: none

### Speed and tokens (model answers only)
- 3 calls; latency median 103.4s, max 281.1s
- Tokens per call: 1090 in, 1583 out; 8019 total

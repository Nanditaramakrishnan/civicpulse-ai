# Prompt comparison

## Development surveys (seen while revising the prompt)

| provider / model | prompt | ok runs | valid | sentiment acc. | kappa | topic micro-F1 | topic exact match | sentiment stable | topics stable | decision_signal stable |
|---|---|---|---|---|---|---|---|---|---|---|
| gemini / gemini-3.8-flash | v1 | 9 | 100% | 81% | 0.74 | 0.65 | 35% | 98% | 71% | 100% |
| gemini / gemini-3.8-flash | v2 | 8 | 100% | 83% | 0.76 | 0.70 | 47% | 98% | 76% | 100% |

## Held-out survey (never used to revise the prompt)

| provider / model | prompt | ok runs | valid | sentiment acc. | kappa | topic micro-F1 | topic exact match | sentiment stable | topics stable | decision_signal stable |
|---|---|---|---|---|---|---|---|---|---|---|
| gemini / gemini-3.8-flash | v1 | 3 | 100% | 80% | 0.73 | 0.55 | 33% | 100% | 80% | 100% |
| gemini / gemini-3.8-flash | v2 | 3 | 100% | 80% | 0.73 | 0.55 | 33% | 100% | 80% | 100% |

decision_signal stable = the lowest share of runs agreeing on one value, across surveys.

"""Provider-agnostic LLM layer.

Every provider receives the same prompt and the same JSON Schema and returns raw
text. Parsing and validation happen once, in llm.validation, so all providers
are held to exactly the same rules.
"""

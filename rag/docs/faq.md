# FarisAgent FAQ

## What is the confirmation gate?

Tools marked requires_confirmation are not executed until the user approves them. Callers pass approved_tools or auto_approve to the agent chat endpoint.

## How do I switch to a real model?

Set FARIS_GATEWAY_PROVIDER to openai and provide OPENAI_BASE_URL, OPENAI_API_KEY and OPENAI_MODEL. Any OpenAI-compatible endpoint works.

## How does memory work?

The rag service stores short-term conversation messages per session in SQLite and long-term facts per user. The agent loads the last twenty messages and up to five facts into the system prompt.

## How are traces recorded?

The agent posts a trace with the message, reply, tool steps, token usage and latency to the gateway after every chat turn.

## What ports does FarisAgent use?

Gateway 8101, rag 8102, agent 8103 and ui 8108.

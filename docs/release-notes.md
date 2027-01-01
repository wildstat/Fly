# Release notes

What is new in each version, newest first. Each new version needs a section here. GitHub puts that section on the
version's release page, as described in [How Fly is built](development.md#releasing-a-version).

## 0.12.2

**New in 0.12.2**

- The LLM panel can use Claude, ChatGPT or Grok, each with your own API key from its company.
- An LLM can find a data file by its name. Scripts can too, with `find_files`.
- If a step fails or you stop it, you can carry on with the same conversation.
- Scripts can use empty text, which used to fail.
- The panel says where your key is saved.

**Removed since 0.11.0**

- Your company's own Claude service, and signing in to Claude in the browser. An API key is now the only way to connect.

## 0.11.0

**New in 0.11.0**

- The LLM panel can use Claude from a service that your own company runs. You fill in its address and the rest in the panel, and they stay on your computer.

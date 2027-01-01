# Using an LLM

An LLM, such as Claude, ChatGPT or Grok, can work in Fly for you. You write what you want in plain words, such as "leave
out penguins with no sex recorded, then compare body mass between the species". The LLM does it by running steps in the
[Fly language](language.md), so it can do what a script can do and nothing else. You see every step, and each one is in
the script that Fly keeps, so the work can be repeated without the LLM.

You choose the provider and the model. Others can be [added](#adding-a-provider).

## Before the first time

An LLM runs on its company's computers, so it needs the internet and a key, and the company charges for its use. Each
provider has a key of its own:

| Provider | Company | Get a key at | Variable for batch mode |
| --- | --- | --- | --- |
| Claude | Anthropic | [platform.claude.com](https://platform.claude.com/settings/keys) | `ANTHROPIC_API_KEY` |
| ChatGPT | OpenAI | [platform.openai.com](https://platform.openai.com/settings/organization/api-keys) | `OPENAI_API_KEY` |
| Grok | SpaceXSI, called xAI until 2026 | [console.x.ai](https://console.x.ai/team/default/api-keys) | `XAI_API_KEY` |

A subscription to the company's own app, such as Claude Pro or ChatGPT Plus, does not work here. Keys are paid for separately.

1. Make a key at the company's page above.
2. Press **LLM** at the top of the window. Without a key, it opens at **LLM settings**. Press the provider, paste the key, and press
   **Save key**.

You can save a key for each provider, and change between them.

The key is saved in Keychain on a Mac, Credential Manager on Windows, or the keyring on Linux, so you enter it only once on
each computer. Fly never writes it in a file, a script or a message. If Fly can't use that place, it forgets the key when it
quits. In the terminal, `set_llm_key("claude")` asks for the key without showing it. A key in the environment
variable above works too, and suits batch mode.

## In the window

Press **LLM**. The panel stays beside the data table, GraphIt and the analyses. Write what you want, and press **Ask** or the Enter key.
A line above the conversation says which LLM you are using and what it sees.

Three buttons at the top of the panel choose what it shows:

| Button | Shows |
| --- | --- |
| Conversation | What was said and done |
| Everything sent | The exact text that left your computer |
| LLM settings | The provider, model, key, what the LLM sees and when it asks first |

These are the controls:

| Control | Does |
| --- | --- |
| Provider, Model | Choose the LLM. A model without a button can be written by name |
| Claude sees, ChatGPT sees or Grok sees | What is sent, explained below |
| Ask me | When Fly waits for your agreement, explained below |
| Stop | Stops at once, whether the LLM is thinking or a step is running |
| New conversation | The LLM forgets what was said before |

Changes to a table can be undone with **Undo**, one command at a time. LLMs make mistakes, so read the steps before you
rely on a result.

## What is sent

| Choice | Sent to the provider |
| --- | --- |
| **Names only** | Your requests. The names of tables and columns, with their types, units, descriptions and formulas. How many rows there are, and how many are selected or excluded. Whether each step worked |
| **Names and results** | All that, and everything the LLM's steps show. That can include any of your data |

Fly starts with **Names only**. The LLM can still make tables and graphs and show you statistics, but it can't tell you
what they mean, because it doesn't see them. Error messages that may hold values are kept from it too. Some commands turn
values into names: after `split`, the new columns are named after values, and those names are sent.

You can ask for a file by its name, such as "open the clinic visits file". Fly looks for it on your computer, starting in the
folder that you last opened a file from, and then in your other folders and in cloud folders such as Dropbox. The list of what it
found is shown to you, and with **Names only** it is not sent. A Mac may ask you whether to let it look in some folders.

With **Names and results**, the LLM can also open any data file that you can open, and see what is in it.

Changing the provider, the model, the key or this choice starts a new conversation. What was sent earlier can't be taken back.
Providers keep what they receive for a time that they decide. Anthropic keeps requests to Opus 5.6 and Fable 5.2 for 30
days. OpenAI and SpaceXSI usually keep requests for up to 30 days too, to look for misuse. Fly asks them not to store the
conversation for any other use. If one of the newer Claude models declines a request, Anthropic may pass it to another Claude model.

## When it asks first

| Choice | Waits for you |
| --- | --- |
| **Before saving or closing** | Before a step that saves a file, runs a script file, or closes or replaces a table. These can't be undone |
| **Before every step** | Before anything runs |

You are shown the whole step, and none of it runs until you agree. The LLM can't change these choices, or the key.

## In the terminal and in scripts

```
fly> set_llm(share: "results")
fly> ask_llm("which species is heaviest?")
```

`ask_llm` gives back the answer as text. In the terminal it shows each step, and asks there when it needs your agreement.

In batch mode nobody is there to ask, so steps that need agreement are refused. To allow them, write
`ask_llm("...", without_asking: true)`. The same request can give different steps on another day. For work that must
come out the same each time, use the script the LLM made and not the request.

| Function | Does |
| --- | --- |
| `ask_llm(request)` | Send a request and wait for the answer |
| `set_llm(provider, model: ..., share: ..., ask_first: ...)` | Make the choices above. They last until Fly quits, or for good with `remember: true` |
| `set_llm_key(provider)` | Type in a key, in the terminal only |
| `start_llm_conversation()` | Forget what was said |
| `llm_settings()` | The present choices |
| `llm_sent()` | Everything sent in this conversation |

Until `set_llm` says otherwise, scripts and the terminal use the choices made in the window. In Python, use
`fly.run('answer = ask_llm("...")', {"penguins": penguins})`.

Other programs can use the [web API](api.md#llm).

## Adding a provider

`fly/llm_providers.py` holds a class for each provider. A new one gives its names, its models, where to get a key, and one
method, `reply`, which sends the conversation and returns the answer. Add it to `PROVIDERS`, and the window, the language
and the web API all offer it. The tests do exactly this with a made-up provider.

# Using an LLM

An LLM, such as Claude, can work in Fly for you. You write what you want in plain words, such as "leave out penguins with
no sex recorded, then compare body mass between the species". The LLM does it by running steps in the
[Fly language](language.md), so it can do what a script can do and nothing else. You see every step, and each one is in
the script that Fly keeps, so the work can be repeated without the LLM.

The LLM is Claude, either from Anthropic or from [your own company's service](#your-companys-own-service). Others can be
[added](#adding-a-provider).

## Before the first time

An LLM runs on its company's computers, so it needs the internet, and the company charges for its use. Connect to Claude
in one of two ways. Both are paid for by a Claude Console organization at
[platform.claude.com](https://platform.claude.com). Anthropic does not let other companies' programs use a Claude
subscription (Free, Pro, Max or Ultra), so signing in with one is not offered.

| Way | Suits |
| --- | --- |
| **Sign-in** | Your own computer. You sign in in the browser (OAuth), and there is no key to copy or keep |
| **Key** | Batch mode, servers, and computers where you can't install a program |

**Connect by** in the LLM panel shows which is in use. Fly uses only that one, and never changes to the other by itself.

### Signing in

Signing in is done by Anthropic's own program, `ant`, so install that once:

- Mac and Linux: run `curl -fsSL https://platform.claude.com/install/ant.sh | sh` in a terminal.
- Windows: get the file that ends in `windows_amd64.zip` from
  [Anthropic's downloads](https://github.com/anthropics/anthropic-cli/releases), open it, and copy `ant.exe` to the folder
  that the LLM panel names.

Then press **LLM** at the top of the window, press **Sign in**, and finish in the browser. In the terminal, use
`sign_in_llm("claude")`. The panel shows the organization you signed in to, which is the one that pays. To change it, press
**Sign out** and sign in again. Sign-ins end by themselves after some weeks, and Fly then says so.

The sign-in is kept in a folder of Fly's own, beside Fly's settings, in a file that only you can open. Other programs that use Claude don't
see it. Fly never sees your password.

### Using a key

1. Make a key at [platform.claude.com](https://platform.claude.com/settings/keys).
2. Press **LLM** at the top of the window, paste the key, and press **Save key**.

The key is kept in your computer's password store: Keychain on a Mac, Credential Manager on Windows, Secret Service on
Linux. Fly never writes it in a file, a script or a message. If there is no password store, Fly forgets the key when it
quits. In the terminal, `set_llm_key("claude")` asks for the key without showing it. A key in the environment variable
`ANTHROPIC_API_KEY` works too, and suits batch mode.

### Your company's own service

Some companies run a service of their own that offers Claude. What you ask then goes there, and not straight to Anthropic.
Fly can use it if it answers the way Anthropic's Messages API does. Press **Claude (your company's service)** beside
Provider, fill in these, and press **Save service**. The people who run the service can tell you what to write.

| Setting | In scripts | Holds |
| --- | --- | --- |
| Address | `address` | Where the service is, such as `https://llm.example.com/claude`. Fly adds `/v1/messages` |
| Key header | `key_header` | The name of the header that carries your key or application ID. Empty sends the key as Anthropic takes it |
| Token script | `token_script` | A Python script on your computer that prints a token. Fly runs it before each request, and doesn't keep the token |
| For script | `script_variables` | Environment variables for that script, such as `REGION=east, LEVEL=test` |
| Models | `models` | The names of the models, with commas between them. Each gets a button, and the first is the usual one |

Then save your key, or application ID, beside **Key**. The settings are kept with Fly's other settings on your computer, and
the key in its password store. None of them is ever sent to Anthropic, or put in a script by the window.

In the terminal, `set_llm_service(address: "https://llm.example.com/claude", models: "large, small")` does the same, and
asks you to agree, because your key is sent to that address and the token script is a program that Fly will run. Then use
`set_llm_key("company_claude")` and `set_llm("company_claude")`. For batch mode, make the settings once in the window or
terminal. The environment variables `COMPANY_LLM_KEY` and `COMPANY_LLM_TOKEN` can give the key and a token.

## In the window

Press **LLM**. The panel stays beside the data table and GraphIt. Write what you want, and press **Ask** or the Enter key.

| Control | Does |
| --- | --- |
| Provider, Model | Choose the LLM. A model without a button can be written by name |
| Connect by | Choose the sign-in or the key |
| Sign in, Cancel, Sign out | Sign in to the provider in the browser, give up on that, or end the sign-in |
| Claude sees | What is sent, explained below |
| Ask me | When Fly waits for your agreement, explained below |
| Conversation, Everything sent | Show what was said and done, or the exact text that left your computer |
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

With **Names and results**, the LLM can also open any data file that you can open, and see what is in it.

Changing the provider, the model, how you connect or this choice starts a new conversation. What was sent earlier can't be taken back.
Providers keep what they receive for a time that they decide. Anthropic keeps requests to Opus 5.6 and Fable 5.2 for 30
days. If one of its newer models declines a request, Anthropic may pass it to another Claude model.

## When it asks first

| Choice | Waits for you |
| --- | --- |
| **Before saving or closing** | Before a step that saves a file, runs a script file, or closes or replaces a table. These can't be undone |
| **Before every step** | Before anything runs |

You are shown the whole step, and none of it runs until you agree. The LLM can't change these choices, the key or the sign-in.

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
| `set_llm(provider, model: ..., connect_with: ..., share: ..., ask_first: ...)` | Make the choices above. They last until Fly quits, or for good with `remember: true` |
| `set_llm_key(provider)` | Type in a key, in the terminal only |
| `sign_in_llm(provider)` | Sign in in the browser, in the terminal only |
| `sign_out_llm(provider)` | End the sign-in |
| `set_llm_service(address: ..., ...)` | Say how to reach your company's service, in the terminal only |
| `llm_service()` | Those settings |
| `start_llm_conversation()` | Forget what was said |
| `llm_settings()` | The present choices |
| `llm_sent()` | Everything sent in this conversation |

Until `set_llm` says otherwise, scripts and the terminal use the choices made in the window. In Python, use
`fly.run('answer = ask_llm("...")', {"penguins": penguins})`.

Other programs can use the [web API](api.md#llm).

## Adding a provider

`fly/llm_providers.py` holds a class for each provider. A new one gives its names, its models, where to get a key, and one
method, `reply`, which sends the conversation and returns the answer. If the company allows signing in, it also gives `sign_in`. Add it to `PROVIDERS`, and the window, the language
and the web API all offer it. The tests do exactly this with a made-up provider.

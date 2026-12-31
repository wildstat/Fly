"""The companies whose LLMs Fly can use.

To add one, write a subclass of Provider and put it in PROVIDERS. Nothing else
in Fly needs to change: the window, the language and the web API all read this list.
"""

import json
from dataclasses import dataclass, field

from .errors import StatError


@dataclass(frozen=True)
class Model:
    """A model that is offered with a button. Others can be used by writing their names."""
    name: str
    title: str
    note: str


@dataclass(frozen=True)
class Call:
    """The LLM asks for a tool to be used."""
    id: str
    tool: str
    settings: dict


@dataclass(frozen=True)
class Result:
    """What came of a call."""
    id: str
    text: str
    failed: bool = False


@dataclass(frozen=True)
class Turn:
    """One part of a conversation.

    who is "person" (text), "tools" (results) or "llm" (text and calls). raw is the
    LLM's turn exactly as its provider sent it, for giving back unchanged.
    """
    who: str
    text: str = ""
    results: tuple = ()
    calls: tuple = ()
    raw: object = field(default=None, repr=False)


class Provider:
    """How to talk to one company's LLMs."""

    name = ""  # as written in scripts
    title = ""  # as shown in the window
    company = ""  # who receives what is sent
    key_variable = ""  # the environment variable that can hold a key
    key_page = ""  # where to get a key
    models = ()  # the first is the usual one

    def reply(self, key, model, instructions, tools, turns, stopped):
        """Send the conversation and return the LLM's Turn.

        tools is a list of {"name", "description", "settings"}, with settings as a JSON schema.
        stopped() becomes true when the person no longer wants the answer. Raise StatError for any problem.
        """
        raise NotImplementedError


class Claude(Provider):
    name = "claude"
    title = "Claude"
    company = "Anthropic"
    key_variable = "ANTHROPIC_API_KEY"
    key_page = "https://platform.claude.com/settings/keys"
    models = (Model("claude-opus-5-6", "Opus 5.6", "Best for most work"),
              Model("claude-sonnet-5-6", "Sonnet 5.6", "Costs less"),
              Model("claude-haiku-5-5", "Haiku 5.5", "Costs least, for simple requests"),
              Model("claude-fable-5-2", "Fable 5.2", "Most capable, and costs most"))
    # If one of these declines by mistake, Anthropic passes the request to another Claude model.
    FALLBACK = ("claude-opus-5-6", "claude-sonnet-5-6", "claude-fable-5-2")
    MOST_WORDS = 32_000  # the most tokens in one reply

    def reply(self, key, model, instructions, tools, turns, stopped):
        import anthropic
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} if model in self.FALLBACK else {}
        try:
            with anthropic.Anthropic(api_key=key) as client, client.beta.messages.stream(
                    model=model, max_tokens=self.MOST_WORDS, system=instructions, cache_control={"type": "ephemeral"},
                    tools=[{"name": t["name"], "description": t["description"], "input_schema": t["settings"]} for t in tools],
                    messages=[self.message(t) for t in turns], **extra) as stream:
                for _ in stream:
                    if stopped():
                        raise StatError("Stopped.")
                answer = stream.get_final_message()
        except anthropic.AuthenticationError:
            raise StatError("Anthropic did not accept the key. Check it, or make a new one.") from None
        except anthropic.PermissionDeniedError as e:
            raise StatError(f"This key is not allowed to do that. Anthropic says: {self.reason(e)}") from None
        except anthropic.NotFoundError:
            raise StatError(f'Anthropic has no model called "{model}" that this key can use.') from None
        except anthropic.RateLimitError:
            raise StatError("Anthropic says this key has reached its limit for now. Wait a little and try again.") from None
        except anthropic.APIStatusError as e:
            if e.status_code >= 500:
                raise StatError("Anthropic is having a problem. Try again in a few minutes.") from None
            raise StatError(f"Anthropic could not use the request. It says: {self.reason(e)}") from None
        except anthropic.APIConnectionError:
            raise StatError("Can't reach Anthropic. Check the internet connection.") from None
        except anthropic.AnthropicError as e:
            raise StatError(f"The conversation with Anthropic failed ({type(e).__name__}). Try again.") from None
        except ValueError as e:
            if isinstance(e, StatError):
                raise
            raise StatError("Claude's answer could not be read. Try again.") from None
        return self.turn(answer)

    @staticmethod
    def message(turn):
        if turn.who == "llm":
            return {"role": "assistant", "content": turn.raw}
        if turn.who == "tools":
            return {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": r.id, "content": r.text, "is_error": r.failed} for r in turn.results]}
        return {"role": "user", "content": turn.text}

    @staticmethod
    def turn(answer):
        """Only a finished answer is used. Any other may hold half a script."""
        if answer.stop_reason == "refusal":
            raise StatError("Claude declined this request. Try asking in another way, or start a new conversation.")
        if answer.stop_reason == "max_tokens":
            raise StatError("Claude's answer was too long to finish. Ask for less at a time.")
        if answer.stop_reason == "model_context_window_exceeded":
            raise StatError("This conversation is too long for the model. Start a new conversation.")
        if answer.stop_reason not in ("end_turn", "tool_use", "stop_sequence"):
            raise StatError(f"Claude stopped early ({answer.stop_reason}). Try again.")
        text = "\n".join(b.text for b in answer.content if b.type == "text" and b.text.strip())
        calls = tuple(Call(b.id, b.name, b.input) for b in answer.content if b.type == "tool_use")
        return Turn("llm", text, calls=calls if answer.stop_reason == "tool_use" else (), raw=answer.content)

    @staticmethod
    def reason(error):
        body = error.body if isinstance(error.body, dict) else {}
        inner = body.get("error")
        return str(inner.get("message") if isinstance(inner, dict) else "") or f"error {error.status_code}"


class ResponsesProvider(Provider):
    """A company whose LLMs answer through the Responses API, which OpenAI made and others offer too."""

    address = None  # where the company answers, if it is not OpenAI
    MOST_WORDS = 32_000  # the most tokens in one reply

    def reply(self, key, model, instructions, tools, turns, stopped):
        import openai
        answer = None
        try:
            with self.client(key) as client, client.responses.create(
                    model=model, max_output_tokens=self.MOST_WORDS, instructions=instructions, stream=True,
                    # The company is told not to keep the conversation, so all of it is sent each time, with what the LLM thought
                    store=False, include=["reasoning.encrypted_content"],
                    tools=[{"type": "function", "name": t["name"], "description": t["description"], "parameters": t["settings"]}
                           for t in tools],
                    input=[item for t in turns for item in self.items(t)]) as stream:
                for event in stream:
                    if stopped():
                        raise StatError("Stopped.")
                    if event.type in ("response.completed", "response.incomplete", "response.failed"):
                        answer = event.response
        except openai.AuthenticationError:
            raise StatError(self.bad_key) from None
        except openai.PermissionDeniedError as e:
            raise StatError(f"This key is not allowed to do that. {self.company} says: {self.reason(e)}") from None
        except openai.NotFoundError:
            raise StatError(f'{self.company} has no model called "{model}" that this key can use.') from None
        except openai.RateLimitError as e:  # also when there is no credit left, which waiting does not help
            raise StatError(f"{self.company} says this key has reached its limit: {self.reason(e)}") from None
        except openai.APIStatusError as e:
            if e.status_code >= 500:
                raise StatError(f"{self.company} is having a problem. Try again in a few minutes.") from None
            if "incorrect api key" in self.reason(e).lower():  # Grok's service sends this as an ordinary problem
                raise StatError(self.bad_key) from None
            if e.code == "context_length_exceeded":
                raise StatError("This conversation is too long for the model. Start a new conversation.") from None
            raise StatError(f"{self.company} could not use the request. It says: {self.reason(e)}") from None
        except openai.APIConnectionError:
            raise StatError(f"Can't reach {self.company}. Check the internet connection.") from None
        except openai.APIError as e:  # a problem that came up during the answer
            raise StatError(f"{self.title} could not finish. {self.company} says: {self.reason(e)}") from None
        except openai.OpenAIError as e:
            raise StatError(f"The conversation with {self.company} failed ({type(e).__name__}). Try again.") from None
        except ValueError as e:
            if isinstance(e, StatError):
                raise
            raise StatError(f"{self.title}'s answer could not be read. Try again.") from None
        return self.turn(answer)

    @property
    def bad_key(self):
        return f"{self.company} did not accept the key. Check it, or make a new one."

    def client(self, key):
        import openai
        if not self.address:
            return openai.OpenAI(api_key=key)
        client = openai.OpenAI(api_key=key, base_url=self.address)
        # OpenAI's package adds these from the computer's environment. They are for OpenAI, and may be secret.
        client.organization = client.project = None
        client._custom_headers = {}
        return client

    @staticmethod
    def items(turn):
        """A turn, as the items that the company takes. The LLM's own are given back just as they came."""
        if turn.who == "llm":
            return turn.raw
        if turn.who == "tools":
            return [{"type": "function_call_output", "call_id": r.id, "output": f"This failed. {r.text}" if r.failed else r.text}
                    for r in turn.results]
        return [{"role": "user", "content": turn.text}]

    def turn(self, answer):
        """Only a finished answer is used. Any other may hold half a script."""
        if answer is None:
            raise StatError(f"{self.title} stopped before it had finished. Try again.")
        if answer.status == "failed":
            raise StatError(f"{self.title} could not finish. {self.company} says: {answer.error.message if answer.error else 'nothing'}")
        if answer.status != "completed":
            why = answer.incomplete_details.reason if answer.incomplete_details else answer.status
            if why == "max_output_tokens":
                raise StatError(f"{self.title}'s answer was too long to finish. Ask for less at a time.")
            if why == "content_filter":
                raise StatError(self.declined)
            raise StatError(f"{self.title} stopped early ({why}). Try again.")
        said = [part for item in answer.output if item.type == "message" for part in item.content]
        if any(part.type == "refusal" for part in said):
            raise StatError(self.declined)
        text = "\n".join(part.text for part in said if part.type == "output_text" and part.text.strip())
        try:
            calls = tuple(Call(item.call_id, item.name, json.loads(item.arguments))
                          for item in answer.output if item.type == "function_call")
        except ValueError:
            raise StatError(f"{self.title}'s answer could not be read. Try again.") from None
        return Turn("llm", text, calls=calls, raw=[item.to_dict() for item in answer.output])

    @property
    def declined(self):
        return f"{self.title} declined this request. Try asking in another way, or start a new conversation."

    @staticmethod
    def reason(error):
        """What the company says is wrong: some send {"error": {"message": ...}}, and some {"error": ...}."""
        body = error.body
        said = body.get("message") or body.get("error") if isinstance(body, dict) else body
        return str(said or f"error {getattr(error, 'status_code', '')}".strip())


class ChatGPT(ResponsesProvider):
    name = "chatgpt"
    title = "ChatGPT"
    company = "OpenAI"
    key_variable = "OPENAI_API_KEY"
    key_page = "https://platform.openai.com/settings/organization/api-keys"
    models = (Model("gpt-6.2-sol", "GPT-6.2 Sol", "Best for most work"),
              Model("gpt-6.1-terra", "GPT-6.1 Terra", "Costs less"),
              Model("gpt-6-luna", "GPT-6 Luna", "Costs least, for simple requests"),
              Model("gpt-6.3-astra", "GPT-6.3 Astra", "Most capable, and costs most"))


class Grok(ResponsesProvider):
    name = "grok"
    title = "Grok"
    company = "SpaceXSI"  # called xAI until 2026
    key_variable = "XAI_API_KEY"
    key_page = "https://console.x.ai/team/default/api-keys"
    address = "https://api.grok.com/v1"
    models = (Model("grok-4.7", "Grok 4.7", "Best for most work"),
              Model("grok-4.3", "Grok 4.3", "Costs less"))


PROVIDERS = {p.name: p for p in (Claude(), ChatGPT(), Grok())}

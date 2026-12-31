"""The companies whose LLMs Fly can use.

To add one, write a subclass of Provider and put it in PROVIDERS. Nothing else
in Fly needs to change: the window, the language and the web API all read this list.
"""

from dataclasses import dataclass, field

from .errors import StatError
from .llm_service import CompanyService
from .llm_sign_in import ClaudeSignIn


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
    sign_in = None  # for signing in without a key, where the company allows it: see llm_sign_in.py
    models = ()  # the first is the usual one. If there are none, the person writes a name
    service = None  # what the person has to say about where the service is: see llm_service.py

    def reply(self, key, model, instructions, tools, turns, stopped):
        """Send the conversation and return the LLM's Turn.

        key is None if the person chose to connect by signing in.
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
    sign_in = ClaudeSignIn()
    models = (Model("claude-opus-5-6", "Opus 5.6", "Best for most work"),
              Model("claude-sonnet-5-6", "Sonnet 5.6", "Costs less"),
              Model("claude-haiku-5-5", "Haiku 5.5", "Costs least, for simple requests"),
              Model("claude-fable-5-2", "Fable 5.2", "Most capable, and costs most"))
    # If one of these declines by mistake, Anthropic passes the request to another Claude model.
    FALLBACK = ("claude-opus-5-6", "claude-sonnet-5-6", "claude-fable-5-2")
    MOST_WORDS = 32_000  # the most tokens in one reply
    NOT_ACCEPTED = "Anthropic did not accept the key. Check it, or make a new one."
    ENDED = "The sign-in to Anthropic has ended. Sign in again."

    def reply(self, key, model, instructions, tools, turns, stopped):
        import anthropic
        from anthropic.lib.credentials import WorkloadIdentityError
        access = "key" if key else "sign-in"
        they = self.company[0].upper() + self.company[1:]
        request = {"model": model, "max_tokens": self.MOST_WORDS, "messages": [self.message(t) for t in turns],
                   "tools": [{"name": t["name"], "description": t["description"], "input_schema": t["settings"]} for t in tools]}
        try:
            with self.client(key) as client, self.stream(client, instructions, request) as stream:
                for _ in stream:
                    if stopped():
                        raise StatError("Stopped.")
                answer = stream.get_final_message()
        except anthropic.AuthenticationError:
            raise StatError(self.NOT_ACCEPTED if key else self.ENDED) from None
        except anthropic.PermissionDeniedError as e:
            raise StatError(f"This {access} is not allowed to do that. {they} says: {self.reason(e)}") from None
        except anthropic.NotFoundError:
            raise StatError(f'{they} has no model called "{model}" that this {access} can use.') from None
        except anthropic.RateLimitError:
            raise StatError(f"{they} says this {access} has reached its limit for now. Wait a little and try again.") from None
        except anthropic.APIStatusError as e:
            if e.status_code >= 500:
                raise StatError(f"{they} is having a problem. Try again in a few minutes.") from None
            raise StatError(f"{they} could not use the request. It says: {self.reason(e)}") from None
        except anthropic.APIConnectionError:
            raise StatError(f"Can't reach {self.company}. Check the connection.") from None
        except (anthropic.CredentialsError, WorkloadIdentityError) as e:  # the sign-in is not there, or can't be renewed
            if (getattr(e, "status_code", None) or 0) >= 500:
                raise StatError(f"{they} is having a problem. Try again in a few minutes.") from None
            raise StatError(self.ENDED) from None
        except anthropic.AnthropicError as e:
            raise StatError(f"The conversation with {self.company} failed ({type(e).__name__}). Try again.") from None
        except ValueError as e:
            if isinstance(e, StatError):
                raise
            raise StatError("Claude's answer could not be read. Try again.") from None
        return self.turn(answer)

    def stream(self, client, instructions, request):
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} if request["model"] in self.FALLBACK else {}
        return client.beta.messages.stream(**request, system=instructions, cache_control={"type": "ephemeral"}, **extra)

    def client(self, key):
        """Both ways are named outright, so a key or sign-in that belongs to other software is never used by chance."""
        import anthropic
        return anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic(config=self.sign_in.config())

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


class CompanyClaude(Claude):
    """Claude from a service that the person's own company runs. Where it is and how to reach it are settings, never part of Fly."""

    name = "company_claude"
    title = "Claude"
    company = "your company's service"
    key_variable = "COMPANY_LLM_KEY"
    key_page = ""
    sign_in = None
    service = CompanyService()
    NOT_ACCEPTED = "Your company's service did not accept the key or the token. Check the key and the service's settings."

    @property
    def models(self):
        return tuple(Model(name, name, "From your company's service") for name in self.service.model_names)

    def client(self, key):
        return self.service.client(key)

    def stream(self, client, instructions, request):
        """Only what every such service can be expected to have: nothing that Anthropic calls beta."""
        return client.messages.stream(**request, system=[{"type": "text", "text": instructions, "cache_control": {"type": "ephemeral"}}])


PROVIDERS = {p.name: p for p in (Claude(), CompanyClaude())}

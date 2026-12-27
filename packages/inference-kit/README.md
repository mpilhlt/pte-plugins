# inference-kit

Providers of language models as packages that several applications can share. [PDF-TEI-Editor](https://github.com/mpilhlt/pdf-tei-editor) and [Bibliograph](https://github.com/cboulanger/bibliograph) use it: a provider package such as [anthropic-llm](../../plugins/anthropic-llm) contains one connector, and both applications load it.

The library knows neither a web framework nor a database. The application passes in the settings, the keys and a function that stores the usage. Its only dependency is `requests`.

| Module | Content |
| --- | --- |
| `base` | `LLMProvider`, the base class of a provider, with text, images and PDF as input |
| `connector` | `Connector`, what a package offers to all applications, and `installed_connectors()` |
| `openai_compatible` | Provider and client for services that speak the format of OpenAI |
| `rate_limit` | Waiting for short limits, and remembering long ones |
| `usage`, `metered_provider` | Counting requests and tokens, and `provider_for_user()` |
| `access` | The rules for who may use which model |
| `json_response`, `review_call` | Reading lists of objects from imperfect answers |
| `testing` | A provider in memory and a server that answers like Anthropic or OpenAI |

## Writing a connector

```python
class Anthropic(Connector):
    id = "anthropic"
    label = "Anthropic Claude"
    key_url = "https://console.anthropic.com/settings/keys"
    settings = (Setting("address", {"en": "Address", "de": "Adresse"}, "https://api.anthropic.com/v1"),)

    def providers(self, host: Host) -> Sequence[LLMProvider]:
        return [AnthropicLLMProvider(self.id, self.label, None, str(host.setting("address")), self.id, lambda: host.shared_key(self.id))]
```

Announce the class in `pyproject.toml`, and add the library as a dependency:

```toml
[project]
dependencies = ["inference-kit"]

[project.entry-points."inference_kit.connectors"]
anthropic = "pte_plugin_anthropic_llm.connector:Anthropic"

[tool.uv.sources]
inference-kit = { workspace = true }
```

- `providers()` is called for each request. Read settings and keys only when they are needed, so that changes apply at once.
- The connector and all it imports must not import an application. If the package also contains a plugin for the PDF-TEI-Editor, its `__init__.py` loads that part only on access, as in `anthropic-llm`.
- If a provider makes its requests without `post_completion()`, for example with an SDK, it reports attempts and tokens itself with `report_attempt()` and `report_usage()`.
- Messages of `LLMProviderError` are shown to users. They must not contain keys.
- A connector for a list of services, such as servers of the administrator's own, extends `ListConnector`.

## Using it in an application

```python
host = Host(setting=read_setting, shared_key=read_shared_key)
for connector in installed_connectors():
    for registered in connector.providers(host):
        provider = provider_for_user(registered, "alice", key_of_alice, record=store_usage)
        answer = await provider.chat_completion(model_id, system_prompt, user_prompt)
```

`key_of_alice` receives the ID of a `KeyService`. Without any key, `provider_for_user()` raises `KeyRequiredError`.

## Tests

The tests need neither an application nor the network:

```bash
uv run --package inference-kit --with pytest pytest -c /dev/null packages/inference-kit/tests
```

## Versions

The package is not published on PyPI. Applications refer to a commit of this repository. A change that breaks connectors or applications increases the first number of the version that is not 0.

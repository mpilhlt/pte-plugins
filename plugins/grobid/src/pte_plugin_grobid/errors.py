"""Errors of the GROBID plugin whose message the browser can translate."""

from fastapi_app.lib.i18n.messages import ParamValue, user_message


class GrobidUserError(RuntimeError):
    """
    An error for the user: the exception text is the English message, `user_message` the message
    with its code (a key of the plugin's catalog) and parameters. Jobs that fail with it report the
    code (`code` and `params`, see the editor's docs/code-assistant/jobs.md).
    """

    def __init__(self, code: str, **params: ParamValue):
        self.user_message = user_message(code, params)
        self.code = code
        self.params = params
        super().__init__(self.user_message.message)

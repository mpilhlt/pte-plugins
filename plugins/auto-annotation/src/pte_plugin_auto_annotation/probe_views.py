"""
HTML pages of the stored model tests: the page of a run (its scores and the comparison with other
runs) and the list of all runs. Rendered by probe_routes.py.

The texts come from the plugin's catalogs (namespace `plugin.auto-annotation`, keys
`model_test.page.*`): rendered in English, with their codes for the translation in the browser
(`window.pteI18n` of the sandbox client, see `TRANSLATE_SCRIPT`). Times are formatted in the
page's locale there.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from html import escape
from urllib.parse import quote, urlencode

from fastapi_app.lib.i18n.messages import ParamValue, user_message

from .evaluation import Summary
from .probe_compare import RunOverview, model_key
from .probe_store import RESULT_FILES, ProbeStatus

BASE = "/api/plugins/auto-annotation/probe"

# Prefix of the keys of the page texts
PAGE_KEYS = "plugin.auto-annotation:model_test.page."

CSS = """
body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; font-size: 14px; color: #1f2933; margin: 16px; }
h1 { font-size: 20px; margin: 0 0 4px; }
h2 { font-size: 16px; margin: 24px 0 6px; }
p.note { color: #52606d; margin: 4px 0 8px; max-width: 70em; }
table { border-collapse: collapse; margin: 6px 0 12px; }
th, td { border: 1px solid #d9e2ec; padding: 3px 8px; text-align: right; white-space: nowrap; }
th { background: #f0f4f8; font-weight: 600; }
td.text, th.text { text-align: left; }
tr.baseline td { color: #52606d; font-style: italic; }
tr.best td { background: #e3f8e8; }
tr.current td { font-weight: 600; }
dl.meta { display: grid; grid-template-columns: max-content auto; gap: 2px 16px; margin: 8px 0; }
dl.meta dt { color: #52606d; }
dl.meta dd { margin: 0; }
.badge { display: inline-block; padding: 0 6px; border-radius: 8px; font-size: 12px; background: #e4e7eb; }
.badge.warn { background: #fff3c4; }
.badge.danger { background: #ffe3e3; }
.badge.ok { background: #e3f8e8; }
.links a { margin-right: 12px; }
.error { color: #ab091e; }
button.delete { margin-left: 12px; }
"""


# The sandbox client translates the elements with a message (`data-i18n` and `data-i18n-params`, see
# `_m()`). Once it has, this script formats the times of the page in its locale: the timestamps of
# messages (`data-i18n-times`, the names of the parameters that are ISO timestamps, see `_started()`)
# and `<time datetime>` elements; it also puts the catalog's own HTML into paragraphs with markup
# (`data-i18n-html`, see `_html()`).
TRANSLATE_SCRIPT = """<script>
(window.pteI18n ? pteI18n.ready : Promise.resolve()).then(function () {
  if (!window.pteI18n) return;
  var format = new Intl.DateTimeFormat(pteI18n.locale, { dateStyle: 'medium', timeStyle: 'short' });
  var formatTime = function (value) {
    var date = new Date(value);
    return isNaN(date.getTime()) ? value : format.format(date);
  };
  document.querySelectorAll('[data-i18n][data-i18n-times]').forEach(function (element) {
    var key = element.getAttribute('data-i18n');
    if (!pteI18n.hasTranslation(key)) return;
    var params = JSON.parse(element.getAttribute('data-i18n-params') || '{}');
    JSON.parse(element.getAttribute('data-i18n-times')).forEach(function (name) {
      if (params[name]) params[name] = formatTime(params[name]);
    });
    element.textContent = pteI18n.t(key, params);
  });
  document.querySelectorAll('[data-i18n-html]').forEach(function (element) {
    var key = element.getAttribute('data-i18n-html');
    if (pteI18n.hasTranslation(key)) element.innerHTML = pteI18n.t(key);
  });
  document.querySelectorAll('time[datetime]').forEach(function (element) {
    element.textContent = formatTime(element.getAttribute('datetime'));
  });
  var heading = document.querySelector('h1');
  if (heading) document.title = heading.textContent;
});
</script>"""


def _marks(code: str, params: Mapping[str, object] | None) -> str:
    """
    The attributes that let the page translate a message: its catalog key (`data-i18n`; a code
    without namespace is one of the server) and its parameters (`data-i18n-params`).
    """
    key = code if ":" in code else f"server:{code}"
    attrs = f' data-i18n="{escape(key, quote=True)}"'
    if params:
        attrs += f' data-i18n-params="{escape(json.dumps(dict(params)), quote=True)}"'
    return attrs


def _m(key: str, params: Mapping[str, ParamValue] | None = None, tag: str = "span", css: str = "", attrs: str = "") -> str:
    """
    An element with a page text (`model_test.page.<key>`): its English text, and its key and
    parameters for the translation in the browser.
    """
    message = user_message(PAGE_KEYS + key, dict(params or {}))
    css_attr = f' class="{css}"' if css else ""
    return f'<{tag}{css_attr}{attrs}{_marks(message.code, message.params)}>{escape(message.message)}</{tag}>'


def _text_of(key: str, params: Mapping[str, ParamValue] | None = None) -> str:
    """The English text of a page text, for attributes and titles."""
    return user_message(PAGE_KEYS + key, dict(params or {})).message


def _html(key: str, tag: str = "p", css: str = "note") -> str:
    """A paragraph whose page text contains markup (<b>, <i>, <code>): the catalog's own HTML."""
    css_attr = f' class="{css}"' if css else ""
    return f'<{tag}{css_attr} data-i18n-html="{PAGE_KEYS}{key}">{_text_of(key)}</{tag}>'


def _not_gold() -> str:
    return _m("badges.not_gold", css="badge warn")


def _pct(value: object) -> str:
    return "–" if not isinstance(value, (int, float)) else f"{100 * value:.1f}"


def _text(value: object) -> str:
    return escape("" if value is None else str(value))


def _time(value: object) -> str:
    """An ISO timestamp as "2026-11-13 08:07 UTC", in a <time> element that the browser formats in the page's locale."""
    try:
        moment = datetime.fromisoformat(str(value)).astimezone(timezone.utc)
    except ValueError:
        return _text(value)
    return f'<time datetime="{escape(moment.isoformat())}">{moment.strftime("%Y-%m-%d %H:%M UTC")}</time>'


def _page(title: str, body: str, refresh_seconds: int | None = None) -> str:
    refresh = f'<meta http-equiv="refresh" content="{refresh_seconds}">' if refresh_seconds else ""
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">{refresh}<title>{escape(title)}</title>'
        f"<style>{CSS}</style></head><body>{body}{TRANSLATE_SCRIPT}</body></html>"
    )


def run_url(run_id: str) -> str:
    return f"{BASE}/view?run={quote(run_id)}"


def history_url(model: str | None = None) -> str:
    return f"{BASE}/history" + (f"?{urlencode({'model': model})}" if model else "")


def export_url(run_id: str, file: str = "zip") -> str:
    return f"{BASE}/export?{urlencode({'run': run_id, 'file': file})}"


def _state_badge(status: ProbeStatus) -> str:
    cls = {"done": "ok", "running": "", "cancelled": "warn", "interrupted": "warn", "failed": "danger"}[status.state]
    if status.state != "done" and status.planned_runs:
        return _m(f"state_runs.{status.state}", {"done": status.finished_runs, "total": status.planned_runs}, css=f"badge {cls}")
    return _m(f"state.{status.state}", css=f"badge {cls}")


def _model_label(meta: Mapping[str, object]) -> str:
    return str(meta.get("model_label") or model_key(meta))


def _document_label(meta: Mapping[str, object]) -> str:
    return str(meta.get("doc_label") or meta.get("title") or meta.get("doc_id") or meta.get("reference_stable_id"))


# The paragraphs of the section "How the scores are computed", keys `model_test.page.method.<name>`
METHOD_PARAGRAPHS = ("compared", "fields", "edits", "field_scores", "pages", "failures", "averaging")


def _method_section() -> str:
    return _m("method.title", tag="h2", attrs=' id="method"') + "".join(_html(f"method.{name}") for name in METHOD_PARAGRAPHS)


# Columns of the score tables, keys `model_test.page.columns.<id>`
SUMMARY_COLUMNS = ["batching", "mode", "runs", "calls", "retries", "errors", "failures", "exact", "edit_p", "edit_r", "edit_f1", "field_f1", "edit_r_quarters", "seconds"]
# Zone documents (pages): label accuracy after Exact %, and the zone boundaries in place of the fields
ZONE_SUMMARY_COLUMNS = [*SUMMARY_COLUMNS[:8], "label_accuracy", *SUMMARY_COLUMNS[8:11], "boundary_f1", *SUMMARY_COLUMNS[12:]]
POOLED_COLUMNS = ["batching", "mode", "tests", "units", "errors", "failures", "exact", "edit_p", "edit_r", "edit_f1", "field_f1"]


def _head(columns: Sequence[str], text_columns: int = 2) -> str:
    return "".join(_m(f"columns.{c}", tag="th", css="text" if i < text_columns else "") for i, c in enumerate(columns))


def _summary_row(s: Mapping[str, object], css: str = "", zones: bool = False) -> str:
    quarters = s.get("edit_recall_by_quarter")
    quarter_text = " / ".join(_pct(q) for q in quarters) if isinstance(quarters, list) and s.get("calls") else "–"
    seconds = s.get("seconds")
    batching = _m("baseline", tag="td", css="text") if s.get("baseline") else f'<td class="text">{_text(s.get("batching"))}</td>'
    cells = [
        batching, f'<td class="text">{_text(s.get("mode"))}</td>',
        f"<td>{_text(s.get('repeats'))}</td>", f"<td>{_text(s.get('calls'))}</td>", f"<td>{_text(s.get('retries'))}</td>",
        f"<td>{_pct(s.get('error_rate'))}</td>", f"<td>{_pct(s.get('failure_rate'))}</td>", f"<td>{_pct(s.get('exact_rate'))}</td>",
        *([f"<td>{_pct(s.get('label_accuracy'))}</td>"] if zones else []),
        f"<td>{_pct(s.get('edit_precision'))}</td>", f"<td>{_pct(s.get('edit_recall'))}</td>", f"<td>{_pct(s.get('edit_f1'))}</td>",
        f"<td>{_pct(s.get('field_f1'))}</td>", f"<td>{quarter_text}</td>",
        f"<td>{seconds:.1f}</td>" if isinstance(seconds, (int, float)) else "<td>–</td>",
    ]
    return f'<tr class="{css}">{"".join(cells)}</tr>'


def _summary_table(
    rows: Sequence[Mapping[str, object]], baseline: Mapping[str, object] | None, best: Mapping[str, object] | None, zones: bool = False,
) -> str:
    head = _head(ZONE_SUMMARY_COLUMNS if zones else SUMMARY_COLUMNS)
    body = [_summary_row({**baseline, "baseline": True, "mode": "–"}, "baseline", zones)] if baseline else []
    body += [_summary_row(s, "best" if best is not None and s is best else "", zones) for s in rows]
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _pooled_table(pooled: Sequence[Summary]) -> str:
    """Scores pooled over several tests: no request counts or durations, which summarize() leaves empty."""
    head = _head(POOLED_COLUMNS)
    best = max((s for s in pooled if s.edit_f1 is not None), key=lambda s: s.edit_f1 or 0.0, default=None)
    rows = [
        f'<tr class="{"best" if s is best else ""}"><td class="text">{_text(s.batching)}</td><td class="text">{_text(s.mode)}</td>'
        f"<td>{s.repeats}</td><td>{s.units}</td><td>{_pct(s.error_rate)}</td><td>{_pct(s.failure_rate)}</td><td>{_pct(s.exact_rate)}</td>"
        f"<td>{_pct(s.edit_precision)}</td><td>{_pct(s.edit_recall)}</td><td>{_pct(s.edit_f1)}</td><td>{_pct(s.field_f1)}</td></tr>"
        for s in pooled
    ]
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"


def _best_cells(item: RunOverview) -> str:
    best = item.best
    if best is None:
        return '<td class="text">–</td><td>–</td><td>–</td><td>–</td><td>–</td>'
    baseline = item.baseline or {}
    return (
        f'<td class="text">{_text(best.get("batching"))}, {_text(best.get("mode"))}</td>'
        f"<td>{_pct(best.get('edit_f1'))}</td><td>{_pct(best.get('field_f1'))}</td>"
        f"<td>{_pct(baseline.get('field_f1'))}</td><td>{_pct(best.get('failure_rate'))}</td>"
    )


def _comparability(item: RunOverview, current: Mapping[str, object], same_document: bool) -> str:
    notes = []
    if item.meta.get("prompt_version") != current.get("prompt_version"):
        notes.append(_m("badges.other_prompt", {"version": str(item.meta.get("prompt_version"))}))
    if same_document and item.meta.get("rules_hash") != current.get("rules_hash"):
        notes.append(_m("badges.other_rules"))
    if not item.meta.get("reference_is_gold"):
        notes.append(_m("badges.reference_not_gold"))
    return f'<span class="badge warn">{", ".join(notes)}</span>' if notes else ""


# Columns of the tables of other tests
COMPARISON_COLUMNS = ["best_configuration", "edit_f1", "field_f1", "input_field_f1", "failures"]


def render_run_page(
    item: RunOverview,
    same_model: Sequence[RunOverview],
    pooled: Sequence[Summary],
    same_document: Sequence[RunOverview],
    can_delete: bool,
) -> str:
    """The page of a run: parameters, scores, and the comparison with the other stored runs."""
    meta = item.meta
    status = item.run.status
    run_id = item.run.run_id
    params = meta.get("params") if isinstance(meta.get("params"), dict) else {}
    assert isinstance(params, dict)
    names = {"model": _model_label(meta), "document": _document_label(meta)}
    reference_note = _m("badges.gold_version") if meta.get("reference_is_gold") else _m("badges.not_a_gold_version", css="badge warn")
    started_key = "started_finished" if status.finished_at else "started"
    parts = [
        _m("heading", names, tag="h1"),
        f"<p>{_state_badge(status)} {_started(started_key, status, str(meta.get('username') or ''))}</p>",
    ]
    if status.error:
        if status.error_detail:
            detail = status.error_detail
            code, detail_params = detail.get("code"), detail.get("params")
            marks = _marks(code, detail_params if isinstance(detail_params, dict) else None) if isinstance(code, str) else ""
            parts.append(f'<p class="error"{marks}>{escape(status.error)}</p>')
        else:
            parts.append(f'<p class="error">{escape(status.error)}</p>')
    input_choice = str(meta.get("input_choice"))
    run_params: dict[str, ParamValue] = {
        "batches": ", ".join(map(str, params.get("batches", []))), "modes": ", ".join(map(str, params.get("modes", []))),
        "repeats": str(params.get("repeats")), "concurrency": str(params.get("concurrency")), "temperature": str(params.get("temperature")),
        "max_units": str(params.get("max_units")),
    }
    parts.append(
        '<dl class="meta">'
        f'{_m("meta.model", tag="dt")}<dd>{_text(_model_label(meta))} <code>{_text(model_key(meta))}</code></dd>'
        f'{_m("meta.document", tag="dt")}<dd>{_text(_document_label(meta))} <code>{_text(meta.get("doc_id"))}</code></dd>'
        f'{_m("meta.variant", tag="dt")}<dd><code>{_text(meta.get("variant"))}</code></dd>'
        f'{_m("meta.reference", tag="dt")}<dd><code>{_text(meta.get("reference_stable_id"))}</code> ({reference_note})</dd>'
        f'{_m("meta.input", tag="dt")}<dd><code>{_text(meta.get("input_stable_id"))}</code> ('
        + (_m(f"input_choices.{input_choice}") if input_choice in ("given", "lineage", "earliest") else _text(meta.get("input_choice")))
        + ")</dd>"
        f'{_m("meta.units", tag="dt")}{_m("meta.aligned", {"n": str(meta.get("aligned_units"))}, tag="dd")}'
        f'{_m("meta.parameters", tag="dt")}{_m("meta.params_max" if params.get("max_units") else "meta.params", run_params, tag="dd")}'
        f'{_m("meta.prompt", tag="dt")}<dd>v{_text(meta.get("prompt_version"))}</dd>'
        f'{_m("meta.rules", tag="dt")}<dd><code>{_text(meta.get("rules_hash"))}</code></dd>'
        "</dl>"
    )
    links = [f'<a href="{export_url(run_id, name)}">{name}</a>' for name in RESULT_FILES if name != "meta.json"]
    parts.append(
        f'<p class="links">{_m("download")} <a href="{export_url(run_id)}">{_m("all_files")}</a> {" ".join(links)} '
        f'· <a href="{history_url()}">{_m("all_tests")}</a>'
        + (_m("delete.button", tag="button", css="delete", attrs=' id="delete-run"') if can_delete and status.state != "running" else "")
        + "</p>"
    )

    parts.append(_m("scores_title", tag="h2"))
    if item.summaries:
        zones = any(isinstance(s, Mapping) and s.get("label_accuracy") is not None for s in item.summaries)
        parts.append(_summary_table(item.summaries, item.baseline, item.best, zones))
        parts.append(f'<p class="note">{_m("scores_note")} <a href="#method">{_m("method.title")}</a></p>')
    else:
        parts.append(_m("no_finished_run", tag="p", css="note"))

    parts.append(_m("other_documents_title", {"model": _model_label(meta)}, tag="h2"))
    others = [o for o in same_model if o.run.run_id != run_id]
    if pooled:
        parts.append(_m("pooled_note", {"n": max(s.repeats for s in pooled), "version": str(meta.get("prompt_version"))}, tag="p", css="note"))
        parts.append(_pooled_table(pooled))
    if others or same_model:
        head = _head(["started", "document", "state", *COMPARISON_COLUMNS], 4) + '<th class="text"></th>'
        rows = []
        for o in same_model:
            css = "current" if o.run.run_id == run_id else ""
            rows.append(
                f'<tr class="{css}"><td class="text"><a href="{run_url(o.run.run_id)}">{_time(o.run.status.started_at)}</a></td>'
                f'<td class="text">{_text(_document_label(o.meta))}</td><td class="text">{_state_badge(o.run.status)}</td>'
                f'{_best_cells(o)}<td class="text">{_comparability(o, meta, False)}</td></tr>'
            )
        parts.append(f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>")
    if not others:
        parts.append(_m("no_other_documents", tag="p", css="note"))

    parts.append(_m("other_models_title", tag="h2"))
    models = [o for o in same_document if model_key(o.meta) != model_key(meta)]
    if models:
        head = _head(["model", "started", "state", *COMPARISON_COLUMNS], 4) + '<th class="text"></th>'
        rows = [
            f'<tr><td class="text"><a href="{run_url(o.run.run_id)}">{_text(_model_label(o.meta))}</a></td><td class="text">{_time(o.run.status.started_at)}</td>'
            f'<td class="text">{_state_badge(o.run.status)}</td>{_best_cells(o)}<td class="text">{_comparability(o, meta, True)}</td></tr>'
            for o in models
        ]
        parts.append(f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>")
        parts.append(_m("other_models_note", tag="p", css="note"))
    else:
        parts.append(_m("no_other_models", tag="p", css="note"))

    parts.append(_method_section())

    if can_delete:
        # English texts, for pages without the catalogs; "{{error}}" stays in `failed`
        texts = {name: _text_of(f"delete.{name}") for name in ("confirm", "title", "ok", "failed", "error_title")}
        parts.append(
            "<script>"
            f"const deleteTexts = {json.dumps(texts)};"
            "const deleteText = (name, params = {}) => window.pteI18n && pteI18n.hasTranslation('" + PAGE_KEYS + "delete.' + name)"
            "  ? pteI18n.t('" + PAGE_KEYS + "delete.' + name, params) : deleteTexts[name].replace('{{error}}', params.error || '');"
            "const button = document.getElementById('delete-run');"
            "if (button) button.addEventListener('click', async () => {"
            "  if (!await pteDialog.confirm(deleteText('confirm'), deleteText('title'), {okLabel: deleteText('ok'), danger: true})) return;"
            f"  const response = await fetch('{BASE}/delete', {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify({{run_id: {run_id!r}}})}});"
            f"  if (response.ok) window.location.href = '{history_url()}';"
            "  else await pteDialog.alert(deleteText('failed', {error: await response.text()}), deleteText('error_title'));"
            "});"
            "</script>"
        )
    return _page(_text_of("heading", names), "".join(parts), refresh_seconds=10 if status.state == "running" else None)


def _utc(value: str | None) -> str:
    """An ISO timestamp as "2026-11-13 08:07 UTC"."""
    try:
        return datetime.fromisoformat(str(value)).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return str(value)


def _started(key: str, status: ProbeStatus, username: str) -> str:
    """
    "started <time> by <user>[, finished <time>]": the message with the times in UTC; the browser
    formats the times (`times`: the names of the parameters that are ISO timestamps) in its locale.
    """
    message = user_message(PAGE_KEYS + key, {"started": _utc(status.started_at), "user": username, "finished": _utc(status.finished_at)})
    params = {**message.params, "started": status.started_at, "finished": status.finished_at}
    times = escape(json.dumps(["started", "finished"]), quote=True)
    return f'<span{_marks(message.code, params)} data-i18n-times="{times}">{escape(message.message)}</span>'


def render_history_page(items: Sequence[RunOverview], model: str | None, models: Mapping[str, str]) -> str:
    """All stored tests, newest first, optionally of one model; `models` maps model keys to labels for the filter links."""
    parts = [_m("history.title", tag="h1")]
    all_label = _m("history.all")
    filters = [f'<a href="{history_url()}">{f"<b>{all_label}</b>" if model is None else all_label}</a>']
    for key, label in sorted(models.items(), key=lambda kv: kv[1].lower()):
        text = escape(label)
        filters.append(f'<a href="{history_url(key)}">{f"<b>{text}</b>" if key == model else text}</a>')
    parts.append(f'<p class="links">{_m("history.model")} {" ".join(filters)}</p>')
    if not items:
        parts.append(_m("history.none", tag="p", css="note"))
        return _page(_text_of("history.title"), "".join(parts))
    head = _head(["started", "model", "document", "by", "state", *COMPARISON_COLUMNS], 6) + _m("columns.reference", tag="th", css="text")
    rows = [
        f'<tr><td class="text"><a href="{run_url(o.run.run_id)}">{_time(o.run.status.started_at)}</a></td>'
        f'<td class="text">{_text(_model_label(o.meta))}</td><td class="text">{_text(_document_label(o.meta))}</td>'
        f'<td class="text">{_text(o.meta.get("username"))}</td><td class="text">{_state_badge(o.run.status)}</td>{_best_cells(o)}'
        f'<td class="text">{_m("badges.gold") if o.meta.get("reference_is_gold") else _not_gold()}</td></tr>'
        for o in items
    ]
    parts.append(f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>")
    refresh = 10 if any(o.run.status.state == "running" for o in items) else None
    return _page(_text_of("history.title"), "".join(parts), refresh_seconds=refresh)

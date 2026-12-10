"""
Reading and writing the fields of the Document Description Form in a TEI header.

Each field has a mapping with `read(tei) -> value | None`, `write(tei, value)` and
`is_structured(tei)`, the TEI mapping protocol of the editor's metadata registry.
`tei` is the TEI root element or the teiHeader; elements may be in the TEI namespace
(stored documents) or in no namespace (the output of header_builder before serialization).

The value of a field is the entry as typed in the form, with the form's conventions:
[inferred] values, a trailing "?" for uncertain ones, "Surname, Forename" for persons,
authority ids, semicolon-separated lists. Reading reconstructs this entry from the
attributes header_builder writes (ana="#inferred", cert="low", @when, @ref, ...), and
writing produces the same markup as header_builder, so that the form, the XMP of the
PDF and the TEI header carry the same values.

Writing follows the rules of the editor's header editor: only the elements of the
field are touched, missing elements are created in schema order, and an empty value
removes the field's elements (and the containers that become empty).
"""

import re
from dataclasses import dataclass
from typing import Protocol, Sequence

from lxml import etree

from .header_builder import (
    AVAILABILITY,
    DATE_EVIDENCE,
    OBJECT_FORMS,
    XML_ID,
    parse_doc_type,
)
from .values import ParsedName, parse_date, parse_languages, parse_name, parse_name_and_date, parse_names, parse_value, split_list

TEI_NS = "http://www.tei-c.org/ns/1.0"

FieldValue = str | list[str]

# Order of the children of the header elements, as header_builder writes them (and the schema allows)
CHILD_ORDER: dict[str, list[str]] = {
    "teiHeader": ["fileDesc", "encodingDesc", "profileDesc", "revisionDesc"],
    "fileDesc": ["titleStmt", "editionStmt", "extent", "publicationStmt", "seriesStmt", "notesStmt", "sourceDesc"],
    "titleStmt": ["title", "author", "editor", "respStmt"],
    "publicationStmt": ["publisher", "authority", "distributor", "pubPlace", "idno", "availability", "date"],
    "availability": ["p", "licence"],
    "sourceDesc": ["msDesc", "biblStruct"],
    "msDesc": ["msIdentifier", "msContents", "physDesc", "history", "additional"],
    "msIdentifier": ["country", "settlement", "repository", "collection", "idno"],
    "msContents": ["msItem"],
    "msItem": ["author", "title", "note"],
    "physDesc": ["objectDesc", "handDesc", "typeDesc", "additions", "accMat"],
    "objectDesc": ["supportDesc"],
    "supportDesc": ["support", "extent", "foliation", "condition"],
    "history": ["origin"],
    "origin": ["origDate", "origPlace"],
    "additional": ["listBibl"],
    "profileDesc": ["abstract", "creation", "langUsage", "textClass", "correspDesc"],
    "textClass": ["catRef", "keywords"],
    "correspDesc": ["correspAction", "correspContext"],
    "correspAction": ["persName", "orgName", "placeName", "date"],
    "biblStruct": ["monogr"],
    "monogr": ["title", "respStmt", "meeting", "imprint"],
    "imprint": ["publisher", "pubPlace"],
}

# Containers removed when a write leaves them without content
PRUNABLE = {
    "biblStruct", "monogr", "availability", "notesStmt", "msContents", "msItem", "physDesc", "objectDesc", "supportDesc", "handDesc", "typeDesc",
    "history", "origin", "additional", "listBibl", "abstract", "langUsage", "keywords", "correspDesc", "correspAction",
    "correspContext", "meeting", "imprint", "respStmt", "relatedItem", "note",
}


# --- paths ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """One step of a field path: a tag with required attribute values and attributes that must be absent."""

    tag: str
    attrs: tuple[tuple[str, str], ...] = ()
    absent: tuple[str, ...] = ()

    def matches(self, elem: etree._Element) -> bool:
        """Whether an element matches this step."""
        if not isinstance(elem.tag, str) or etree.QName(elem).localname != self.tag:
            return False
        return all(elem.get(k) == v for k, v in self.attrs) and all(elem.get(a) is None for a in self.absent)


STEP_RE = re.compile(r"^([A-Za-z]+)((?:\[[^\]]+\])*)$")
PRED_RE = re.compile(r"\[(?:@([\w:]+)=\"([^\"]*)\"|not\(@([\w:]+)\))\]")


def parse_path(path: str) -> tuple[Step, ...]:
    """
    Parse a path relative to teiHeader: `a/b[@type="x"]/c[not(@type)]`.

    Only child steps with attribute equality and absence predicates are supported.
    """
    steps: list[Step] = []
    for part in path.split("/"):
        match = STEP_RE.match(part)
        if not match:
            raise ValueError(f"Unsupported path step: {part}")
        attrs: list[tuple[str, str]] = []
        absent: list[str] = []
        for name, value, missing in PRED_RE.findall(match.group(2)):
            if missing:
                absent.append(_attr_name(missing))
            else:
                attrs.append((_attr_name(name), value))
        steps.append(Step(match.group(1), tuple(attrs), tuple(absent)))
    return tuple(steps)


def _attr_name(name: str) -> str:
    """Attribute name with the xml: prefix expanded."""
    return XML_ID if name == "xml:id" else name


class Tree:
    """Access to the header of a TEI document in its namespace (TEI or none)."""

    def __init__(self, tei: etree._Element) -> None:
        qname = etree.QName(tei)
        self.ns = qname.namespace or ""
        if qname.localname == "teiHeader":
            self.header = tei
        else:
            header = tei.find(self.q("teiHeader"))
            if header is None:
                header = etree.Element(self.q("teiHeader"))
                tei.insert(0, header)
            self.header = header

    def q(self, tag: str) -> str:
        """Qualified tag name."""
        return f"{{{self.ns}}}{tag}" if self.ns else tag

    def children(self, parent: etree._Element, step: Step) -> list[etree._Element]:
        """Children of an element that match a step."""
        return [c for c in parent if step.matches(c)]

    def find_all(self, steps: Sequence[Step], parent: etree._Element | None = None) -> list[etree._Element]:
        """All elements at the end of a path."""
        current = [self.header if parent is None else parent]
        for step in steps:
            current = [c for p in current for c in self.children(p, step)]
        return current

    def find(self, steps: Sequence[Step], parent: etree._Element | None = None) -> etree._Element | None:
        """The first element at the end of a path."""
        found = self.find_all(steps, parent)
        return found[0] if found else None

    def new(self, parent: etree._Element, step: Step, text: str | None = None) -> etree._Element:
        """Create an element for a step, inserted in schema order."""
        elem = etree.Element(self.q(step.tag), {k: v for k, v in step.attrs})
        if text:
            elem.text = text
        self.insert(parent, elem)
        return elem

    def insert(self, parent: etree._Element, elem: etree._Element) -> None:
        """Insert a child after the last sibling that comes before it in schema order."""
        order = CHILD_ORDER.get(etree.QName(parent).localname, [])
        tag = etree.QName(elem).localname
        rank = order.index(tag) if tag in order else len(order)
        position = 0
        for i, child in enumerate(parent):
            child_tag = etree.QName(child).localname if isinstance(child.tag, str) else ""
            child_rank = order.index(child_tag) if child_tag in order else len(order)
            if child_rank <= rank:
                position = i + 1
        parent.insert(position, elem)

    def ensure(self, steps: Sequence[Step], parent: etree._Element | None = None) -> etree._Element:
        """The first element at the end of a path, creating missing elements."""
        current = self.header if parent is None else parent
        for step in steps:
            existing = self.children(current, step)
            current = existing[0] if existing else self.new(current, step)
        return current

    def remove(self, elem: etree._Element) -> None:
        """Remove an element and the containers that become empty."""
        parent = elem.getparent()
        if parent is None:
            return
        _remove_keep_tail(elem)
        self.prune(parent)

    def prune(self, elem: etree._Element) -> None:
        """Remove an empty container and its empty ancestors."""
        while elem is not None and elem is not self.header:
            if etree.QName(elem).localname not in PRUNABLE or len(elem) or (elem.text or "").strip():
                return
            if any(name != "type" for name in elem.attrib):
                return  # e.g. objectDesc/@form, availability/@status carry a value of their own
            parent = elem.getparent()
            if parent is None:
                return
            _remove_keep_tail(elem)
            elem = parent


def _remove_keep_tail(elem: etree._Element) -> None:
    """Remove an element; its tail is whitespace in the header and is dropped with it."""
    parent = elem.getparent()
    if parent is not None:
        parent.remove(elem)


def text_of(elem: etree._Element) -> str:
    """The text content of an element, whitespace normalized."""
    return re.sub(r"\s+", " ", "".join(elem.itertext())).strip()


def has_markup(elem: etree._Element, allowed: frozenset[str] | set[str] = frozenset()) -> bool:
    """Whether an element has child elements other than the allowed ones."""
    return any(isinstance(c.tag, str) and etree.QName(c).localname not in allowed for c in elem.iter() if c is not elem)


# --- form conventions -----------------------------------------------------------------------------------------------


def with_markers(text: str, elem: etree._Element) -> str:
    """The form entry for a value: [text] if inferred, a trailing ? if uncertain."""
    if not text:
        return ""
    if elem.get("cert") == "low":
        text += "?"
    if elem.get("ana") == "#inferred":
        text = f"[{text}]"
    return text


def set_markers(elem: etree._Element, inferred: bool, uncertain: bool) -> None:
    """Record the inferred/uncertain markers of a form value on an element."""
    for attr, on, value in (("ana", inferred, "#inferred"), ("cert", uncertain, "low")):
        if on:
            elem.set(attr, value)
        elif elem.get(attr) == value:
            del elem.attrib[attr]


def name_entry(elem: etree._Element) -> str:
    """The form entry for a persName/orgName: "Surname, Forename (refs)" with markers."""
    surname = next((c for c in elem if isinstance(c.tag, str) and etree.QName(c).localname == "surname"), None)
    forename = next((c for c in elem if isinstance(c.tag, str) and etree.QName(c).localname == "forename"), None)
    if surname is not None or forename is not None:
        text = ", ".join(p for p in (text_of(surname) if surname is not None else "", text_of(forename) if forename is not None else "") if p)
    else:
        text = text_of(elem)
    refs = (elem.get("ref") or "").split()
    if refs:
        text += f" ({' '.join(refs)})"
    return with_markers(text, elem)


def build_name(tree: Tree, parent: etree._Element, name: ParsedName, role: str = "") -> etree._Element:
    """Create a persName (with surname/forename) or orgName, like header_builder."""
    attrs = {k: v for k, v in (("ref", " ".join(name.refs)), ("role", role)) if v}
    if not name.is_person:
        elem = etree.Element(tree.q("orgName"), attrs)
        elem.text = name.text
    else:
        elem = etree.Element(tree.q("persName"), attrs)
        if name.forename:
            etree.SubElement(elem, tree.q("surname")).text = name.surname
            etree.SubElement(elem, tree.q("forename")).text = name.forename
        else:
            elem.text = name.text
    set_markers(elem, name.inferred, name.uncertain)
    tree.insert(parent, elem)
    return elem


def as_text(value: FieldValue | None) -> str:
    """A field value as one form entry (lists joined with semicolons)."""
    if value is None:
        return ""
    if isinstance(value, list):
        return "; ".join(str(v).strip() for v in value if str(v).strip())
    return str(value).strip()


def join_entries(entries: Sequence[str]) -> str:
    """Join list items as typed in the form."""
    return "; ".join(e for e in entries if e)


# --- mappings -------------------------------------------------------------------------------------------------------


class TeiMapping(Protocol):
    """Read and write one field in a TEI document."""

    def read(self, tei: etree._Element) -> FieldValue | None: ...

    def write(self, tei: etree._Element, value: FieldValue | None) -> None: ...

    def is_structured(self, tei: etree._Element) -> bool: ...

    def locate(self, tei: etree._Element) -> list[etree._Element]: ...


class _Mapping:
    """Base class: list fields return a list of entries, others one entry."""

    repeatable = False

    def read(self, tei: etree._Element) -> FieldValue | None:
        entries = self.read_entries(Tree(tei))
        if not entries:
            return None
        return entries if self.repeatable else join_entries(entries)

    def write(self, tei: etree._Element, value: FieldValue | None) -> None:
        tree = Tree(tei)
        if join_entries(self.read_entries(tree)) == as_text(value):
            return
        self.write_entry(tree, as_text(value))
        complete_printed(tree)

    def is_structured(self, tei: etree._Element) -> bool:
        return self.structured(Tree(tei))

    def locate(self, tei: etree._Element) -> list[etree._Element]:
        """The elements the value is read from ("Show source" in the header editor)."""
        return self.elements(Tree(tei))

    def elements(self, tree: Tree) -> list[etree._Element]:
        raise NotImplementedError

    def read_entries(self, tree: Tree) -> list[str]:
        raise NotImplementedError

    def write_entry(self, tree: Tree, entry: str) -> None:
        raise NotImplementedError

    def structured(self, tree: Tree) -> bool:
        return False


class TextMapping(_Mapping):
    """A text value with the form's markers in one element; `attrs` are set on new elements by the path."""

    def __init__(self, path: str) -> None:
        self.steps = parse_path(path)

    def read_entries(self, tree: Tree) -> list[str]:
        elem = tree.find(self.steps)
        return [with_markers(text_of(elem), elem)] if elem is not None and text_of(elem) else []

    def write_entry(self, tree: Tree, entry: str) -> None:
        value = parse_value(entry)
        elems = tree.find_all(self.steps)
        for extra in elems[1:]:
            tree.remove(extra)
        if not value:
            if elems:
                tree.remove(elems[0])
            return
        elem = elems[0] if elems else tree.ensure(self.steps)
        for child in list(elem):
            elem.remove(child)
        elem.text = value.text
        set_markers(elem, value.inferred, value.uncertain)

    def structured(self, tree: Tree) -> bool:
        elem = tree.find(self.steps)
        return elem is not None and has_markup(elem)

    def elements(self, tree: Tree) -> list[etree._Element]:
        return tree.find_all(self.steps)[:1]


class ChoiceAttrMapping(_Mapping):
    """A choice stored as an attribute value: form entry <-> attribute value."""

    def __init__(self, path: str, attribute: str, values: dict[str, str], labels: dict[str, str] | None = None) -> None:
        self.steps = parse_path(path)
        self.attribute = attribute
        self.values = values
        # attribute value -> entry: the first form entry that maps to it, unless given
        self.labels = dict(labels or {})
        for entry, attr_value in values.items():
            self.labels.setdefault(attr_value, entry)

    def read_entries(self, tree: Tree) -> list[str]:
        elem = tree.find(self.steps)
        attr_value = elem.get(self.attribute) if elem is not None else None
        return [self.labels.get(attr_value, attr_value)] if attr_value else []

    def write_entry(self, tree: Tree, entry: str) -> None:
        attr_value = self.values.get(parse_value(entry).text.lower(), "") if entry else ""
        elem = tree.find(self.steps)
        if not attr_value:
            if elem is not None and self.attribute in elem.attrib:
                del elem.attrib[self.attribute]
                tree.prune(elem)
            return
        (elem if elem is not None else tree.ensure(self.steps)).set(self.attribute, attr_value)

    def elements(self, tree: Tree) -> list[etree._Element]:
        return [e for e in tree.find_all(self.steps)[:1] if e.get(self.attribute)]


class DateMapping(TextMapping):
    """A date with @when or @notBefore/@notAfter; the text keeps the entry."""

    def write_entry(self, tree: Tree, entry: str) -> None:
        super().write_entry(tree, entry)
        elem = tree.find(self.steps)
        if elem is None:
            return
        for attr in ("when", "notBefore", "notAfter"):
            elem.attrib.pop(attr, None)
        date = parse_date(entry)
        if date is not None:
            for attr, attr_value in date.attrs.items():
                elem.set(attr, attr_value)


class DateEvidenceMapping(_Mapping):
    """The source of the date: origDate/@evidence, "other" for free text."""

    steps = parse_path("fileDesc/sourceDesc/msDesc/history/origin/origDate")
    labels = {v: k for k, v in DATE_EVIDENCE.items()}

    def read_entries(self, tree: Tree) -> list[str]:
        elem = tree.find(self.steps)
        evidence = elem.get("evidence") if elem is not None else None
        return [self.labels.get(evidence, evidence)] if evidence else []

    def write_entry(self, tree: Tree, entry: str) -> None:
        elem = tree.find(self.steps)
        text = parse_value(entry).text.lower()
        evidence = DATE_EVIDENCE.get(text, "other" if text else "")
        if elem is None:
            # @evidence describes the date; without a date there is nothing to attach it to
            return
        if evidence:
            elem.set("evidence", evidence)
        else:
            elem.attrib.pop("evidence", None)

    def elements(self, tree: Tree) -> list[etree._Element]:
        return [e for e in tree.find_all(self.steps)[:1] if e.get("evidence")]


class PlaceMapping(TextMapping):
    """origPlace: "unknown" gets cert="unknown"."""

    def write_entry(self, tree: Tree, entry: str) -> None:
        super().write_entry(tree, entry)
        elem = tree.find(self.steps)
        if elem is not None and (elem.text or "").lower() == "unknown":
            elem.set("cert", "unknown")


class NamesMapping(_Mapping):
    """
    A list of names, each a persName or orgName in a container element.

    `container`: path of the container of all names (e.g. note[@type="entities"]), or
    `wrapper`: path of one wrapper element per name below `parent` (e.g. titleStmt/author).
    """

    repeatable = True

    def __init__(self, parent: str, wrapper: str | None = None, person: bool | None = None, role: str = "",
                 name_tags: tuple[str, ...] = ("persName", "orgName"), mirror: str | None = None,
                 mirror_wrapper: str | None = None) -> None:
        self.parent = parse_path(parent)
        self.wrapper = parse_path(wrapper)[0] if wrapper else None
        self.person = person
        self.role = role
        self.name_tags = name_tags
        self.mirror = parse_path(mirror) if mirror else None
        self.mirror_wrapper = parse_path(mirror_wrapper)[0] if mirror_wrapper else None

    def _names(self, tree: Tree, container: etree._Element) -> list[etree._Element]:
        result = []
        for child in container:
            if not isinstance(child.tag, str):
                continue
            tag = etree.QName(child).localname
            if tag in self.name_tags and (child.get("role") or "") == self.role:
                result.append(child)
        return result

    def _items(self, tree: Tree) -> list[tuple[etree._Element, etree._Element | None]]:
        """(element to remove, name element or None for plain text) for each name."""
        items: list[tuple[etree._Element, etree._Element | None]] = []
        for container in tree.find_all(self.parent):
            if self.wrapper is None:
                items.extend((n, n) for n in self._names(tree, container))
                continue
            for wrapper in tree.children(container, self.wrapper):
                names = self._names(tree, wrapper)
                if names:
                    items.append((wrapper, names[0]))
                elif len(wrapper) == 0 and text_of(wrapper) and self.person is not False:
                    items.append((wrapper, None))  # "Unknown"
        return items

    def read_entries(self, tree: Tree) -> list[str]:
        return [name_entry(n) if n is not None else text_of(w) for w, n in self._items(tree)]

    def write_entry(self, tree: Tree, entry: str) -> None:
        for elem, _ in self._items(tree):
            tree.remove(elem)
        names = parse_names(entry, self.person)
        if self.mirror is not None:
            for container in tree.find_all(self.mirror):
                assert self.mirror_wrapper is not None
                for wrapper in tree.children(container, self.mirror_wrapper):
                    tree.remove(wrapper)
        if not names:
            return
        container = tree.ensure(self.parent)
        for name in names:
            self._write_name(tree, container, self.wrapper, name)
        if self.mirror is not None:
            known = [n for n in names if n.text.lower() != "unknown"]
            if known:
                mirror = tree.ensure(self.mirror)
                for name in known:
                    self._write_name(tree, mirror, self.mirror_wrapper, name)

    def _write_name(self, tree: Tree, container: etree._Element, wrapper: Step | None, name: ParsedName) -> None:
        if wrapper is None:
            build_name(tree, container, name, self.role)
            return
        wrap = tree.new(container, wrapper)
        if name.text.lower() == "unknown":
            wrap.text = "Unknown"
        else:
            build_name(tree, wrap, name, self.role)

    def structured(self, tree: Tree) -> bool:
        return any(n is not None and has_markup(n, {"surname", "forename"}) for _, n in self._items(tree))

    def elements(self, tree: Tree) -> list[etree._Element]:
        return [elem for elem, _ in self._items(tree)]


class ListMapping(_Mapping):
    """A semicolon-separated list, one element per item (keywords/term, relatedItem/bibl)."""

    repeatable = True

    def __init__(self, parent: str, item: str) -> None:
        self.parent = parse_path(parent)
        self.item = parse_path(item)

    def read_entries(self, tree: Tree) -> list[str]:
        result = []
        for container in tree.find_all(self.parent):
            for first in tree.children(container, self.item[0]):
                leaf = tree.find(self.item[1:], first) if len(self.item) > 1 else first
                if leaf is not None and text_of(leaf):
                    result.append(with_markers(text_of(leaf), leaf))
        return result

    def write_entry(self, tree: Tree, entry: str) -> None:
        for container in tree.find_all(self.parent):
            for first in tree.children(container, self.item[0]):
                tree.remove(first)
        items = split_list(entry)
        if not items:
            return
        container = tree.ensure(self.parent)
        for item in items:
            value = parse_value(item)
            first = etree.Element(tree.q(self.item[0].tag), dict(self.item[0].attrs))
            leaf = first
            for step in self.item[1:]:
                leaf = etree.SubElement(leaf, tree.q(step.tag), dict(step.attrs))
            leaf.text = value.text
            set_markers(leaf, value.inferred, value.uncertain)
            existing = tree.children(container, self.item[0])
            if existing:
                existing[-1].addnext(first)
            else:
                tree.insert(container, first)

    def structured(self, tree: Tree) -> bool:
        return any(has_markup(e, {s.tag for s in self.item}) for e in tree.find_all(self.parent))

    def elements(self, tree: Tree) -> list[etree._Element]:
        return [first for container in tree.find_all(self.parent) for first in tree.children(container, self.item[0])]


class LanguagesMapping(_Mapping):
    """profileDesc/langUsage/language/@ident, the label as text if it is not the code."""

    repeatable = True
    parent = parse_path("profileDesc/langUsage")

    def read_entries(self, tree: Tree) -> list[str]:
        container = tree.find(self.parent)
        if container is None:
            return []
        return [text_of(e) or e.get("ident", "") for e in tree.children(container, Step("language"))]

    def write_entry(self, tree: Tree, entry: str) -> None:
        container = tree.find(self.parent)
        if container is not None:
            tree.remove(container)
        languages = [(code, label) for code, label in parse_languages(entry) if code]
        if not languages:
            return
        container = tree.ensure(self.parent)
        for code, label in languages:
            lang = etree.SubElement(container, tree.q("language"), ident=code)
            if label.lower() != code:
                lang.text = label

    def elements(self, tree: Tree) -> list[etree._Element]:
        return tree.find_all(self.parent)


class RespStmtMapping(_Mapping):
    """titleStmt/respStmt with resp text `resp`: "Name, YYYY-MM-DD"."""

    def __init__(self, resp: str) -> None:
        self.resp = resp
        self.parent = parse_path("fileDesc/titleStmt")

    def _stmts(self, tree: Tree) -> list[etree._Element]:
        result = []
        for title_stmt in tree.find_all(self.parent):
            for stmt in tree.children(title_stmt, Step("respStmt")):
                resp = stmt.find(tree.q("resp"))
                if resp is not None and text_of(resp) == self.resp:
                    result.append(stmt)
        return result

    def read_entries(self, tree: Tree) -> list[str]:
        for stmt in self._stmts(tree):
            name = next((c for c in stmt if isinstance(c.tag, str) and etree.QName(c).localname in ("persName", "orgName")), None)
            resp = stmt.find(tree.q("resp"))
            when = resp.get("when", "") if resp is not None else ""
            text = name_entry(name) if name is not None else ""
            return [", ".join(p for p in (text, when) if p)] if text or when else []
        return []

    def write_entry(self, tree: Tree, entry: str) -> None:
        stmts = self._stmts(tree)
        name_text, date = parse_name_and_date(entry)
        name = parse_name(name_text, person=True) if name_text else None
        anchor = stmts[0].getprevious() if stmts else None
        parent = stmts[0].getparent() if stmts else None
        for stmt in stmts:
            tree.remove(stmt)
        if name is None:
            return
        title_stmt = tree.ensure(self.parent)
        stmt = etree.Element(tree.q("respStmt"))
        resp = etree.SubElement(stmt, tree.q("resp"))
        resp.text = self.resp
        if date:
            resp.set("when", date)
        if parent is title_stmt and anchor is not None:
            anchor.addnext(stmt)
        else:
            tree.insert(title_stmt, stmt)
        build_name(tree, stmt, name)

    def elements(self, tree: Tree) -> list[etree._Element]:
        return self._stmts(tree)[:1]


class DocTypeMapping(_Mapping):
    """textClass/catRef/@target (#doctype-x) plus notesStmt/note[@type="doctype"] for "other"."""

    catref = parse_path('profileDesc/textClass/catRef[@scheme="#doctype"]')
    note = parse_path('fileDesc/notesStmt/note[@type="doctype"]')
    entries = {
        "letter": "letter", "postcard": "postcard", "telegram": "telegram", "program": "conference program",
        "manuscript": "manuscript of paper or talk", "offprint": "printed paper or offprint", "notes": "notes",
    }

    def read_entries(self, tree: Tree) -> list[str]:
        catref = tree.find(self.catref)
        target = (catref.get("target") or "") if catref is not None else ""
        category = target.removeprefix("#doctype-")
        if not category:
            return []
        if category == "other":
            note = tree.find(self.note)
            return [f"other: {text_of(note)}" if note is not None and text_of(note) else "other"]
        return [self.entries.get(category, category)]

    def write_entry(self, tree: Tree, entry: str) -> None:
        note = tree.find(self.note)
        if note is not None:
            tree.remove(note)
        catref = tree.find(self.catref)
        if not entry:
            if catref is not None:
                tree.remove(catref)
            return
        doc_type = parse_doc_type(entry)
        catref = catref if catref is not None else tree.ensure(self.catref)
        catref.set("target", f"#doctype-{doc_type.category}")
        if doc_type.category == "other" and doc_type.text and doc_type.text.lower() != "other":
            tree.ensure(self.note).text = doc_type.text

    def elements(self, tree: Tree) -> list[etree._Element]:
        return tree.find_all(self.catref)[:1] + tree.find_all(self.note)[:1]


class WritingMapping(_Mapping):
    """Handwritten/typewritten/printed/mixed: handNote[@xml:id="hand-main"] and typeDesc."""

    phys = parse_path("fileDesc/sourceDesc/msDesc/physDesc")

    def read_entries(self, tree: Tree) -> list[str]:
        phys = tree.find(self.phys)
        if phys is None:
            return []
        hand = any(e.get(XML_ID) == "hand-main" for e in phys.iter(tree.q("handNote")))
        type_note = phys.find(f"{tree.q('typeDesc')}/{tree.q('typeNote')}")
        if hand and type_note is not None:
            return ["mixed"]
        if hand:
            return ["handwritten"]
        if type_note is not None:
            return ["printed" if "printed" == text_of(type_note).removeprefix("The document is ").rstrip(".") else "typewritten"]
        return []

    def write_entry(self, tree: Tree, entry: str) -> None:
        writing = parse_value(entry).text.lower()
        phys = tree.find(self.phys)
        if phys is not None:
            for note in list(phys.iter(tree.q("handNote"))):
                if note.get(XML_ID) == "hand-main":
                    tree.remove(note)
            for type_desc in tree.children(phys, Step("typeDesc")):
                tree.remove(type_desc)
        if writing in ("handwritten", "mixed"):
            phys = tree.ensure(self.phys)
            hand_desc = tree.ensure((Step("handDesc"),), phys)
            main = etree.Element(tree.q("handNote"), scope="major", script="handwritten")
            main.set(XML_ID, "hand-main")
            main.text = "Main hand of the document."
            hand_desc.insert(0, main)
            later = tree.find(parse_path('additions[@type="later"]'), phys)
            if later is not None and not any(e.get(XML_ID) == "hand-later" for e in hand_desc):
                _add_later_hand(tree, hand_desc, later)
        if writing in ("typewritten", "printed", "mixed"):
            phys = tree.ensure(self.phys)
            type_desc = tree.new(phys, Step("typeDesc"))
            kind = "typewritten" if writing != "printed" else "printed"
            note = etree.SubElement(type_desc, tree.q("typeNote"))
            note.text = f"The document is {kind}." if writing != "mixed" else "Typewritten or printed parts."

    def elements(self, tree: Tree) -> list[etree._Element]:
        phys = tree.find(self.phys)
        if phys is None:
            return []
        hands = [e for e in phys.iter(tree.q("handNote")) if e.get(XML_ID) == "hand-main"]
        return hands + tree.children(phys, Step("typeDesc"))


def _add_later_hand(tree: Tree, hand_desc: etree._Element, additions: etree._Element) -> None:
    """The handNote of later additions, like header_builder."""
    note = etree.SubElement(hand_desc, tree.q("handNote"), scope="minor")
    note.set(XML_ID, "hand-later")
    note.text = text_of(additions)
    for attr in ("ana", "cert"):
        if additions.get(attr):
            note.set(attr, additions.get(attr, ""))


class LaterAdditionsMapping(TextMapping):
    """physDesc/additions[@type="later"], mirrored in handNote[@xml:id="hand-later"] of handwritten documents."""

    def __init__(self) -> None:
        super().__init__('fileDesc/sourceDesc/msDesc/physDesc/additions[@type="later"]')

    def write_entry(self, tree: Tree, entry: str) -> None:
        super().write_entry(tree, entry)
        phys = tree.find(parse_path("fileDesc/sourceDesc/msDesc/physDesc"))
        if phys is None:
            return
        for note in list(phys.iter(tree.q("handNote"))):
            if note.get(XML_ID) == "hand-later":
                tree.remove(note)
        hand_desc = tree.find((Step("handDesc"),), phys)
        additions = tree.find(self.steps)
        if hand_desc is not None and additions is not None:
            _add_later_hand(tree, hand_desc, additions)


class PrefixedTextMapping(TextMapping):
    """A text value written with a fixed prefix (the note on differences of a published paper)."""

    def __init__(self, path: str, prefix: str) -> None:
        super().__init__(path)
        self.prefix = prefix

    def read_entries(self, tree: Tree) -> list[str]:
        elem = tree.find(self.steps)
        if elem is None or not text_of(elem):
            return []
        return [with_markers(text_of(elem).removeprefix(self.prefix), elem)]

    def write_entry(self, tree: Tree, entry: str) -> None:
        value = parse_value(entry)
        super().write_entry(tree, f"{self.prefix}{value.text}" if value else "")


class MixedTextMapping(TextMapping):
    """The leading text of an element with element content (meeting, published bibl): only `.text` is the value."""

    def read_entries(self, tree: Tree) -> list[str]:
        elem = tree.find(self.steps)
        text = re.sub(r"\s+", " ", elem.text or "").strip() if elem is not None else ""
        return [with_markers(text, elem)] if elem is not None and text else []

    def write_entry(self, tree: Tree, entry: str) -> None:
        value = parse_value(entry)
        elem = tree.find(self.steps)
        if not value:
            if elem is not None:
                elem.text = None
                tree.prune(elem)
            return
        elem = elem if elem is not None else tree.ensure(self.steps)
        elem.text = value.text
        set_markers(elem, value.inferred, value.uncertain)

    def elements(self, tree: Tree) -> list[etree._Element]:
        return [e for e in tree.find_all(self.steps)[:1] if (e.text or "").strip()]


class OrganisersMapping(NamesMapping):
    """biblStruct/monogr/respStmt (resp: organiser), one respStmt per organiser."""

    monogr = parse_path('fileDesc/sourceDesc/biblStruct[@type="printed"]/monogr')

    def __init__(self) -> None:
        super().__init__('fileDesc/sourceDesc/biblStruct[@type="printed"]/monogr')

    def _items(self, tree: Tree) -> list[tuple[etree._Element, etree._Element | None]]:
        items: list[tuple[etree._Element, etree._Element | None]] = []
        for monogr in tree.find_all(self.monogr):
            for stmt in tree.children(monogr, Step("respStmt")):
                resp = stmt.find(tree.q("resp"))
                names = self._names(tree, stmt)
                if resp is not None and text_of(resp) == "organiser" and names:
                    items.append((stmt, names[0]))
        return items

    def write_entry(self, tree: Tree, entry: str) -> None:
        for stmt, _ in self._items(tree):
            tree.remove(stmt)
        names = parse_names(entry)
        if not names:
            return
        monogr = tree.ensure(self.monogr)
        for name in names:
            stmt = tree.new(monogr, Step("respStmt"))
            etree.SubElement(stmt, tree.q("resp")).text = "organiser"
            build_name(tree, stmt, name)


def complete_printed(tree: Tree) -> None:
    """
    Keep the biblStruct of printed matter consistent after a write: a new monogr gets the
    document's title (title[@level="m"]), as in header_builder; a biblStruct left with
    nothing but that title is removed.
    """
    for bibl_struct in tree.find_all(parse_path('fileDesc/sourceDesc/biblStruct[@type="printed"]')):
        monogr = tree.find((Step("monogr"),), bibl_struct)
        if monogr is None:
            continue
        content = [c for c in monogr if isinstance(c.tag, str) and not Step("title", (("level", "m"),)).matches(c)]
        title = tree.find((Step("title", (("level", "m"),)),), monogr)
        if not content:
            tree.remove(bibl_struct)
            continue
        if title is None:
            source = tree.find(parse_path('fileDesc/titleStmt/title[@level="a"][not(@type)]'))
            if source is None:
                source = tree.find(parse_path('fileDesc/titleStmt/title[@level="a"]'))
            if source is not None and text_of(source):
                tree.new(monogr, Step("title", (("level", "m"),)), text_of(source))


# --- field id -> mapping --------------------------------------------------------------------------------------------

MS = "fileDesc/sourceDesc/msDesc"
SUPPORT = f"{MS}/physDesc/objectDesc/supportDesc"
SENT = 'profileDesc/correspDesc/correspAction[@type="sent"]'
RECEIVED = 'profileDesc/correspDesc/correspAction[@type="received"]'
MONOGR = 'fileDesc/sourceDesc/biblStruct[@type="printed"]/monogr'
PUBLISHED = f'{MS}/additional/listBibl/bibl[@type="published"]'

MAPPINGS: dict[str, TeiMapping] = {
    # A1
    "doc_id": TextMapping('fileDesc/publicationStmt/idno[@type="document-id"]'),
    "doc_type": DocTypeMapping(),
    "title": TextMapping('fileDesc/titleStmt/title[@level="a"][not(@type)]'),
    "supplied_title": TextMapping('fileDesc/titleStmt/title[@level="a"][@type="supplied"]'),
    "authors": NamesMapping("fileDesc/titleStmt", wrapper="author", person=True, name_tags=("persName",),
                            mirror=f"{MS}/msContents/msItem", mirror_wrapper="author"),
    "corporate_author": NamesMapping("fileDesc/titleStmt", wrapper="author", person=False, name_tags=("orgName",)),
    # A2
    "country": TextMapping(f"{MS}/msIdentifier/country"),
    "city": TextMapping(f"{MS}/msIdentifier/settlement"),
    "repository": TextMapping(f"{MS}/msIdentifier/repository"),
    "collection": TextMapping(f"{MS}/msIdentifier/collection"),
    "shelfmark": TextMapping(f'{MS}/msIdentifier/idno[@type="shelfmark"]'),
    # A3
    "date": DateMapping(f"{MS}/history/origin/origDate"),
    "date_evidence": DateEvidenceMapping(),
    "place": PlaceMapping(f"{MS}/history/origin/origPlace"),
    # A4
    "extent": TextMapping(f"{SUPPORT}/extent"),
    "material": TextMapping(f"{SUPPORT}/support"),
    "form": ChoiceAttrMapping(f"{MS}/physDesc/objectDesc", "form", OBJECT_FORMS, {"transcript": "transcript by someone else"}),
    "writing": WritingMapping(),
    "letterhead": TextMapping(f'{MS}/physDesc/additions[@type="letterhead"]'),
    "later_additions": LaterAdditionsMapping(),
    "damage": TextMapping(f"{SUPPORT}/condition"),
    "enclosures": TextMapping(f"{MS}/physDesc/accMat"),
    # A5
    "languages": LanguagesMapping(),
    "summary": TextMapping("profileDesc/abstract/p"),
    "keywords": ListMapping("profileDesc/textClass/keywords", "term"),
    "names": NamesMapping('fileDesc/notesStmt/note[@type="entities"]'),
    "related": ListMapping("fileDesc/notesStmt", "relatedItem/bibl"),
    # A6
    "publishable": ChoiceAttrMapping("fileDesc/publicationStmt/availability", "status", AVAILABILITY),
    "restriction": TextMapping("fileDesc/publicationStmt/availability/p"),
    "rights_holder": TextMapping("fileDesc/publicationStmt/availability/licence"),
    # A7 (the image files are in facsimile, outside the header)
    "not_photographed": TextMapping(f"{SUPPORT}/foliation"),
    "photographed_by": RespStmtMapping("photography"),
    "form_filled_by": RespStmtMapping("metadata"),
    "remarks": TextMapping("fileDesc/notesStmt/note[not(@type)]"),
    # B
    "senders": NamesMapping(SENT),
    "sent_place": TextMapping(f"{SENT}/placeName"),
    "sent_date": DateMapping(f"{SENT}/date"),
    "addressees": NamesMapping(RECEIVED),
    "received_place": TextMapping(f"{RECEIVED}/placeName"),
    "received_date": DateMapping(f"{RECEIVED}/date"),
    "replies_to": TextMapping('profileDesc/correspDesc/correspContext/ref[@type="replyTo"]'),
    "replied_by": TextMapping('profileDesc/correspDesc/correspContext/ref[@type="repliedBy"]'),
    "scribe": NamesMapping(SENT, person=True, role="scribe"),
    # C
    "event": MixedTextMapping(f"{MONOGR}/meeting"),
    "event_dates": DateMapping(f"{MONOGR}/meeting/date"),
    "event_place": TextMapping(f"{MONOGR}/meeting/placeName"),
    "organisers": OrganisersMapping(),
    "publisher": TextMapping(f"{MONOGR}/imprint/publisher"),
    "creator_role": TextMapping('fileDesc/notesStmt/note[@type="participation"]'),
    # D
    "stage": TextMapping(f'{MS}/msContents/msItem/note[@type="stage"]'),
    "occasion": TextMapping("profileDesc/creation"),
    "published_as": MixedTextMapping(PUBLISHED),
    "differs": PrefixedTextMapping(f'{PUBLISHED}/note[@type="differences"]', "Differences from the manuscript: "),
}


def read_fields(tei: etree._Element) -> dict[str, str]:
    """All form entries found in a TEI header, field id -> entry (lists joined with semicolons)."""
    result: dict[str, str] = {}
    for field_id, mapping in MAPPINGS.items():
        value = as_text(mapping.read(tei))
        if value:
            result[field_id] = value
    return result

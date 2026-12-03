"""A component as code: a React component in a JSX file, which renders as the Preview does."""

import json
import re
from collections.abc import Mapping
from copy import copy
from dataclasses import dataclass
from typing import Final

from compono.graph.evaluate import Evaluation, NodeResult, evaluate
from compono.graph.library import COMPONENT_OUTPUT_ID
from compono.graph.model import Graph, Node, Wire
from compono.graph.node_types import (
    MAX_ITERATIONS,
    Choose,
    Code,
    CodeContext,
    Group,
    Js,
    Jsx,
    NodeError,
    NodeType,
    bare,
    expression,
    js_of,
    known,
    literal,
    markup,
    object_key,
)
from compono.graph.repeats import Zone, zones_of
from compono.graph.sockets import StateKind
from compono.graph.values import Element, Value, from_json
from compono.nodes.component import COMPONENT_INPUT, render_path

# Words JavaScript keeps for itself, which can't name a prop
RESERVED: Final = frozenset(
    {
        "await",
        "break",
        "case",
        "catch",
        "class",
        "const",
        "continue",
        "debugger",
        "default",
        "delete",
        "do",
        "else",
        "enum",
        "export",
        "extends",
        "false",
        "finally",
        "for",
        "function",
        "if",
        "implements",
        "import",
        "in",
        "instanceof",
        "interface",
        "let",
        "new",
        "null",
        "package",
        "private",
        "protected",
        "public",
        "return",
        "static",
        "super",
        "switch",
        "this",
        "throw",
        "true",
        "try",
        "typeof",
        "var",
        "void",
        "while",
        "with",
        "yield",
    }
)

# Attributes that React spells another way
REACT_NAMES: Final = {
    "class": "className",
    "tabindex": "tabIndex",
    "for": "htmlFor",
    "colspan": "colSpan",
    "rowspan": "rowSpan",
    "autocomplete": "autoComplete",
    "stroke-width": "strokeWidth",
    "stroke-linecap": "strokeLinecap",
    "stroke-linejoin": "strokeLinejoin",
    "fill-rule": "fillRule",
}


class CodeError(Exception):
    """The graph can't be code yet, and why: each node in error, or what code can't do."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class Generated:
    filename: str
    code: str


def component_name(name: str) -> str:
    """The component's name for React: its words, each with a capital, like PricingCard."""
    words = "".join(
        letter if letter.isascii() and letter.isalnum() else " " for letter in name
    ).split()
    joined = "".join(word[:1].upper() + word[1:] for word in words)
    if not joined or joined[0].isdigit():
        return f"Component{joined}"

    return joined


def _jsx_of(element: Element) -> Jsx:
    """A rendered element as JSX, as the Preview shows it."""
    return Jsx(
        tag=element.tag,
        attributes=(
            ("key", element.key or None),
            ("class", element.class_name or None),
            ("style", {name: value for name, value in element.style} or None),
            *element.attributes,
        ),
        children=element.children,
    )


class _Printer:
    """Writes JSX, with a variable for each tag that depends on the props."""

    def __init__(self, taken: set[str], parent: _Printer | None = None) -> None:
        self.tags: list[str] = []
        self.fragment: str | None = None
        self.create_element: str | None = None
        self.carry_fragment: str | None = None
        # Names the tags' variables can't have, like the props'
        self.taken = taken
        self.parent = parent
        self.remaining_items: str | None = None
        self.use_state: str | None = None
        self.state_helpers: tuple[str, str] | None = None
        self.state_declarations: list[str] = []

    def _name(self, prefix: str) -> str:
        number = 1
        while (name := prefix if number == 1 else f"{prefix}{number}") in self.taken:
            number += 1
        self.taken.add(name)
        return name

    def _fragment(self) -> str:
        if self.parent is not None:
            return self.parent._fragment()
        if self.fragment is None:
            self.fragment = self._name("Fragment")
        return self.fragment

    def budget(self) -> str:
        if self.parent is not None:
            return self.parent.budget()
        if self.remaining_items is None:
            self.remaining_items = self._name("remainingItems")
        return self.remaining_items

    def state_runtime(self) -> tuple[str, str]:
        if self.parent is not None:
            return self.parent.state_runtime()
        if self.state_helpers is None:
            self.use_state = self._name("useState")
            entries = self._name("stateValues")
            update = self._name("updateStateValues")
            read = self._name("readState")
            reference = self._name("stateReference")
            self.state_helpers = (read, reference)
            self.state_declarations = [
                f"  const [{entries}, {update}] = {self.use_state}({{}});",
                f"  const {read} = (id, kind, initial) => {entries}[id]?.kind === kind ? {entries}[id].value : initial;",
                f"  const {reference} = (id, kind, initial) => (mode, value) => {update}(previous => {{",
                "    if (mode === 'reset') {",
                "      if (!globalThis.Object.hasOwn(previous, id)) return previous;",
                "      const { [id]: retired, ...rest } = previous; return rest;",
                "    }",
                "    const current = previous[id]?.kind === kind ? previous[id].value : initial;",
                "    const next = mode === 'toggle' ? !current : value;",
                "    const valid = next === null || (kind === 'boolean' ? typeof next === 'boolean' : kind === 'text' ? typeof next === 'string' : globalThis.Number.isFinite(next) && (kind !== 'integer' || globalThis.Number.isInteger(next)));",
                "    return valid && !globalThis.Object.is(next, current) ? { ...previous, [id]: { kind, value: next } } : previous;",
                "  });",
            ]
        return self.state_helpers

    def compact_fragments(self) -> str:
        if self.parent is not None:
            return self.parent.compact_fragments()
        if self.carry_fragment is None:
            self.carry_fragment = self._name("carryFragment")
            self.create_element = self._name("createElement")
            fragment = self._fragment()
            self.tags.append(
                f"function {self.carry_fragment}(previous, next) {{\n"
                f"    if (previous?.type !== {fragment} || previous.key !== null ||\n"
                f"        next?.type !== {fragment} || next.key !== null) return next;\n"
                "    const children = next.props.children;\n"
                "    if (children === previous) return previous;\n"
                "    if (!globalThis.Array.isArray(children) || !children.includes(previous)) return next;\n"
                "    const flattened = children.flatMap(child => child === previous ? previous.props.children ?? [] : [child]);\n"
                f"    return {self.create_element}({fragment}, null, ...flattened);\n"
                "  }"
            )
        return self.carry_fragment

    def _tag(self, jsx: Jsx) -> str:
        if isinstance(jsx.tag, Js):
            # JSX takes a tag from a variable with a capital
            name = self._name("Tag")
            self.tags.append(f"const {name} = {bare(expression(jsx.tag))};")
            return name

        if jsx.tag == "" and any(
            name == "key" and value is not None for name, value in jsx.attributes
        ):
            return self._fragment()

        return jsx.tag

    @staticmethod
    def _attribute(name: str, value: Code) -> str:
        if value is None or value is False:
            return ""

        name = REACT_NAMES.get(name, name)
        if value is True:
            return f" {name}"

        if isinstance(value, Js):
            return f" {name}={{{bare(expression(value))}}}"

        if isinstance(value, str) and re.fullmatch(r'[^"&\\{}\n\r]*', value):
            return f' {name}="{value}"'

        if markup(value):
            raise TypeError(f"{name} can't be an element")

        return f" {name}={{{literal(known(value))}}}"

    @staticmethod
    def _text(value: Code) -> str | None:
        """A child that's text, or None for one that's an element."""
        if isinstance(value, Js):
            return f"{{{bare(expression(value))}}}"

        if isinstance(value, str):
            # JSX trims a line's ends and reads braces, tags and entities in text, so such text is a string
            if value == value.strip() and re.fullmatch(r"[^{}<>&\n\r]+", value):
                return value
            return f"{{{json.dumps(value, ensure_ascii=False)}}}"

        if isinstance(value, int | float) and not isinstance(value, bool):
            return f"{{{literal(value)}}}"

        return None

    @staticmethod
    def _is_tag(tag: str, allowed: tuple[str, ...]) -> str:
        if len(allowed) == 1:
            return f"{tag} === {literal(allowed[0])}"
        return f"{json.dumps(allowed)}.includes({tag})"

    def lines(self, node: Jsx | Element, indent: str) -> list[str]:
        """The element's lines, each with its indent."""
        jsx = node if isinstance(node, Jsx) else _jsx_of(node)
        tag = self._tag(jsx)
        attributes = "".join(
            self._attribute(name, value)
            for name, value in jsx.attributes
            if not (tag == "" and name == "key")
        )
        if isinstance(jsx.tag, Js):
            attributes += "".join(
                self._attribute(
                    name,
                    Js(
                        f"{self._is_tag(tag, allowed)} ? {self.expression_of(value)} : undefined"
                    ),
                )
                for allowed, name, value in jsx.tag_attributes
            )
        children = [
            child
            for child in jsx.children
            if markup(child) or self._text(child) is not None
        ]
        if not children:
            return [f"{indent}<{tag}{attributes} />" if tag else f"{indent}<></>"]

        if isinstance(jsx.tag, Js) and jsx.childless_tags:
            # A caller can supply another tag even when the preview has children.
            body = (
                children[0] if len(children) == 1 else Jsx("", children=tuple(children))
            )
            is_void = Js(self._is_tag(tag, jsx.childless_tags))
            children = [Choose(is_void, None, body)]

        texts = [self._text(child) for child in children]
        one_line = (
            f"{indent}<{tag}{attributes}>{''.join(t or '' for t in texts)}</{tag}>"
        )
        if all(text is not None for text in texts) and len(one_line) <= 100:
            return [one_line]

        inner = f"{indent}  "
        lines = [f"{indent}<{tag}{attributes}>"]
        for child, text in zip(children, texts, strict=True):
            if text is not None:
                lines.append(f"{inner}{text}")
            elif isinstance(child, Choose):
                lines += self.choose(child, inner, "{", "}")
            elif isinstance(child, Jsx | Element):
                lines += self.lines(child, inner)
        lines.append(f"{indent}</{tag}>")
        return lines

    def branch(self, code: Code, indent: str) -> list[str] | str:
        """A branch of a choice: an expression, or the lines of an element."""
        if isinstance(code, Choose):
            return self.choose(code, indent, "", "")

        if isinstance(code, Jsx | Element):
            return self.lines(code, indent)

        written = js_of(code)
        return "null" if written is None else bare(written)

    def expression_of(self, code: Code) -> str:
        """A JavaScript expression, including JSX embedded in data."""
        if isinstance(code, dict):
            fields = ", ".join(
                f"{object_key(name)}: {self.expression_of(value)}"
                for name, value in code.items()
            )
            return "{" + fields + "}"
        if isinstance(code, tuple):
            return f"[{', '.join(map(self.expression_of, code))}]"
        if markup(code):
            written = self.branch(code, "")
            return (
                "(" + "\n".join(written) + ")" if isinstance(written, list) else written
            )
        return js_of(code) or "null"

    def choose(
        self, choose: Choose, indent: str, opening: str, closing: str
    ) -> list[str]:
        """One of two branches by its condition, in braces as a child or bare to return."""
        test = choose.condition.code
        then = self.branch(choose.then, f"{indent}  ")
        otherwise = self.branch(choose.otherwise, f"{indent}  ")
        if isinstance(then, str) and isinstance(otherwise, str):
            return [f"{indent}{opening}{test} ? {then} : {otherwise}{closing}"]

        lines = [
            f"{indent}{opening}{test} ? " + (then if isinstance(then, str) else "(")
        ]
        if isinstance(then, list):
            lines += [*then, f"{indent})"]
        lines[-1] += " : " + (otherwise if isinstance(otherwise, str) else "(")
        if isinstance(otherwise, list):
            lines += [*otherwise, f"{indent})"]
        lines[-1] += closing
        return lines


class _Generator:
    def __init__(
        self,
        graph: Graph,
        node_types: Mapping[str, NodeType],
        printer: _Printer,
        *,
        bindings: Mapping[str, Code] | None = None,
        prop_values: Mapping[str, Value] | None = None,
        active_components: frozenset[str] = frozenset(),
        path: tuple[Code, ...] = (),
    ) -> None:
        self.graph = graph
        self.node_types = node_types
        self.printer = printer
        self.bindings = bindings
        self.active_components = active_components
        self.path = path
        self.zones = zones_of(graph.nodes)
        self.scope: tuple[_Generator, Zone, Mapping[str, Code]] | None = None
        self.evaluation: Evaluation = evaluate(
            graph, node_types, prop_values=prop_values
        )
        # The first of two nodes with one id, as evaluating takes it
        self.nodes: dict[str, Node] = {}
        for node in graph.nodes:
            self.nodes.setdefault(node.id, node)
        # The wires evaluation accepted, by the input they go into.
        self.into: dict[tuple[str, str], Wire] = {
            (wire.to.node, wire.to.socket): wire
            for wire in graph.wires
            if wire.id not in self.evaluation.wires
        }
        self.props = {prop.id: prop for prop in graph.props}
        self._dynamic: dict[str, bool] = {}
        self._outputs: dict[str, Mapping[str, Code]] = {}

    def wires_into(self, node_id: str) -> list[Wire]:
        return [
            wire
            for (to, _), wire in self.into.items()
            if to == node_id and wire.id not in self.evaluation.inactive_wires
        ]

    def dynamic(self, node_id: str) -> bool:
        """Whether the node's outputs depend on the props."""
        if node_id not in self._dynamic:
            node = self.nodes[node_id]
            if node.type == COMPONENT_INPUT.type:
                self._dynamic[node_id] = self.bindings is None or any(
                    isinstance(value, Js) or markup(value)
                    for value in self.bindings.values()
                )
            else:
                kind = self.node_types.get(node.type)
                self._dynamic[node_id] = (kind is not None and kind.code_always) or any(
                    self.dynamic(wire.from_.node) for wire in self.wires_into(node_id)
                )
        return self._dynamic[node_id]

    def value(self, node: Node, socket: str, typed: Value) -> Code:
        """What goes into an input: its wire's value, or what's typed in when the wire brings Nothing."""
        wire = self.into.get((node.id, socket))
        if wire is None:
            return typed

        brought = self.output(wire.from_.node, wire.from_.socket)
        options = self.evaluation.choice_options.get(wire.id)
        if options is not None:
            if isinstance(brought, Js):
                value = expression(brought)
                allowed = ", ".join(map(literal, options))
                brought = Js(f"([{allowed}].includes({value}) ? {value} : undefined)")
            elif not isinstance(brought, str) or brought not in options:
                return typed

        if isinstance(brought, Js):
            # A wire that never brings Nothing needs nothing to fall back to
            if not brought.may_be_nothing:
                return brought
            return Js(expression(brought), fallback=typed)

        # A wire that brings Nothing counts as no wire
        return typed if brought is None else brought

    def output(self, node_id: str, socket: str) -> Code:
        if self.scope is not None:
            outer, zone, bindings = self.scope
            if node_id == zone.entry.id:
                return bindings.get(socket)
            if node_id not in zone.members and node_id != zone.exit.id:
                return outer.output(node_id, socket)
        node = self.nodes[node_id]
        if node.type == COMPONENT_INPUT.type:
            if self.bindings is not None:
                return self.bindings.get(socket)
            prop = self.props.get(socket)
            return None if prop is None else Js(prop.name)

        result: NodeResult = self.evaluation.nodes[node_id]
        if self.scope is not None and result.error:
            raise CodeError([result.error])
        if not self.dynamic(node_id):
            return result.outputs.get(socket)

        if node_id not in self._outputs:
            self._outputs[node_id] = self.code(node, result)
        return self._outputs[node_id].get(socket)

    def code(self, node: Node, result: NodeResult) -> Mapping[str, Code]:
        if (zone := self.zones.get(node.id)) is not None:
            return self._repeat(zone)
        node_type = self.node_types[node.type]
        inputs = {
            each.id: self.value(node, each.id, each.local_value(node.values))
            for each in result.sockets.inputs
        }
        if node_type.component_graph is not None:
            return {
                COMPONENT_OUTPUT_ID: self._component(
                    node.type,
                    inputs,
                    result.inputs,
                    self.printer,
                    (*self.path, node.id),
                )
            }
        if node_type.code is None:
            raise CodeError([f"{node_type.name} can't take a prop in code yet"])

        def group_value(group: Group, row: str) -> Code:
            socket = f"{group.id}/{row}"
            try:
                typed = from_json(node.values.get(socket), group.type)
            except ValueError:
                # The preview only accepts a stale local value while its wire is supplying the input.
                typed = None
            return self.value(node, socket, typed)

        def group_values(group: Group) -> tuple[Code, ...]:
            return tuple(
                group_value(group, row) for row in node.groups.get(group.id, [])
            )

        def inactive_group(id_: str) -> tuple[Code, ...]:
            for group in result.sockets.inactive_groups:
                if group.id == id_:
                    return group_values(group)
            return ()

        groups = {group.id: group_values(group) for group in result.sockets.groups}
        properties: dict[str, Code] = {
            prop.id: inputs[prop.id]
            if prop.id in node.exposed and prop.id in inputs
            else (
                from_json(node.properties[prop.id], prop.type)
                if prop.id in node.properties
                else prop.default
            )
            for prop in node_type.properties
        }

        def inactive_input(socket: str) -> Code:
            for each in result.sockets.inactive_inputs:
                if each.id == socket:
                    try:
                        typed = each.local_value(node.values)
                    except ValueError as error:
                        raise NodeError(f"{each.label} {error}") from error
                    return self.value(node, socket, typed)
            return None

        try:
            return node_type.code(
                CodeContext(
                    inputs=inputs,
                    groups=groups,
                    properties=properties,
                    fields=node.fields,
                    expression_of=self.printer.expression_of,
                    outputs=result.sockets.outputs,
                    inactive_input=inactive_input,
                    inactive_group=inactive_group,
                    input_sockets=result.sockets.inputs,
                    input_values=result.inputs,
                    node_types=self.node_types,
                    render_iteration=lambda kind, bindings, values, key: (
                        self._iteration(kind, bindings, values, key, node.id)
                    ),
                    state_code=lambda kind, value: self._state(node.id, kind, value),
                    wired_inputs=frozenset(
                        wire.to.socket for wire in self.wires_into(node.id)
                    ),
                    style=node.style,
                )
            )
        except NodeError as error:
            raise CodeError([f"{node_type.name}: {error}"]) from error

    def _state(self, node: str, kind: StateKind, initial: Code) -> tuple[Js, Js]:
        read, reference = self.printer.state_runtime()
        path = (
            "["
            + ", ".join(self.printer.expression_of(part) for part in (*self.path, node))
            + "]"
        )
        args = f"globalThis.JSON.stringify({path}), {literal(kind)}, {self.printer.expression_of(initial)}"
        return Js(f"{read}({args})"), Js(f"{reference}({args})", nothing=False)

    def _repeat(self, zone: Zone) -> Mapping[str, Code]:
        write = self.printer.expression_of
        entry = zone.entry
        active = self.evaluation.nodes[entry.id].sockets.inputs
        inputs = {
            socket.id: self.value(entry, socket.id, socket.local_value(entry.values))
            for socket in active
        }
        carried = {name: inputs.get(name) for name in zone.variable_ids}
        items = inputs.get("list")
        count = inputs.get("iterations")
        counted = "iterations" in inputs
        if (
            not carried
            or (counted and count == 0)
            or (not counted and (items is None or items == ()))
        ):
            return carried

        state = self.printer._name("repeatState")
        sequence = self.printer._name("repeatItems")
        length = self.printer._name("repeatCount")
        index = self.printer._name("iteration")
        lookup = {name: Js(f"{state}[{literal(name)}]") for name in carried}
        local = copy(self)
        local.printer = _Printer(self.printer.taken, parent=self.printer)
        local._dynamic = {}
        local._outputs = {}
        local.path = (*self.path, entry.id, Js(index, nothing=False))
        local.scope = (
            self,
            zone,
            {
                **lookup,
                "iteration": Js(index, nothing=False),
                "item": Js(f"{sequence}[{index}]"),
            },
        )
        updates = {
            name: local.value(zone.exit, name, None)
            if (zone.exit.id, name) in self.into
            else value
            for name, value in lookup.items()
        }
        initial = ", ".join(
            f"{object_key(name)}: {write(value)}" for name, value in carried.items()
        )
        fragment_fields = {
            field.id
            for field in entry.fields
            if field.type.kind in {"element", "slot", "any"}
        }

        def updated_value(name: str, value: Code) -> str:
            written = local.printer.expression_of(value)
            if name in fragment_fields and value is not lookup[name]:
                compact = local.printer.compact_fragments()
                return f"{compact}({expression(lookup[name])}, {written}) ?? null"
            return f"{written} ?? null"

        next_state = ", ".join(
            f"{object_key(name)}: {updated_value(name, value)}"
            for name, value in updates.items()
        )
        run = self.printer._name("repeatZone")
        budget = self.printer.budget()
        size = f"{write(count)} ?? 1" if counted else f"{sequence}.length"
        lines = [
            f"const {run} = (() => {{",
            "  let result;",
            "  return () => {",
            "    if (result !== undefined) return result;",
            f"    const {sequence} = {write(items)} ?? [];",
            f"    const {length} = {size};",
            f'    if (!globalThis.Number.isSafeInteger({length}) || {length} < 0) throw new RangeError("Invalid iteration count");',
            f'    if ({length} > {budget}) throw new RangeError("A render can use up to {MAX_ITERATIONS} loop items");',
            f"    {budget} -= {length};",
            f"    let {state} = {{{initial}}};",
            f"    for (let {index} = 0; {index} < {length}; {index}++) {{",
            *(f"      {declaration}" for declaration in local.printer.tags),
            f"      {state} = {{{next_state}}};",
            "    }",
            f"    return (result = {state});",
            "  };",
            "})();",
        ]
        self.printer.tags.append("\n  ".join(lines))
        return {name: Js(f"{run}()[{literal(name)}]") for name in carried}

    def _component(
        self,
        kind: str,
        bindings: Mapping[str, Code],
        values: Mapping[str, Value],
        printer: _Printer,
        path: tuple[Code, ...],
    ) -> Code:
        target = self.node_types[kind]
        if kind in self.active_components:
            raise CodeError(
                [f"Using {target.name} here creates a circular component reference"]
            )
        assert target.component_graph is not None
        return _Generator(
            target.component_graph,
            self.node_types,
            printer,
            bindings=bindings,
            prop_values=values,
            active_components=self.active_components | {kind},
            path=path,
        ).rendered()

    def _iteration(
        self,
        kind: str,
        bindings: Mapping[str, Code],
        values: Mapping[str, Value],
        key: Js,
        node: str,
    ) -> tuple[str, str]:
        local = _Printer(self.printer.taken, parent=self.printer)
        rendered = self._component(
            kind, bindings, values, local, (*self.path, node, key)
        )
        expression = local.expression_of(
            Jsx("", attributes=(("key", key),), children=(rendered,))
        )
        if local.tags:
            expression = (
                "(() => { " + " ".join(local.tags) + f" return {expression}; }})()"
            )
        return expression, self.printer.budget()

    def rendered(self) -> Code:
        path = render_path(
            self.graph, self.evaluation.wires, self.evaluation.inactive_wires
        )
        errors = [f"Wire: {reason}" for reason in path.refused.values()]
        if self.bindings is None:
            errors.extend(
                f"{prop.name} can't name a prop"
                for prop in self.graph.props
                if not re.fullmatch(r"[A-Za-z_$][\w$]*", prop.name)
                or prop.name in RESERVED
            )
        for node_id, node in self.nodes.items():
            if node_id in path.nodes:
                error = self.evaluation.nodes[node_id].error
                if error is not None:
                    node_type = self.node_types.get(node.type)
                    errors.append(
                        f"{node_type.name if node_type else 'A node'}: {error}"
                    )
        if errors:
            raise CodeError(errors)
        return None if path.output is None else self.value(path.output, "render", None)


def generate(graph: Graph, node_types: Mapping[str, NodeType], name: str) -> Generated:
    """The component as JSX. Raises CodeError for render errors or invalid prop names."""
    component = component_name(name)
    printer = _Printer({component, *(prop.name for prop in graph.props)})
    generator = _Generator(graph, node_types, printer)

    render = generator.rendered()
    if isinstance(render, Jsx | Element):
        body = ["  return (", *printer.lines(render, "    "), "  );"]
    elif isinstance(render, Choose):
        body = ["  return (", *printer.choose(render, "    ", "", ""), "  );"]
    elif isinstance(render, Js):
        body = [f"  return {expression(render)};"]
    else:
        body = ["  return null;"]

    props = [
        prop.name
        if (default := from_json(prop.default, prop.type)) is None
        else f"{prop.name} = {literal(default)}"
        for prop in graph.props
    ]
    head = f"export default function {component}({{ {', '.join(props)} }}) {{"
    if not props:
        head = f"export default function {component}() {{"
    elif len(head) > 80:
        # A prop a line, when they don't fit on one
        head = "\n".join(
            [
                f"export default function {component}({{",
                *(f"  {prop}," for prop in props),
                "}) {",
            ]
        )
    imports = ", ".join(
        name if name == alias else f"{name} as {alias}"
        for name, alias in (
            ("Fragment", printer.fragment),
            ("createElement", printer.create_element),
            ("useState", printer.use_state),
        )
        if alias is not None
    )
    lines = [
        *([f'import {{ {imports} }} from "react";', ""] if imports else []),
        head,
        *printer.state_declarations,
        *(
            [f"  let {printer.remaining_items} = {MAX_ITERATIONS};"]
            if printer.remaining_items
            else []
        ),
        *(f"  {tag}" for tag in printer.tags),
        *body,
        "}",
        "",
    ]
    return Generated(filename=f"{component}.jsx", code="\n".join(lines))

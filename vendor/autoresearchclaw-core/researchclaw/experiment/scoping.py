"""Definite local assignment over Python control-flow and lexical scopes.

This is a conservative static diagnostic, not a replacement for isolated execution.
Only local bindings are checked; globals and deferred closure reads are not guessed.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field


class Bindings(ast.NodeVisitor):
    """Collect bindings of one scope, excluding nested and comprehension scopes."""

    def __init__(self):
        self.names: set[str] = set()
        self.external: set[str] = set()

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.names.add(node.id)

    def visit_FunctionDef(self, node):
        self.names.add(node.name)

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef

    def visit_Lambda(self, node):
        pass

    def visit_Import(self, node):
        self.names.update(alias.asname or alias.name.split(".")[0] for alias in node.names)

    def visit_ImportFrom(self, node):
        self.names.update(alias.asname or alias.name for alias in node.names if alias.name != "*")

    def visit_Global(self, node):
        self.external.update(node.names)

    visit_Nonlocal = visit_Global

    def visit_ExceptHandler(self, node):
        if node.name:
            self.names.add(node.name)
        for statement in node.body:
            self.visit(statement)

    def visit_ListComp(self, node):
        # Comprehension induction variables belong to its implicit scope.
        for item in ast.walk(node):
            if isinstance(item, ast.NamedExpr):
                self.visit(item.target)

    visit_SetComp = visit_ListComp
    visit_DictComp = visit_ListComp
    visit_GeneratorExp = visit_ListComp

    def visit_MatchAs(self, node):
        if node.name:
            self.names.add(node.name)
        self.generic_visit(node)

    def visit_MatchStar(self, node):
        if node.name:
            self.names.add(node.name)

    def visit_MatchMapping(self, node):
        if node.rest:
            self.names.add(node.rest)
        self.generic_visit(node)


def bindings(statements) -> set[str]:
    collector = Bindings()
    for statement in statements:
        collector.visit(statement)
    return collector.names - collector.external


def _join(states):
    reachable = [state for state in states if state is not None]
    return set.intersection(*(set(state) for state in reachable)) if reachable else None


@dataclass
class Flow:
    normal: set[str] | None
    breaks: list[set[str]] = field(default_factory=list)
    continues: list[set[str]] = field(default_factory=list)
    exits: list[set[str]] = field(default_factory=list)
    raises: list[set[str]] = field(default_factory=list)

    def extend(self, other):
        self.breaks.extend(other.breaks)
        self.continues.extend(other.continues)
        self.exits.extend(other.exits)
        self.raises.extend(other.raises)


class AssignmentCheck:
    def __init__(self, node, filename):
        self.filename = filename
        args = node.args
        self.parameters = {a.arg for a in args.posonlyargs + args.args + args.kwonlyargs}
        self.parameters.update(a.arg for a in (args.vararg, args.kwarg) if a)
        self.locals = bindings(node.body) | self.parameters
        self.warnings: dict[tuple[str, int], str] = {}

    def read(self, node, state):
        if node.id in self.locals and node.id not in state:
            self.warnings[node.id, node.lineno] = (
                f"[{self.filename}:{node.lineno}] Local variable '{node.id}' may be read "
                "before assignment on a reachable path — possible UnboundLocalError"
            )

    def target(self, node, state, delete=False):
        if isinstance(node, ast.Name):
            if delete:
                self.read(node, state)
                state.discard(node.id)
            else:
                state.add(node.id)
        elif isinstance(node, (ast.Tuple, ast.List)):
            for item in node.elts:
                self.target(item, state, delete)
        elif isinstance(node, ast.Starred):
            self.target(node.value, state, delete)
        else:
            self.expr(node, state)

    def expr(self, node, state):
        if node is None:
            return
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                self.read(node, state)
        elif isinstance(node, ast.Lambda):
            # Defaults execute now; the body has a deferred, independent scope.
            for default in node.args.defaults + node.args.kw_defaults:
                self.expr(default, state)
        elif isinstance(node, ast.NamedExpr):
            self.expr(node.value, state)
            self.target(node.target, state)
        elif isinstance(node, ast.IfExp):
            self.expr(node.test, state)
            left, right = set(state), set(state)
            self.expr(node.body, left)
            self.expr(node.orelse, right)
            state.update(left & right)
        elif isinstance(node, ast.BoolOp):
            self.expr(node.values[0], state)
            # Later operands can be skipped; their bindings are not definite.
            branch = set(state)
            for value in node.values[1:]:
                self.expr(value, branch)
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            if isinstance(node, ast.GeneratorExp):
                # Only the outer iterable is evaluated at creation. Deferred body
                # reads are verified by the mandatory isolated execution.
                self.expr(node.generators[0].iter, state)
                return
            branch = set(state)
            for generator in node.generators:
                self.expr(generator.iter, branch)
                self.target(generator.target, branch)
                for condition in generator.ifs:
                    self.expr(condition, branch)
            for value in [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]:
                self.expr(value, branch)
        else:
            for child in ast.iter_child_nodes(node):
                self.expr(child, state)

    def block(self, statements, incoming):
        flow = Flow(set(incoming))
        for statement in statements:
            if flow.normal is None:
                break
            if self.may_raise(statement, flow.normal):
                flow.raises.append(set(flow.normal))
            step = self.statement(statement, set(flow.normal))
            flow.normal = step.normal
            flow.extend(step)
        return flow

    def may_raise(self, statement, state):
        if isinstance(statement, (ast.Import, ast.ImportFrom, ast.Assert, ast.AugAssign)):
            return True
        # Nested statement bodies contribute their own exception edges.
        for field_name, value in ast.iter_fields(statement):
            if field_name in {"body", "orelse", "finalbody", "handlers", "cases"}:
                continue
            values = value if isinstance(value, list) else [value]
            for child in values:
                if not isinstance(child, ast.AST):
                    continue
                for node in ast.walk(child):
                    if isinstance(
                        node,
                        (
                            ast.Call,
                            ast.Attribute,
                            ast.Subscript,
                            ast.BinOp,
                            ast.Compare,
                            ast.Await,
                            ast.YieldFrom,
                        ),
                    ):
                        return True
                    if (
                        isinstance(node, ast.Name)
                        and isinstance(node.ctx, ast.Load)
                        and node.id in self.locals
                        and node.id not in state
                    ):
                        return True
        return False

    def statement(self, node, state):
        if isinstance(node, ast.If):
            self.expr(node.test, state)
            truth = bool(node.test.value) if isinstance(node.test, ast.Constant) else None
            left = self.block(node.body, state) if truth is not False else Flow(None)
            right = self.block(node.orelse, state) if truth is not True else Flow(None)
            flow = Flow(_join([left.normal, right.normal]))
            flow.extend(left)
            flow.extend(right)
            return flow
        if isinstance(node, (ast.Return, ast.Raise)):
            self.expr(getattr(node, "value", getattr(node, "exc", None)), state)
            self.expr(getattr(node, "cause", None), state)
            return (
                Flow(None, raises=[state])
                if isinstance(node, ast.Raise)
                else Flow(None, exits=[state])
            )
        if isinstance(node, ast.Break):
            return Flow(None, breaks=[state])
        if isinstance(node, ast.Continue):
            return Flow(None, continues=[state])
        if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            is_for = isinstance(node, (ast.For, ast.AsyncFor))
            self.expr(node.iter if is_for else node.test, state)
            body_state = set(state)
            if is_for:
                self.target(node.target, body_state)
            never = not is_for and isinstance(node.test, ast.Constant) and not bool(node.test.value)
            body = Flow(None) if never else self.block(node.body, body_state)
            always = not is_for and isinstance(node.test, ast.Constant) and bool(node.test.value)
            exhausted = None if always else set(state)  # The loop may execute zero times.
            otherwise = self.block(node.orelse, exhausted) if exhausted is not None else Flow(None)
            return Flow(
                _join([otherwise.normal] + body.breaks),
                exits=body.exits + otherwise.exits,
                raises=body.raises + otherwise.raises,
            )
        if isinstance(node, (ast.Try, ast.TryStar)):
            body = self.block(node.body, state)
            otherwise = (
                self.block(node.orelse, body.normal) if body.normal is not None else Flow(None)
            )
            paths = [otherwise]
            for handler in node.handlers:
                branch = _join(body.raises)
                if branch is None:
                    continue
                self.expr(handler.type, branch)
                if handler.name:
                    branch.add(handler.name)
                handled = self.block(handler.body, branch)
                # Python deletes the exception target on leaving its handler.
                for outgoing in (
                    [handled.normal]
                    + handled.breaks
                    + handled.continues
                    + handled.exits
                    + handled.raises
                ):
                    if outgoing is not None and handler.name:
                        outgoing.discard(handler.name)
                paths.append(handled)
            flow = Flow(_join([path.normal for path in paths]))
            flow.extend(body)
            for path in paths:
                flow.extend(path)
            if node.finalbody:
                finished = Flow(None)
                for category in ("normal", "breaks", "continues", "exits", "raises"):
                    states = (
                        ([flow.normal] if flow.normal is not None else [])
                        if category == "normal"
                        else getattr(flow, category)
                    )
                    for outgoing in states:
                        final = self.block(node.finalbody, outgoing)
                        finished.extend(final)
                        if final.normal is not None:
                            if category == "normal":
                                finished.normal = final.normal
                            else:
                                getattr(finished, category).append(final.normal)
                flow = finished
            return flow
        if isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                self.expr(item.context_expr, state)
                if item.optional_vars:
                    self.target(item.optional_vars, state)
            return self.block(node.body, state)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for value in node.decorator_list + node.args.defaults + node.args.kw_defaults:
                self.expr(value, state)
            state.add(node.name)
        elif isinstance(node, ast.ClassDef):
            for value in node.decorator_list + node.bases + [kw.value for kw in node.keywords]:
                self.expr(value, state)
            state.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            state.update(bindings([node]))
        elif isinstance(node, ast.Assign):
            self.expr(node.value, state)
            for target in node.targets:
                self.target(target, state)
        elif isinstance(node, ast.AnnAssign):
            self.expr(node.value, state)
            if node.value is not None:
                self.target(node.target, state)
        elif isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name):
                self.read(node.target, state)
            else:
                self.expr(node.target, state)
            self.expr(node.value, state)
            self.target(node.target, state)
        elif isinstance(node, ast.Delete):
            for target in node.targets:
                self.target(target, state, delete=True)
        elif isinstance(node, ast.Match):
            self.expr(node.subject, state)
            paths = []
            exhaustive = False
            for case in node.cases:
                branch = set(state) | bindings([case.pattern])
                self.expr(case.guard, branch)
                paths.append(self.block(case.body, branch))
                if (
                    isinstance(case.pattern, ast.MatchAs)
                    and case.pattern.pattern is None
                    and case.guard is None
                ):
                    exhaustive = True
            flow = Flow(_join([path.normal for path in paths] + ([] if exhaustive else [state])))
            for path in paths:
                flow.extend(path)
            return flow
        else:
            self.expr(node, state)
        return Flow(state)


@dataclass(frozen=True)
class ScopeFinding:
    name: str
    line: int
    severity: str
    message: str


def scope_findings(code: str, filename: str) -> list[ScopeFinding]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    findings = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            checker = AssignmentCheck(node, filename)
            checker.block(node.body, checker.parameters)
            # Hard errors are restricted to unconditional straight-line reads
            # before any preceding binding. Branch correlation, exception types,
            # loop invariants and deferred scopes are intentionally not solved.
            certain = set()
            prefix = set(checker.parameters)
            for statement in node.body:
                if not isinstance(
                    statement,
                    (
                        ast.Expr,
                        ast.Assign,
                        ast.AnnAssign,
                        ast.AugAssign,
                        ast.Return,
                        ast.Import,
                        ast.ImportFrom,
                        ast.Pass,
                    ),
                ):
                    break
                if any(
                    isinstance(
                        item,
                        (
                            ast.BoolOp,
                            ast.IfExp,
                            ast.Compare,
                            ast.Lambda,
                            ast.GeneratorExp,
                            ast.ListComp,
                            ast.SetComp,
                            ast.DictComp,
                            ast.NamedExpr,
                        ),
                    )
                    for item in ast.walk(statement)
                ):
                    # These expressions have conditional/deferred evaluation or
                    # internal binding order. Keep their diagnostics advisory.
                    break
                for item in ast.walk(statement):
                    if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Load):
                        if item.id in checker.locals and item.id not in prefix:
                            certain.add((item.id, item.lineno))
                prefix.update(bindings([statement]))
            for (name, line), message in checker.warnings.items():
                severity = "error" if (name, line) in certain else "warning"
                if severity == "warning":
                    message = (
                        f"[{filename}:{line}] Potential local-assignment risk for '{name}'; "
                        "conditional or exceptional flow requires isolated execution review"
                    )
                findings.append(ScopeFinding(name, line, severity, message))
    return findings


def check_scoping(code: str, filename: str) -> list[str]:
    return [finding.message for finding in scope_findings(code, filename)]
